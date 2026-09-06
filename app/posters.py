"""
Local-first poster image caching (TODO 27). The local cache is always
checked before ever hitting TMDB, and a fetch's result is cached so it's
never needed again - TMDB should never be a hard dependency for loading
the wishlist itself.

TODO 29: cached assets live under their own ASSET_DIR, deliberately
separate from DATA_DIR (the SQLite DB's location) - e.g. on Unraid, the
DB stays on the appdata share while posters can point at a different
share entirely, since they're just a disposable image cache rather than
data worth protecting the same way as the wishlist DB.
"""
import logging
import os
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

ASSET_DIR = Path(os.getenv("ASSET_DIR", "./assets"))
POSTER_DIR = ASSET_DIR / "posters"
POSTER_DIR.mkdir(parents=True, exist_ok=True)

TMDB_IMAGE_BASE_URL = "https://image.tmdb.org/t/p/w200"


def get_cache_path(poster_path: str) -> Path:
    return POSTER_DIR / poster_path.lstrip("/")


def ensure_cached(poster_path: str) -> Path:
    """Returns the local file path for poster_path, fetching and caching it
    from TMDB first if it isn't already cached. Raises httpx.HTTPError if a
    fetch is needed and TMDB is unreachable/errors - callers decide how to
    degrade (see app.web's GET /posters route, which turns this into a 404
    rather than letting it become an unhandled 500)."""
    cache_path = get_cache_path(poster_path)
    if cache_path.exists():
        return cache_path

    try:
        response = httpx.get(f"{TMDB_IMAGE_BASE_URL}{poster_path}", timeout=10)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.error("Failed to fetch poster %s from TMDB: %s", poster_path, exc)
        raise

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(response.content)
    return cache_path
