"""
Scan and link (C69): find the TMDb title of each library item no A2RM job tracks, from its name, and
file the ones it's sure about the way a new rip is filed: named "Title (Year)" from TMDb's title, moved to
movies/ or tv/, .nfo with the TMDb and IMDb ids, Jellyfin told. Each link is a normal library change
(library.apply), so it's in Recent changes and can be undone. Items it isn't sure about are left alone
and listed with the best guess.

A match is scored 0-100 from:
- how close the name is to TMDb's title (spaces, hyphens, "&" and apostrophes don't count),
- the year in the name (exact, off by one, different, or none),
- for a movie, the main file's length against TMDb's runtime.
It's "sure" at AUTOLINK_MIN (default 85) or more, with a TMDb title that has an IMDb id, no other result
scoring close to it, and no other folder already at the new name. An IMDb id already in the folder's .nfo
is used as is.

The scan runs in a thread (TMDb takes a few seconds an item); progress and results are in
state.json "autolink" for the Files page.
"""
import datetime
import difflib
import logging
import os
import re
import threading

from arm.automation import library, store

CLOSE = 10  # another result within this many points: not sure
_lock = threading.Lock()


def arm_title(title):
    """A TMDb title the way ARM names a rip (arm.ripper.utils.clean_for_filename): 'John Wick: Chapter 2' ->
    'John Wick- Chapter 2', '&' -> 'and', other punctuation dropped"""
    text = re.sub(r"\[(.*?)]", "", str(title or ""))
    text = re.sub(r"\s+", " ", text).replace(" : ", " - ").replace(":", "-").replace("&", "and")
    text = re.sub(r"[^\w.() -]", "", text.replace("\\", " - "))
    return re.sub(" +", " ", text).strip()


def search_text(title):
    """'John-Wick--Chapter-3---Parabellum' -> 'John Wick Chapter 3 Parabellum'"""
    return re.sub(r"\s+", " ", re.sub(r"[-_.:]+", " ", str(title or ""))).strip()


def _plain(title):
    from arm.automation.confidence import normalize_title
    return normalize_title(search_text(title).replace("'", ""))


def name_similarity(name, title):
    """0..1; 1 when only spaces/hyphens/punctuation differ ('Spiderman 2' = 'Spider-Man 2')"""
    left, right = _plain(name), _plain(title)
    if not left or not right:
        return 0.0
    if left.replace(" ", "") == right.replace(" ", ""):
        return 1.0
    return round(difflib.SequenceMatcher(None, left, right).ratio(), 3)


def score(name, year, minutes, candidate, kind):
    """(0-100, [reasons]) for one TMDb result"""
    reasons = []
    sim = name_similarity(name, candidate["title"])
    points = sim * (60 if kind == "movie" else 70)
    reasons.append("Name matches" if sim == 1 else f"Name {round(sim * 100)}% alike")
    found = str(candidate.get("year") or "")
    if year and found:
        gap = abs(int(year) - int(found))
        points += (25 if kind == "movie" else 30) if gap == 0 else 15 if gap == 1 else -30
        reasons.append("Same year" if gap == 0 else f"Year {found}, the name says {year}")
    else:
        reasons.append("No year in the name" if not year else "TMDb has no year")
    if kind == "movie":
        runtime = candidate.get("runtime")
        if minutes and runtime:
            gap = abs(minutes - runtime)
            points += 15 if gap <= 5 else 8 if gap <= 12 else 0 if gap <= 20 else -30
            reasons.append(f"Length {round(minutes)} min, TMDb {runtime} min")
            if not year and sim == 1 and gap <= 3:
                points += 10  # the exact name and the exact length make up for the missing year
                reasons.append("Same name and length")
        else:
            reasons.append("Length not compared")
    return max(0, min(100, round(points))), reasons


def _main_minutes(item):
    from arm.automation.organize import duration_seconds
    path = library.absolute(item["id"])
    base = path if os.path.isdir(path) else os.path.dirname(path)
    videos = library._contents(path)[0]
    if not videos:
        return None
    biggest = max(videos, key=lambda rel: library._size(os.path.join(base, rel)))
    seconds = duration_seconds(os.path.join(base, biggest))
    return seconds / 60 if seconds else None


