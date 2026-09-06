"""
Database engine and session handling.

Uses SQLite via SQLModel. The database file lives under /config so it can be
mounted as a persistent volume in Docker (e.g. -v /mnt/user/appdata/wishlist:/config).

TODO 24: add a scheduled backup (e.g. a timestamped copy of the SQLite
file) — cheap insurance for a self-hosted single-file database.
"""
import os
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

# Directory the DB file lives in. Defaults to a local ./data folder for
# running outside Docker; inside the container this is overridden to /config.
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Name of the SQLite file within DATA_DIR. Rarely needs changing - like
# DATA_DIR, this is Docker/infra plumbing rather than a typical .env setting.
DB_FILENAME = os.getenv("DB_FILENAME", "movies.db")
DATABASE_URL = f"sqlite:///{DATA_DIR / DB_FILENAME}"

# Cached assets (e.g. app.posters' poster cache) live under this same
# persistent volume, not the application's own code/build tree, so repeated
# Docker builds don't bloat the image with accumulated data.
POSTER_DIR = DATA_DIR / "posters"
POSTER_DIR.mkdir(parents=True, exist_ok=True)

# check_same_thread=False is required for SQLite when used with FastAPI's
# threaded request handling.
engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False})


def init_db() -> None:
    """Create all tables that don't already exist. Import models here so
    SQLModel's metadata is aware of them before create_all runs."""
    from app import models  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session():
    """FastAPI dependency that yields a DB session per-request."""
    with Session(engine) as session:
        yield session