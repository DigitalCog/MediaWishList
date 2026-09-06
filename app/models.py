"""
Database models.
"""
from datetime import datetime, timezone

from sqlmodel import Field, SQLModel

from app.config import DEFAULT_ASSET_DIR, DEFAULT_LOG_LEVEL, DEFAULT_SCHEDULER_INTERVAL_MINUTES


class Movie(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    year: int | None = None
    tmdb_id: int | None = None
    poster_path: str | None = None
    overview: str | None = None
    vote_average: float | None = None
    owned: bool = False
    # Automatic - set by a future Plex/Jellyfin library check (TODO 38/41),
    # never toggled directly. Always False until those checks exist.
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
