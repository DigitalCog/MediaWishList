"""
Tests for the API key (X-Api-Key): it unlocks the JSON API and the API
docs for scripts and other apps, never the HTML UI; admins see and
regenerate it on Settings. Also covers the API docs (/docs, /redoc,
/openapi.json) now sitting behind the login gate like everything else.
"""
import re

from fastapi.testclient import TestClient
from sqlmodel import Session

from app import auth

HTML = {"Accept": "text/html,application/xhtml+xml"}


def _key(session: Session) -> str:
    return auth.get_api_key(session)


def _make_admin(session: Session):
    return auth.create_user(session, "alice", "long enough", is_admin=True)


def _log_in(client: TestClient):
    client.post("/login", data={"username": "alice", "password": "long enough"}, follow_redirects=False)


# --- the key itself ---

def test_api_key_is_generated_once_and_stable(session: Session):
    first = auth.get_api_key(session)
    assert len(first) >= 32
    assert auth.get_api_key(session) == first


def test_regenerate_api_key_replaces_it(session: Session):
    old = auth.get_api_key(session)
    new = auth.regenerate_api_key(session)
    assert new != old
    assert auth.get_api_key(session) == new


# --- what the key unlocks ---

def test_api_key_unlocks_the_json_api_without_a_session(anon_client: TestClient, session: Session):
    _make_admin(session)
    response = anon_client.get("/media-items", headers={"X-Api-Key": _key(session)})
    assert response.status_code == 200
    assert response.json() == []


def test_api_key_unlocks_json_api_writes(anon_client: TestClient, session: Session):
    """A 404 for a missing item means the request got past the gate."""
    _make_admin(session)
    response = anon_client.delete("/media-items/999", headers={"X-Api-Key": _key(session)})
    assert response.status_code == 404


def test_api_key_unlocks_tmdb_search(anon_client: TestClient, session: Session, monkeypatch):
    from app import tmdb

    monkeypatch.setattr(tmdb, "search", lambda query, media_type="all": [{"id": 1}])
    _make_admin(session)
    response = anon_client.get("/tmdb/search?query=dune", headers={"X-Api-Key": _key(session)})
    assert response.status_code == 200


def test_wrong_api_key_is_rejected(anon_client: TestClient, session: Session):
    _make_admin(session)
    _key(session)
    response = anon_client.get("/media-items", headers={"X-Api-Key": "not-the-key"})
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid API key"}


def test_wrong_api_key_is_rejected_even_with_a_valid_session(anon_client: TestClient, session: Session):
    """An explicit key that's wrong is an error, not something to quietly
    fall back from."""
    _make_admin(session)
    _log_in(anon_client)
    assert anon_client.get("/media-items", headers={"X-Api-Key": "not-the-key"}).status_code == 401


def test_api_key_does_not_unlock_html_pages(anon_client: TestClient, session: Session):
    _make_admin(session)
    response = anon_client.get("/wishlist", headers={**HTML, "X-Api-Key": _key(session)}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login")


def test_api_key_does_not_unlock_ui_actions(anon_client: TestClient, session: Session):
    _make_admin(session)
    response = anon_client.post(
        "/ui/media-items", data={"tmdb_id": 1}, headers={"X-Api-Key": _key(session), "HX-Request": "true"}
    )
    assert response.status_code == 401


def test_session_still_works_for_the_json_api(anon_client: TestClient, session: Session):
    _make_admin(session)
    _log_in(anon_client)
    assert anon_client.get("/media-items").status_code == 200


def test_regenerated_key_stops_the_old_one_working(anon_client: TestClient, session: Session):
    _make_admin(session)
    old = _key(session)
    new = auth.regenerate_api_key(session)
    assert anon_client.get("/media-items", headers={"X-Api-Key": old}).status_code == 401
    assert anon_client.get("/media-items", headers={"X-Api-Key": new}).status_code == 200


# --- API docs are gated ---

def test_openapi_schema_needs_a_session_or_key(anon_client: TestClient, session: Session):
    _make_admin(session)
    assert anon_client.get("/openapi.json").status_code == 401
    response = anon_client.get("/openapi.json", headers={"X-Api-Key": _key(session)})
    assert response.status_code == 200
    assert "/media-items" in response.json()["paths"]


def test_openapi_schema_with_a_session(anon_client: TestClient, session: Session):
    _make_admin(session)
    _log_in(anon_client)
    assert anon_client.get("/openapi.json").status_code == 200


def test_docs_pages_redirect_to_login_when_logged_out(anon_client: TestClient, session: Session):
    _make_admin(session)
    for path in ("/docs", "/redoc"):
        response = anon_client.get(path, headers=HTML, follow_redirects=False)
        assert response.status_code == 303, path
        assert response.headers["location"].startswith("/login"), path


def test_docs_pages_render_when_logged_in(anon_client: TestClient, session: Session):
    _make_admin(session)
    _log_in(anon_client)
    assert "swagger" in anon_client.get("/docs", headers=HTML).text.lower()
    assert "redoc" in anon_client.get("/redoc", headers=HTML).text.lower()


def test_docs_are_open_to_regular_users_too(member_client: TestClient):
    assert member_client.get("/docs", headers=HTML).status_code == 200


# --- Settings: show and regenerate ---

def _api_key_section(html: str) -> str:
    match = re.search(r'<section id="api-key-section".*?</section>', html, re.S)
    assert match is not None
    return match.group(0)


def test_settings_shows_the_api_key(client: TestClient, session: Session):
    assert _key(session) in _api_key_section(client.get("/settings").text)


def test_regenerate_from_settings(client: TestClient, session: Session):
    old = _key(session)
    response = client.post("/ui/settings/api-key")
    assert response.status_code == 200
    new = _key(session)
    assert new != old
    section = _api_key_section(response.text)
    assert new in section and old not in section


def test_regenerate_button_asks_for_confirmation(client: TestClient):
    section = _api_key_section(client.get("/settings").text)
    assert 'hx-post="/ui/settings/api-key"' in section
    assert "hx-confirm=" in section


def test_member_cannot_regenerate_the_api_key(member_client: TestClient, session: Session):
    old = _key(session)
    assert member_client.post("/ui/settings/api-key").status_code == 403
    assert _key(session) == old


def test_api_docs_list_only_the_json_api(client: TestClient):
    """The HTML pages and /ui/* htmx routes aren't an API anyone should
    call - they'd only clutter /docs."""
    paths = set(client.get("/openapi.json").json()["paths"])
    assert {"/media-items", "/media-items/{item_id}", "/tmdb/search"} <= paths
    assert not any(path.startswith("/ui/") for path in paths)
    for page in ("/wishlist", "/library", "/search", "/settings", "/account", "/login", "/setup", "/logout"):
        assert page not in paths
