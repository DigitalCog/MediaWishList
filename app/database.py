"""
Database engine and session handling.

Uses SQLite via SQLModel. The database file lives under /config so it can be
mounted as a persistent volume in Docker (e.g. -v /mnt/user/appdata/wishlist:/config).

Schema changes are managed by Alembic rather than SQLModel.metadata.create_all
- see migrations/ (env.py + versions/) at the repo root, run_migrations
below, and docs/Database-Migrations.md. init_db calls alembic upgrade head
on every startup, which both creates a fresh DB's tables and brings an
existing one's schema up to date.
"""
import os
from pathlib import Path

from alembic.config import Config
from alembic import command
from sqlmodel import Session, create_engine

# Directory the DB file lives in. Defaults to a local ./data folder for
# running outside Docker; inside the container this is overridden to /config.
DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Name of the SQLite file within DATA_DIR. Rarely needs changing - like
# DATA_DIR, this is Docker/infra plumbing rather than a typical .env setting.
DB_FILENAME = os.getenv("DB_FILENAME", "movies.db")
DATABASE_URL = f"sqlite:///{DATA_DIR / DB_FILENAME}"

# Scheduled backups (app.scheduler._backup_database) land here, under the
# same persistent volume as the DB itself rather than ASSET_DIR - unlike
# posters, a backup is exactly the data worth protecting. See
# docs/Backups.md for the manual restore procedure.
#
# TODO 46: no restore *command* exists - restoring means manually stopping
# the container, copying a .bak file from here over DB_FILENAME, and
# restarting (documented in docs/Backups.md). A small restore script/CLI
# command would remove the manual steps.
BACKUP_DIR = DATA_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

# check_same_thread=False is required for SQLite when used with FastAPI's
# threaded request handling.
engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False})

# Repo root's alembic.ini, resolved from this file's location rather than
# the process's cwd so this works the same whether run from Docker's
# /app WORKDIR or a contributor's own shell.
ALEMBIC_INI_PATH = Path(__file__).resolve().parent.parent / "alembic.ini"


def run_migrations(db_engine=None) -> None:
    """Runs Alembic's migrations/ against db_engine (the module's real
    engine by default; overridable for tests against a temp DB file).
    Brings both a fresh DB and an existing one up to today's schema -
    see migrations/versions/0001_baseline_schema.py."""
    cfg = Config(str(ALEMBIC_INI_PATH))
    cfg.attributes["connectable"] = db_engine or engine
    command.upgrade(cfg, "head")


def init_db() -> None:
    """Runs on every startup: creates a fresh DB's tables, or migrates an
    existing one to the current schema. Import models here so SQLModel's
    metadata (used by migrations/env.py) is aware of them first."""
    from app import models  # noqa: F401

    run_migrations()


def get_session():
    """FastAPI dependency that yields a DB session per-request."""
    with Session(engine) as session:
        yield session