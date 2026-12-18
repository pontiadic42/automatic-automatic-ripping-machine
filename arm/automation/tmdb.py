"""
The few TMDb lookups automation needs: runtimes, a search with runtimes, TV seasons.
All calls time out and return None on any problem, so a TMDb outage never stops a rip.
"""
import functools
import logging
import re

import requests

import arm.config.config as cfg

API = "https://api.themoviedb.org/3"
POSTER = "https://image.tmdb.org/t/p/w342"


def _key():
    return str(cfg.arm_config.get("TMDB_API_KEY") or "")


def _get(path, **params):
    if not _key():
        return None
    params["api_key"] = _key()
    try:
        response = requests.get(f"{API}{path}", params=params, timeout=15)
        if response.status_code != 200:
            logging.debug(f"TMDb {path}: HTTP {response.status_code}")
            return None
        return response.json()
    except (requests.RequestException, ValueError) as error:
        logging.info(f"TMDb lookup failed ({path}): {error}")
        return None


@functools.lru_cache(maxsize=64)
def find_by_imdb(imdb_id):
    """(media_type, tmdb_id) for an IMDb id, or None"""
    if not imdb_id or not str(imdb_id).startswith("tt"):
        return None
    data = _get(f"/find/{imdb_id}", external_source="imdb_id")
    if not data:
        return None
    if data.get("movie_results"):
        return "movie", data["movie_results"][0]["id"]
    if data.get("tv_results"):
        return "tv", data["tv_results"][0]["id"]
    return None


@functools.lru_cache(maxsize=128)
def movie_details(tmdb_id):
    return _get(f"/movie/{int(tmdb_id)}", append_to_response="external_ids")


@functools.lru_cache(maxsize=32)
def tv_details(tmdb_id):
    return _get(f"/tv/{int(tmdb_id)}", append_to_response="external_ids")


@functools.lru_cache(maxsize=64)
def season(tmdb_id, season_number):
    return _get(f"/tv/{int(tmdb_id)}/season/{int(season_number)}")


def runtime_minutes(imdb_id):
    """Movie runtime, or typical episode runtime for a series, from TMDb"""
    found = find_by_imdb(imdb_id)
    if not found:
        return None
    kind, tmdb_id = found
    if kind == "movie":
        details = movie_details(tmdb_id) or {}
        return details.get("runtime") or None
    details = tv_details(tmdb_id) or {}
    runtimes = details.get("episode_run_time") or []
    return runtimes[0] if runtimes else None


def title_for_imdb(imdb_id):
    """TMDb's own title for an IMDb id (movie title or TV show name), or None"""
    found = find_by_imdb(imdb_id)
    if not found:
        return None
    kind, tmdb_id = found
    details = (movie_details(tmdb_id) if kind == "movie" else tv_details(tmdb_id)) or {}
    return details.get("title") or details.get("name") or None


def season_choices(imdb_id):
    """
    A TV show's seasons for the Season drop-down: [{number, name, year, episodes}], specials last.
    Empty when the IMDb id isn't a TV show on TMDb.
    """
    found = find_by_imdb(imdb_id)
    if not found or found[0] != "tv":
        return []
    seasons = [{"number": s.get("season_number"), "name": s.get("name") or f"Season {s.get('season_number')}",
                "year": str(s.get("air_date") or "")[:4], "episodes": s.get("episode_count") or 0}
               for s in (tv_details(found[1]) or {}).get("seasons") or [] if s.get("season_number") is not None]
    return sorted(seasons, key=lambda s: (s["number"] == 0, s["number"]))


def search_movies(query, limit=8, year=None):
    """Search results with their runtimes (one extra call per result); year: only films released that year"""
    query = re.sub(r"\s+", " ", str(query or "")).strip()
    if len(query) < 2:
        return []
    data = _get("/search/movie", query=query, **({"primary_release_year": year} if year else {})) or {}
    results = []
    for item in (data.get("results") or [])[:limit]:
        details = movie_details(item["id"]) or {}
        results.append({
            "tmdb_id": item["id"],
            "title": item.get("title") or "",
            "year": (item.get("release_date") or "")[:4],
            "runtime": details.get("runtime") or None,
            "imdb_id": (details.get("external_ids") or {}).get("imdb_id") or details.get("imdb_id"),
            "poster_url": f"{POSTER}{item['poster_path']}" if item.get("poster_path") else None,
            "popularity": item.get("popularity") or 0,
        })
    return results


@functools.lru_cache(maxsize=64)
def tv_imdb_id(tmdb_id):
    return (_get(f"/tv/{int(tmdb_id)}/external_ids") or {}).get("imdb_id")


def search_tv(query, limit=5, year=None):
    """TV show search results (title, first-air year, imdb id, poster); year: first aired that year"""
    query = re.sub(r"\s+", " ", str(query or "")).strip()
    if len(query) < 2:
        return []
    data = _get("/search/tv", query=query, **({"first_air_date_year": year} if year else {})) or {}
    return [{
        "tmdb_id": item["id"],
        "title": item.get("name") or "",
        "year": (item.get("first_air_date") or "")[:4],
        "imdb_id": tv_imdb_id(item["id"]),
        "poster_url": f"{POSTER}{item['poster_path']}" if item.get("poster_path") else None,
        "popularity": item.get("popularity") or 0,
        "video_type": "series",
    } for item in (data.get("results") or [])[:limit]]
