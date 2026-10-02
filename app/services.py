"""
Wishlist business logic shared by the JSON API (app/main.py) and the HTML
UI (app/web.py), so both talk to the database the same way.
"""
from dataclasses import dataclass

from fastapi import HTTPException
from sqlmodel import Session, select

from app import library, posters, scheduler, tmdb
from app.config import (
    ASSET_DIR,
    DEFAULT_NAV_ORDER,
    DEFAULT_PLEX_PORT,
    LOG_LEVEL,
    PLEX_HOST,
    PLEX_PORT,
    PLEX_TOKEN,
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


def _validate_cron(field_name: str, cron_expr: str) -> None:
    try:
        scheduler.parse_cron(cron_expr)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} is not a valid cron expression: {exc}") from exc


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


# Secondary sort for ties in any SORT_OPTIONS key - most importantly two
# quick adds sharing an added_at timestamp - so order is deterministic;
# the later insert (higher id) counts as newer.
TIEBREAK_ORDER = MediaItem.id.desc()


def _resolve_sort(sort: str):
    return SORT_OPTIONS.get(sort, SORT_OPTIONS["added_at"])


def list_media_items(session: Session, sort: str = "added_at", hide_owned: bool = False) -> list[MediaItem]:
    """hide_owned filters on owned only, never in_library - the two are
    independent, so an item that's in Plex/Jellyfin but not physically
    owned stays on the list."""
    query = select(MediaItem)
    if hide_owned:
        query = query.where(~MediaItem.owned)
    return session.exec(query.order_by(_resolve_sort(sort), TIEBREAK_ORDER)).all()


def list_owned_media_items(session: Session, sort: str = "added_at") -> list[MediaItem]:
    """The Library page's counterpart to list_media_items - every MediaItem
    the user has actually bought (owned=True), not just wishlisted."""
    return session.exec(select(MediaItem).where(MediaItem.owned).order_by(_resolve_sort(sort), TIEBREAK_ORDER)).all()


