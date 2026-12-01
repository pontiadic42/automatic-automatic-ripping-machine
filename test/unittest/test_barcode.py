"""
C47: scan a case's barcode (photo read on the phone, or typed digits), look it up, use it for the next disc.
No outside service is called: TheDiscDB, the UPC database and TMDb are faked.
"""
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, '/opt/arm')
import arm.config.config as cfg  # noqa: E402
from arm.automation import barcode, store  # noqa: E402
from arm.ui import app  # noqa: E402

FAST_FIVE = {"data": {"mediaItems": {"nodes": [{
    "title": "Fast Five", "year": 2011, "type": "Movie", "externalids": {"tmdb": "51497", "imdb": "tt1596343"},
    "releases": [{"title": "Extended Edition Blu-ray", "year": 2011, "upc": "025192107696",
                  "discs": [{"index": 1, "name": "Blu-ray", "format": "Blu-ray"}]}]}]}}}


class BarcodeCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = patch.dict(cfg.arm_config, {"DBFILE": os.path.join(self.tmp.name, "arm.db")})
        self.config.start()
        self.poster = patch.object(barcode, "_poster_for", return_value="https://image.tmdb.org/t/p/w342/ff.jpg")
        self.poster.start()

    def tearDown(self):
        self.poster.stop()
        self.config.stop()
        self.tmp.cleanup()


class TestCodes(BarcodeCase):

    def test_upc_and_ean_are_checked_and_normalised(self):
        self.assertEqual(barcode.normalize("0 25192 10769 6"), "025192107696")
        self.assertEqual(barcode.normalize("0025192107696"), "025192107696")  # UPC-A read as EAN-13
        self.assertEqual(barcode.normalize("4006381333931"), "4006381333931")  # a European EAN-13
        with self.assertRaisesRegex(barcode.BarcodeError, "last digit"):
            barcode.normalize("025192107697")
        with self.assertRaisesRegex(barcode.BarcodeError, "12 or 13 digits"):
            barcode.normalize("12345")

    def test_store_listings_become_titles(self):
        self.assertEqual(barcode.clean_product("Fast Five (Extended Edition) [Blu-ray + DVD + Digital]"), "Fast Five")
        self.assertEqual(barcode.clean_product("10 Cloverfield Lane [Blu-ray]"), "10 Cloverfield Lane")
        self.assertEqual(barcode.clean_product("Inception (Blu-ray/DVD Combo Pack, Widescreen)"), "Inception")
        self.assertEqual(barcode._edition("Fast Five (Extended Edition) [Blu-ray]"), "Extended cut")
        self.assertEqual(barcode._format("Inception [4K Ultra HD + Blu-ray]"), "4K Ultra HD")


class TestLookup(BarcodeCase):

    def test_thediscdb_knows_the_release(self):
        response = MagicMock(json=MagicMock(return_value=FAST_FIVE))
        with patch.object(barcode.requests, "post", return_value=response) as post, \
                patch.object(barcode.requests, "get") as get:
            found = barcode.lookup("025192107696")
            again = barcode.lookup("0025192107696")
        self.assertEqual((found["title"], found["year"], found["type"], found["imdb_id"]),
                         ("Fast Five", "2011", "movie", "tt1596343"))
        self.assertEqual((found["edition"], found["format"], found["source"]), ("Extended cut", "Blu-ray", "TheDiscDB"))
        self.assertIn('"025192107696", "0025192107696"', post.call_args.kwargs["json"]["query"])
        self.assertEqual(again["title"], "Fast Five")
        self.assertEqual(post.call_count, 1)  # the second lookup came from the cache
        get.assert_not_called()

    def test_unknown_to_thediscdb_uses_the_upc_database_and_tmdb(self):
        empty = MagicMock(json=MagicMock(return_value={"data": {"mediaItems": {"nodes": []}}}))
        upc = MagicMock(status_code=200, json=MagicMock(return_value={"items": [
            {"title": "10 Cloverfield Lane [Blu-ray]", "brand": "Paramount"}]}))
        movies = [{"tmdb_id": 333371, "title": "10 Cloverfield Lane", "year": "2016", "imdb_id": "tt1179933",
                   "poster_url": "https://image.tmdb.org/t/p/w342/a.jpg", "popularity": 30},
                  {"tmdb_id": 7191, "title": "Cloverfield", "year": "2008", "imdb_id": "tt1060277",
                   "poster_url": None, "popularity": 40}]
        with patch.object(barcode.requests, "post", return_value=empty), \
                patch.object(barcode.requests, "get", return_value=upc), \
                patch("arm.automation.tmdb.search_movies", return_value=movies) as search, \
                patch("arm.automation.tmdb.search_tv", return_value=[]):
            found = barcode.lookup("032429244482")
        search.assert_called_once_with("10 Cloverfield Lane", limit=5)
        self.assertEqual((found["title"], found["year"], found["format"]), ("10 Cloverfield Lane", "2016", "Blu-ray"))
        self.assertEqual(found["others"][0]["title"], "Cloverfield")

    def test_nothing_found_says_so(self):
        empty = MagicMock(json=MagicMock(return_value={"data": {"mediaItems": {"nodes": []}}}))
        none = MagicMock(status_code=200, json=MagicMock(return_value={"items": []}))
        with patch.object(barcode.requests, "post", return_value=empty), \
                patch.object(barcode.requests, "get", return_value=none):
            with self.assertRaisesRegex(barcode.BarcodeError, "Nothing found"):
                barcode.lookup("032429244482")


