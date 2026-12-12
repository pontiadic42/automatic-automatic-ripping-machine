"""
C57 follow-up: a preview of tv/Doctor Who (2005) with Season 8 put job 45's files (disc D23, a re-rip whose
label is "not identified") after discs D24/D25, and numbered Specials/ and other seasons' files as Season 8
episodes. Now a job without a disc number goes by job id among the others, and files in Specials/ or another
season's folder are "keep" by default.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, '/opt/arm')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # for LibraryCase
from arm.automation import library, organize, store, tmdb  # noqa: E402
from test_automation_library import LibraryCase  # noqa: E402
from test_c57_episodes import fake_season  # noqa: E402

BASE = "tv/Doctor Who (2005)"
# job, label, [(file, title number)]
S8 = "Season 08/Doctor Who S08E{:02d}.mkv"
JOBS = [
    (45, "not identified", [(S8.format(n), n - 1) for n in range(1, 5)]),
    (46, "DR_WHO_COMPLETE_SERIES_2018_D24", [(S8.format(n), t) for n, t in zip(range(5, 10), (0, 1, 2, 3, 5))]),
    (47, "DR_Who_Complete_Series_2018_D25",
     [(S8.format(n), n - 10) for n in range(10, 13)] + [("Specials/Doctor Who S00E142.mkv", 3)]),
    (54, "not identified", [("Season 09/Doctor Who S09E11.mkv", 0)]),
    (69, "DR_WHO_COMPLETE_SERIES_2018_D03", [("Season 01/Doctor Who S01E13.mkv", 0)]),
]


class TestFollowUp(LibraryCase):

    def setUp(self):
        super().setUp()
        for job_id, label, files in JOBS:
            store.update_job(job_id, label=label, files=[{"file": self.write(f"{BASE}/{rel}", 100 + tid),
                                                          "role": "episode", "tid": tid} for rel, tid in files])
        self.patches = [patch.object(tmdb, "find_by_imdb", return_value=("tv", 57243)),
                        patch.object(tmdb, "season", side_effect=fake_season),
                        patch.object(organize, "duration_seconds", return_value=None),
                        patch.object(library, "_db_label", return_value="not identified")]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in self.patches:
            item.stop()
        super().tearDown()

    def values(self, season="8", first="1"):
        return {"kind": "series", "title": "Doctor Who", "year": "2005", "season": season,
                "first_episode": first, "imdb_id": "tt0436992"}

    def test_a_job_without_a_disc_number_goes_before_the_next_disc(self):
        keys = library._disc_keys(os.path.join(self.lib, BASE))
        order = sorted((rel for rel in keys if rel.startswith("Season 08/")), key=library.episode_sort_key(keys))
        self.assertEqual(order, [f"Season 08/Doctor Who S08E{n:02d}.mkv" for n in range(1, 13)])
        self.assertEqual(keys["Season 08/Doctor Who S08E01.mkv"][0], 23.5)  # just before D24 (job 46)
        self.assertEqual(keys["Season 09/Doctor Who S09E11.mkv"][0], 2.5)  # before job 69's D03

    def test_after_every_known_disc_it_goes_after_the_last(self):
        store.update_job(70, label="", files=[{"file": self.write(f"{BASE}/Season 08/late.mkv"), "tid": 0}])
        keys = library._disc_keys(os.path.join(self.lib, BASE))
        self.assertEqual(keys["Season 08/late.mkv"][0], 3.5)

    def test_the_database_label_is_used_when_the_record_has_none(self):
        with patch.object(library, "_db_label", side_effect=lambda job_id: "DR_WHO_D23" if job_id == 45 else ""):
            keys = library._disc_keys(os.path.join(self.lib, BASE))
        self.assertEqual(keys["Season 08/Doctor Who S08E01.mkv"][0], 23)

    def test_folder_season(self):
        self.assertEqual(library.folder_season("Season 08/x.mkv"), 8)
        self.assertEqual(library.folder_season("series 1/x.mkv"), 1)
        self.assertEqual(library.folder_season("Specials/x.mkv"), 0)
        self.assertIsNone(library.folder_season("x.mkv"))
        self.assertIsNone(library.folder_season("extras/x.mkv"))

    def test_specials_and_other_seasons_are_kept(self):
        roles = library.default_roles(BASE, "series", "8")
        self.assertEqual(roles["Specials/Doctor Who S00E142.mkv"], "keep")
        self.assertEqual(roles["Season 09/Doctor Who S09E11.mkv"], "keep")
        self.assertEqual(roles["Season 01/Doctor Who S01E13.mkv"], "keep")
        self.assertEqual(roles["Season 08/Doctor Who S08E01.mkv"], "episode")
        # no season picked: only Specials/ is held back
        roles = library.default_roles(BASE, "series", None)
        self.assertEqual(roles["Specials/Doctor Who S00E142.mkv"], "keep")
        self.assertEqual(roles["Season 09/Doctor Who S09E11.mkv"], "episode")

    def test_the_real_folder_needs_no_changes(self):
        result = library.plan(BASE, self.values())
        self.assertEqual(result["moves"], [])
        self.assertFalse(any("TMDb's episode" in note or "has 12 episodes" in note for note in result["notes"]),
                         result["notes"])

    def test_an_episode_you_mark_in_specials_still_counts(self):
        roles = {"Specials/Doctor Who S00E142.mkv": "episode"}
        result = library.plan(BASE, self.values(), roles)
        moves = {m["from"].split(BASE + "/")[1]: m["to"].split(BASE + "/")[1] for m in result["moves"]}
        self.assertEqual(moves, {"Specials/Doctor Who S00E142.mkv": "Season 08/Doctor Who S08E13.mkv"})


if __name__ == '__main__':
    unittest.main()
