"""
C47: identify a disc from the barcode on its case, before it goes in.

The phone reads the barcode (photo or typed digits) and sends the digits here. A2RM looks them up
(TheDiscDB, then a UPC database plus a TMDb search), shows the result, and on "Use for the next disc"
keeps it as a pending scan. The next disc inserted in that drive (or any drive) within
BARCODE_WAIT_MINUTES gets that title, unless its label clearly says something else.
"""
import logging
import re
import time
import uuid

import requests

from arm.automation import settings, store

UPCITEMDB_URL = "https://api.upcitemdb.com/prod/trial/lookup"
FORMATS = (("4k", "4K Ultra HD"), ("ultra hd", "4K Ultra HD"), ("uhd", "4K Ultra HD"), ("blu-ray", "Blu-ray"),
           ("bluray", "Blu-ray"), ("blu ray", "Blu-ray"), ("dvd", "DVD"))
EDITIONS = (("director's cut", "Director's cut"), ("directors cut", "Director's cut"),
            ("extended", "Extended cut"), ("unrated", "Unrated"), ("theatrical", "Theatrical"),
            ("special edition", "Special edition"), ("collector's edition", "Collector's edition"),
            ("anniversary edition", "Anniversary edition"), ("remastered", "Remastered"), ("imax", "IMAX"))
# Words on store listings that aren't part of the title
PRODUCT_NOISE = re.compile(
    r"\[[^\]]*\]|\((?:[^)]*(?:blu-?\s?ray|dvd|4k|uhd|digital|widescreen|full\s?screen|edition|region|"
    r"steelbook|cut|unrated|combo|copy|disc|pack|set)[^)]*)\)|"
    r"\b(?:blu-?\s?ray|dvd|4k|ultra\s?hd|uhd|digital(?:\s?copy|\s?hd)?|widescreen|full\s?screen|steelbook|"
    r"combo\s?pack|\+|/)\b", re.IGNORECASE)
CACHE_DAYS = 90


class BarcodeError(ValueError):
    """Something to show on the scan sheet"""


# ---------------------------------------------------------------- the code itself

