"""
C43: type a file or folder name by hand in the file editor.
C64: tick which files the editor changes; unticked files stay exactly as they are.
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, '/opt/arm')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # for LibraryCase
from arm.automation import library  # noqa: E402
from test_automation_library import LibraryCase  # noqa: E402
from arm.ui import app  # noqa: E402

MOVIE_DIR = "movies/Fast-Five (2011)"
MOVIE = {"kind": "movie", "title": "Fast Five", "year": "2011"}
SHOW_DIR = "tv/Doctor Who (2005)"
SHOW = {"kind": "series", "title": "Doctor Who", "year": "2005", "season": "9", "first_episode": "11"}


def moves_of(result):
    return {m["from"]: m["to"] for m in result["moves"]}


class TestTypedNames(LibraryCase):

    def setUp(self):
        super().setUp()
        self.write(f"{MOVIE_DIR}/Fast-Five (2011).mkv", 100)
        self.write(f"{MOVIE_DIR}/Fast-Five (2011).en.srt")
        self.write(f"{MOVIE_DIR}/B1_t03.mkv", 50)

    def test_a_typed_name_is_used_as_it_is_and_its_subtitle_follows(self):
        result = library.plan(MOVIE_DIR, MOVIE, {"Fast-Five (2011).mkv": "main", "B1_t03.mkv": "typed"},
                              typed={"B1_t03.mkv": "extras/Behind the scenes.mkv"})
        moves = moves_of(result)
        self.assertEqual(moves[f"{MOVIE_DIR}/B1_t03.mkv"], "movies/Fast Five (2011)/extras/Behind the scenes.mkv")
        self.assertEqual(moves[f"{MOVIE_DIR}/Fast-Five (2011).mkv"], "movies/Fast Five (2011)/Fast Five (2011).mkv")
        self.assertEqual(moves[f"{MOVIE_DIR}/Fast-Five (2011).en.srt"],
                         "movies/Fast Five (2011)/Fast Five (2011).en.srt")

    def test_typed_names_are_made_safe(self):
        roles = {"a.mkv": "typed", "b.mkv": "typed", "c.mkv": "main"}
        clean = library.clean_typed({"a.mkv": ' /extras//The "making" of?: part 1. ', "b.mkv": "Bonus.MKV",
                                     "c.mkv": "ignored, not typed"}, roles)
        self.assertEqual(clean, {"a.mkv": "extras/The making of part 1.mkv", "b.mkv": "Bonus.mkv"})

    def test_no_dot_dot_and_no_empty_name(self):
        with self.assertRaises(library.LibraryError):
            library.clean_typed({"a.mkv": "../../etc/evil"}, {"a.mkv": "typed"})
        with self.assertRaises(library.LibraryError):
            library.clean_typed({"a.mkv": "  ?? "}, {"a.mkv": "typed"})
        with self.assertRaises(library.LibraryError):
            library.clean_typed({}, {"a.mkv": "typed"})

    def test_a_typed_name_never_overwrites(self):
        result = library.plan(MOVIE_DIR, MOVIE, {"Fast-Five (2011).mkv": "main", "B1_t03.mkv": "typed"},
                              typed={"B1_t03.mkv": "Fast Five (2011)"})
        self.assertEqual(moves_of(result)[f"{MOVIE_DIR}/B1_t03.mkv"],
                         "movies/Fast Five (2011)/Fast Five (2011) (2).mkv")

    def test_a_typed_folder_name_replaces_title_and_year(self):
        result = library.plan(MOVIE_DIR, dict(MOVIE, folder="Fast & Furious 5 (2011)"))
        self.assertEqual(result["target"], "movies/Fast & Furious 5 (2011)")
        with self.assertRaises(library.LibraryError):
            library.plan(MOVIE_DIR, dict(MOVIE, folder="../movies"))
        with self.assertRaises(library.LibraryError):
            library.plan(MOVIE_DIR, dict(MOVIE, folder=".."))
        self.assertEqual(library.plan(MOVIE_DIR, dict(MOVIE, folder="  "))["target"], "movies/Fast Five (2011)")

    def test_apply_does_it(self):
        library.apply(MOVIE_DIR, MOVIE, {"Fast-Five (2011).mkv": "main", "B1_t03.mkv": "typed"},
                      typed={"B1_t03.mkv": "Fast Five (2011) - Deleted scenes"})
        self.assertTrue(self.exists("movies/Fast Five (2011)/Fast Five (2011) - Deleted scenes.mkv"))


class TestPicks(LibraryCase):

    def setUp(self):
        super().setUp()
        for tid in range(4):
            self.write(f"{SHOW_DIR}/Doctor Who - title {tid}.mkv", 100 + tid)
        self.write(f"{SHOW_DIR}/Doctor Who - title 2.en.srt")
        self.write(f"{SHOW_DIR}/tvshow.nfo")

    def test_only_ticked_files_change_and_keep_their_numbers(self):
        result = library.plan(SHOW_DIR, SHOW, selected=["Doctor Who - title 2.mkv"])
        self.assertEqual(moves_of(result), {
            f"{SHOW_DIR}/Doctor Who - title 2.mkv": f"{SHOW_DIR}/Season 09/Doctor Who S09E13.mkv",
            f"{SHOW_DIR}/Doctor Who - title 2.en.srt": f"{SHOW_DIR}/Season 09/Doctor Who S09E13.en.srt"})
        self.assertEqual(result["selected"], ["Doctor Who - title 2.mkv"])
        self.assertFalse(result["whole"])
        self.assertTrue(any("unticked files stay" in note for note in result["notes"]))

    def test_all_ticked_is_the_same_as_before(self):
        everything = library.plan(SHOW_DIR, SHOW)
        ticked = library.plan(SHOW_DIR, SHOW, selected=[f"Doctor Who - title {t}.mkv" for t in range(4)])
        self.assertEqual(everything["moves"], ticked["moves"])
        self.assertTrue(ticked["whole"])
        self.assertIsNone(ticked["selected"])

    def test_tmdb_notes_only_for_ticked_files(self):
        season = {"episodes": [{"episode_number": n, "name": f"E{n}", "runtime": 45} for n in range(1, 13)]}
        with patch("arm.automation.tmdb.find_by_imdb", return_value=("tv", 57243)), \
                patch("arm.automation.tmdb.season", return_value=season), \
                patch("arm.automation.organize.season_specials", return_value=[]), \
                patch("arm.automation.organize.duration_seconds", return_value=2700):
            values = dict(SHOW, imdb_id="tt0436992")
            everything = library.plan(SHOW_DIR, values)["notes"]
            ticked = library.plan(SHOW_DIR, values, selected=["Doctor Who - title 0.mkv"])["notes"]
        self.assertEqual(sum("can't be episode" in note for note in everything), 2)  # E13, E14
        self.assertFalse(any("can't be episode" in note for note in ticked))

    def test_nothing_ticked_is_refused(self):
        with self.assertRaises(library.LibraryError):
            library.plan(SHOW_DIR, SHOW, selected=[])

    def test_unticked_files_and_other_files_stay_when_the_folder_moves(self):
        library.apply(SHOW_DIR, dict(SHOW, title="Doctor Who", year="2006"), selected=["Doctor Who - title 0.mkv"])
        self.assertTrue(self.exists("tv/Doctor Who (2006)/Season 09/Doctor Who S09E11.mkv"))
        for tid in (1, 2, 3):
            self.assertTrue(self.exists(f"{SHOW_DIR}/Doctor Who - title {tid}.mkv"))
        self.assertTrue(self.exists(f"{SHOW_DIR}/tvshow.nfo"))

    def test_typed_and_ticked_together(self):
        result = library.plan(SHOW_DIR, dict(SHOW, season=""), {"Doctor Who - title 3.mkv": "typed"},
                              typed={"Doctor Who - title 3.mkv": "Specials/Doctor Who S00E149"},
                              selected=["Doctor Who - title 3.mkv"])
        self.assertEqual(moves_of(result), {
            f"{SHOW_DIR}/Doctor Who - title 3.mkv": f"{SHOW_DIR}/Specials/Doctor Who S00E149.mkv"})


class TestEditorPage(LibraryCase):

    def setUp(self):
        super().setUp()
        for tid in range(3):
            self.write(f"{SHOW_DIR}/Doctor Who - title {tid}.mkv", 100 + tid)
        self.config = patch.dict(app.config, {"WTF_CSRF_ENABLED": False, "LOGIN_DISABLED": True})
        self.config.start()
        self.length = patch("arm.automation.organize.duration_seconds", side_effect=lambda p: 2700)
        self.length.start()
        self.client = app.test_client()

    def tearDown(self):
        self.length.stop()
        self.config.stop()
        super().tearDown()

    def form(self, **extra):
        form = {"id": SHOW_DIR, "kind": "series", "title": "Doctor Who", "year": "2005", "season": "9",
                "first_episode": "11", "picks": "1", "action": "preview"}
        for tid in range(3):
            form.update({f"file_{tid}": f"Doctor Who - title {tid}.mkv", f"role_{tid}": "episode"})
        form.update(extra)
        return form

    def test_page_has_tick_boxes_type_a_name_and_a_folder_box(self):
        page = self.client.get("/library/files/item", query_string={"id": SHOW_DIR}).get_data(as_text=True)
        self.assertIn('name="pick_0" value="1" class="lib-pick-one" checked', page)
        self.assertIn('<option value="typed" >Type a name</option>', page)
        self.assertIn('value="Doctor Who - title 0" maxlength="200" data-built="Doctor Who - title 0"', page)
        self.assertIn('name="folder"', page)

    def test_preview_and_apply_only_the_ticked_row_with_a_typed_name(self):
        form = self.form(pick_1="1", role_1="typed", typed_1="Season 09/Doctor Who S09E12 - Hell Bent")
        preview = self.client.post("/library/files/item", data=form).get_data(as_text=True)
        self.assertIn("Season 09/Doctor Who S09E12 - Hell Bent.mkv", preview)
        self.assertNotIn("S09E11.mkv", preview)  # unticked: not moved (its name box does show S09E11, C67)
        self.assertIn('value="Season 09/Doctor Who S09E12 - Hell Bent"', preview)  # the typed name survives
        self.client.post("/library/files/item", data=dict(form, action="apply"))
        self.assertTrue(self.exists(f"{SHOW_DIR}/Season 09/Doctor Who S09E12 - Hell Bent.mkv"))
        self.assertTrue(self.exists(f"{SHOW_DIR}/Doctor Who - title 0.mkv"))
        self.assertTrue(self.exists(f"{SHOW_DIR}/Doctor Who - title 2.mkv"))

    def test_nothing_ticked_says_so(self):
        page = self.client.post("/library/files/item", data=self.form()).get_data(as_text=True)
        self.assertIn("Tick at least one file", page)


if __name__ == '__main__':
    unittest.main()
