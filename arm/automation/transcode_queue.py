"""
C52: transcode at set hours (an option, off by default).

With TRANSCODE_QUEUE on, a disc is ripped right away, then its job waits as "waiting_transcode" with the
drive freed (so the next disc can go in) until its turn: inside TRANSCODE_START-TRANSCODE_END, at most
TRANSCODE_AT_ONCE transcodes at a time, optionally not while a disc rips, in queue order. Home can start a
job now, move it up or down, and pause the queue. The ripper process waits; the raw files stay until the
transcode is done, as before.
"""
import datetime
import logging
import time

from arm.automation import settings, store

WAITING = "waiting_transcode"
POLL_SECONDS = 60


def enabled():
    return bool(settings.get("TRANSCODE_QUEUE"))


def _minutes(text):
    hours, minutes = str(text or "0:0").split(":")[:2]
    return int(hours) * 60 + int(minutes)


def hours_text():
    return f"{settings.get('TRANSCODE_START')}-{settings.get('TRANSCODE_END')}"


def in_hours(now=None):
    """Inside the transcode hours; a window may cross midnight (23:00-07:00); start = end means all day"""
    now = now or datetime.datetime.now()
    start, end = _minutes(settings.get("TRANSCODE_START")), _minutes(settings.get("TRANSCODE_END"))
    current = now.hour * 60 + now.minute
    if start == end:
        return True
    return start <= current < end if start < end else (current >= start or current < end)


# ---------------------------------------------------------------- the queue (state.json)

def state():
    saved = store.load_state().get("transcode_queue") or {}
    return {"order": list(saved.get("order") or []), "run_now": list(saved.get("run_now") or []),
            "paused": bool(saved.get("paused"))}


def _save(queue):
    store.update_state(transcode_queue=queue)


def add(job_id):
    queue = state()
    if job_id not in queue["order"]:
        queue["order"].append(job_id)
        _save(queue)


def remove(job_id):
    queue = state()
    queue["order"] = [j for j in queue["order"] if j != job_id]
    queue["run_now"] = [j for j in queue["run_now"] if j != job_id]
    _save(queue)


def start_now(job_id):
    queue = state()
    if job_id not in queue["run_now"]:
        queue["run_now"].append(job_id)
    _save(queue)


def move(job_id, step):
    """Move a waiting job up (step -1) or down (+1) among the jobs still waiting"""
    queue = state()
    live = waiting_jobs()
    order = [j for j in queue["order"] if j in live]
    if job_id not in order:
        return False
    index = order.index(job_id)
    other = index + step
    if not 0 <= other < len(order):
        return False
    order[index], order[other] = order[other], order[index]
    queue["order"] = order + [j for j in queue["order"] if j not in order]
    _save(queue)
    return True


def set_paused(paused):
    queue = state()
    queue["paused"] = bool(paused)
    _save(queue)


# ---------------------------------------------------------------- whose turn it is

def _jobs(*statuses):
    from arm.models.job import Job
    from arm.ui import db
    try:
        return [job.job_id for job in Job.query.filter(Job.status.in_(statuses)).all()]
    finally:
        db.session.rollback()  # end the read so the other processes can write


def waiting_jobs():
    return _jobs(WAITING)


def may_start(job_id, now=None):
    """(True/False, why) for a waiting job"""
    queue = state()
    if job_id in queue["run_now"]:
        return True, "started by you"
    if queue["paused"]:
        return False, "the queue is paused"
    if not in_hours(now):
        return False, f"transcodes run {hours_text()}"
    if settings.get("TRANSCODE_NOT_WHILE_RIPPING") and _jobs("ripping", "info"):
        return False, "a disc is ripping"
    if len(_jobs("transcoding")) >= max(1, settings.get("TRANSCODE_AT_ONCE") or 1):
        return False, "another transcode is running"
    waiting = waiting_jobs()
    first = next((j for j in queue["order"] if j in waiting), job_id)
    if first != job_id:
        return False, "waiting for the jobs ahead of it"
    return True, "its turn"


def _release_drive(job):
    """Free the drive for the next disc (the rip is done and the disc ejected)"""
    from arm.ui import db
    try:
        drive = job.drive
        if drive is not None and drive.job_id_current == job.job_id:
            drive.release_current_job()
            db.session.commit()
    except Exception as error:  # noqa: BLE001 - the queue works without it, the drive is just held longer
        logging.info(f"Transcode queue: couldn't free the drive: {error}")
        db.session.rollback()


def wait_turn(job, poll=POLL_SECONDS, sleep=time.sleep):
    """
    Right before the transcode: with the queue on, wait for this job's turn. Returns True if it waited.
    Only for jobs whose disc is already ripped to files (not HandBrake reading the disc itself).
    """
    if not enabled():
        return False
    from arm.ripper import utils
    add(job.job_id)
    utils.database_updater({"status": WAITING}, job)
    _release_drive(job)
    store.update_job(job.job_id, queued=time.time())
    logging.info(f"Transcode queued (transcodes run {hours_text()}); the drive is free for the next disc")
    while True:
        ok, why = may_start(job.job_id)
        if ok:
            break
        sleep(poll)
    # Take the slot before leaving the queue, so the next job doesn't see an empty slot in between
    utils.database_updater({"status": "transcoding"}, job)
    remove(job.job_id)
    store.update_job(job.job_id, queued=None)
    logging.info(f"Transcode starting: {why}")
    return True


def summary():
    """For Home: on/off, hours, paused, and each waiting job's place and reason"""
    if not enabled():
        return None
    queue = state()
    waiting = waiting_jobs()
    order = [j for j in queue["order"] if j in waiting] + [j for j in waiting if j not in queue["order"]]
    return {"hours": hours_text(), "paused": queue["paused"], "in_hours": in_hours(),
            "jobs": [{"job_id": j, "place": i + 1, "why": may_start(j)[1]} for i, j in enumerate(order)]}


def orphans():
    """
    Jobs left "waiting_transcode" by a restart of the container (their ripper process is gone): mark them
    failed with where the rip is, so they don't wait forever. Called from the maintenance tick.
    """
    from arm.models.job import Job
    from arm.ripper import utils
    from arm.ui import db
    found = []
    for job in Job.query.filter(Job.status == WAITING).all():
        if utils.job_process_running(job):
            continue
        job.status = "fail"
        job.errors = ("A2RM was restarted while this job waited to transcode. The rip stays in the raw folder "
                      "for CLEANUP_LEFTOVER_DAYS days; rip the disc again, or transcode those files by hand.")
        found.append(job.job_id)
        store.add_attention(job.job_id, "queue", job.errors, "bad")
        remove(job.job_id)
    if found:
        db.session.commit()
        logging.warning(f"Transcode queue: jobs {found} were waiting when A2RM restarted; marked failed")
    return found
