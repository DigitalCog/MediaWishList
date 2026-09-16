"""
Wishlist business logic shared by the JSON API (app/main.py) and the HTML
UI (app/web.py), so both talk to the database the same way.
"""
from fastapi import HTTPException
from sqlmodel import Session, select

from app import library, posters, scheduler, tmdb
from app.config import (
    ASSET_DIR,
    DEFAULT_NAV_ORDER,
    DEFAULT_SCHEDULER_INTERVAL_MINUTES,
    LOG_LEVEL,
    SCHEDULER_INTERVAL_MINUTES,
)
from app.logging_config import set_log_level
from app.models import Settings, MediaItem
from app.schemas import MediaItemCreate

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
VALID_LIBRARY_GROUP_BY = {"media_type", "format"}
VALID_NAV_IDS = set(DEFAULT_NAV_ORDER)
VALID_THEMES = {"system", "light", "dark"}
VALID_GRID_DENSITIES = {"comfy", "compact"}
VALID_INTERVAL_UNITS = {"minutes", "hours"}


def interval_to_minutes(amount: int, unit: str) -> int:
    """app.scheduler only ever deals in total minutes - this is the one
    place amount+unit (the user-facing form) gets converted to that."""
    return amount * 60 if unit == "hours" else amount


def resolve_nav_order(nav_order: list[str]) -> list[str]:
    """Appends any nav id missing from a stored order (e.g. a new nav item
    added to the app after this Settings row was last saved) at the end, so
    an old/incomplete stored order never hides a page from the sidebar."""
    return nav_order + [nav_id for nav_id in DEFAULT_NAV_ORDER if nav_id not in nav_order]


SORT_OPTIONS = {
    "added_at": MediaItem.added_at.desc(),
    "title": MediaItem.title.asc(),
    "year": MediaItem.year.desc(),
    "rating": MediaItem.vote_average.desc(),
}


def list_media_items(session: Session, sort: str = "added_at") -> list[MediaItem]:
    order_by = SORT_OPTIONS.get(sort, SORT_OPTIONS["added_at"])
    return session.exec(select(MediaItem).order_by(order_by)).all()


def list_owned_media_items(session: Session, sort: str = "added_at") -> list[MediaItem]:
    """The Library page's counterpart to list_media_items - every MediaItem
    the user has actually bought (owned=True), not just wishlisted."""
    order_by = SORT_OPTIONS.get(sort, SORT_OPTIONS["added_at"])
    return session.exec(select(MediaItem).where(MediaItem.owned).order_by(order_by)).all()


