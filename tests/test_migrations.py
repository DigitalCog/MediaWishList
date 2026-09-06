"""
Tests for the Alembic-based migration runner (app.database.run_migrations,
TODO 43). Uses a real file-backed SQLite engine, not the in-memory
StaticPool engine tests/conftest.py uses elsewhere - this specifically
exercises on-disk CREATE TABLE / ALTER TABLE behavior.
"""
from sqlalchemy import create_engine, inspect, text
from sqlmodel import Session

from app import database
from app.models import Movie


def test_migrate_fresh_database_creates_current_schema(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")

    database.run_migrations(db_engine=engine)

    inspector = inspect(engine)
    assert "movie" in inspector.get_table_names()
    assert "settings" in inspector.get_table_names()

    movie_columns = {c["name"] for c in inspector.get_columns("movie")}
    assert {"id", "title", "vote_average", "owned", "in_library"} <= movie_columns

    settings_columns = {c["name"] for c in inspector.get_columns("settings")}
    assert {"log_level", "scheduler_interval_minutes", "asset_dir"} <= settings_columns


def test_migrate_fresh_database_allows_orm_round_trip(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}", connect_args={"check_same_thread": False})
    database.run_migrations(db_engine=engine)

    with Session(engine) as session:
        session.add(Movie(title="Dune", tmdb_id=1))
        session.commit()

    with Session(engine) as session:
        movie = session.get(Movie, 1)
        assert movie.title == "Dune"


def test_migrate_legacy_database_missing_columns_gets_upgraded(tmp_path):
    """Reproduces the incidents that motivated TODO 43: a DB created before
    vote_average/asset_dir existed - and, discovered while building this
    fix, one predating owned/in_library too (this repo's own local dev DB
    was still on that older schema)."""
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
    movie_columns = {c["name"] for c in inspector.get_columns("movie")}
    assert {"vote_average", "owned", "in_library"} <= movie_columns
    assert "asset_dir" in {c["name"] for c in inspector.get_columns("settings")}

    with engine.connect() as conn:
        movie_row = conn.execute(text("SELECT title, year, owned, in_library FROM movie WHERE id = 1")).one()
        assert movie_row.title == "Dune: Part Two"
        assert movie_row.year == 2024
        assert movie_row.owned == 0
        assert movie_row.in_library == 0

        settings_row = conn.execute(
            text("SELECT log_level, scheduler_interval_minutes, asset_dir FROM settings WHERE id = 1")
        ).one()
        assert settings_row.log_level == "DEBUG"
        assert settings_row.scheduler_interval_minutes == 45
        assert settings_row.asset_dir == "./assets"


def test_migrate_is_idempotent_when_run_twice(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'twice.db'}")

    database.run_migrations(db_engine=engine)
    first_columns = {c["name"] for c in inspect(engine).get_columns("movie")}

    database.run_migrations(db_engine=engine)
    second_columns = {c["name"] for c in inspect(engine).get_columns("movie")}

    assert first_columns == second_columns
