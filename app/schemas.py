"""
Request/response schemas that are distinct from the DB table models.
"""
from sqlmodel import SQLModel


class MediaItemCreate(SQLModel):
    """title/year/poster/overview are always pulled from TMDB by tmdb_id."""

    tmdb_id: int


class MediaItemOwnedUpdate(SQLModel):
    owned: bool


class MediaItemFormatsUpdate(SQLModel):
    media_formats: list[str]
