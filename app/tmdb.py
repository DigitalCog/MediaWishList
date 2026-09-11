"""
Thin client for the TMDB (The Movie Database) API, used to look up canonical
movie metadata (title, release year, poster, overview) by search or by id.

TODO 50: TV support - search_tv/get_tv/get_tv_watch_providers, mirroring
search_movies/get_movie/get_watch_providers below against TMDB's /search/tv,
/tv/{id}, and /tv/{id}/watch/providers. TMDB's TV objects use "name"/
"first_air_date" instead of "title"/"release_date" - callers (app.services)
will need their own tv-flavored field mapping alongside
_movie_fields_from_tmdb. Prerequisite for TODO 51 (search/add UI for TV) and
TODO 52 (Plex/Jellyfin TV matching, which needs a TV entry's tmdb_id to
exist in the first place). See app.models.WishlistItem.media_type.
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
        raise HTTPException(status_code=404, detail="Movie not found on TMDB")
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