def get_media_item(item_id: int, session: Session) -> MediaItem:
    item = session.get(MediaItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return item


def _movie_fields_from_tmdb(details: dict) -> dict:
    """Maps a raw TMDB movie details response onto MediaItem's fields."""
    release_date = details.get("release_date") or ""
    return {
        "title": details["title"],
        "year": int(release_date[:4]) if release_date else None,
        "poster_path": details.get("poster_path"),
        "overview": details.get("overview"),
        "vote_average": details.get("vote_average"),
    }


def _tv_fields_from_tmdb(details: dict) -> dict:
    """Maps a raw TMDB TV details response onto MediaItem's fields. TMDB TV
    objects use "name"/"first_air_date" instead of a movie's
    "title"/"release_date" - everything else lines up with
    _movie_fields_from_tmdb."""
    first_air_date = details.get("first_air_date") or ""
    return {
        "title": details["name"],
        "year": int(first_air_date[:4]) if first_air_date else None,
        "poster_path": details.get("poster_path"),
        "overview": details.get("overview"),
        "vote_average": details.get("vote_average"),
    }


def create_media_item(item: MediaItemCreate, session: Session) -> MediaItem:
    if session.exec(
        select(MediaItem).where(MediaItem.tmdb_id == item.tmdb_id, MediaItem.media_type == item.media_type)
    ).first():
        raise HTTPException(status_code=409, detail="This title is already on your wishlist")

    if item.media_type == "tv":
        details = tmdb.get_tv(item.tmdb_id)
        fields = _tv_fields_from_tmdb(details)
    else:
        details = tmdb.get_movie(item.tmdb_id)
        fields = _movie_fields_from_tmdb(details)

    db_item = MediaItem(tmdb_id=details["id"], media_type=item.media_type, **fields)
    # Checked immediately rather than waiting for the next scheduled
    # check_library run (app/scheduler.py) - otherwise a freshly-added item
    # sits at in_library=False for up to scheduler_interval_minutes even
    # when it's already in a configured Plex/Jellyfin library.
    db_item.in_library = library.check_in_library(
        library.get_configured_clients(),
        tmdb_id=db_item.tmdb_id,
        title=db_item.title,
        year=db_item.year,
        media_type=db_item.media_type,
    )

    session.add(db_item)
    session.commit()
    session.refresh(db_item)
    return db_item


def get_watch_providers(item_id: int, session: Session) -> dict:
    """On-demand only - never called from a wishlist page load, since it's a
    live per-item TMDB call and would break posters.py's local-first
    principle (docs/Posters.md)."""
    item = get_media_item(item_id, session)
    if item.tmdb_id is None:
        return {}
    if item.media_type == "tv":
        return tmdb.get_tv_watch_providers(item.tmdb_id)
    return tmdb.get_watch_providers(item.tmdb_id)


def resync_media_item(item_id: int, session: Session) -> MediaItem:
    """Re-fetches a TMDB-linked entry's title/year/poster/overview from TMDB
    via its stored tmdb_id, pulling in any TMDB-side correction."""
    item = get_media_item(item_id, session)
    if item.tmdb_id is None:
        raise HTTPException(status_code=400, detail="This entry has no tmdb_id to re-sync from")

    if item.media_type == "tv":
        details = tmdb.get_tv(item.tmdb_id)
        fields = _tv_fields_from_tmdb(details)
    else:
        details = tmdb.get_movie(item.tmdb_id)
        fields = _movie_fields_from_tmdb(details)
    for field, value in fields.items():
        setattr(item, field, value)

    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def set_owned(item_id: int, owned: bool, session: Session) -> MediaItem:
    item = get_media_item(item_id, session)
    item.owned = owned
    if not owned:
        # media_formats only makes sense for an owned item - see set_media_formats.
        item.media_formats = []
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def set_media_formats(item_id: int, media_formats: list[str], session: Session) -> MediaItem:
    item = get_media_item(item_id, session)
    if media_formats and not item.owned:
        raise HTTPException(status_code=422, detail="media_formats can only be set on an owned item")
    item.media_formats = media_formats
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def toggle_media_format(item_id: int, media_format: str, session: Session) -> MediaItem:
    """Adds media_format if the item doesn't have it yet, removes it if it
    does - backs the Library/Wishlist card's format toggle buttons (Blu-ray/
    DVD/Digital). Delegates the owned-only rule to set_media_formats."""
    item = get_media_item(item_id, session)
    formats = set(item.media_formats)
    if media_format in formats:
        formats.discard(media_format)
    else:
        formats.add(media_format)
    return set_media_formats(item_id, sorted(formats), session)


def delete_media_item(item_id: int, session: Session) -> None:
    item = get_media_item(item_id, session)
    session.delete(item)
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
    session: Session,
    *,
    log_level: str,
    scheduler_interval_minutes: int,
    asset_dir: str,
    library_group_by: str = "media_type",
    nav_order: list[str] | None = None,
    theme: str = "system",
    grid_density: str = "comfy",
    disabled_jobs: list[str] | None = None,
    check_library_interval_amount: int = DEFAULT_SCHEDULER_INTERVAL_MINUTES,
    check_library_interval_unit: str = "minutes",
    backup_interval_amount: int = 24,
    backup_interval_unit: str = "hours",
) -> Settings:
    if nav_order is None:
        nav_order = list(DEFAULT_NAV_ORDER)
    if disabled_jobs is None:
        disabled_jobs = []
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
    if library_group_by not in VALID_LIBRARY_GROUP_BY:
        raise HTTPException(
            status_code=422, detail=f"library_group_by must be one of {sorted(VALID_LIBRARY_GROUP_BY)}"
        )
    if len(nav_order) != len(VALID_NAV_IDS) or set(nav_order) != VALID_NAV_IDS:
        raise HTTPException(status_code=422, detail=f"nav_order must be a permutation of {sorted(VALID_NAV_IDS)}")
    if theme not in VALID_THEMES:
        raise HTTPException(status_code=422, detail=f"theme must be one of {sorted(VALID_THEMES)}")
    if grid_density not in VALID_GRID_DENSITIES:
        raise HTTPException(status_code=422, detail=f"grid_density must be one of {sorted(VALID_GRID_DENSITIES)}")
    if not set(disabled_jobs) <= set(scheduler.TOGGLEABLE_JOBS):
        raise HTTPException(
            status_code=422, detail=f"disabled_jobs may only contain {sorted(scheduler.TOGGLEABLE_JOBS)}"
        )
    if check_library_interval_unit not in VALID_INTERVAL_UNITS:
        raise HTTPException(
            status_code=422, detail=f"check_library_interval_unit must be one of {sorted(VALID_INTERVAL_UNITS)}"
        )
    if backup_interval_unit not in VALID_INTERVAL_UNITS:
        raise HTTPException(
            status_code=422, detail=f"backup_interval_unit must be one of {sorted(VALID_INTERVAL_UNITS)}"
        )
    if check_library_interval_amount < 1:
        raise HTTPException(status_code=422, detail="check_library_interval_amount must be at least 1")
    if backup_interval_amount < 1:
        raise HTTPException(status_code=422, detail="backup_interval_amount must be at least 1")

    try:
        posters.set_asset_dir(asset_dir)
    except OSError as exc:
        raise HTTPException(status_code=422, detail=f"Could not use asset_dir {asset_dir!r}: {exc}") from exc

    settings = get_settings(session)
    settings.log_level = log_level
    settings.scheduler_interval_minutes = scheduler_interval_minutes
    settings.asset_dir = asset_dir
    settings.library_group_by = library_group_by
    settings.nav_order = nav_order
    settings.theme = theme
    settings.grid_density = grid_density
    settings.disabled_jobs = disabled_jobs
    settings.check_library_interval_amount = check_library_interval_amount
    settings.check_library_interval_unit = check_library_interval_unit
    settings.backup_interval_amount = backup_interval_amount
    settings.backup_interval_unit = backup_interval_unit
    session.add(settings)
    session.commit()
    session.refresh(settings)

    set_log_level(log_level)
    scheduler.reschedule_heartbeat(scheduler_interval_minutes)
    scheduler.reschedule_library_check(interval_to_minutes(check_library_interval_amount, check_library_interval_unit))
    scheduler.reschedule_backup(interval_to_minutes(backup_interval_amount, backup_interval_unit))
    # Last: reschedule_* above recomputes next_run_time unconditionally,
    # which would silently resume a paused job - set_disabled_jobs must run
    # after them to be the final word on each toggleable job's pause state.
    scheduler.set_disabled_jobs(disabled_jobs)
    return settings
