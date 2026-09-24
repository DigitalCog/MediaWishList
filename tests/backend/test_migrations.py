"""
Tests for the Alembic-based migration runner (app.database.run_migrations -
see docs/Database-Migrations.md). Uses a real file-backed SQLite engine,
not the in-memory StaticPool engine tests/conftest.py uses elsewhere - this
specifically exercises on-disk CREATE TABLE / ALTER TABLE behavior.
"""
from sqlalchemy import create_engine, inspect, text
from sqlmodel import Session

from app import database
from app.models import MediaItem


def test_migrate_fresh_database_creates_current_schema(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")

    database.run_migrations(db_engine=engine)

    inspector = inspect(engine)
    assert "mediaitem" in inspector.get_table_names()
    assert "settings" in inspector.get_table_names()

    item_columns = {c["name"] for c in inspector.get_columns("mediaitem")}
    assert {"id", "title", "vote_average", "owned", "in_library", "media_type", "media_formats"} <= item_columns

    settings_columns = {c["name"] for c in inspector.get_columns("settings")}
    assert {
        "log_level",
        "scheduler_interval_minutes",
        "asset_dir",
        "library_group_by",
        "nav_order",
        "theme",
        "grid_density",
        "disabled_jobs",
        "check_plex_cron",
        "backup_cron",
        "maintain_database_cron",
        "poster_cleanup_cron",
        "api_key",
        "plex_host",
        "plex_port",
        "plex_token",
    } <= settings_columns
    assert "check_library_cron" not in settings_columns


def test_migrate_fresh_database_creates_user_table(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")

    database.run_migrations(db_engine=engine)

    inspector = inspect(engine)
    assert "user" in inspector.get_table_names()
    assert {"id", "username", "password_hash", "is_admin", "created_at", "session_version"} <= {
        c["name"] for c in inspector.get_columns("user")
    }
    username_indexes = [i for i in inspector.get_indexes("user") if i["column_names"] == ["username"]]
    assert username_indexes and username_indexes[0]["unique"]


def test_migrate_fresh_database_allows_orm_round_trip(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}", connect_args={"check_same_thread": False})
    database.run_migrations(db_engine=engine)

    with Session(engine) as session:
        session.add(MediaItem(title="Dune", tmdb_id=1))
        session.commit()

    with Session(engine) as session:
        item = session.get(MediaItem, 1)
        assert item.title == "Dune"
        assert item.media_type == "movie"
        assert item.media_formats == []


def test_migrate_legacy_database_missing_columns_gets_upgraded(tmp_path):
    """Reproduces the incidents that motivated moving to Alembic: a DB
    created before vote_average/asset_dir existed - and, discovered while
    building this fix, one predating owned/in_library too (this repo's own
    local dev DB was still on that older schema)."""
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE movie ("
                "id INTEGER NOT NULL PRIMARY KEY, title VARCHAR NOT NULL, year INTEGER, "
                "tmdb_id INTEGER, poster_path VARCHAR, overview VARCHAR, added_at DATETIME NOT NULL)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO movie (id, title, year, added_at) "
                "VALUES (1, 'Dune: Part Two', 2024, '2024-01-01T00:00:00')"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE settings ("
                "id INTEGER NOT NULL PRIMARY KEY, log_level VARCHAR NOT NULL, "
                "scheduler_interval_minutes INTEGER NOT NULL)"
            )
        )
        conn.execute(text("INSERT INTO settings (id, log_level, scheduler_interval_minutes) VALUES (1, 'DEBUG', 45)"))

    database.run_migrations(db_engine=engine)

    inspector = inspect(engine)
    item_columns = {c["name"] for c in inspector.get_columns("mediaitem")}
    assert {"vote_average", "owned", "in_library", "media_type", "media_formats"} <= item_columns
    settings_columns = {c["name"] for c in inspector.get_columns("settings")}
    assert {
        "asset_dir",
        "library_group_by",
        "nav_order",
        "theme",
        "grid_density",
        "disabled_jobs",
        "check_plex_cron",
        "backup_cron",
        "maintain_database_cron",
        "poster_cleanup_cron",
        "api_key",
        "plex_host",
        "plex_port",
        "plex_token",
    } <= settings_columns
    assert "check_library_cron" not in settings_columns

    with engine.connect() as conn:
        item_row = conn.execute(
            text("SELECT title, year, owned, in_library, media_type, media_formats FROM mediaitem WHERE id = 1")
        ).one()
        assert item_row.title == "Dune: Part Two"
        assert item_row.year == 2024
        assert item_row.owned == 0
        assert item_row.in_library == 0
        assert item_row.media_type == "movie"
        # Raw connection, not the ORM - server_default is the literal JSON
        # text SQLite stored, not a Python list (that decoding only
        # happens when SQLAlchemy's JSON type is involved, e.g. via Session).
        assert item_row.media_formats == "[]"

        settings_row = conn.execute(
            text(
                "SELECT log_level, scheduler_interval_minutes, asset_dir, library_group_by, nav_order, "
                "theme, grid_density, disabled_jobs, check_plex_cron, backup_cron, maintain_database_cron, "
                "poster_cleanup_cron "
                "FROM settings WHERE id = 1"
            )
        ).one()
        assert settings_row.log_level == "DEBUG"
        assert settings_row.scheduler_interval_minutes == 45
        assert settings_row.asset_dir == "./assets"
        assert settings_row.library_group_by == "media_type"
        # Raw connection, not the ORM - server_default is the literal JSON
        # text SQLite stored, not a Python list.
        assert settings_row.nav_order == '["wishlist", "library", "search", "settings"]'
        assert settings_row.theme == "system"
        assert settings_row.grid_density == "comfy"
        assert settings_row.disabled_jobs == "[]"
        assert settings_row.check_plex_cron == "0 3 * * *"
        assert settings_row.backup_cron == "0 3 * * *"
        assert settings_row.maintain_database_cron == "0 3 * * *"
        assert settings_row.poster_cleanup_cron == "0 3 * * *"


def test_migrate_is_idempotent_when_run_twice(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'twice.db'}")

    database.run_migrations(db_engine=engine)
    first_columns = {c["name"] for c in inspect(engine).get_columns("mediaitem")}

    database.run_migrations(db_engine=engine)
    second_columns = {c["name"] for c in inspect(engine).get_columns("mediaitem")}

    assert first_columns == second_columns
