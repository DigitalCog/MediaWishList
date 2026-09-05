"""
Tests for app/scheduler.py. Verifies our wiring (job registration, interval,
start/shutdown) rather than APScheduler's own timing/clock behavior.
"""
from app import scheduler


def test_start_scheduler_registers_heartbeat_job():
    scheduler.start_scheduler(30)
    try:
        job = scheduler.scheduler.get_job("heartbeat")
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
