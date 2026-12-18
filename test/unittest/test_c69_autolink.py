"""
C69: Scan and link. Items no A2RM job tracks are matched to TMDb from their names; sure matches are filed like a
new rip (TMDb's title, .nfo, Jellyfin, undoable), the rest are only listed.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, '/opt/arm')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # for LibraryCase
import arm.config.config as cfg  # noqa: E402
from arm.automation import autolink, library, store  # noqa: E402
from test_automation_library import LibraryCase  # noqa: E402
from arm.ui import app  # noqa: E402

FILMS = [
    {"tmdb_id": 1, "title": "John Wick: Chapter 2", "year": "2017", "runtime": 122, "imdb_id": "tt4425200"},
    {"tmdb_id": 2, "title": "Rush Hour 2", "year": "2001", "runtime": 90, "imdb_id": "tt0266915"},
    {"tmdb_id": 3, "title": "The Last Ride", "year": "2004", "runtime": 84, "imdb_id": "tt0402336"},
    {"tmdb_id": 4, "title": "The Last Ride", "year": "1991", "runtime": 85, "imdb_id": "tt0102275"},
    {"tmdb_id": 5, "title": "Paul Blart: Mall Cop", "year": "2009", "runtime": 91, "imdb_id": "tt1114740"},
    {"tmdb_id": 6, "title": "Miracle on 34th Street", "year": "1947", "runtime": 96, "imdb_id": "tt0039628"},
    {"tmdb_id": 7, "title": "The Fast and the Furious", "year": "2001", "runtime": 106, "imdb_id": "tt0232500"},
    {"tmdb_id": 8, "title": "Fast & Furious", "year": "2009", "runtime": 107, "imdb_id": "tt1013752"},
]
CALLS = []


def search_movies(query, limit=8, year=None):
    """TMDb's search, roughly: the query (spaces ignored) inside the title; the year narrows it"""
    CALLS.append((query, year))
    compact = autolink._plain(query).replace(" ", "")
    found = [dict(f) for f in FILMS if compact in autolink._plain(f["title"]).replace(" ", "")
             and (not year or f["year"] == str(year))]
    if query == "Fast and Furious" and not year:
        found = [f for f in found if f["tmdb_id"] == 7]  # the 2009 film isn't in the first results
    return found[:limit]


class TestNames(unittest.TestCase):

    def test_arm_title(self):
        self.assertEqual(autolink.arm_title("John Wick: Chapter 3 - Parabellum"), "John Wick- Chapter 3 - Parabellum")
        self.assertEqual(autolink.arm_title("Yours, Mine & Ours"), "Yours Mine and Ours")
        self.assertEqual(autolink.arm_title("Beethoven's 5th"), "Beethovens 5th")

    def test_names_that_only_differ_in_spaces_and_punctuation_match(self):
        for name, title in (("John-Wick--Chapter-2", "John Wick: Chapter 2"), ("Spiderman 2", "Spider-Man 2"),
                            ("RUSH HOUR2", "Rush Hour 2"), ("Gods Not Dead", "God's Not Dead"),
                            ("Fast-and-Furious-6", "Fast & Furious 6")):
            self.assertEqual(autolink.name_similarity(name, title), 1.0, name)
        self.assertLess(autolink.name_similarity("Garfield- The Movie", "Garfield"), 0.8)

    def test_score(self):
        film = FILMS[0]
        self.assertEqual(autolink.score("John-Wick--Chapter-2", "2017", 122, film, "movie")[0], 100)
        self.assertEqual(autolink.score("John-Wick--Chapter-2", "", 122, film, "movie")[0], 85)  # no year: name+length
        self.assertEqual(autolink.score("John-Wick--Chapter-2", "", 110, film, "movie")[0], 68)
        self.assertEqual(autolink.score("John-Wick--Chapter-2", "2016", 122, film, "movie")[0], 90)
        self.assertLess(autolink.score("John-Wick--Chapter-2", "2017", 50, film, "movie")[0], 85)  # wrong length
        self.assertEqual(autolink.score("Psych", "2006", None, {"title": "Psych", "year": "2006"}, "series")[0], 100)


class AutolinkCase(LibraryCase):

    def setUp(self):
        super().setUp()
        CALLS.clear()
        self.tmdb = [patch("arm.automation.tmdb.search_movies", side_effect=search_movies),
                     patch("arm.automation.tmdb.search_tv", return_value=[]),
                     patch("arm.automation.tmdb.find_by_imdb", side_effect=self.find),
                     patch("arm.automation.tmdb.movie_details", side_effect=self.details),
                     patch("arm.automation.tmdb.title_for_imdb", return_value=None),
                     patch("arm.automation.organize.duration_seconds", side_effect=self.length),
                     patch.dict(cfg.arm_config, {"WRITE_NFO": True})]
        for one in self.tmdb:
            one.start()
        self.lengths = {}

    def tearDown(self):
        for one in reversed(self.tmdb):
            one.stop()
        super().tearDown()

    @staticmethod
    def find(imdb_id):
        film = next((f for f in FILMS if f["imdb_id"] == imdb_id), None)
        return ("movie", film["tmdb_id"]) if film else None

    @staticmethod
    def details(tmdb_id):
        film = next(f for f in FILMS if f["tmdb_id"] == tmdb_id)
        return {"title": film["title"], "release_date": f"{film['year']}-01-01"}

    def length(self, path):
        return self.lengths.get(os.path.basename(path), 0) * 60 or None

    def film(self, rel, minutes):
        self.lengths[os.path.basename(rel)] = minutes
        return self.write(rel, 1000)

    def item(self, item_id):
        return library.find(item_id)


