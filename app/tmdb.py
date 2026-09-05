"""
Thin client for the TMDB (The Movie Database) API, used to look up canonical
movie metadata (title, release year, poster, overview) by search or by id.

TODO 20: add a "where to watch" check via TMDB's /movie/{id}/watch/providers
endpoint, so a wishlisted movie can show whether it's already streaming
somewhere before deciding to acquire it.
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
