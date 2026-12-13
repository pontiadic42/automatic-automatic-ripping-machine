"""
C65: the play-all's length decides which titles are episodes (Arrow S1 disc 5: titles 1-3 add up to the play-all,
     the 29- and 27-min titles outside it are extras).
C66: on a job's page the first episode is for the whole folder (disc 5 = E21 after discs 2-4's E06-E20 -> 6).
C67: every file in the editor has a name box: A2RM's name, or yours.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, '/opt/arm')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # for LibraryCase
import arm.config.config as cfg  # noqa: E402
from arm.automation import library, store, titles  # noqa: E402
from arm.automation.titles import Title  # noqa: E402
from test_automation_library import LibraryCase  # noqa: E402
from arm.ui import app  # noqa: E402


def hms(h, m, s):
    return h * 3600 + m * 60 + s


def series(disc):
    with patch.dict(cfg.arm_config, {"MINLENGTH": 600, "SKIP_DUPLICATE_TITLES": True}):
        return {tid: d["role"] for tid, d in titles.analyze_series(disc).items()}


class TestPlayAllParts(unittest.TestCase):

    ARROW_D5 = [Title(0, hms(2, 7, 12)), Title(1, hms(0, 42, 27)), Title(2, hms(0, 42, 18)), Title(3, hms(0, 42, 27)),
                Title(4, hms(0, 29, 33)), Title(5, hms(0, 18, 52)), Title(6, hms(0, 27, 24))]

    def test_arrow_disc_5_titles_outside_the_play_all_are_extras(self):
        self.assertEqual(series(self.ARROW_D5), {0: "playall", 1: "episode", 2: "episode", 3: "episode",
                                                 4: "extra", 5: "extra", 6: "extra"})
        with patch.dict(cfg.arm_config, {"MINLENGTH": 600, "SKIP_DUPLICATE_TITLES": True}):
            reason = titles.analyze_series(self.ARROW_D5)[4]["reason"]
        self.assertIn("Not part of the play-all", reason)

    def test_the_parts(self):
        parts = titles.play_all_parts(self.ARROW_D5[0], self.ARROW_D5)
        self.assertEqual(sorted(t.tid for t in parts), [1, 2, 3])

    def test_more_than_one_way_to_add_up_changes_nothing(self):
        # 4 x 22 min and a play-all of 44 min: any two make it, so nothing is demoted
        disc = [Title(0, 44 * 60), Title(1, 22 * 60), Title(2, 22 * 60), Title(3, 22 * 60), Title(4, 22 * 60)]
        self.assertIsNone(titles.play_all_parts(disc[0], disc))
        self.assertEqual(series(disc), {0: "playall", 1: "episode", 2: "episode", 3: "episode", 4: "episode"})

    def test_an_episode_length_title_outside_the_play_all_stays_an_episode(self):
        disc = [Title(0, 88 * 60), Title(1, 44 * 60), Title(2, 44 * 60 + 20), Title(3, 43 * 60)]
        # 1+2 and 1+3 and 2+3 all add up within 2.5%: no single set, today's rule
        self.assertEqual(series(disc)[3], "episode")
        disc = [Title(0, 88 * 60), Title(1, 44 * 60), Title(2, 44 * 60 + 20), Title(3, 40 * 60)]
        # only 1+2 adds up; title 3 (40 min) is over 85% of 44 min, so it stays an episode
        self.assertEqual(series(disc)[3], "episode")


ARROW = "tv/Arrow (2012)"


class TestFolderFirstEpisode(LibraryCase):

    def setUp(self):
        super().setUp()
        episode = 6
        for job_id, disc in ((57, 2), (60, 3), (62, 4)):
            files = []
            for tid in range(1, 6):
                files.append({"file": self.write(f"{ARROW}/Season 01/Arrow S01E{episode:02d}.mkv", 300 + tid),
                              "role": "episode", "tid": tid})
                episode += 1
            store.update_job(job_id, label=f"ARROW_SEASON_1_DISC_{disc}", files=files)
        store.update_job(64, label="ARROW_SEASON_1_DISC_5", tv_season={"season": 1, "first_episode": 21},
                         files=[{"file": self.write(f"{ARROW}/Arrow - title {tid}.mkv", 300 + tid), "role": "episode",
                                 "tid": tid} for tid in (1, 2, 3)])

    def test_disc_5s_first_episode_becomes_the_folders(self):
        self.assertEqual(library.folder_first_episode(ARROW, 64, 1, 21), 6)
        result = library.plan(ARROW, {"kind": "series", "title": "Arrow", "year": "2012", "season": "1",
                                      "first_episode": "6"})
        self.assertEqual({m["from"].split("/")[-1]: m["to"].split("/")[-1] for m in result["moves"]},
                         {f"Arrow - title {tid}.mkv": f"Arrow S01E{20 + tid}.mkv" for tid in (1, 2, 3)})

    def test_unchanged_when_the_job_comes_first_or_is_alone(self):
        self.assertEqual(library.folder_first_episode(ARROW, 57, 1, 6), 6)
        self.assertEqual(library.folder_first_episode(ARROW, 99, 1, 4), 4)  # no files of that job here
        self.assertEqual(library.folder_first_episode(ARROW, 64, 1, None), None)


class TestNameBoxes(LibraryCase):

    SHOW = "tv/Doctor Who (2005)"

    def setUp(self):
        super().setUp()
        for tid in range(2):
            self.write(f"{self.SHOW}/Doctor Who - title {tid}.mkv", 100 + tid)
        self.config = patch.dict(app.config, {"WTF_CSRF_ENABLED": False, "LOGIN_DISABLED": True})
        self.config.start()
        self.length = patch("arm.automation.organize.duration_seconds", return_value=2700)
        self.length.start()
        self.client = app.test_client()

    def tearDown(self):
        self.length.stop()
        self.config.stop()
        super().tearDown()

    def values(self):
        return {"kind": "series", "title": "Doctor Who", "year": "2005", "season": "9", "first_episode": "11"}

    def test_built_names(self):
        names = library.built_names(self.SHOW, self.values())
        self.assertEqual(names, {"Doctor Who - title 0.mkv": "Season 09/Doctor Who S09E11",
                                 "Doctor Who - title 1.mkv": "Season 09/Doctor Who S09E12"})
        # a typed row shows A2RM's name as its "reset" name
        names = library.built_names(self.SHOW, self.values(), {"Doctor Who - title 0.mkv": "typed",
                                                               "Doctor Who - title 1.mkv": "episode"})
        self.assertEqual(names["Doctor Who - title 0.mkv"], "Season 09/Doctor Who S09E11")
        self.assertEqual(library.built_names(self.SHOW, dict(self.values(), title="")), {})  # can't plan yet

    def test_every_row_has_a_name_box_with_the_new_name(self):
        form = {"id": self.SHOW, "action": "preview", "picks": "1", **self.values()}
        for tid in range(2):
            form.update({f"file_{tid}": f"Doctor Who - title {tid}.mkv", f"role_{tid}": "episode",
                         f"pick_{tid}": "1", f"typed_{tid}": f"Doctor Who - title {tid}"})
        form.update(role_1="typed", typed_1="Season 09/My own name")
        page = self.client.post("/library/files/item", data=form).get_data(as_text=True)
        built = 'maxlength="200" data-built="Season 09/Doctor Who S09E1'
        self.assertIn('value="Season 09/Doctor Who S09E11" ' + built + '1"', page)
        self.assertIn('value="Season 09/My own name" ' + built + '2"', page)
        self.assertIn('class="lib-typed lib-own"', page)
        self.assertIn("Season 09/My own name.mkv", page)  # in the preview's moves
        self.assertEqual(page.count('class="lib-reset"'), 2)


if __name__ == '__main__':
    unittest.main()