class TestMatch(AutolinkCase):

    def test_a_sure_match_goes_to_tmdbs_title(self):
        self.film("movies/John-Wick--Chapter-2 (2017)/John-Wick--Chapter-2 (2017).mkv", 122)
        result = autolink.match(self.item("movies/John-Wick--Chapter-2 (2017)"), 85)
        self.assertEqual((result["status"], result["score"]), ("sure", 100))
        self.assertEqual(result["target"], "movies/John Wick- Chapter 2 (2017)")
        self.assertEqual(result["values"]["imdb_id"], "tt4425200")

    def test_the_years_results_come_first(self):
        self.film("movies/Fast and Furious (2009)/Fast and Furious (2009).mkv", 107)
        result = autolink.match(self.item("movies/Fast and Furious (2009)"), 85)
        self.assertEqual((result["status"], result["best"]["year"]), ("sure", "2009"))
        self.assertEqual(CALLS[0], ("Fast and Furious", "2009"))

    def test_no_year_needs_the_exact_name_and_length(self):
        self.film("movies/RUSH_HOUR2/RUSH_HOUR2.mkv", 90)
        result = autolink.match(self.item("movies/RUSH_HOUR2"), 85)
        self.assertEqual((result["status"], result["target"]), ("sure", "movies/Rush Hour 2 (2001)"))

    def test_two_close_results_are_not_sure(self):
        self.film("movies/The Last Ride/The Last Ride.mkv", 84)
        result = autolink.match(self.item("movies/The Last Ride"), 85)
        self.assertEqual(result["status"], "unsure")
        self.assertIn("Also close: The Last Ride (1991)", result["reasons"])

    def test_a_wrong_length_is_not_sure(self):
        self.film("movies/Paul-Blart--Mall-Cop (2009)/Paul-Blart--Mall-Cop (2009).mkv", 50)
        result = autolink.match(self.item("movies/Paul-Blart--Mall-Cop (2009)"), 85)
        self.assertEqual(result["status"], "unsure")
        self.assertIn("Length 50 min, TMDb 91 min", result["reasons"])

    def test_an_extra_word_is_dropped_when_nothing_is_found(self):
        self.film("movies/Miracle-on-34th-Street Color (1947)/Miracle-on-34th-Street Color (1947).mkv", 96)
        result = autolink.match(self.item("movies/Miracle-on-34th-Street Color (1947)"), 85)
        self.assertEqual((result["status"], result["target"]), ("sure", "movies/Miracle on 34th Street (1947)"))
        self.assertIn("Found without the last word of the name", result["reasons"])

    def test_an_existing_folder_is_not_merged(self):
        self.film("movies/RUSH_HOUR2/RUSH_HOUR2.mkv", 90)
        self.film("movies/Rush Hour 2 (2001)/Rush Hour 2 (2001).mkv", 90)
        result = autolink.match(self.item("movies/RUSH_HOUR2"), 85)
        self.assertEqual(result["status"], "unsure")
        self.assertIn("movies/Rush Hour 2 (2001) is already there; merge them on the Fix page", result["reasons"])

    def test_nothing_found_and_no_files(self):
        self.film("movies/Deep-Dont-Breathe (2019)/x.mkv", 90)
        os.makedirs(os.path.join(self.lib, "movies/Empty (2004)"))
        self.assertEqual(autolink.match(self.item("movies/Deep-Dont-Breathe (2019)"), 85)["status"], "none")
        self.assertEqual(autolink.match(self.item("movies/Empty (2004)"), 85)["status"], "skip")

    def test_an_nfo_id_is_used_and_a_right_name_is_left_alone(self):
        self.film("movies/Rush Hour 2 (2001)/Rush Hour 2 (2001).mkv", 90)
        with open(os.path.join(self.lib, "movies/Rush Hour 2 (2001)/movie.nfo"), "w") as handle:
            handle.write("<movie><imdbid>tt0266915</imdbid></movie>")
        result = autolink.match(self.item("movies/Rush Hour 2 (2001)"), 85)
        self.assertEqual(result["status"], "linked")
        self.assertEqual(CALLS, [])  # no search