def _search(kinds, query, year):
    """TMDb results for the name, that year's first (a common title's film can be past the first five)"""
    from arm.automation import tmdb
    found, seen = [], set()
    for kind, search in (("movie", tmdb.search_movies), ("series", tmdb.search_tv)):
        if kind not in kinds:
            continue
        for options in ([{"year": year}] if year else []) + [{}]:
            for result in search(query, limit=5, **options):
                if (kind, result["tmdb_id"]) not in seen:
                    seen.add((kind, result["tmdb_id"]))
                    found.append(dict(result, kind=kind))
    return found


def _candidates(kinds, query, year):
    """Results for the name; with nothing found, again without the last word or two ("... Color")"""
    words = query.split()
    for drop in range(0, 3):
        if drop and len(words) - drop < 2:
            break
        found = _search(kinds, " ".join(words[:len(words) - drop]), year)
        if found:
            return found, drop
    return [], 0


def _from_nfo(item, imdb_id):
    """The title for an IMDb id already in the folder's .nfo"""
    from arm.automation import tmdb
    found = tmdb.find_by_imdb(imdb_id)
    if not found:
        return None
    kind, tmdb_id = found
    details = (tmdb.movie_details(tmdb_id) if kind == "movie" else tmdb.tv_details(tmdb_id)) or {}
    title = details.get("title") or details.get("name")
    if not title:
        return None
    return {"kind": "movie" if kind == "movie" else "series", "title": title, "tmdb_id": tmdb_id,
            "year": str(details.get("release_date") or details.get("first_air_date") or "")[:4], "imdb_id": imdb_id}


def match(item, minimum):
    """
    What to do with one item: {"id", "name", "status": sure|unsure|none|linked|skip, "score", "reasons",
    "best": {title, year, imdb_id, kind}, "values" (for library.apply), "target"}
    """
    result = {"id": item["id"], "name": item["name"], "status": "none", "score": 0, "reasons": [], "best": None}
    if not item.get("videos"):
        return dict(result, status="skip", reasons=["No video files"])
    path = library.absolute(item["id"])
    imdb_id = library.nfo_ids(path if os.path.isdir(path) else os.path.dirname(path))
    best = _from_nfo(item, imdb_id) if imdb_id else None
    if best:
        points, reasons, close = 100, [f"IMDb id {imdb_id} in the folder's .nfo"], None
    else:
        kinds = {"movies": ("movie",), "tv": ("series",)}.get(item["root"], ("movie", "series"))
        query = search_text(item["title"])
        candidates, dropped = _candidates(kinds, query, item["year"]) if len(query) >= 2 else ([], 0)
        if not candidates:
            return dict(result, reasons=["Nothing found on TMDb for \"" + query + "\""])
        minutes = _main_minutes(item) if any(c["kind"] == "movie" for c in candidates) else None
        scored = sorted(((score(item["title"], item["year"], minutes, c, c["kind"]), c) for c in candidates),
                        key=lambda pair: -pair[0][0])
        (points, reasons), best = scored[0]
        close = next((c for (p, _r), c in scored[1:] if points - p < CLOSE
                      and (c.get("imdb_id") or c["tmdb_id"]) != (best.get("imdb_id") or best["tmdb_id"])), None)
        if dropped:
            reasons = reasons + [f"Found without the last {'word' if dropped == 1 else f'{dropped} words'} of the name"]
    values = {"kind": best["kind"], "title": arm_title(best["title"]), "year": best.get("year") or "",
              "imdb_id": best.get("imdb_id") or "", "season": None, "first_episode": None}
    result.update(score=points, reasons=list(reasons), values=values,
                  best={"title": best["title"], "year": best.get("year") or "", "imdb_id": best.get("imdb_id") or "",
                        "kind": best["kind"]})
    target = f"{library.KIND_ROOT[values['kind']]}/{library.folder_name(values['title'], values['year'])}"
    result["target"] = target
    if close is not None:
        result["reasons"].append(f"Also close: {close['title']} ({close.get('year') or 'no year'})")
    if not values["imdb_id"]:
        result["reasons"].append("TMDb has no IMDb id for it, so the link can't be saved")
    if target != item["id"] and os.path.exists(library.absolute(target)):
        result["reasons"].append(f"{target} is already there; merge them on the Fix page")
        return dict(result, status="unsure")
    if target == item["id"] and imdb_id == values["imdb_id"] and values["imdb_id"]:
        return dict(result, status="linked", reasons=["Already named and linked"])
    sure = points >= minimum and close is None and bool(values["imdb_id"])
    return dict(result, status="sure" if sure else "unsure")


