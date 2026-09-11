"""
Wishlist business logic shared by the JSON API (app/main.py) and the HTML
UI (app/web.py), so both talk to the database the same way.
"""
from fastapi import HTTPException
from sqlmodel import Session, select

from app import posters, scheduler, tmdb
from app.config import ASSET_DIR, LOG_LEVEL, SCHEDULER_INTERVAL_MINUTES
from app.logging_config import set_log_level
from app.models import Settings, WishlistItem
from app.schemas import MovieCreate

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


SORT_OPTIONS = {
    "added_at": WishlistItem.added_at.desc(),
    "title": WishlistItem.title.asc(),
    "year": WishlistItem.year.desc(),
    "rating": WishlistItem.vote_average.desc(),
}


def list_movies(session: Session, sort: str = "added_at") -> list[WishlistItem]:
    order_by = SORT_OPTIONS.get(sort, SORT_OPTIONS["added_at"])
    return session.exec(select(WishlistItem).order_by(order_by)).all()


def get_movie(movie_id: int, session: Session) -> WishlistItem:
    movie = session.get(WishlistItem, movie_id)
    if movie is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return movie


def _movie_fields_from_tmdb(details: dict) -> dict:
    """Maps a raw TMDB movie details response onto Movie's fields."""
    release_date = details.get("release_date") or ""
    return {
        "title": details["title"],
        "year": int(release_date[:4]) if release_date else None,
        "poster_path": details.get("poster_path"),
        "overview": details.get("overview"),
        "vote_average": details.get("vote_average"),
    }


def create_movie(movie: MovieCreate, session: Session) -> WishlistItem:
    if session.exec(select(WishlistItem).where(WishlistItem.tmdb_id == movie.tmdb_id)).first():
        raise HTTPException(status_code=409, detail="This movie is already on your wishlist")

    details = tmdb.get_movie(movie.tmdb_id)
    db_movie = WishlistItem(tmdb_id=details["id"], **_movie_fields_from_tmdb(details))

    session.add(db_movie)
    session.commit()
    session.refresh(db_movie)
    return db_movie


def get_watch_providers(movie_id: int, session: Session) -> dict:
    """On-demand only - never called from a wishlist page load, since it's a
    live per-movie TMDB call and would break the local-first principle
    posters.py established (TODO 27/29)."""
    movie = get_movie(movie_id, session)
    if movie.tmdb_id is None:
        return {}
    return tmdb.get_watch_providers(movie.tmdb_id)


def resync_movie(movie_id: int, session: Session) -> WishlistItem:
    """Re-fetches a TMDB-linked entry's title/year/poster/overview from TMDB
    via its stored tmdb_id, pulling in any TMDB-side correction."""
    movie = get_movie(movie_id, session)
    if movie.tmdb_id is None:
        raise HTTPException(status_code=400, detail="This entry has no tmdb_id to re-sync from")

    details = tmdb.get_movie(movie.tmdb_id)
    for field, value in _movie_fields_from_tmdb(details).items():
        setattr(movie, field, value)

    session.add(movie)
    session.commit()
    session.refresh(movie)
    return movie


def set_owned(movie_id: int, owned: bool, session: Session) -> WishlistItem:
    movie = get_movie(movie_id, session)
    movie.owned = owned
    session.add(movie)
    session.commit()
    session.refresh(movie)
    return movie


def delete_movie(movie_id: int, session: Session) -> None:
    movie = get_movie(movie_id, session)
    session.delete(movie)
    session.commit()


def get_settings(session: Session) -> Settings:
    """Returns the single Settings row, creating it (with model defaults) if
    it doesn't exist yet. For each field, an explicitly-set env var always
    overwrites whatever's stored - re-asserted on every call, not just once -
    so a docker-compose env var change still takes effect on the next
    restart or settings-page view, same as before this table existed."""
    settings = session.get(Settings, 1)
    is_new = settings is None
    if is_new:
        settings = Settings(id=1)

    env_overridden = False
    if LOG_LEVEL is not None and settings.log_level != LOG_LEVEL:
        settings.log_level = LOG_LEVEL
        env_overridden = True
    if SCHEDULER_INTERVAL_MINUTES is not None and settings.scheduler_interval_minutes != SCHEDULER_INTERVAL_MINUTES:
        settings.scheduler_interval_minutes = SCHEDULER_INTERVAL_MINUTES
        env_overridden = True
    if ASSET_DIR is not None and settings.asset_dir != ASSET_DIR:
        settings.asset_dir = ASSET_DIR
        env_overridden = True

    if is_new or env_overridden:
        session.add(settings)
        session.commit()
        session.refresh(settings)
    return settings


def update_settings(
    session: Session, *, log_level: str, scheduler_interval_minutes: int, asset_dir: str
) -> Settings:
    if LOG_LEVEL is not None and log_level != LOG_LEVEL:
        raise HTTPException(status_code=422, detail="log_level is set via the LOG_LEVEL environment variable")
    if SCHEDULER_INTERVAL_MINUTES is not None and scheduler_interval_minutes != SCHEDULER_INTERVAL_MINUTES:
        raise HTTPException(
            status_code=422,
            detail="scheduler_interval_minutes is set via the SCHEDULER_INTERVAL_MINUTES environment variable",
        )
    if ASSET_DIR is not None and asset_dir != ASSET_DIR:
        raise HTTPException(status_code=422, detail="asset_dir is set via the ASSET_DIR environment variable")
    if log_level not in VALID_LOG_LEVELS:
        raise HTTPException(status_code=422, detail=f"log_level must be one of {sorted(VALID_LOG_LEVELS)}")
    if scheduler_interval_minutes < 1:
        raise HTTPException(status_code=422, detail="scheduler_interval_minutes must be at least 1")
    if not asset_dir.strip():
        raise HTTPException(status_code=422, detail="asset_dir must not be empty")

    try:
        posters.set_asset_dir(asset_dir)
    except OSError as exc:
        raise HTTPException(status_code=422, detail=f"Could not use asset_dir {asset_dir!r}: {exc}") from exc

    settings = get_settings(session)
    settings.log_level = log_level
    settings.scheduler_interval_minutes = scheduler_interval_minutes
    settings.asset_dir = asset_dir
    session.add(settings)
    session.commit()
    session.refresh(settings)

    set_log_level(log_level)
    scheduler.reschedule_heartbeat(scheduler_interval_minutes)
    scheduler.reschedule_library_check(scheduler_interval_minutes)
    return settings
