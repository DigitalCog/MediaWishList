"""
Request/response schemas that are distinct from the DB table models.
"""
from sqlmodel import SQLModel


class MovieCreate(SQLModel):
    """Either `title` or `tmdb_id` must be supplied. When `tmdb_id` is given,
    the title/year/poster/overview are pulled from TMDB and any manually
    supplied title/year are ignored."""

    title: str | None = None
    year: int | None = None
    tmdb_id: int | None = None
