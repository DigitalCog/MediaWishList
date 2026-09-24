"""
Tests for app/scheduler.py. Verifies our wiring (job registration, cron
schedule, start/shutdown) rather than APScheduler's own timing/clock behavior.
"""
import logging
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine

from app import database, library, posters, scheduler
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


def test_start_scheduler_registers_check_plex_job_when_plex_configured(monkeypatch):
    """check_plex isn't tied to interval_minutes (heartbeat's own field) at
    all - it defaults to DEFAULT_CRON (daily at 3am) when no cron is given.
    Only registered when Plex is actually configured - the autouse
    _no_real_library_clients fixture blanks that by default, so this
    overrides it back to "configured" for this test specifically."""
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("check_plex")
        assert job is not None
        assert _cron_field(job.trigger, "hour") == "3"
        assert _cron_field(job.trigger, "minute") == "0"
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_does_not_register_check_plex_when_plex_not_configured():
    """Default test state (Plex not configured, via the autouse fixture) -
    the job shouldn't exist at all, not just no-op internally."""
    scheduler.start_scheduler(30)
    try:
        assert scheduler.scheduler.get_job("check_plex") is None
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


def test_reschedule_check_plex_changes_cron(monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_check_plex("30 4 * * *")
        job = scheduler.scheduler.get_job("check_plex")
        assert _cron_field(job.trigger, "hour") == "4"
        assert _cron_field(job.trigger, "minute") == "30"
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_check_plex_uses_its_own_cron_when_given(monkeypatch):
    """check_plex doesn't share heartbeat's interval at all - passing
    check_plex_cron gives it an independent schedule."""
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    scheduler.start_scheduler(30, check_plex_cron="15 2 * * *")
    try:
        heartbeat = scheduler.scheduler.get_job("heartbeat")
        check_plex = scheduler.scheduler.get_job("check_plex")
        assert heartbeat.trigger.interval.total_seconds() == 30 * 60
        assert _cron_field(check_plex.trigger, "hour") == "2"
        assert _cron_field(check_plex.trigger, "minute") == "15"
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
        next_run = scheduler.get_next_run_time("backup_database")
        assert next_run is not None
    finally:
        scheduler.shutdown_scheduler()


def test_get_next_run_time_returns_none_for_a_paused_job():
    scheduler.start_scheduler(30, disabled_jobs=["backup_database"])
    try:
        assert scheduler.get_next_run_time("backup_database") is None
    finally:
        scheduler.shutdown_scheduler()


def test_get_next_run_time_returns_none_for_an_unregistered_job():
    """check_plex isn't registered at all when Plex isn't configured
    (the default test state) - distinct from a registered-but-paused job,
    but both should render as "Not scheduled" on the Settings page."""
    scheduler.start_scheduler(30)
    try:
        assert scheduler.get_next_run_time("check_plex") is None
    finally:
        scheduler.shutdown_scheduler()


def test_heartbeat_is_not_toggleable():
    """Diagnostic-only - proving the scheduler itself is alive isn't
    something a user needs to pause, unlike the jobs with real side
    effects (Plex checks, backups, maintenance, poster cleanup)."""
    assert "heartbeat" not in scheduler.TOGGLEABLE_JOBS


def test_check_plex_is_not_in_the_static_toggleable_jobs_list():
    """check_plex is conditional on Plex being configured, so it lives in
    configured_toggleable_jobs() instead of the static TOGGLEABLE_JOBS -
    the latter is only the always-on jobs."""
    assert "check_plex" not in scheduler.TOGGLEABLE_JOBS


def test_configured_toggleable_jobs_excludes_check_plex_when_not_configured():
    assert scheduler.configured_toggleable_jobs() == scheduler.TOGGLEABLE_JOBS


def test_configured_toggleable_jobs_includes_check_plex_when_configured(monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    assert "check_plex" in scheduler.configured_toggleable_jobs()


def test_start_scheduler_defaults_to_no_disabled_jobs():
    scheduler.start_scheduler(30)
    try:
        assert scheduler.scheduler.get_job("backup_database").next_run_time is not None
        assert scheduler.scheduler.get_job("maintain_database").next_run_time is not None
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_applies_initial_disabled_jobs():
    scheduler.start_scheduler(30, disabled_jobs=["backup_database"])
    try:
        assert scheduler.scheduler.get_job("backup_database").next_run_time is None
        assert scheduler.scheduler.get_job("maintain_database").next_run_time is not None
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_applies_initial_disabled_jobs_to_check_plex(monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    scheduler.start_scheduler(30, disabled_jobs=["check_plex"])
    try:
        assert scheduler.scheduler.get_job("check_plex").next_run_time is None
    finally:
        scheduler.shutdown_scheduler()


def test_set_disabled_jobs_does_not_crash_when_check_plex_is_not_registered():
    """set_disabled_jobs must only ever touch jobs actually registered in
    APScheduler - pause_job/resume_job raise for an unknown job id, and
    check_plex isn't registered at all when Plex isn't configured (the
    default test state)."""
    scheduler.start_scheduler(30)
    try:
        scheduler.set_disabled_jobs(["backup_database"])
    finally:
        scheduler.shutdown_scheduler()


def test_set_disabled_jobs_pauses_specified_job():
    scheduler.start_scheduler(30)
    try:
        scheduler.set_disabled_jobs(["backup_database"])
        assert scheduler.scheduler.get_job("backup_database").next_run_time is None
        assert scheduler.scheduler.get_job("maintain_database").next_run_time is not None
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


def test_check_plex_is_noop_when_plex_not_configured(session, monkeypatch):
    monkeypatch.setattr(library, "get_plex_client", lambda: None)
    movie = MediaItem(title="Dune", tmdb_id=1)
    session.add(movie)
    session.commit()

    scheduler._check_plex(session=session)

    session.refresh(movie)
    assert movie.in_library is False


def test_check_plex_updates_movies_found_by_plex(session, monkeypatch):
    monkeypatch.setattr(library, "get_plex_client", lambda: FakeLibraryClient(has_it=True))
    movie = MediaItem(title="Dune", tmdb_id=1)
    session.add(movie)
    session.commit()

    scheduler._check_plex(session=session)

    session.refresh(movie)
    assert movie.in_library is True


def test_check_plex_clears_in_library_when_no_longer_found_by_plex(session, monkeypatch):
    monkeypatch.setattr(library, "get_plex_client", lambda: FakeLibraryClient(has_it=False))
    movie = MediaItem(title="Dune", tmdb_id=1, in_library=True)
    session.add(movie)
    session.commit()

    scheduler._check_plex(session=session)

    session.refresh(movie)
    assert movie.in_library is False


def test_check_plex_passes_each_items_media_type_through(session, monkeypatch):
    client = FakeLibraryClient(has_it=True)
    monkeypatch.setattr(library, "get_plex_client", lambda: client)
    show = MediaItem(title="Breaking Bad", tmdb_id=1396, media_type="tv")
    session.add(show)
    session.commit()

    scheduler._check_plex(session=session)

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


def test_start_scheduler_registers_maintain_database_job_on_default_cron():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("maintain_database")
        assert job is not None
        assert _cron_field(job.trigger, "hour") == "3"
        assert _cron_field(job.trigger, "minute") == "0"
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_maintain_database_uses_custom_cron_when_given():
    scheduler.start_scheduler(30, maintain_database_cron="0 2 * * *")
    try:
        job = scheduler.scheduler.get_job("maintain_database")
        assert _cron_field(job.trigger, "hour") == "2"
    finally:
        scheduler.shutdown_scheduler()


def test_reschedule_maintain_database_changes_cron():
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_maintain_database("0 6 * * *")
        job = scheduler.scheduler.get_job("maintain_database")
        assert _cron_field(job.trigger, "hour") == "6"
    finally:
        scheduler.shutdown_scheduler()


def test_maintain_database_is_toggleable():
    assert "maintain_database" in scheduler.TOGGLEABLE_JOBS


def test_start_scheduler_applies_initial_disabled_jobs_to_maintain_database():
    scheduler.start_scheduler(30, disabled_jobs=["maintain_database"])
    try:
        assert scheduler.scheduler.get_job("maintain_database").next_run_time is None
    finally:
        scheduler.shutdown_scheduler()


def test_maintain_database_vacuums_a_real_database_without_error(tmp_path):
    """Functional smoke test against a real (file-based, not in-memory)
    SQLite engine - VACUUM requires exclusive access to the actual file,
    unlike the in-memory `session` fixture used elsewhere in this file."""
    db_engine = create_engine(f"sqlite:///{tmp_path / 'maint.db'}")
    with db_engine.connect() as conn:
        conn.exec_driver_sql("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
        conn.exec_driver_sql("INSERT INTO t (val) VALUES ('x')")
        conn.commit()

    scheduler._maintain_database(db_engine=db_engine)

    with db_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT val FROM t").scalar() == "x"


class _FakeIntegrityResult:
    def __init__(self, value):
        self._value = value

    def scalar(self):
        return self._value


class _FakeIntegrityConnection:
    def __init__(self, integrity_result: str):
        self._integrity_result = integrity_result

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def exec_driver_sql(self, sql):
        if "integrity_check" in sql:
            return _FakeIntegrityResult(self._integrity_result)
        return _FakeIntegrityResult(None)


class _FakeIntegrityEngine:
    """Stands in for a real Engine so a failed integrity_check can be
    exercised without needing to construct an actually-corrupted SQLite
    file on disk."""

    def __init__(self, integrity_result: str):
        self._integrity_result = integrity_result

    def connect(self):
        return _FakeIntegrityConnection(self._integrity_result)

    def execution_options(self, **kwargs):
        return self


def test_maintain_database_logs_error_when_integrity_check_fails(caplog):
    with caplog.at_level(logging.ERROR):
        scheduler._maintain_database(db_engine=_FakeIntegrityEngine("database disk image is malformed"))

    assert "database disk image is malformed" in caplog.text


def test_maintain_database_does_not_log_error_when_integrity_check_passes(caplog):
    with caplog.at_level(logging.ERROR):
        scheduler._maintain_database(db_engine=_FakeIntegrityEngine("ok"))

    assert caplog.text == ""


def test_start_scheduler_registers_cleanup_posters_job_on_default_cron():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("cleanup_posters")
        assert job is not None
        assert _cron_field(job.trigger, "hour") == "3"
        assert _cron_field(job.trigger, "minute") == "0"
    finally:
        scheduler.shutdown_scheduler()


def test_start_scheduler_cleanup_posters_uses_custom_cron_when_given():
    scheduler.start_scheduler(30, poster_cleanup_cron="0 2 * * *")
    try:
        job = scheduler.scheduler.get_job("cleanup_posters")
        assert _cron_field(job.trigger, "hour") == "2"
    finally:
        scheduler.shutdown_scheduler()


def test_reschedule_cleanup_posters_changes_cron():
    scheduler.start_scheduler(30)
    try:
        scheduler.reschedule_cleanup_posters("0 6 * * *")
        job = scheduler.scheduler.get_job("cleanup_posters")
        assert _cron_field(job.trigger, "hour") == "6"
    finally:
        scheduler.shutdown_scheduler()


def test_cleanup_posters_is_toggleable():
    assert "cleanup_posters" in scheduler.TOGGLEABLE_JOBS


def test_start_scheduler_applies_initial_disabled_jobs_to_cleanup_posters():
    scheduler.start_scheduler(30, disabled_jobs=["cleanup_posters"])
    try:
        assert scheduler.scheduler.get_job("cleanup_posters").next_run_time is None
    finally:
        scheduler.shutdown_scheduler()


@pytest.fixture
def _poster_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "POSTER_DIR", tmp_path)
    return tmp_path


def test_cleanup_posters_removes_a_file_not_referenced_by_any_media_item(session, _poster_dir):
    orphan = _poster_dir / "orphan.jpg"
    orphan.write_bytes(b"stale-poster-bytes")

    scheduler._cleanup_posters(session=session)

    assert not orphan.exists()


def test_cleanup_posters_keeps_a_file_referenced_by_a_media_item(session, _poster_dir):
    referenced = _poster_dir / "kept.jpg"
    referenced.write_bytes(b"still-used-bytes")
    session.add(MediaItem(title="Dune", tmdb_id=1, poster_path="/kept.jpg"))
    session.commit()

    scheduler._cleanup_posters(session=session)

    assert referenced.exists()
    assert referenced.read_bytes() == b"still-used-bytes"


def test_cleanup_posters_removes_a_zero_byte_file_even_if_referenced(session, _poster_dir):
    """app.posters.ensure_cached never re-validates an already-cached
    file, so a corrupted/empty write from a partial fetch would otherwise
    stick around forever - the sweep re-deletes it so it gets re-fetched
    from TMDB next time it's requested."""
    corrupted = _poster_dir / "corrupted.jpg"
    corrupted.write_bytes(b"")
    session.add(MediaItem(title="Dune", tmdb_id=1, poster_path="/corrupted.jpg"))
    session.commit()

    scheduler._cleanup_posters(session=session)

    assert not corrupted.exists()


def test_cleanup_posters_is_a_noop_when_nothing_needs_removing(session, _poster_dir, caplog):
    referenced = _poster_dir / "kept.jpg"
    referenced.write_bytes(b"still-used-bytes")
    session.add(MediaItem(title="Dune", tmdb_id=1, poster_path="/kept.jpg"))
    session.commit()

    with caplog.at_level(logging.INFO):
        scheduler._cleanup_posters(session=session)

    assert referenced.exists()
    assert caplog.text == ""


def test_cleanup_posters_logs_how_many_files_it_removed(session, _poster_dir, caplog):
    (_poster_dir / "orphan1.jpg").write_bytes(b"x")
    (_poster_dir / "orphan2.jpg").write_bytes(b"x")

    with caplog.at_level(logging.INFO):
        scheduler._cleanup_posters(session=session)

    assert "2" in caplog.text


def test_job_functions_cover_every_toggleable_job():
    assert set(scheduler.JOB_FUNCTIONS) == set(scheduler.TOGGLEABLE_JOBS) | {"check_plex"}


def test_run_job_now_runs_the_jobs_function(monkeypatch):
    calls = []
    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", lambda: calls.append("ran"))

    scheduler.run_job_now("backup_database")

    assert calls == ["ran"]


def test_run_job_now_runs_a_paused_job_without_resuming_it(monkeypatch):
    """Run now bypasses APScheduler entirely, so disabling a job's schedule
    doesn't stop a manual run - and a manual run doesn't re-enable it."""
    calls = []
    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", lambda: calls.append("ran"))
    scheduler.start_scheduler(30, disabled_jobs=["backup_database"])
    try:
        scheduler.run_job_now("backup_database")
        assert calls == ["ran"]
        assert scheduler.get_next_run_time("backup_database") is None
    finally:
        scheduler.shutdown_scheduler()


def test_run_job_now_runs_check_plex_when_plex_configured(monkeypatch):
    monkeypatch.setattr(library, "is_plex_configured", lambda: True)
    calls = []
    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "check_plex", lambda: calls.append("ran"))

    scheduler.run_job_now("check_plex")

    assert calls == ["ran"]


@pytest.mark.parametrize("job_id", ["heartbeat", "not_a_job", "check_plex"])
def test_run_job_now_rejects_a_job_that_isnt_configured_and_toggleable(job_id):
    """check_plex is rejected here because Plex isn't configured in the
    default test state - same rule as configured_toggleable_jobs()."""
    with pytest.raises(ValueError):
        scheduler.run_job_now(job_id)


def test_run_job_now_propagates_a_failing_job(monkeypatch):
    def boom():
        raise RuntimeError("disk full")

    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", boom)

    with pytest.raises(RuntimeError, match="disk full"):
        scheduler.run_job_now("backup_database")
