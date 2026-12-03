"""
C57: Doctor Who Series 8 came out as 13 episodes. Discs D24 (episodes 5-9) and D25 (episodes 10-12 + the
Christmas special) were numbered alternately in a merged folder, nothing checked TMDb, and the special was
taken as episode 13. TMDb is faked with the real Series 8 runtimes.
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, '/opt/arm')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # for LibraryCase
from arm.automation import library, naming, organize, store, tmdb  # noqa: E402
from test_automation_library import LibraryCase  # noqa: E402

RUNTIMES = [77, 47, 47, 48, 45, 45, 45, 47, 43, 45, 46, 57]
SERIES_8 = {"episodes": [{"episode_number": n + 1, "runtime": r, "air_date": f"2014-{8 + (n + 1) // 5:02d}-01",
                          "name": f"Episode {n + 1}"} for n, r in enumerate(RUNTIMES)]}
SERIES_8["episodes"][-1]["air_date"] = "2014-11-08"
SPECIALS = {"episodes": [
    {"episode_number": 127, "runtime": 49, "air_date": "2014-12-25", "name": "Earth Conquest"},
    {"episode_number": 142, "runtime": 60, "air_date": "2014-12-25", "name": "Last Christmas"},
    {"episode_number": 99, "runtime": 62, "air_date": "2012-12-25", "name": "The Snowmen"}]}


def fake_season(_tv_id, number):
    return SPECIALS if int(number) == 0 else SERIES_8


class TestEditor(LibraryCase):

    BASE = "tv/Doctor Who (2005)"
    # disc, file, title number, minutes
    FILES = [("D24", "Doctor Who - title 0.mkv", 0, 45.6), ("D24", "Doctor Who - title 1.mkv", 1, 45.5),
             ("D24", "Doctor Who - title 5.mkv", 5, 43.6), ("D25", "Doctor Who - title 0 (2).mkv", 0, 45.5),
             ("D25", "Doctor Who - title 1 (2).mkv", 1, 46.4), ("D25", "Doctor Who - title 2 (2).mkv", 2, 57.0),
             ("D25", "Doctor Who - title 3 (2).mkv", 3, 62.8)]

    def setUp(self):
        super().setUp()
        lengths = {}
        for job_id, disc in ((46, "D24"), (47, "D25")):
            files = []
            for file_disc, name, tid, minutes in self.FILES:
                if file_disc == disc:
                    path = self.write(f"{self.BASE}/{name}", 100 + tid)
                    files.append({"file": path, "role": "episode", "tid": tid})
                    lengths[name] = minutes * 60
            store.update_job(job_id, label=f"DR_WHO_COMPLETE_SERIES_2018_{disc}", files=files)
        self.patches = [patch.object(tmdb, "find_by_imdb", return_value=("tv", 57243)),
                        patch.object(tmdb, "season", side_effect=fake_season),
                        patch.object(organize, "duration_seconds",
                                     side_effect=lambda p: lengths.get(os.path.basename(p)))]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in self.patches:
            item.stop()
        super().tearDown()

    def plan(self, first):
        roles = {name: "episode" for _d, name, _t, _m in self.FILES}
        return library.plan(self.BASE, {"kind": "series", "title": "Doctor Who", "year": "2005", "season": "8",
                                        "first_episode": str(first), "imdb_id": "tt0436992"}, roles)

    def test_discs_are_numbered_one_after_the_other_and_the_special_goes_to_specials(self):
        result = self.plan(5)
        moves = {m["from"].split("/")[-1]: m["to"].split("Doctor Who (2005)/")[1] for m in result["moves"]}
        self.assertEqual(moves, {
            "Doctor Who - title 0.mkv": "Season 08/Doctor Who S08E05.mkv",
            "Doctor Who - title 1.mkv": "Season 08/Doctor Who S08E06.mkv",
            "Doctor Who - title 5.mkv": "Season 08/Doctor Who S08E07.mkv",
            "Doctor Who - title 0 (2).mkv": "Season 08/Doctor Who S08E08.mkv",
            "Doctor Who - title 1 (2).mkv": "Season 08/Doctor Who S08E09.mkv",
            "Doctor Who - title 2 (2).mkv": "Season 08/Doctor Who S08E10.mkv",
            "Doctor Who - title 3 (2).mkv": "Season 08/Doctor Who S08E11.mkv"})
        # With 3 of D24's 5 episodes in this test, D25's lengths no longer line up, and the preview says so
        self.assertTrue(any("is 57 min, but TMDb's episode 10" in note for note in result["notes"]), result["notes"])

    def test_past_the_last_episode_a_matching_special_is_used(self):
        roles = {name: ("episode" if disc == "D25" else "keep") for disc, name, _t, _m in self.FILES}
        result = library.plan(self.BASE, {"kind": "series", "title": "Doctor Who", "year": "2005", "season": "8",
                                          "first_episode": "10", "imdb_id": "tt0436992"}, roles)
        moves = {m["from"].split("/")[-1]: m["to"].split("Doctor Who (2005)/")[1] for m in result["moves"]}
        self.assertEqual(moves["Doctor Who - title 2 (2).mkv"], "Season 08/Doctor Who S08E12.mkv")
        self.assertEqual(moves["Doctor Who - title 3 (2).mkv"], "Specials/Doctor Who S00E142.mkv")
        self.assertTrue(any("looks like the special Last Christmas" in note for note in result["notes"]))
        self.assertFalse(any("TMDb's episode" in note for note in result["notes"]), result["notes"])

    def test_no_special_fits_says_the_number_doesnt_exist(self):
        result = self.plan(9)
        self.assertTrue(any("has 12 episodes, so" in note and "episode 13" in note for note in result["notes"]),
                        result["notes"])


class TestAtRipTime(unittest.TestCase):

    def test_the_last_discs_special_is_numbered_as_a_special(self):
        job = SimpleNamespace(job_id=47, imdb_id="tt0436992", label="DR_Who_Complete_Series_2018_D25",
                              title="Doctor Who", title_manual=None)
        episodes = [{"tid": tid, "seconds": int(minutes * 60)} for tid, minutes in
                    enumerate((45.5, 46.4, 57.0, 62.8))]
        with patch.object(tmdb, "find_by_imdb", return_value=("tv", 57243)), \
                patch.object(tmdb, "season", side_effect=fake_season), \
                patch.object(organize, "chosen_season", return_value={"season": 8, "first_episode": 10}), \
                patch.object(organize, "_discdb_numbers", return_value=None), \
                patch.object(organize.settings, "get", return_value=True), \
                patch.object(store, "load_state", return_value={}), patch.object(store, "update_state"):
            numbers, message = organize.match_episodes(job, episodes)
        self.assertEqual(numbers, {0: (8, 10), 1: (8, 11), 2: (8, 12), 3: (0, 142)})
        self.assertEqual(message, "Season 8, episodes 10-12, plus the special Last Christmas")

    def test_specials_folder(self):
        self.assertEqual(naming.season_folder(0), "Specials")
        self.assertEqual(organize.match_special(63, SPECIALS["episodes"][:2])["name"], "Last Christmas")
        self.assertIsNone(organize.match_special(30, SPECIALS["episodes"][:2]))


if __name__ == '__main__':
    unittest.main()
