"""
Tests for the Settings singleton row (app.services.get_settings/update_settings).
Precedence: an explicitly-set env var always wins and is re-asserted into the
DB on every load; an unset env var leaves the DB/UI value authoritative.
"""
import logging

import pytest

from app import scheduler, services


@pytest.fixture(autouse=True)
def _scheduler_lifecycle():
    scheduler.start_scheduler(60)
    yield
    scheduler.shutdown_scheduler()


def test_get_settings_creates_default_row(session):
    settings = services.get_settings(session)
    assert settings.log_level == "INFO"
    assert settings.scheduler_interval_minutes == 60


def test_get_settings_returns_same_row_on_second_call(session):
    first = services.get_settings(session)
    first.log_level = "DEBUG"
    session.add(first)
    session.commit()

    second = services.get_settings(session)
    assert second.log_level == "DEBUG"


def test_get_settings_reasserts_env_log_level(session, monkeypatch):
    monkeypatch.setattr(services, "LOG_LEVEL", "WARNING")

    settings = services.get_settings(session)
    assert settings.log_level == "WARNING"

    # Simulate a stale DB value from before the env var was set/changed.
    settings.log_level = "DEBUG"
    session.add(settings)
    session.commit()

    settings_again = services.get_settings(session)
    assert settings_again.log_level == "WARNING"


def test_update_settings_persists_and_applies(session):
    services.update_settings(session, log_level="DEBUG", scheduler_interval_minutes=45)

    settings = services.get_settings(session)
    assert settings.log_level == "DEBUG"
    assert settings.scheduler_interval_minutes == 45
    assert logging.getLogger().level == logging.DEBUG
    assert scheduler.scheduler.get_job("heartbeat").trigger.interval.total_seconds() == 45 * 60
    assert scheduler.scheduler.get_job("check_library").trigger.interval.total_seconds() == 45 * 60


def test_update_settings_rejects_invalid_log_level(session):
    with pytest.raises(Exception):
        services.update_settings(session, log_level="NOT_A_LEVEL", scheduler_interval_minutes=60)


def test_update_settings_rejects_non_positive_interval(session):
    with pytest.raises(Exception):
        services.update_settings(session, log_level="INFO", scheduler_interval_minutes=0)


def test_update_settings_rejects_change_to_env_locked_field(session, monkeypatch):
    monkeypatch.setattr(services, "LOG_LEVEL", "ERROR")

    with pytest.raises(Exception):
        services.update_settings(session, log_level="DEBUG", scheduler_interval_minutes=60)
