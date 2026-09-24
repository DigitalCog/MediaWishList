"""
Tests for the Plex section of the Settings page: editing host/port/token
(the token never echoed back), env-locked fields, and the live connection
status following the saved settings.
"""
import re

from fastapi.testclient import TestClient
from sqlmodel import Session

from app import library, plex, services


def _plex_section(html: str) -> str:
    match = re.search(r'<section id="plex-section".*?</section>', html, re.S)
    assert match is not None
    return match.group(0)


def _input(section: str, name: str) -> str:
    match = re.search(rf'<input[^>]*name="{name}"[^>]*>', section)
    assert match is not None, name
    return match.group(0)


def test_settings_page_shows_the_plex_fields(client: TestClient):
    section = _plex_section(client.get("/settings").text)
    assert 'id="plex-status"' in section
    for name in ("plex_host", "plex_port", "plex_token"):
        _input(section, name)


def test_status_indicator_swaps_only_itself(client: TestClient):
    """The section sets hx-target for its form - the lazily loaded status
    must not inherit it and replace the whole section."""
    section = _plex_section(client.get("/settings").text)
    status = re.search(r'<div id="plex-status"[^>]*>', section).group(0)
    assert 'hx-target="this"' in status


def test_saved_values_are_shown_but_the_token_never_is(client: TestClient, session: Session):
    services.update_plex_settings(session, host="plex.local", port="32401", token="super-secret", clear_token=False)
    section = _plex_section(client.get("/settings").text)
    assert 'value="plex.local"' in _input(section, "plex_host")
    assert 'value="32401"' in _input(section, "plex_port")
    token = _input(section, "plex_token")
    assert 'type="password"' in token
    assert "value=" not in token
    assert "super-secret" not in client.get("/settings").text
    assert 'name="clear_plex_token"' in section


def test_no_clear_token_option_when_no_token_is_saved(client: TestClient):
    assert 'name="clear_plex_token"' not in _plex_section(client.get("/settings").text)


def test_save_plex_settings(client: TestClient, session: Session):
    response = client.post(
        "/ui/settings/plex", data={"plex_host": "plex.local", "plex_port": "32400", "plex_token": "secret-token"}
    )
    assert response.status_code == 200
    section = _plex_section(response.text)
    assert "saved" in section.lower()
    config = services.get_plex_config(session)
    assert (config.host, config.token) == ("plex.local", "secret-token")
    assert library.is_plex_configured()


def test_save_with_blank_token_keeps_it(client: TestClient, session: Session):
    services.update_plex_settings(session, host="plex.local", port="", token="secret-token", clear_token=False)
    client.post("/ui/settings/plex", data={"plex_host": "plex.local", "plex_port": "32400", "plex_token": ""})
    assert services.get_plex_config(session).token == "secret-token"


def test_clear_token_from_the_page(client: TestClient, session: Session):
    services.update_plex_settings(session, host="plex.local", port="", token="secret-token", clear_token=False)
    client.post(
        "/ui/settings/plex",
        data={"plex_host": "plex.local", "plex_port": "32400", "plex_token": "", "clear_plex_token": "true"},
    )
    assert services.get_plex_config(session).token is None


def test_invalid_host_shows_an_error_in_the_section(client: TestClient, session: Session):
    response = client.post("/ui/settings/plex", data={"plex_host": "http://plex.local", "plex_port": "32400"})
    # 200 so htmx swaps the section in and shows the message.
    assert response.status_code == 200
    assert "http://" in _plex_section(response.text)
    assert services.get_plex_config(session).host is None


def test_invalid_port_shows_an_error(client: TestClient):
    response = client.post("/ui/settings/plex", data={"plex_host": "plex.local", "plex_port": "99999"})
    assert "65535" in _plex_section(response.text)


def test_env_locked_fields_are_disabled_with_a_note(client: TestClient, monkeypatch):
    monkeypatch.setattr(services, "PLEX_HOST", "env-host")
    monkeypatch.setattr(services, "PLEX_TOKEN", "env-token")
    section = _plex_section(client.get("/settings").text)
    assert "disabled" in _input(section, "plex_host")
    assert "disabled" in _input(section, "plex_token")
    assert "disabled" not in _input(section, "plex_port")
    assert "PLEX_HOST" in section and "PLEX_TOKEN" in section
    assert "env-token" not in section


def test_member_cannot_change_plex_settings(member_client: TestClient, session: Session):
    response = member_client.post("/ui/settings/plex", data={"plex_host": "plex.local", "plex_port": "32400"})
    assert response.status_code == 403
    assert services.get_plex_config(session).host is None


def test_status_follows_the_saved_settings(client: TestClient, session: Session, monkeypatch):
    monkeypatch.setattr(plex.PlexClient, "check_connection", lambda self: True)
    assert "Not configured" in client.get("/ui/settings/plex-status").text

    client.post("/ui/settings/plex", data={"plex_host": "plex.local", "plex_port": "32400", "plex_token": "t0ken"})
    assert "Connected" in client.get("/ui/settings/plex-status").text
