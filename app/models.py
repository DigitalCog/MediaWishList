"""
Database models.
"""
from datetime import datetime

from sqlmodel import Field, SQLModel


class Movie(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    year: int | None = None
    # TODO: datetime.utcnow() is deprecated; switch to datetime.now(timezone.utc).
    added_at: datetime = Field(default_factory=datetime.utcnow)
