"""
Request/response schemas that are distinct from the DB table models.
"""
from sqlmodel import SQLModel


class MovieCreate(SQLModel):
    title: str
    year: int | None = None
