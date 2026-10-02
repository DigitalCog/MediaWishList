"""
Tests for the Settings singleton row (app.services.get_settings/update_settings).
Precedence: an explicitly-set env var always wins and is re-asserted into the
DB on every load; an unset env var leaves the DB/UI value authoritative.
"""
import logging

import pytest
from fastapi import HTTPException

from app import posters, scheduler, services


@pytest.fixture(autouse=True)
def _scheduler_lifecycle():
    scheduler.start_scheduler(60)
    yield
    scheduler.shutdown_scheduler()


def test_get_settings_creates_default_row(session):
    settings = services.get_settings(session)
    assert settings.log_level == "INFO"
    assert settings.scheduler_interval_minutes == 60
    assert settings.asset_dir == "./assets"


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


def test_get_settings_reasserts_env_asset_dir(session, monkeypatch, tmp_path):
    monkeypatch.setattr(services, "ASSET_DIR", str(tmp_path))

    settings = services.get_settings(session)
    assert settings.asset_dir == str(tmp_path)


def test_get_settings_defaults_library_group_by_to_media_type(session):
    settings = services.get_settings(session)
    assert settings.library_group_by == "media_type"


def test_get_settings_defaults_nav_order(session):
    settings = services.get_settings(session)
    assert settings.nav_order == ["wishlist", "library", "search", "settings"]


def test_get_settings_defaults_theme_to_system(session):
    assert services.get_settings(session).theme == "system"


def test_get_settings_defaults_grid_density_to_comfy(session):
    assert services.get_settings(session).grid_density == "comfy"


def test_get_settings_defaults_disabled_jobs_to_empty(session):
    assert services.get_settings(session).disabled_jobs == []


def test_update_settings_persists_and_applies(session, tmp_path):
    services.update_settings(
        session, log_level="DEBUG", scheduler_interval_minutes=45, asset_dir=str(tmp_path)
    )

    settings = services.get_settings(session)
    assert settings.log_level == "DEBUG"
    assert settings.scheduler_interval_minutes == 45
    assert settings.asset_dir == str(tmp_path)
    assert logging.getLogger().level == logging.DEBUG
    assert scheduler.scheduler.get_job("heartbeat").trigger.interval.total_seconds() == 45 * 60
    assert posters.ASSET_DIR == tmp_path
    assert posters.POSTER_DIR == tmp_path / "posters"
    assert posters.POSTER_DIR.exists()


def test_update_settings_log_level_actually_governs_log_output(session, tmp_path, caplog):
    """Beyond persisting the value and setting logging.getLogger().level
    (test_update_settings_persists_and_applies above), confirms the level
    change really governs what gets logged - a DEBUG message is
    suppressed while log_level is WARNING, then actually appears once
    it's lowered to DEBUG. A dedicated logger name keeps this independent
    of any real module's own logger."""
    logger = logging.getLogger("test_update_settings_log_level_effect")

    services.update_settings(session, log_level="WARNING", scheduler_interval_minutes=60, asset_dir=str(tmp_path))
    logger.debug("debug message while log_level is WARNING")
    assert "debug message while log_level is WARNING" not in caplog.text

    services.update_settings(session, log_level="DEBUG", scheduler_interval_minutes=60, asset_dir=str(tmp_path))
    logger.debug("debug message while log_level is DEBUG")
    assert "debug message while log_level is DEBUG" in caplog.text


def test_update_settings_rejects_invalid_log_level(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session, log_level="NOT_A_LEVEL", scheduler_interval_minutes=60, asset_dir=str(tmp_path)
        )


def test_update_settings_rejects_non_positive_interval(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session, log_level="INFO", scheduler_interval_minutes=0, asset_dir=str(tmp_path)
        )


def test_update_settings_rejects_empty_asset_dir(session):
    with pytest.raises(Exception):
        services.update_settings(session, log_level="INFO", scheduler_interval_minutes=60, asset_dir="  ")