def _check_digit_ok(digits):
    body, check = digits[:-1], int(digits[-1])
    weights = (3, 1)  # from the right: the digit next to the check digit counts 3 times (UPC-A, EAN-13, EAN-8)
    total = sum(int(d) * weights[i % 2] for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def normalize(code):
    """
    The barcode as digits, checked: UPC-A (12), EAN-13 (13) or EAN-8 (8). A UPC-A read as EAN-13
    (a leading 0) is turned back into the 12-digit form, which is what TheDiscDB and UPC databases use.
    """
    digits = re.sub(r"\D", "", str(code or ""))
    if len(digits) not in (8, 12, 13):
        raise BarcodeError("A disc barcode has 12 or 13 digits (8 on some small cases).")
    if not _check_digit_ok(digits):
        raise BarcodeError("Those digits aren't a valid barcode (the last digit doesn't check out). "
                           "Try the photo again or check the numbers.")
    if len(digits) == 13 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def variants(digits):
    """The forms a database may have stored it under"""
    return [digits, "0" + digits] if len(digits) == 12 else [digits]


# ---------------------------------------------------------------- lookups

DISCDB_QUERY = """
query {
  mediaItems(where: {releases: {some: {upc: {in: [%s]}}}}) {
    nodes {
      title year type
      externalids { tmdb imdb }
      releases { title year upc discs { index name format } }
    }
  }
}
"""


def discdb_lookup(digits):
    """TheDiscDB knows the exact release: title, year, type, ids and the discs in the case"""
    codes = ", ".join(f'"{code}"' for code in variants(digits))
    try:
        response = requests.post(settings.get("DISCDB_URL"), json={"query": DISCDB_QUERY % codes}, timeout=15,
                                 headers={"Content-Type": "application/json"})
        nodes = ((response.json().get("data") or {}).get("mediaItems") or {}).get("nodes") or []
    except (requests.RequestException, ValueError, AttributeError) as error:
        logging.info(f"Barcode {digits}: TheDiscDB lookup failed: {error}")
        return None
    for node in nodes:
        release = next((r for r in node.get("releases") or [] if r.get("upc") in variants(digits)), None)
        if release is None:
            continue
        ids = node.get("externalids") or {}
        discs = release.get("discs") or []
        kind = "series" if str(node.get("type") or "").lower() == "series" else "movie"
        formats = sorted({d.get("format") or "" for d in discs if d.get("format")})
        return {"title": node.get("title") or "", "year": str(node.get("year") or ""), "type": kind,
                "imdb_id": ids.get("imdb") or "", "tmdb_id": ids.get("tmdb") or None,
                "release": release.get("title") or "", "format": ", ".join(formats),
                "edition": _edition(release.get("title") or ""),
                "discs": [{"index": d.get("index"), "name": d.get("name") or ""} for d in discs],
                "source": "TheDiscDB"}
    return None


def upcdb_lookup(digits):
    """A product name from a UPC database (free tier, about 100 lookups a day per address)"""
    try:
        response = requests.get(UPCITEMDB_URL, params={"upc": digits}, timeout=15)
        if response.status_code == 429:
            raise BarcodeError("The free barcode database's daily limit is used up; type the title instead.")
        items = (response.json() or {}).get("items") or []
    except (requests.RequestException, ValueError) as error:
        logging.info(f"Barcode {digits}: UPC database lookup failed: {error}")
        return None
    if not items:
        return None
    return {"product": items[0].get("title") or "", "brand": items[0].get("brand") or ""}


def _edition(text):
    lower = str(text or "").lower()
    return next((label for word, label in EDITIONS if word in lower), "")


def _format(text):
    lower = str(text or "").lower()
    return next((label for word, label in FORMATS if word in lower), "")


def clean_product(name):
    """'Fast Five (Extended Edition) [Blu-ray + DVD + Digital]' -> 'Fast Five'"""
    text = PRODUCT_NOISE.sub(" ", str(name or ""))
    text = re.sub(r"\b(?:the\s+)?(?:\w+\s+)?(?:edition|collection)\b\s*$", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip(" -:,")


def _tmdb_best(query, year=""):
    """The TMDb movie or TV result whose title is closest to the product name"""
    from arm.automation import confidence, tmdb
    results = [dict(r, type="movie") for r in tmdb.search_movies(query, limit=5)]
    results += [dict(r, type="series") for r in tmdb.search_tv(query, limit=3)]
    if not results:
        return None, []
    for result in results:
        result["score"] = confidence.similarity(query, result["title"]) + (0.2 if year and result["year"] == year
                                                                           else 0)
    results.sort(key=lambda r: (r["score"], r.get("popularity") or 0), reverse=True)
    return results[0], results[1:5]


def _poster_for(found):
    from arm.automation import tmdb
    try:
        if found.get("tmdb_id"):
            details = (tmdb.tv_details if found["type"] == "series" else tmdb.movie_details)(int(found["tmdb_id"]))
        elif found.get("imdb_id"):
            kind_id = tmdb.find_by_imdb(found["imdb_id"])
            details = (tmdb.tv_details if kind_id[0] == "tv" else tmdb.movie_details)(kind_id[1]) if kind_id else None
        else:
            details = None
    except Exception as error:  # noqa: BLE001 - the card works without a poster
        logging.info(f"Barcode: no poster ({error})")
        return ""
    path = (details or {}).get("poster_path")
    return f"{tmdb.POSTER}{path}" if path else ""


def lookup(code):
    """
    What the barcode is. Cached (results don't change, and the UPC database has a daily limit).
    :return: {"code", "title", "year", "type", "imdb_id", "poster_url", "format", "edition", "release",
              "discs", "source", "product", "others"} - raises BarcodeError when nothing is found
    """
    digits = normalize(code)
    cache = store.load_state().get("barcodes") or {}
    hit = cache.get(digits)
    if hit and time.time() - hit.get("cached", 0) < CACHE_DAYS * 86400:
        return hit
    found = discdb_lookup(digits) if settings.get("BARCODE_DISCDB") else None
    product = None
    if found is None and settings.get("BARCODE_UPCDB"):
        product = upcdb_lookup(digits)
        if product and product["product"]:
            best, others = _tmdb_best(clean_product(product["product"]))
            if best:
                found = {"title": best["title"], "year": best["year"], "type": best["type"],
                         "imdb_id": best.get("imdb_id") or "", "tmdb_id": best.get("tmdb_id"),
                         "poster_url": best.get("poster_url") or "", "release": product["product"],
                         "format": _format(product["product"]), "edition": _edition(product["product"]),
                         "discs": [], "source": "UPC database + TMDb",
                         "others": [{"title": o["title"], "year": o["year"], "type": o["type"],
                                     "imdb_id": o.get("imdb_id") or "", "poster_url": o.get("poster_url") or ""}
                                    for o in others]}
    if found is None:
        if product:
            raise BarcodeError(f"The barcode is \"{product['product']}\", but TMDb has nothing like it. "
                               "Type the title instead.")
        raise BarcodeError("Nothing found for that barcode. Type the title instead.")
    found.setdefault("others", [])
    found["poster_url"] = found.get("poster_url") or _poster_for(found)
    found.update(code=digits, product=(product or {}).get("product", ""), cached=time.time())
    found.pop("tmdb_id", None)
    cache[digits] = found
    store.update_state(barcodes=dict(list(cache.items())[-200:]))
    logging.info(f"Barcode {digits}: {found['title']} ({found['year']}) from {found['source']}")
    return found


# ---------------------------------------------------------------- waiting for the disc

def _live(scans):
    now = time.time()
    return [s for s in scans if s.get("expires", 0) > now]


def pending():
    """Scans still waiting for their disc, oldest first"""
    return _live(store.load_state().get("pending_scans") or [])


def add_pending(found, drive="any"):
    """Keep a scan result for the next disc in this drive ("any" = whichever drive gets a disc first)"""
    minutes = settings.get("BARCODE_WAIT_MINUTES") or 30
    keys = ("code", "title", "year", "type", "imdb_id", "poster_url", "edition", "format", "release")
    scan = {key: found.get(key) or "" for key in keys}
    scan.update(id=uuid.uuid4().hex[:10], drive=str(drive or "any"), created=time.time(),
                expires=time.time() + minutes * 60)
    # One waiting scan per drive: a new scan for the same drive replaces the old one
    scans = [s for s in pending() if s["drive"] != scan["drive"]] + [scan]
    store.update_state(pending_scans=scans)
    logging.info(f"Barcode {scan['code']}: waiting for the next disc in {scan['drive']} "
                 f"({scan['title']} ({scan['year']}), {minutes} min)")
    return scan


def cancel(scan_id):
    scans = pending()
    store.update_state(pending_scans=[s for s in scans if s["id"] != scan_id])
    return len(scans) != len(pending())


def _take(devpath):
    """The waiting scan for this drive (a drive-specific one before an "any" one), removed from the list"""
    scans = pending()
    scan = next((s for s in scans if s["drive"] == devpath), None) or next(
        (s for s in scans if s["drive"] == "any"), None)
    if scan:
        store.update_state(pending_scans=[s for s in scans if s["id"] != scan["id"]])
    return scan


def label_disagrees(job, scan):
    """The disc's label clearly names something else (then A2RM asks instead of using the scan)"""
    from arm.automation import confidence
    if not confidence.clean_label(job.label):
        return False  # a generic label ("DVD_VIDEO", "LOGICAL_VOLUME_ID") says nothing
    return confidence.similarity(job.label, scan["title"]) < 0.3 and confidence.similarity(
        job.label, job.title or "") >= 0.6


def apply_pending(job):
    """Right after identification: use a waiting scan for this disc. Returns the scan used, or None."""
    if not settings.get("BARCODE_SCAN") or job.disctype not in ("dvd", "bluray"):
        return None
    scan = _take(job.devpath)
    if scan is None:
        return None
    if label_disagrees(job, scan):
        store.update_job(job.job_id, barcode=dict(scan, used=False))
        store.add_attention(job.job_id, "barcode",
                            f"You scanned {scan['title']} ({scan['year']}), but the disc label says {job.label}. "
                            "The scan wasn't used: check the title.", "warn")
        logging.info(f"Barcode {scan['code']}: not used, the label {job.label} names something else")
        return None
    from arm.ripper import utils
    kind = scan["type"] if scan["type"] in ("movie", "series") else "movie"
    utils.database_updater({
        "title": scan["title"], "title_manual": scan["title"], "year": scan["year"], "year_manual": scan["year"],
        "video_type": kind, "video_type_manual": kind, "imdb_id": scan["imdb_id"],
        "imdb_id_manual": scan["imdb_id"], "poster_url": scan["poster_url"], "poster_url_manual": scan["poster_url"],
        "hasnicetitle": True,
    }, job)
    store.update_job(job.job_id, barcode=dict(scan, used=True))
    logging.info(f"Barcode {scan['code']}: this disc is {scan['title']} ({scan['year']})")
    return scan
