"""
C52: transcode at set hours. Rip now, transcode in the hours, one at a time, in queue order, with
Start now / Up / Down / Pause on Home. The database is faked: only the queue logic is tested.
"""
import datetime
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, '/opt/arm')
import arm.config.config as cfg  # noqa: E402
from arm.automation import settings, store, transcode_queue as tq  # noqa: E402
from arm.ui import app  # noqa: E402

ON = {"TRANSCODE_QUEUE": True, "TRANSCODE_START": "23:00", "TRANSCODE_END": "07:00", "TRANSCODE_AT_ONCE": 1,
      "TRANSCODE_NOT_WHILE_RIPPING": True}


def at(hour, minute=0):
    return datetime.datetime(2026, 12, 7, hour, minute)


class QueueCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = patch.dict(cfg.arm_config, {"DBFILE": os.path.join(self.tmp.name, "arm.db")})
        self.config.start()
        self.values = dict(ON)
        self.settings = patch.object(settings, "get", side_effect=lambda key: self.values.get(key))
        self.settings.start()
        self.db = {"waiting_transcode": [], "transcoding": [], "ripping": [], "info": []}
        self.jobs = patch.object(tq, "_jobs", side_effect=lambda *s: [j for st in s for j in self.db.get(st, [])])
        self.jobs.start()

    def tearDown(self):
        self.jobs.stop()
        self.settings.stop()
        self.config.stop()
        self.tmp.cleanup()


class TestHours(QueueCase):

    def test_a_window_across_midnight(self):
        self.assertTrue(tq.in_hours(at(23, 30)))
        self.assertTrue(tq.in_hours(at(6, 59)))
        self.assertFalse(tq.in_hours(at(7, 0)))
        self.assertFalse(tq.in_hours(at(12)))

    def test_a_daytime_window_and_all_day(self):
        self.values.update(TRANSCODE_START="09:00", TRANSCODE_END="17:00")
        self.assertTrue(tq.in_hours(at(9)))
        self.assertFalse(tq.in_hours(at(17)))
        self.values.update(TRANSCODE_END="09:00")
        self.assertTrue(tq.in_hours(at(3)))


class TestTurns(QueueCase):

    def test_order_one_at_a_time_and_the_hours(self):
        self.db["waiting_transcode"] = [52, 53]
        tq.add(52)
        tq.add(53)
        self.assertEqual(tq.may_start(52, at(12)), (False, "transcodes run 23:00-07:00"))
        self.assertEqual(tq.may_start(52, at(23, 5)), (True, "its turn"))
        self.assertEqual(tq.may_start(53, at(23, 5)), (False, "waiting for the jobs ahead of it"))
        self.db["transcoding"] = [51]
        self.assertEqual(tq.may_start(52, at(23, 5)), (False, "another transcode is running"))
        self.db["transcoding"], self.db["ripping"] = [], [54]
        self.assertEqual(tq.may_start(52, at(23, 5)), (False, "a disc is ripping"))
        self.values["TRANSCODE_NOT_WHILE_RIPPING"] = False
        self.assertTrue(tq.may_start(52, at(23, 5))[0])

    def test_start_now_pause_and_moving(self):
        self.db["waiting_transcode"] = [52, 53]
        tq.add(52)
        tq.add(53)
        tq.start_now(53)
        self.assertEqual(tq.may_start(53, at(12)), (True, "started by you"))  # outside the hours too
        tq.set_paused(True)
        self.assertEqual(tq.may_start(52, at(23, 5)), (False, "the queue is paused"))
        tq.set_paused(False)
        self.assertTrue(tq.move(53, -1))
        self.assertEqual(tq.state()["order"], [53, 52])
        self.assertFalse(tq.move(53, -1))  # already first

    def test_waiting_frees_the_drive_and_takes_the_slot_when_its_turn_comes(self):
        job = SimpleNamespace(job_id=52)
        answers = iter([(False, "transcodes run 23:00-07:00"), (False, "a disc is ripping"), (True, "its turn")])
        statuses, sleeps = [], []
        with patch.object(tq, "may_start", side_effect=lambda job_id: next(answers)), \
                patch.object(tq, "_release_drive") as release, \
                patch("arm.ripper.utils.database_updater", side_effect=lambda v, j: statuses.append(v["status"])):
            self.assertTrue(tq.wait_turn(job, poll=60, sleep=sleeps.append))
        release.assert_called_once_with(job)
        self.assertEqual(statuses, ["waiting_transcode", "transcoding"])
        self.assertEqual(sleeps, [60, 60])
        self.assertEqual(tq.state()["order"], [])  # left the queue

    def test_off_means_no_waiting(self):
        self.values["TRANSCODE_QUEUE"] = False
        with patch("arm.ripper.utils.database_updater") as update:
            self.assertFalse(tq.wait_turn(SimpleNamespace(job_id=52)))
        update.assert_not_called()
        self.assertIsNone(tq.summary())

    def test_home_summary(self):
        self.db["waiting_transcode"] = [52, 53]
        tq.add(53)
        summary = tq.summary()
        self.assertEqual([(j["job_id"], j["place"]) for j in summary["jobs"]], [(53, 1), (52, 2)])
        self.assertEqual(summary["hours"], "23:00-07:00")

    def test_a_restart_leaves_no_job_waiting_forever(self):
        dead = SimpleNamespace(job_id=60, status="waiting_transcode", errors=None)
        query = MagicMock()
        query.filter.return_value.all.return_value = [dead]
        tq.add(60)
        with patch("arm.models.job.Job.query", query), \
                patch("arm.ripper.utils.job_process_running", return_value=False), \
                patch("arm.ui.db.session.commit"):
            self.assertEqual(tq.orphans(), [60])
        self.assertEqual(dead.status, "fail")
        self.assertIn("restarted while this job waited", dead.errors)
        self.assertEqual(store.load_job(60)["attention"][0]["kind"], "queue")
        self.assertEqual(tq.state()["order"], [])


class TestHomeButtons(QueueCase):

    def test_start_now_and_pause_from_home(self):
        job = MagicMock(job_id=52, status="waiting_transcode", title_manual=None, title="Dinner for Schmucks")
        self.db["waiting_transcode"] = [52]
        with patch.dict(app.config, {"WTF_CSRF_ENABLED": False, "LOGIN_DISABLED": True}), \
                patch("arm.ui.automation.automation.Job") as model:
            model.query.get.return_value = job
            client = app.test_client()
            reply = client.post("/automation/job_action", data={"job": 52, "action": "queue_now"}).json
            self.assertIn("starts transcoding within a minute", reply["message"])
            self.assertEqual(tq.state()["run_now"], [52])
            reply = client.post("/automation/transcode_queue", data={"action": "pause"}).json
        self.assertTrue(tq.state()["paused"])
        self.assertIn("paused", reply["message"])


if __name__ == '__main__':
    unittest.main()