class TestNextDisc(BarcodeCase):

    SCAN = {"code": "025192107696", "title": "Fast Five", "year": "2011", "type": "movie", "imdb_id": "tt1596343",
            "poster_url": "p.jpg", "edition": "Extended cut"}

    def job(self, devpath="/dev/sr1", label="FAST_FIVE", title="Fast Five", disctype="bluray"):
        return SimpleNamespace(job_id=50, devpath=devpath, label=label, title=title, disctype=disctype)

    def test_the_next_disc_gets_the_scanned_title(self):
        barcode.add_pending(self.SCAN, "/dev/sr1")
        with patch("arm.ripper.utils.database_updater") as update:
            used = barcode.apply_pending(self.job())
        self.assertEqual(used["title"], "Fast Five")
        values = update.call_args.args[0]
        self.assertEqual((values["title_manual"], values["year_manual"], values["imdb_id_manual"]),
                         ("Fast Five", "2011", "tt1596343"))
        self.assertTrue(store.load_job(50)["barcode"]["used"])
        self.assertEqual(barcode.pending(), [])  # used up

    def test_a_drive_specific_scan_wins_and_other_drives_are_left_alone(self):
        barcode.add_pending(dict(self.SCAN, title="Any Drive Film"), "any")
        barcode.add_pending(self.SCAN, "/dev/sr1")
        with patch("arm.ripper.utils.database_updater"):
            self.assertIsNone(barcode.apply_pending(self.job("/dev/sr2", label="DVD_VIDEO", title="")) and None)
        self.assertEqual([s["drive"] for s in barcode.pending()], ["/dev/sr1"])  # sr2 took the "any" one
        with patch("arm.ripper.utils.database_updater"):
            self.assertEqual(barcode.apply_pending(self.job("/dev/sr1"))["title"], "Fast Five")

    def test_an_old_scan_is_dropped(self):
        barcode.add_pending(self.SCAN, "any")
        scans = store.load_state()["pending_scans"]
        scans[0]["expires"] = time.time() - 1
        store.update_state(pending_scans=scans)
        with patch("arm.ripper.utils.database_updater") as update:
            self.assertIsNone(barcode.apply_pending(self.job()))
        update.assert_not_called()

    def test_a_label_that_names_something_else_isnt_overruled(self):
        barcode.add_pending(self.SCAN, "any")
        job = self.job(label="SPIRITED_AWAY", title="Spirited Away")
        with patch("arm.ripper.utils.database_updater") as update:
            self.assertIsNone(barcode.apply_pending(job))
        update.assert_not_called()
        attention = store.load_job(50)["attention"]
        self.assertIn("You scanned Fast Five (2011), but the disc label says SPIRITED_AWAY", attention[0]["message"])


class TestPage(BarcodeCase):

    def setUp(self):
        super().setUp()
        self.web = patch.dict(app.config, {"WTF_CSRF_ENABLED": False, "LOGIN_DISABLED": True})
        self.web.start()
        self.client = app.test_client()

    def tearDown(self):
        self.web.stop()
        super().tearDown()

    def test_lookup_use_and_cancel(self):
        response = MagicMock(json=MagicMock(return_value=FAST_FIVE))
        with patch.object(barcode.requests, "post", return_value=response):
            found = self.client.post("/automation/barcode", data={"action": "lookup", "code": "025192107696"}).json
            self.assertEqual(found["result"]["title"], "Fast Five")
            used = self.client.post("/automation/barcode", data={"action": "use", "code": "025192107696",
                                                                 "drive": "/dev/sr0"}).json
        self.assertIn("The next disc in sr0 will be Fast Five (2011)", used["message"])
        self.assertEqual(barcode.pending()[0]["drive"], "/dev/sr0")
        self.client.post("/automation/barcode", data={"action": "cancel", "id": used["scan"]["id"]})
        self.assertEqual(barcode.pending(), [])

    def test_bad_digits_are_explained(self):
        reply = self.client.post("/automation/barcode", data={"action": "lookup", "code": "123"}).json
        self.assertFalse(reply["success"])
        self.assertIn("12 or 13 digits", reply["message"])


if __name__ == '__main__':
    unittest.main()
