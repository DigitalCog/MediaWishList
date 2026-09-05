"""
Background scheduler for periodic jobs. Ships with a single heartbeat job
for now, proving the scheduler actually runs on schedule inside the
container — real job bodies (e.g. Plex/Jellyfin library checks) get added
here once those clients exist. A future job needing DB access can't reuse
the per-request get_session FastAPI dependency; it should open its own
Session(engine) directly, the same way get_session does internally.
"""
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


def _heartbeat() -> None:
    logger.info("scheduler heartbeat")


def start_scheduler(interval_minutes: int) -> None:
    scheduler.add_job(
        _heartbeat,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="heartbeat",
        replace_existing=True,
    )
    scheduler.start()


def reschedule_heartbeat(interval_minutes: int) -> None:
    scheduler.reschedule_job("heartbeat", trigger=IntervalTrigger(minutes=interval_minutes))


def shutdown_scheduler() -> None:
    scheduler.shutdown(wait=False)