def test_update_settings_rejects_asset_dir_posters_cannot_use(session, tmp_path, monkeypatch):
    """update_settings wraps posters.set_asset_dir in try/except OSError,
    turning a failure to use the new path (permission denied, path is a
    file not a directory, etc.) into a 422 instead of an unhandled 500 -
    checked precisely (not just pytest.raises(Exception)) since OSError
    itself would also satisfy that weaker assertion even without the
    try/except actually converting it."""

    def raise_os_error(path):
        raise OSError("Permission denied")

    monkeypatch.setattr(posters, "set_asset_dir", raise_os_error)

    with pytest.raises(HTTPException) as exc_info:
        services.update_settings(session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path))
    assert exc_info.value.status_code == 422


def test_update_settings_rejects_change_to_env_locked_field(session, monkeypatch, tmp_path):
    monkeypatch.setattr(services, "LOG_LEVEL", "ERROR")

    with pytest.raises(Exception):
        services.update_settings(
            session, log_level="DEBUG", scheduler_interval_minutes=60, asset_dir=str(tmp_path)
        )


def test_update_settings_rejects_change_to_env_locked_asset_dir(session, monkeypatch, tmp_path):
    monkeypatch.setattr(services, "ASSET_DIR", str(tmp_path / "locked"))

    with pytest.raises(Exception):
        services.update_settings(
            session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path / "different")
        )


def test_update_settings_persists_library_group_by(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        library_group_by="format",
    )

    assert services.get_settings(session).library_group_by == "format"


def test_update_settings_defaults_library_group_by_to_media_type(session, tmp_path):
    services.update_settings(session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path))

    assert services.get_settings(session).library_group_by == "media_type"


def test_update_settings_rejects_invalid_library_group_by(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            library_group_by="not_a_real_option",
        )


def test_update_settings_persists_nav_order(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        nav_order=["settings", "search", "library", "wishlist"],
    )

    assert services.get_settings(session).nav_order == ["settings", "search", "library", "wishlist"]


def test_update_settings_rejects_nav_order_missing_an_item(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            nav_order=["wishlist", "library", "search"],
        )


def test_update_settings_rejects_nav_order_with_unknown_item(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            nav_order=["wishlist", "library", "search", "not_a_real_page"],
        )


def test_update_settings_rejects_nav_order_with_duplicate(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            nav_order=["wishlist", "wishlist", "search", "settings"],
        )


def test_update_settings_persists_theme(session, tmp_path):
    services.update_settings(
        session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path), theme="dark"
    )

    assert services.get_settings(session).theme == "dark"


def test_update_settings_defaults_theme_to_system(session, tmp_path):
    services.update_settings(session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path))

    assert services.get_settings(session).theme == "system"


def test_update_settings_rejects_invalid_theme(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path), theme="purple"
        )


def test_update_settings_persists_grid_density(session, tmp_path):
    services.update_settings(
        session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path), grid_density="compact"
    )

    assert services.get_settings(session).grid_density == "compact"


def test_update_settings_rejects_invalid_grid_density(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            grid_density="spacious",
        )


def test_update_settings_persists_disabled_jobs(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        disabled_jobs=["backup_database"],
    )

    assert services.get_settings(session).disabled_jobs == ["backup_database"]


def test_update_settings_rejects_unknown_disabled_job(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            disabled_jobs=["not_a_real_job"],
        )


def test_update_settings_rejects_heartbeat_as_a_disabled_job(session, tmp_path):
    """heartbeat isn't user-toggleable (test_scheduler.py's
    test_heartbeat_is_not_toggleable) - update_settings must enforce that
    too, not just the UI."""
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            disabled_jobs=["heartbeat"],
        )


def test_update_settings_rejects_check_plex_as_a_disabled_job_when_plex_not_configured(session, tmp_path):
    """check_plex isn't a recognized toggleable job at all when Plex isn't
    configured (the default test state) - same enforcement as an
    unknown job id."""
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            disabled_jobs=["check_plex"],
        )


def test_update_settings_applies_disabled_jobs_to_the_live_scheduler(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        disabled_jobs=["backup_database"],
    )

    assert scheduler.scheduler.get_job("backup_database").next_run_time is None
    assert scheduler.scheduler.get_job("maintain_database").next_run_time is not None