def link(result):
    """File one sure match (library.apply, or only the .nfo when the name is already right)"""
    values = result["values"]
    if result["target"] == result["id"]:
        folder = library.absolute(result["id"])
        written = library._write_nfo(library._clean_values(values), folder)
        library._announce(folder)
        return "Name already right; ids saved in the .nfo" if written else "Name already right (no .nfo written)"
    entry = library.apply(result["id"], values)
    return f"Moved to {result['target']} ({len(entry['moves'])} file{'s' if len(entry['moves']) != 1 else ''})"


def items_to_check():
    return [item for item in library.scan()["items"] if item.get("job_id") is None]


def run(dry_run=False, minimum=None):
    """Check every item no job tracks; link the sure ones unless dry_run. Progress in state "autolink"."""
    from arm.automation import settings
    minimum = settings.get("AUTOLINK_MIN") if minimum is None else minimum
    items = items_to_check()
    state = {"status": "running", "dry_run": dry_run, "minimum": minimum, "total": len(items), "done": 0,
             "started": datetime.datetime.now().isoformat(timespec="seconds"), "results": []}
    store.update_state(autolink=state)
    for item in items:
        try:
            result = match(item, minimum)
            if result["status"] == "sure" and not dry_run:
                try:
                    result["done"] = link(result)
                    result["status"] = "linked_now"
                except library.LibraryError as error:
                    result.update(status="failed", done=str(error))
        except Exception as error:  # noqa: BLE001 - one odd item mustn't stop the rest
            logging.exception(f"Scan and link: {item['id']}: {error}")
            result = {"id": item["id"], "name": item["name"], "status": "failed", "score": 0, "best": None,
                      "reasons": [], "done": f"Error: {error}"}
        state["results"].append(result)
        state["done"] += 1
        store.update_state(autolink=state)
    state.update(status="done", finished=datetime.datetime.now().isoformat(timespec="seconds"))
    store.update_state(autolink=state)
    counts = summary(state)
    logging.info(f"Scan and link{' (dry run)' if dry_run else ''}: {counts}")
    return state


def summary(state):
    counts = {}
    for result in state.get("results") or []:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    return counts


def current():
    """The last scan's state; a "running" one with no thread in this process (the web UI restarted) is stopped"""
    state = store.load_state().get("autolink") or {}
    if state.get("status") == "running" and not _thread_alive():
        state = dict(state, status="stopped")
    return state


_thread = None


def _thread_alive():
    return _thread is not None and _thread.is_alive()


def start(dry_run=False):
    """Run the scan in a thread with the app's context; refuses while one is running"""
    global _thread
    with _lock:
        if _thread_alive():
            raise library.LibraryError("A scan is already running.")
        from arm.ui import app

        def work():
            with app.app_context():
                try:
                    run(dry_run)
                except Exception as error:  # noqa: BLE001
                    logging.exception(f"Scan and link failed: {error}")
                    store.update_state(autolink=dict(store.load_state().get("autolink") or {}, status="stopped",
                                                     error=str(error)))

        _thread = threading.Thread(target=work, name="a2rm-autolink", daemon=True)
        # shown as running at once (the page reloads before the thread has listed the items)
        store.update_state(autolink={"status": "running", "dry_run": dry_run, "total": 0, "done": 0, "results": [],
                                     "started": datetime.datetime.now().isoformat(timespec="seconds")})
        _thread.start()
