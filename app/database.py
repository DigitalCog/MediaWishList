"""
Database engine and session handling.

Uses SQLite via SQLModel. The database file lives under /config so it can be
mounted as a persistent volume in Docker (e.g. -v /mnt/user/appdata/wishlist:/config).

TODO 43: real schema migrations (e.g. Alembic). init_db only calls
SQLModel.metadata.create_all, which creates missing tables but never alters
an existing one - adding a column to Movie/Settings (e.g. TODO 23's
vote_average, or asset_dir) leaves an existing deployment's DB stale and
startup fails with "no such column" until the file is deleted/recreated.
Fine for local dev (delete the DB file) but a real problem for anyone with
actual wishlist data once this ships past just this repo's own contributors.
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

# TODO 24: scheduled backups (app.scheduler._backup_database) land here,
# under the same persistent volume as the DB itself rather than ASSET_DIR -
# unlike posters, a backup is exactly the data worth protecting.
BACKUP_DIR = DATA_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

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