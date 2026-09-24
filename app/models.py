"""
Database models.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.config import (
    DEFAULT_ASSET_DIR,
    DEFAULT_LOG_LEVEL,
    DEFAULT_NAV_ORDER,
    DEFAULT_PLEX_PORT,
    DEFAULT_SCHEDULER_INTERVAL_MINUTES,
)


class MediaItem(SQLModel, table=True):
    """A wishlisted title - a movie or a TV series (TODO 50/51 wired up TV
    search/add). All fields below are shared between both; media_type is
    the only thing that tells them apart, since nothing here is movie- or
    TV-specific yet. Plex/Jellyfin TV matching (TODO 52) hasn't landed, so
    a TV item's in_library never becomes True on its own yet."""

    id: int | None = Field(default=None, primary_key=True)
    title: str
    year: int | None = None
    # "movie" or "tv" - set via the Search page's media-type filter or
    # POST .../media-items's media_type field (TODO 50/51).
    media_type: str = "movie"
    tmdb_id: int | None = None
    poster_path: str | None = None
    overview: str | None = None
    vote_average: float | None = None
    owned: bool = False
    # Free-text formats (e.g. ["Blu-ray", "DVD"]) - an item can be owned in
    # more than one format at once. Only meaningful while owned is True:
    # app.services.set_media_formats rejects a non-empty list on an unowned
    # item, and set_owned(owned=False) clears this back to [].
    media_formats: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False, server_default="[]"))
    # Automatic - set by the Plex/Jellyfin library check (TODO 38, done for
    # Plex/movies; TODO 41/52 for Jellyfin/TV), never toggled directly.
    # Stays False until a configured server actually reports the item present.
    in_library: bool = False
    added_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Settings(SQLModel, table=True):
    """Single-row settings table (id is always 1) - this app has one shared
    instance-wide config, not per-user settings. Values here are only
    meaningful for fields whose env var isn't set; see app.services.get_settings."""

    id: int = Field(default=1, primary_key=True)
    log_level: str = DEFAULT_LOG_LEVEL
    scheduler_interval_minutes: int = DEFAULT_SCHEDULER_INTERVAL_MINUTES
    asset_dir: str = DEFAULT_ASSET_DIR
    # Which category the Library page groups owned items into -
    # "media_type" (Movies/TV) or "format" (Blu-ray/DVD/Digital/Unspecified).
    # No env var for this one - always editable here.
    library_group_by: str = "media_type"
    # Sidebar link order, editable only via the Settings page's drag widget
    # (base.html's own sidebar is intentionally not draggable - an
    # accidental long/dragged click on it must never reorder it). See
    # app.services.resolve_nav_order for how a stored order missing a nav id
    # (e.g. one added after this row was last saved) gets handled.
    nav_order: list[str] = Field(
        default_factory=lambda: list(DEFAULT_NAV_ORDER),
        sa_column=Column(JSON, nullable=False, server_default='["wishlist", "library", "search", "settings"]'),
    )
    # "system" (follow the OS/browser's prefers-color-scheme, today's only
    # behavior), "light", or "dark" - applied via a data-theme attribute on
    # <html> that overrides the prefers-color-scheme media query.
    theme: str = "system"
    # "comfy" (today's spacing) or "compact" - applied via a body class
    # shared by the Wishlist/Search/Library poster grids.
    grid_density: str = "comfy"
    # Scheduler job ids the user has paused (app.scheduler.TOGGLEABLE_JOBS)
    # - heartbeat is never in this list, it isn't user-toggleable.
    disabled_jobs: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False, server_default="[]"))
    # check_plex/backup_database's own cadence - independent of
    # scheduler_interval_minutes, which now only drives heartbeat. Full
    # crontab syntax (5 fields: minute hour day month weekday), parsed via
    # apscheduler.triggers.cron.CronTrigger.from_crontab - see
    # app.scheduler.parse_cron. Default "0 3 * * *" = daily at 3am.
    check_plex_cron: str = "0 3 * * *"
    backup_cron: str = "0 3 * * *"
    maintain_database_cron: str = "0 3 * * *"
    poster_cleanup_cron: str = "0 3 * * *"
    # Sent as X-Api-Key to use the JSON API and API docs without a login
    # session. Generated on first use (app.auth.get_api_key), shown and
    # regenerated on the Settings page.
    api_key: str | None = None
    # Plex connection, editable on Settings - each only used while its
    # PLEX_HOST/PLEX_PORT/PLEX_TOKEN env var is unset (app.services.
    # get_plex_config), and an env value is never copied in here. No host
    # means the Plex library check is off.
    plex_host: str | None = None
    plex_port: int = DEFAULT_PLEX_PORT
    plex_token: str | None = None


class User(SQLModel, table=True):
    """An account that can log in to this instance's one shared list -
    users don't own separate data. Usernames are unique
    case-insensitively; app.auth.create_user enforces that, since the
    unique index itself is case-sensitive in SQLite."""

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)
    # argon2 hash (app.auth.hash_password). None for an account that can't
    # use the password form - e.g. one created by SSO sign-in (TODO 76/77).
    password_hash: str | None = None
    is_admin: bool = False
    # Stored in the session cookie at login and checked on every request
    # (app.auth.current_user) - bumping it on a password change ends every
    # other session for this account.
    session_version: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
