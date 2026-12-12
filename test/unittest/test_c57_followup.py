"""
C57 follow-up: a preview of tv/Doctor Who (2005) with Season 8 put job 45's files (disc D23, a re-rip whose
label is "not identified") after discs D24/D25, and numbered Specials/ and other seasons' files as Season 8
episodes. Disc order is used only when every file has a disc number; otherwise SxxEyy names keep their order
and a job without a disc number goes by job id among the others. Files in Specials/ or another season's folder
are "keep" by default.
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
S9 = "Season 09/Doctor Who S09E{:02d}.mkv"
S10 = "Season 10/Doctor Who S10E{:02d}.mkv"
JOBS = [
    (45, "not identified", [(S8.format(n), n - 1) for n in range(1, 5)]),
    (46, "DR_WHO_COMPLETE_SERIES_2018_D24", [(S8.format(n), t) for n, t in zip(range(5, 10), (0, 1, 2, 3, 5))]),
    (47, "DR_Who_Complete_Series_2018_D25",
     [(S8.format(n), n - 10) for n in range(10, 13)] + [("Specials/Doctor Who S00E142.mkv", 3)]),
    (54, "not identified", [("Season 09/Doctor Who S09E11.mkv", 0)]),
    (69, "DR_WHO_COMPLETE_SERIES_2018_D03", [("Season 01/Doctor Who S01E13.mkv", 0)]),
    # the box set wasn't ripped in order: D29/D30 (Series 10) before D1-D3; E01-E05 of Series 9 have no record
    (51, "not identified", [(S9.format(n), t) for n, t in zip(range(6, 11), (0, 1, 2, 3, 5))]),
    (55, "DR_WHO_COMPLETE_SERIES_2018_D29", [(S10.format(n), t) for n, t in zip(range(1, 6), (0, 1, 2, 3, 5))]),
    (56, "not identified", [(S10.format(n), t) for n, t in zip(range(6, 11), (0, 1, 2, 3, 5))]),
]
UNRECORDED = [f"Season 09/Doctor Who S09E{n:02d}.mkv" for n in range(1, 6)]


class TestFollowUp(LibraryCase):

    def setUp(self):
        super().setUp()
        for job_id, label, files in JOBS:
            store.update_job(job_id, label=label, files=[{"file": self.write(f"{BASE}/{rel}", 100 + tid),
                                                          "role": "episode", "tid": tid} for rel, tid in files])
        for rel in UNRECORDED:
            self.write(f"{BASE}/{rel}", 100)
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

    def order(self, prefix):
        keys = library._disc_keys(os.path.join(self.lib, BASE))
        videos = [rel for rel in library._contents(os.path.join(self.lib, BASE))[0] if rel.startswith(prefix)]
        return sorted(videos, key=library.episode_sort_key(keys, videos))

    def test_with_a_disc_number_missing_the_names_keep_their_order(self):
        self.assertEqual(self.order("Season 08/"), [S8.format(n) for n in range(1, 13)])
        self.assertEqual(self.order("Season 09/"), [f"Season 09/Doctor Who S09E{n:02d}.mkv" for n in range(1, 11)]
                         + ["Season 09/Doctor Who S09E11.mkv"])
        self.assertEqual(self.order("Season 10/"), [f"Season 10/Doctor Who S10E{n:02d}.mkv" for n in range(1, 11)])

    def test_unnamed_files_go_by_disc_and_a_job_without_one_by_job_id(self):
        show = "tv/Show"
        for job_id, label, names in ((79, "SHOW_D1", ["title 0.mkv", "title 1.mkv"]),
                                     (80, "not identified", ["title 0 (2).mkv", "title 1 (2).mkv"]),
                                     (81, "SHOW_D2", ["title 0 (3).mkv"]), (78, "", ["title 0 (4).mkv"])):
            store.update_job(job_id, label=label, files=[{"file": self.write(f"{show}/{name}"), "tid": tid}
                                                         for tid, name in enumerate(names)])
        keys = library._disc_keys(os.path.join(self.lib, show))
        videos = sorted(keys)
        order = sorted(videos, key=library.episode_sort_key(keys, videos))
        # job 78 (no disc, before every known one) goes just before D1; job 80 just after D1 (job 79)
        self.assertEqual(order, ["title 0 (4).mkv", "title 0.mkv", "title 1.mkv", "title 0 (2).mkv",
                                 "title 1 (2).mkv", "title 0 (3).mkv"])

    def test_every_disc_known_beats_the_names(self):
        """The original C57 case: two discs' files named alternately are renumbered disc by disc"""
        keys = {"Season 08/Doctor Who S08E05.mkv": (25, 47, 0), "Season 08/Doctor Who S08E06.mkv": (24, 46, 0),
                "Season 08/Doctor Who S08E07.mkv": (25, 47, 1), "Season 08/Doctor Who S08E08.mkv": (24, 46, 1)}
        order = sorted(keys, key=library.episode_sort_key(keys))
        self.assertEqual(order, ["Season 08/Doctor Who S08E06.mkv", "Season 08/Doctor Who S08E08.mkv",
                                 "Season 08/Doctor Who S08E05.mkv", "Season 08/Doctor Who S08E07.mkv"])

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
        for season in ("9", "10"):
            self.assertEqual(library.plan(BASE, self.values(season))["moves"], [], season)

    def test_an_episode_you_mark_in_specials_still_counts(self):
        roles = {"Specials/Doctor Who S00E142.mkv": "episode"}
        result = library.plan(BASE, self.values(), roles)
        moves = {m["from"].split(BASE + "/")[1]: m["to"].split(BASE + "/")[1] for m in result["moves"]}
        self.assertEqual(moves, {"Specials/Doctor Who S00E142.mkv": "Season 08/Doctor Who S08E13.mkv"})


if __name__ == '__main__':
    unittest.main()
