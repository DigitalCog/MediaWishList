"""
Tests for app/scheduler.py. Verifies our wiring (job registration, interval,
start/shutdown) rather than APScheduler's own timing/clock behavior.
"""
from app import library, scheduler
from app.models import Movie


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


class FakeLibraryClient:
    def __init__(self, has_it: bool):
        self.has_it = has_it

    def has_movie(self, *, tmdb_id, title, year) -> bool:
        return self.has_it


def test_check_library_is_noop_with_no_configured_clients(session, monkeypatch):
    monkeypatch.setattr(library, "get_configured_clients", lambda: [])
    movie = Movie(title="Dune", tmdb_id=1)
    session.add(movie)
    session.commit()

    scheduler._check_library(session=session)

    session.refresh(movie)
    assert movie.in_library is False


def test_check_library_updates_movies_found_in_a_configured_client(session, monkeypatch):
    monkeypatch.setattr(library, "get_configured_clients", lambda: [FakeLibraryClient(has_it=True)])
    movie = Movie(title="Dune", tmdb_id=1)
    session.add(movie)
    session.commit()

    scheduler._check_library(session=session)

    session.refresh(movie)
    assert movie.in_library is True


def test_check_library_clears_in_library_when_no_longer_found(session, monkeypatch):
    monkeypatch.setattr(library, "get_configured_clients", lambda: [FakeLibraryClient(has_it=False)])
    movie = Movie(title="Dune", tmdb_id=1, in_library=True)
    session.add(movie)
    session.commit()

    scheduler._check_library(session=session)

    session.refresh(movie)
    assert movie.in_library is False
