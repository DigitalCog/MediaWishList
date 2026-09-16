"""
Tests for app/scheduler.py. Verifies our wiring (job registration, interval,
start/shutdown) rather than APScheduler's own timing/clock behavior.
"""
from datetime import datetime, timedelta, timezone

from app import database, library, scheduler
from app.models import MediaItem


def test_start_scheduler_registers_heartbeat_job():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("heartbeat")
        assert job is not None
        assert job.trigger.interval.total_seconds() == 30 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_registers_check_library_job():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("check_library")
        assert job is not None
        assert job.trigger.interval.total_seconds() == 30 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_registers_backup_database_job_on_fixed_daily_interval():
    """The backup cadence isn't tied to scheduler_interval_minutes -
    backing up a SQLite file that often would be excessive (docs/Backups.md)."""
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("backup_database")
        assert job is not None
        assert job.trigger.interval.total_seconds() == 24 * 60 * 60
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


def test_reschedule_library_check_changes_interval():
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_library_check(45)
        job = scheduler.scheduler.get_job("check_library")
        assert job.trigger.interval.total_seconds() == 45 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_check_library_uses_its_own_interval_when_given():
    """check_library no longer has to share heartbeat's interval - passing
    check_library_interval_minutes gives it an independent cadence."""
    scheduler.start_scheduler(30, check_library_interval_minutes=15)
    try:
        heartbeat = scheduler.scheduler.get_job("heartbeat")
        check_library = scheduler.scheduler.get_job("check_library")
        assert heartbeat.trigger.interval.total_seconds() == 30 * 60
        assert check_library.trigger.interval.total_seconds() == 15 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_check_library_falls_back_to_interval_minutes():
    """When check_library_interval_minutes isn't given, check_library keeps
    following interval_minutes - preserves the pre-per-job-interval
    behavior for callers that don't care about the new field."""
    scheduler.start_scheduler(30)
    try:
        check_library = scheduler.scheduler.get_job("check_library")
        assert check_library.trigger.interval.total_seconds() == 30 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_backup_uses_custom_interval_minutes():
    """reschedule_backup/start_scheduler's backup param is always minutes -
    app.services.interval_to_minutes handles the user's amount+unit choice
    (minutes or hours) before it ever reaches app.scheduler."""
    scheduler.start_scheduler(30, backup_interval_minutes=90)
    try:
        job = scheduler.scheduler.get_job("backup_database")
        assert job.trigger.interval.total_seconds() == 90 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_backup_defaults_to_24_hours_when_not_given():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("backup_database")
        assert job.trigger.interval.total_seconds() == 24 * 60 * 60
    finally:
        scheduler.shutdown_scheduler()


def test_reschedule_backup_changes_interval():
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_backup(360)
        job = scheduler.scheduler.get_job("backup_database")
        assert job.trigger.interval.total_seconds() == 360 * 60
    finally:
        scheduler.shutdown_scheduler()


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
