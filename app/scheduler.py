"""
Background scheduler for periodic jobs: a heartbeat proving the scheduler
runs on schedule inside the container, and check_library, which re-checks
each wishlisted movie against whatever Plex/Jellyfin clients are configured
(app.library.get_configured_clients) and updates Movie.in_library. Jobs open
their own Session(engine) rather than reusing the per-request get_session
FastAPI dependency, since they run outside any request.
"""
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlmodel import Session

from app import library, services
from app.database import engine

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


def _heartbeat() -> None:
    logger.info("scheduler heartbeat")


def _check_library(session: Session | None = None) -> None:
    clients = library.get_configured_clients()
    if not clients:
        return

    owns_session = session is None
    session = session or Session(engine)
    try:
        for movie in services.list_movies(session):
            in_library = library.check_in_library(
                clients, tmdb_id=movie.tmdb_id, title=movie.title, year=movie.year
            )
            if in_library != movie.in_library:
                movie.in_library = in_library
                session.add(movie)
        session.commit()
    finally:
        if owns_session:
            session.close()


def start_scheduler(interval_minutes: int) -> None:
    scheduler.add_job(
        _heartbeat,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="heartbeat",
        replace_existing=True,
    )
    scheduler.add_job(
        _check_library,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="check_library",
        replace_existing=True,
    )
    scheduler.start()


def reschedule_heartbeat(interval_minutes: int) -> None:
    scheduler.reschedule_job("heartbeat", trigger=IntervalTrigger(minutes=interval_minutes))


def reschedule_library_check(interval_minutes: int) -> None:
    scheduler.reschedule_job("check_library", trigger=IntervalTrigger(minutes=interval_minutes))


def shutdown_scheduler() -> None:
    scheduler.shutdown(wait=False)