class TestRun(AutolinkCase):

    def setUp(self):
        super().setUp()
        self.film("movies/John-Wick--Chapter-2 (2017)/John-Wick--Chapter-2 (2017).mkv", 122)
        self.film("movies/Paul-Blart--Mall-Cop (2009)/Paul-Blart--Mall-Cop (2009).mkv", 50)
        self.film("movies/RUSH_HOUR2.mkv", 90)  # a loose file
        self.film("movies/Some Job Folder/title_t00.mkv", 90)

    def test_dry_run_changes_nothing(self):
        state = autolink.run(dry_run=True, minimum=85)
        self.assertEqual(autolink.summary(state), {"sure": 2, "unsure": 1, "none": 1})
        self.assertTrue(self.exists("movies/John-Wick--Chapter-2 (2017)/John-Wick--Chapter-2 (2017).mkv"))
        self.assertEqual(library.history(), [])

    def test_sure_matches_are_filed_and_can_be_undone(self):
        library.tracked_jobs.return_value = {"movies/Some Job Folder": 9}  # a job's folder isn't checked
        state = autolink.run(minimum=85)
        self.assertEqual(autolink.summary(state), {"linked_now": 2, "unsure": 1})
        self.assertEqual(store.load_state()["autolink"]["status"], "done")
        self.assertTrue(self.exists("movies/John Wick- Chapter 2 (2017)/John Wick- Chapter 2 (2017).mkv"))
        self.assertTrue(self.exists("movies/Rush Hour 2 (2001)/Rush Hour 2 (2001).mkv"))
        with open(os.path.join(self.lib, "movies/John Wick- Chapter 2 (2017)/movie.nfo")) as handle:
            nfo = handle.read()
        self.assertIn("tt4425200", nfo)
        self.assertIn("<tmdbid>1</tmdbid>", nfo)
        self.assertTrue(self.exists("movies/Paul-Blart--Mall-Cop (2009)/Paul-Blart--Mall-Cop (2009).mkv"))
        self.assertEqual(len(library.history()), 2)
        library.undo(library.history()[-1]["id"])
        self.assertTrue(self.exists("movies/John-Wick--Chapter-2 (2017)/John-Wick--Chapter-2 (2017).mkv"))

    def test_a_running_job_with_that_title_stops_only_that_one(self):
        library.running_jobs.return_value = [{"job_id": 90, "name": "Rush Hour 2 (2001)", "item": None,
                                              "key": library.title_key("Rush Hour 2", "2001")}]
        state = autolink.run(minimum=85)
        failed = next(r for r in state["results"] if r["status"] == "failed")
        self.assertIn("Job 90", failed["done"])
        self.assertTrue(self.exists("movies/RUSH_HOUR2.mkv"))
        self.assertTrue(self.exists("movies/John Wick- Chapter 2 (2017)/John Wick- Chapter 2 (2017).mkv"))


class TestPage(AutolinkCase):

    def setUp(self):
        super().setUp()
        self.config = patch.dict(app.config, {"WTF_CSRF_ENABLED": False, "LOGIN_DISABLED": True})
        self.config.start()
        self.client = app.test_client()
        self.film("movies/John-Wick--Chapter-2 (2017)/John-Wick--Chapter-2 (2017).mkv", 122)
        self.film("movies/Paul-Blart--Mall-Cop (2009)/Paul-Blart--Mall-Cop (2009).mkv", 50)

    def tearDown(self):
        self.config.stop()
        super().tearDown()

    def test_the_button_starts_a_scan(self):
        page = self.client.get("/library/files").get_data(as_text=True)
        self.assertIn("Scan and link", page)
        self.assertIn("(score 85 or more", page)
        with patch.object(autolink, "start") as start:
            self.client.post("/library/files", data={"action": "autolink", "dry_run": "1"})
        start.assert_called_once_with(True)

    def test_the_results(self):
        autolink.run(minimum=85)
        page = self.client.get("/library/files").get_data(as_text=True)
        self.assertIn("Linked 1 · Not sure 1", page)
        self.assertIn("Moved to movies/John Wick- Chapter 2 (2017) (1 file).", page)
        self.assertIn("Paul Blart: Mall Cop (2009)", page)
        self.assertIn("/library/files/item?id=movies/Paul-Blart--Mall-Cop", page)
        self.assertNotIn("/library/files/item?id=movies/John", page)  # no Fix link for a linked one

    def test_the_page_shows_a_started_scan_as_running(self):
        with patch.object(autolink, "run", side_effect=lambda dry_run: __import__("time").sleep(0.5)):
            self.client.post("/library/files", data={"action": "autolink"})
            page = self.client.get("/library/files").get_data(as_text=True)
            autolink._thread.join()
        self.assertIn("Listing the items", page)
        self.assertIn("location.reload()", page)

    def test_a_scan_left_running_by_a_restart_shows_as_stopped(self):
        store.update_state(autolink={"status": "running", "done": 3, "total": 9, "results": []})
        self.assertEqual(autolink.current()["status"], "stopped")
        page = self.client.get("/library/files").get_data(as_text=True)
        self.assertIn('value="autolink"', page)  # the button is back


if __name__ == '__main__':
    unittest.main()
