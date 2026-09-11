"""
Thin client for the TMDB (The Movie Database) API, used to look up canonical
movie and TV metadata by search or by id. TMDB's TV objects use "name"/
"first_air_date" instead of a movie's "title"/"release_date" - callers
(app.services) need their own tv-flavored field mapping alongside
_movie_fields_from_tmdb; that mapping, plus actually wiring TV into the
add/search flow, is TODO 51. TODO 52 (Plex/Jellyfin TV matching) needs a TV
entry's tmdb_id to exist in the first place, via that same TODO 51 flow. See
app.models.MediaItem.media_type.
"""
import logging

import httpx
from fastapi import HTTPException

from app.config import TMDB_API_KEY

logger = logging.getLogger(__name__)

TMDB_BASE_URL = "https://api.themoviedb.org/3"


def _get(path: str, params: dict | None = None) -> dict:
    if not TMDB_API_KEY:
        raise HTTPException(status_code=500, detail="TMDB_API_KEY is not configured")

    try:
        response = httpx.get(
            f"{TMDB_BASE_URL}{path}",
            params={**(params or {}), "api_key": TMDB_API_KEY},
            timeout=10,
        )
    except httpx.RequestError as exc:
        logger.error("TMDB request to %s failed: %s", path, exc)
        raise HTTPException(status_code=502, detail="Failed to reach TMDB") from exc

    if response.status_code == 401:
        logger.error("TMDB rejected the configured API key")
        raise HTTPException(status_code=502, detail="TMDB rejected the configured API key")
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="Not found on TMDB")
    response.raise_for_status()
    return response.json()


def search_movies(query: str) -> list[dict]:
    """Search TMDB by title, returning raw TMDB result objects."""
    return _get("/search/movie", {"query": query}).get("results", [])


def get_movie(tmdb_id: int) -> dict:
    """Fetch full details for a single TMDB movie id."""
    return _get(f"/movie/{tmdb_id}")


def get_watch_providers(tmdb_id: int) -> dict:
    """Fetch where-to-watch info for a single TMDB movie id, US region only
    (this app has no region setting anywhere yet). Returns a dict with
    "flatrate"/"rent"/"buy" provider lists, or {} if unavailable in the US."""
    return _get(f"/movie/{tmdb_id}/watch/providers").get("results", {}).get("US", {})


def search_tv(query: str) -> list[dict]:
    """Search TMDB by title, returning raw TMDB TV result objects."""
    return _get("/search/tv", {"query": query}).get("results", [])


def get_tv(tmdb_id: int) -> dict:
    """Fetch full details for a single TMDB TV series id."""
    return _get(f"/tv/{tmdb_id}")


def get_tv_watch_providers(tmdb_id: int) -> dict:
    """Fetch where-to-watch info for a single TMDB TV series id, US region
    only, mirroring get_watch_providers above."""
    return _get(f"/tv/{tmdb_id}/watch/providers").get("results", {}).get("US", {})


def search_multi(query: str) -> list[dict]:
    """Search TMDB across movies, TV, and people in one call, returning raw
    TMDB result objects - each already tagged with TMDB's own "media_type"
    ("movie"/"tv"/"person")."""
    return _get("/search/multi", {"query": query}).get("results", [])


def search(query: str, media_type: str = "all") -> list[dict]:
    """Single search entry point for both the JSON API (GET /tmdb/search)
    and the HTML UI (app.web.ui_search). "movie"/"tv" call
    search_movies/search_tv and tag each result with that media_type,
    since those type-scoped endpoints don't include one themselves. "all"
    (the default) uses search_multi instead of merging two separate calls
    - TMDB already ranks/interleaves movies and TV together - dropping
    anything that isn't "movie"/"tv" (search_multi also returns "person"
    results)."""
    if media_type == "movie":
        return [{**result, "media_type": "movie"} for result in search_movies(query)]
    if media_type == "tv":
        return [{**result, "media_type": "tv"} for result in search_tv(query)]
    return [result for result in search_multi(query) if result.get("media_type") in ("movie", "tv")]