def get_media_item(item_id: int, session: Session) -> MediaItem:
    item = session.get(MediaItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return item


def year_from_date(date: str | None) -> int | None:
    """The 4-digit year out of a TMDB date string ("YYYY-MM-DD"), or None
    for a missing/empty one - shared by movie/TV field mapping below and
    app.web's search-result normalization."""
    return int(date[:4]) if date else None


def _movie_fields_from_tmdb(details: dict) -> dict:
    """Maps a raw TMDB movie details response onto MediaItem's fields."""
    return {
        "title": details["title"],
        "year": year_from_date(details.get("release_date")),
        "poster_path": details.get("poster_path"),
        "overview": details.get("overview"),
        "vote_average": details.get("vote_average"),
    }


def _tv_fields_from_tmdb(details: dict) -> dict:
    """Maps a raw TMDB TV details response onto MediaItem's fields. TMDB TV
    objects use "name"/"first_air_date" instead of a movie's
    "title"/"release_date" - everything else lines up with
    _movie_fields_from_tmdb."""
    return {
        "title": details["name"],
        "year": year_from_date(details.get("first_air_date")),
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
    # check_plex run (app/scheduler.py) - otherwise a freshly-added item
    # sits at in_library=False until that job's own cron fires even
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
    check_plex_cron: str = "0 3 * * *",
    backup_cron: str = "0 3 * * *",
    maintain_database_cron: str = "0 3 * * *",
    poster_cleanup_cron: str = "0 3 * * *",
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
    if not set(disabled_jobs) <= set(scheduler.configured_toggleable_jobs()):
        raise HTTPException(
            status_code=422,
            detail=f"disabled_jobs may only contain {sorted(scheduler.configured_toggleable_jobs())}",
        )
    _validate_cron("check_plex_cron", check_plex_cron)
    _validate_cron("backup_cron", backup_cron)
    _validate_cron("maintain_database_cron", maintain_database_cron)
    _validate_cron("poster_cleanup_cron", poster_cleanup_cron)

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
    settings.check_plex_cron = check_plex_cron
    settings.backup_cron = backup_cron
    settings.maintain_database_cron = maintain_database_cron
    settings.poster_cleanup_cron = poster_cleanup_cron
    session.add(settings)
    session.commit()
    session.refresh(settings)

    set_log_level(log_level)
    scheduler.reschedule_heartbeat(scheduler_interval_minutes)
    scheduler.reschedule_check_plex(check_plex_cron)
    scheduler.reschedule_backup(backup_cron)
    scheduler.reschedule_maintain_database(maintain_database_cron)
    scheduler.reschedule_cleanup_posters(poster_cleanup_cron)
    # Last: reschedule_* above recomputes next_run_time unconditionally,
    # which would silently resume a paused job - set_disabled_jobs must run
    # after them to be the final word on each toggleable job's pause state.
    scheduler.set_disabled_jobs(disabled_jobs)
    return settings


@dataclass(frozen=True)
class PlexConfig:
    """The effective Plex connection: each field comes from its env var if
    that's set (and is then locked on the Settings page), else from the
    Settings row."""

    host: str | None
    port: int
    token: str | None
    host_locked: bool
    port_locked: bool
    token_locked: bool

    @property
    def url(self) -> str | None:
        return f"http://{self.host}:{self.port}" if self.host else None

    @property
    def is_configured(self) -> bool:
        return bool(self.url and self.token)


def get_plex_config(session: Session) -> PlexConfig:
    """Unlike get_settings' env-backed fields, env values are never copied
    into the Settings row here - a token set by env var would otherwise end
    up in every database backup."""
    settings = get_settings(session)
    return PlexConfig(
        host=PLEX_HOST if PLEX_HOST is not None else settings.plex_host,
        port=int(PLEX_PORT) if PLEX_PORT is not None else settings.plex_port,
        token=PLEX_TOKEN if PLEX_TOKEN is not None else settings.plex_token,
        host_locked=PLEX_HOST is not None,
        port_locked=PLEX_PORT is not None,
        token_locked=PLEX_TOKEN is not None,
    )


def apply_plex_config(session: Session) -> None:
    """Points app.library at the effective Plex connection - on startup and
    after every save, so a change takes effect without a restart."""
    config = get_plex_config(session)
    library.configure_plex(config.url, config.token)


def _parse_plex_host(host: str) -> str | None:
    host = host.strip()
    if not host:
        return None
    if "://" in host or "/" in host:
        raise ValueError("Enter just the Plex server's host name or IP address, without http:// or a path.")
    if host.count(":") == 1:
        raise ValueError("Enter the port in the Port field, not in the host.")
    return host


def _parse_plex_port(port: str | int | None) -> int:
    if port is None or str(port).strip() == "":
        return DEFAULT_PLEX_PORT
    try:
        value = int(str(port).strip())
    except ValueError:
        value = 0
    if not 1 <= value <= 65535:
        raise ValueError("Port must be a number between 1 and 65535.")
    return value


def update_plex_settings(
    session: Session, *, host: str | None, port: str | int | None, token: str | None, clear_token: bool = False
) -> PlexConfig:
    """Saves the Plex fields that aren't env-locked (locked ones are left
    alone), then applies the result immediately - including adding or
    removing the check_plex scheduled job. A blank token keeps the saved
    one; clear_token removes it. Raises ValueError, with a message fit to
    show the user, for an invalid host or port."""
    config = get_plex_config(session)
    settings = get_settings(session)
    if not config.host_locked:
        settings.plex_host = _parse_plex_host(host or "")
    if not config.port_locked:
        settings.plex_port = _parse_plex_port(port)
    if not config.token_locked:
        if clear_token:
            settings.plex_token = None
        elif token and token.strip():
            settings.plex_token = token.strip()
    session.add(settings)
    session.commit()
    session.refresh(settings)

    apply_plex_config(session)
    scheduler.sync_check_plex_job(settings.check_plex_cron, settings.disabled_jobs)
    return get_plex_config(session)
