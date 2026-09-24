"""
Tests for the Plex connection settings (app.services.get_plex_config /
update_plex_settings / apply_plex_config): editable on the Settings page,
with any explicitly-set PLEX_HOST/PLEX_PORT/PLEX_TOKEN env var winning
and locking its field - and applied at runtime to app.library and the
check_plex scheduled job, no restart needed.
"""
import pytest

from app import library, scheduler, services


def _save(session, **kwargs):
    fields = {"host": "", "port": "", "token": "", "clear_token": False}
    return services.update_plex_settings(session, **{**fields, **kwargs})


# --- effective config ---

def test_defaults_to_unconfigured(session):
    config = services.get_plex_config(session)
    assert config.host is None
    assert config.port == 32400
    assert config.token is None
    assert config.url is None
    assert not config.is_configured


def test_saved_values_become_the_effective_config(session):
    _save(session, host="plex.local", port="32401", token="secret-token")
    config = services.get_plex_config(session)
    assert (config.host, config.port, config.token) == ("plex.local", 32401, "secret-token")
    assert config.url == "http://plex.local:32401"
    assert config.is_configured


def test_env_vars_win_and_lock_each_field(session, monkeypatch):
    _save(session, host="db-host", port="1111", token="db-token")
    monkeypatch.setattr(services, "PLEX_HOST", "env-host")
    monkeypatch.setattr(services, "PLEX_PORT", "2222")
    monkeypatch.setattr(services, "PLEX_TOKEN", "env-token")

    config = services.get_plex_config(session)
    assert (config.host, config.port, config.token) == ("env-host", 2222, "env-token")
    assert config.host_locked and config.port_locked and config.token_locked


def test_env_vars_lock_independently(session, monkeypatch):
    _save(session, host="db-host", token="db-token")
    monkeypatch.setattr(services, "PLEX_TOKEN", "env-token")

    config = services.get_plex_config(session)
    assert config.host == "db-host" and not config.host_locked
    assert config.token == "env-token" and config.token_locked


def test_env_token_is_never_written_to_the_database(session, monkeypatch):
    """A token set by env var would otherwise end up in every DB backup."""
    monkeypatch.setattr(services, "PLEX_TOKEN", "env-token")
    services.get_plex_config(session)
    _save(session, host="plex.local")
    assert services.get_settings(session).plex_token is None


# --- saving ---

def test_blank_token_keeps_the_saved_one(session):
    _save(session, host="plex.local", token="secret-token")
    _save(session, host="plex.local", token="")
    assert services.get_plex_config(session).token == "secret-token"


def test_clear_token_removes_it(session):
    _save(session, host="plex.local", token="secret-token")
    _save(session, host="plex.local", clear_token=True)
    assert services.get_plex_config(session).token is None
    assert not services.get_plex_config(session).is_configured


def test_blank_port_means_the_default(session):
    _save(session, host="plex.local", port="")
    assert services.get_plex_config(session).port == 32400


def test_blank_host_turns_plex_off_but_keeps_the_token(session):
    _save(session, host="plex.local", token="secret-token")
    _save(session, host="")
    config = services.get_plex_config(session)
    assert config.host is None
    assert config.token == "secret-token"
    assert not config.is_configured


def test_host_and_token_are_trimmed(session):
    _save(session, host="  plex.local  ", token="  secret-token  ")
    config = services.get_plex_config(session)
    assert (config.host, config.token) == ("plex.local", "secret-token")


@pytest.mark.parametrize("host", ["http://plex.local", "https://plex.local", "plex.local/web", "plex.local:32400"])
def test_host_rejects_a_scheme_path_or_port(session, host):
    with pytest.raises(ValueError):
        _save(session, host=host)
    assert services.get_plex_config(session).host is None


@pytest.mark.parametrize("port", ["0", "65536", "abc", "-1"])
def test_port_must_be_1_to_65535(session, port):
    with pytest.raises(ValueError):
        _save(session, host="plex.local", port=port)


def test_locked_fields_ignore_submitted_values(session, monkeypatch):
    monkeypatch.setattr(services, "PLEX_HOST", "env-host")
    _save(session, host="ui-host", port="3333", token="ui-token")
    config = services.get_plex_config(session)
    assert config.host == "env-host"
    assert config.port == 3333
    assert config.token == "ui-token"


# --- applied at runtime ---

def test_saving_applies_to_the_library_immediately(session):
    assert not library.is_plex_configured()
    _save(session, host="plex.local", token="secret-token")
    assert library.is_plex_configured()
    assert library.get_plex_client()._url == "http://plex.local:32400"


def test_apply_plex_config_pushes_the_effective_config_to_the_library(session, monkeypatch):
    monkeypatch.setattr(services, "PLEX_HOST", "env-host")
    monkeypatch.setattr(services, "PLEX_TOKEN", "env-token")
    services.apply_plex_config(session)
    assert library.get_plex_client()._url == "http://env-host:32400"


def test_configuring_plex_registers_the_check_plex_job(session):
    scheduler.start_scheduler(60)
    try:
        assert scheduler.scheduler.get_job("check_plex") is None
        _save(session, host="plex.local", token="secret-token")
        assert scheduler.scheduler.get_job("check_plex") is not None
        assert "check_plex" in scheduler.configured_toggleable_jobs()

        _save(session, host="")
        assert scheduler.scheduler.get_job("check_plex") is None
    finally:
        scheduler.shutdown_scheduler()


def test_newly_registered_check_plex_job_respects_it_being_disabled(session):
    settings = services.get_settings(session)
    settings.disabled_jobs = ["check_plex"]
    session.add(settings)
    session.commit()

    scheduler.start_scheduler(60)
    try:
        _save(session, host="plex.local", token="secret-token")
        assert scheduler.get_next_run_time("check_plex") is None  # registered but paused
        assert scheduler.scheduler.get_job("check_plex") is not None
    finally:
        scheduler.shutdown_scheduler()
