"""
Tests for app/scheduler.py. Verifies our wiring (job registration, cron
schedule, start/shutdown) rather than APScheduler's own timing/clock behavior.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app import database, library, scheduler
from app.models import MediaItem


def _cron_field(trigger, name: str) -> str:
    return str(next(f for f in trigger.fields if f.name == name))


def test_start_scheduler_registers_heartbeat_job():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("heartbeat")
        assert job is not None
        assert job.trigger.interval.total_seconds() == 30 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_registers_check_library_job_on_default_cron():
    """check_library isn't tied to interval_minutes (heartbeat's own field)
    at all - it defaults to DEFAULT_CRON (daily at 3am) when no cron is given."""
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("check_library")
        assert job is not None
        assert _cron_field(job.trigger, "hour") == "3"
        assert _cron_field(job.trigger, "minute") == "0"
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_registers_backup_database_job_on_default_cron():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("backup_database")
        assert job is not None
        assert _cron_field(job.trigger, "hour") == "3"
        assert _cron_field(job.trigger, "minute") == "0"
    finally:
        scheduler.shutdown_scheduler()


def test_shutdown_scheduler_stops_running_scheduler():
    scheduler.start_scheduler(30)
    assert scheduler.scheduler.running

    scheduler.shutdown_scheduler()
    assert not scheduler.scheduler.running


def test_reschedule_heartbeat_changes_interval():
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_heartbeat(45)
        job = scheduler.scheduler.get_job("heartbeat")
        assert job.trigger.interval.total_seconds() == 45 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_reschedule_library_check_changes_cron():
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_library_check("30 4 * * *")
        job = scheduler.scheduler.get_job("check_library")
        assert _cron_field(job.trigger, "hour") == "4"
        assert _cron_field(job.trigger, "minute") == "30"
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_check_library_uses_its_own_cron_when_given():
    """check_library doesn't share heartbeat's interval at all - passing
    check_library_cron gives it an independent schedule."""
    scheduler.start_scheduler(30, check_library_cron="15 2 * * *")
    try:
        heartbeat = scheduler.scheduler.get_job("heartbeat")
        check_library = scheduler.scheduler.get_job("check_library")
        assert heartbeat.trigger.interval.total_seconds() == 30 * 60
        assert _cron_field(check_library.trigger, "hour") == "2"
        assert _cron_field(check_library.trigger, "minute") == "15"
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_backup_uses_custom_cron_when_given():
    scheduler.start_scheduler(30, backup_cron="0 1 * * *")
    try:
        job = scheduler.scheduler.get_job("backup_database")
        assert _cron_field(job.trigger, "hour") == "1"
        assert _cron_field(job.trigger, "minute") == "0"
    finally:
        scheduler.shutdown_scheduler()


def test_reschedule_backup_changes_cron():
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_backup("0 5 * * *")
        job = scheduler.scheduler.get_job("backup_database")
        assert _cron_field(job.trigger, "hour") == "5"
    finally:
        scheduler.shutdown_scheduler()


def test_parse_cron_accepts_a_valid_crontab_expression():
    trigger = scheduler.parse_cron("0 3 * * *")
    assert _cron_field(trigger, "hour") == "3"
    assert _cron_field(trigger, "minute") == "0"


def test_parse_cron_rejects_an_invalid_expression():
    with pytest.raises(ValueError):
        scheduler.parse_cron("not a cron expression")


def test_parse_cron_rejects_an_out_of_range_field():
    with pytest.raises(ValueError):
        scheduler.parse_cron("99 3 * * *")


def test_get_next_run_time_returns_a_datetime_for_a_running_job():
    scheduler.start_scheduler(30)
    try:
        next_run = scheduler.get_next_run_time("check_library")
        assert next_run is not None
    finally:
        scheduler.shutdown_scheduler()


def test_get_next_run_time_returns_none_for_a_paused_job():
    scheduler.start_scheduler(30, disabled_jobs=["check_library"])
    try:
        assert scheduler.get_next_run_time("check_library") is None
    finally:
        scheduler.shutdown_scheduler()


def test_heartbeat_is_not_toggleable():
    """Diagnostic-only - proving the scheduler itself is alive isn't
    something a user needs to pause, unlike the two jobs with real
    side effects (Plex checks, backups)."""
    assert "heartbeat" not in scheduler.TOGGLEABLE_JOBS


def test_start_scheduler_defaults_to_no_disabled_jobs():
    scheduler.start_scheduler(30)
    try:
        assert scheduler.scheduler.get_job("check_library").next_run_time is not None
        assert scheduler.scheduler.get_job("backup_database").next_run_time is not None
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_applies_initial_disabled_jobs():
    scheduler.start_scheduler(30, disabled_jobs=["check_library"])
    try:
        assert scheduler.scheduler.get_job("check_library").next_run_time is None
        assert scheduler.scheduler.get_job("backup_database").next_run_time is not None
    finally:
        scheduler.shutdown_scheduler()


def test_set_disabled_jobs_pauses_specified_job():
    scheduler.start_scheduler(30)
    try:
        scheduler.set_disabled_jobs(["backup_database"])
        assert scheduler.scheduler.get_job("backup_database").next_run_time is None
        assert scheduler.scheduler.get_job("check_library").next_run_time is not None
    finally:
        scheduler.shutdown_scheduler()


def test_set_disabled_jobs_resumes_a_previously_paused_job():
    scheduler.start_scheduler(30)
    try:
        scheduler.set_disabled_jobs(["backup_database"])
        scheduler.set_disabled_jobs([])
        assert scheduler.scheduler.get_job("backup_database").next_run_time is not None
    finally:
        scheduler.shutdown_scheduler()


class FakeLibraryClient:
    def __init__(self, has_it: bool):
        self.has_it = has_it
        self.calls = []

    def has_item(self, *, tmdb_id, title, year, media_type) -> bool:
        self.calls.append({"tmdb_id": tmdb_id, "title": title, "year": year, "media_type": media_type})
        return self.has_it


def test_check_library_is_noop_with_no_configured_clients(session, monkeypatch):
    monkeypatch.setattr(library, "get_configured_clients", lambda: [])
    movie = MediaItem(title="Dune", tmdb_id=1)
    session.add(movie)
    session.commit()

    scheduler._check_library(session=session)

    session.refresh(movie)
    assert movie.in_library is False


def test_check_library_updates_movies_found_in_a_configured_client(session, monkeypatch):
    monkeypatch.setattr(library, "get_configured_clients", lambda: [FakeLibraryClient(has_it=True)])
    movie = MediaItem(title="Dune", tmdb_id=1)
    session.add(movie)
    session.commit()

    scheduler._check_library(session=session)

    session.refresh(movie)
    assert movie.in_library is True


def test_check_library_clears_in_library_when_no_longer_found(session, monkeypatch):
    monkeypatch.setattr(library, "get_configured_clients", lambda: [FakeLibraryClient(has_it=False)])
    movie = MediaItem(title="Dune", tmdb_id=1, in_library=True)
    session.add(movie)
    session.commit()

    scheduler._check_library(session=session)

    session.refresh(movie)
    assert movie.in_library is False


def test_check_library_passes_each_items_media_type_through(session, monkeypatch):
    client = FakeLibraryClient(has_it=True)
    monkeypatch.setattr(library, "get_configured_clients", lambda: [client])
    show = MediaItem(title="Breaking Bad", tmdb_id=1396, media_type="tv")
    session.add(show)
    session.commit()

    scheduler._check_library(session=session)

    assert client.calls == [{"tmdb_id": 1396, "title": "Breaking Bad", "year": None, "media_type": "tv"}]


def _setup_fake_db(tmp_path, monkeypatch, content: bytes = b"fake-sqlite-bytes"):
    monkeypatch.setattr(database, "DATA_DIR", tmp_path)
    monkeypatch.setattr(database, "DB_FILENAME", "movies.db")
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    monkeypatch.setattr(database, "BACKUP_DIR", backup_dir)
    (tmp_path / "movies.db").write_bytes(content)
    return backup_dir


def test_backup_database_creates_timestamped_copy_of_db_file(tmp_path, monkeypatch):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch, content=b"fake-sqlite-bytes")

    backup_path = scheduler._backup_database()

    assert backup_path.parent == backup_dir
    assert backup_path.exists()
    assert backup_path.read_bytes() == b"fake-sqlite-bytes"
    assert backup_path.name.startswith("movies.db.")


def test_backup_database_prunes_to_retention_limit_keeping_newest(tmp_path, monkeypatch):
    backup_dir = _setup_fake_db(tmp_path, monkeypatch)
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)

    paths = [
        scheduler._backup_database(retention=7, now=base + timedelta(seconds=i)) for i in range(10)
    ]

    remaining = sorted(backup_dir.glob("movies.db.*.bak"))
    assert len(remaining) == 7
    assert {p.name for p in remaining} == {p.name for p in paths[-7:]}
