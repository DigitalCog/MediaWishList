"""
Request/response schemas that are distinct from the DB table models.
"""
from sqlmodel import SQLModel


class MovieCreate(SQLModel):
    """title/year/poster/overview are always pulled from TMDB by tmdb_id."""

    tmdb_id: int


class MovieOwnedUpdate(SQLModel):
    owned: bool
