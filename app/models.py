"""
Database models.

TODO 4: datetime.utcnow() is deprecated; switch to datetime.now(timezone.utc).
"""
from datetime import datetime

from sqlmodel import Field, SQLModel


class Movie(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    year: int | None = None
    tmdb_id: int | None = None
    poster_path: str | None = None
    overview: str | None = None
    added_at: datetime = Field(default_factory=datetime.utcnow)
