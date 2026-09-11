"""
Database models.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.config import DEFAULT_ASSET_DIR, DEFAULT_LOG_LEVEL, DEFAULT_SCHEDULER_INTERVAL_MINUTES


class MediaItem(SQLModel, table=True):
    """A wishlisted title - a movie today, optionally a TV series once TODO
    50/51/52 wire up TV search/add and Plex/Jellyfin TV matching. All fields
    below are shared between both; media_type is the only thing that tells
    them apart, since nothing here is movie- or TV-specific yet."""

    id: int | None = Field(default=None, primary_key=True)
    title: str
    year: int | None = None
    # "movie" or "tv" - always "movie" for now. Nothing can create a "tv"
    # entry until TODO 50 (app/tmdb.py) adds a TMDB TV client.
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
