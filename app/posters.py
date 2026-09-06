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

TODO 44: orphaned poster cleanup. app.services.delete_movie never removes
the deleted movie's cached poster file - ASSET_DIR/posters grows
unboundedly over a long-running instance's life since nothing ever prunes
it. Needs either an on-delete cleanup (checking no other wishlist entry
shares the same poster_path first) or a periodic sweep comparing cached
files against current Movie.poster_path values, similar in spirit to
TODO 24's backup retention.
"""
import logging
from pathlib import Path

import httpx

from app.config import ASSET_DIR as _ASSET_DIR_ENV
from app.config import DEFAULT_ASSET_DIR

logger = logging.getLogger(__name__)

TMDB_IMAGE_BASE_URL = "https://image.tmdb.org/t/p/w200"

ASSET_DIR = Path(_ASSET_DIR_ENV or DEFAULT_ASSET_DIR)
POSTER_DIR = ASSET_DIR / "posters"
POSTER_DIR.mkdir(parents=True, exist_ok=True)


def set_asset_dir(path: str) -> None:
    """Repoints the poster cache at a new base directory, applied
    immediately from app.services.update_settings (or at startup from
    app.main's lifespan). Already-cached posters under the old path are
    left in place, not moved - they'll just be re-fetched from TMDB under
    the new path if requested again."""
    global ASSET_DIR, POSTER_DIR
    ASSET_DIR = Path(path)
    POSTER_DIR = ASSET_DIR / "posters"
    POSTER_DIR.mkdir(parents=True, exist_ok=True)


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