def test_get_settings_defaults_check_plex_cron(session):
    assert services.get_settings(session).check_plex_cron == "0 3 * * *"


def test_get_settings_defaults_backup_cron(session):
    assert services.get_settings(session).backup_cron == "0 3 * * *"


def test_update_settings_persists_check_plex_cron(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        check_plex_cron="30 4 * * *",
    )

    assert services.get_settings(session).check_plex_cron == "30 4 * * *"


def test_update_settings_rejects_invalid_check_plex_cron(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            check_plex_cron="not a cron expression",
        )


def test_update_settings_persists_backup_cron(session, tmp_path):
    services.update_settings(
        session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path), backup_cron="0 5 * * *"
    )

    assert services.get_settings(session).backup_cron == "0 5 * * *"


def test_update_settings_rejects_invalid_backup_cron(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            backup_cron="99 3 * * *",
        )


def test_update_settings_with_check_plex_cron_does_not_crash_when_plex_not_configured(session, tmp_path):
    """scheduler.reschedule_check_plex must be safe to call even though
    check_plex was never registered (Plex not configured, the default
    test state) - APScheduler's reschedule_job raises for an unregistered
    job id, and update_settings always calls it unconditionally on save.
    The live-scheduler integration when Plex *is* configured is covered
    at the scheduler.py unit level (test_reschedule_check_plex_changes_cron),
    which controls the scheduler's start/shutdown lifecycle directly."""
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        check_plex_cron="30 4 * * *",
    )

    assert services.get_settings(session).check_plex_cron == "30 4 * * *"


def test_update_settings_applies_backup_cron_to_the_live_scheduler(session, tmp_path):
    services.update_settings(
        session, log_level="INFO", scheduler_interval_minutes=60, asset_dir=str(tmp_path), backup_cron="0 5 * * *"
    )

    job = scheduler.scheduler.get_job("backup_database")
    assert str(next(f for f in job.trigger.fields if f.name == "hour")) == "5"


def test_get_settings_defaults_maintain_database_cron(session):
    assert services.get_settings(session).maintain_database_cron == "0 3 * * *"


def test_update_settings_persists_maintain_database_cron(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        maintain_database_cron="0 4 * * *",
    )

    assert services.get_settings(session).maintain_database_cron == "0 4 * * *"


def test_update_settings_rejects_invalid_maintain_database_cron(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            maintain_database_cron="not a cron expression",
        )


def test_update_settings_applies_maintain_database_cron_to_the_live_scheduler(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        maintain_database_cron="0 6 * * *",
    )

    job = scheduler.scheduler.get_job("maintain_database")
    assert str(next(f for f in job.trigger.fields if f.name == "hour")) == "6"


def test_get_settings_defaults_poster_cleanup_cron(session):
    assert services.get_settings(session).poster_cleanup_cron == "0 3 * * *"


def test_update_settings_persists_poster_cleanup_cron(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        poster_cleanup_cron="0 4 * * *",
    )

    assert services.get_settings(session).poster_cleanup_cron == "0 4 * * *"


def test_update_settings_rejects_invalid_poster_cleanup_cron(session, tmp_path):
    with pytest.raises(Exception):
        services.update_settings(
            session,
            log_level="INFO",
            scheduler_interval_minutes=60,
            asset_dir=str(tmp_path),
            poster_cleanup_cron="not a cron expression",
        )


def test_update_settings_applies_poster_cleanup_cron_to_the_live_scheduler(session, tmp_path):
    services.update_settings(
        session,
        log_level="INFO",
        scheduler_interval_minutes=60,
        asset_dir=str(tmp_path),
        poster_cleanup_cron="0 7 * * *",
    )

    job = scheduler.scheduler.get_job("cleanup_posters")
    assert str(next(f for f in job.trigger.fields if f.name == "hour")) == "7"


def test_resolve_nav_order_appends_missing_ids_at_the_end():
    assert services.resolve_nav_order(["search", "wishlist"]) == ["search", "wishlist", "library", "settings"]


def test_resolve_nav_order_leaves_a_complete_order_unchanged():
    order = ["settings", "search", "library", "wishlist"]
    assert services.resolve_nav_order(order) == order
