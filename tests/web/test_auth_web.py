"""
Tests for the auth gate (auth.require_user, applied to every route) and
the /setup, /login, /logout routes - all through anon_client, which runs
the real gate against an in-memory DB with no users until a test adds one.
"""
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import auth
from app.models import User

HTML = {"Accept": "text/html,application/xhtml+xml"}


def _make_user(
    session: Session, username: str = "alice", password: str = "long enough", *, is_admin: bool = True
) -> User:
    """An admin by default, like the first account on a real instance - some
    of these tests reach admin-only pages (e.g. /settings) after logging in."""
    return auth.create_user(session, username, password, is_admin=is_admin)


def _log_in(client: TestClient, username: str = "alice", password: str = "long enough", **extra):
    return client.post(
        "/login", data={"username": username, "password": password, **extra}, follow_redirects=False
    )


# --- first run (no users yet) ---

def test_everything_redirects_to_setup_before_any_user_exists(anon_client: TestClient):
    response = anon_client.get("/wishlist", headers=HTML, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/setup"


def test_login_redirects_to_setup_before_any_user_exists(anon_client: TestClient):
    response = anon_client.get("/login", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/setup"


def test_setup_page_renders_the_create_admin_form(anon_client: TestClient):
    response = anon_client.get("/setup")
    assert response.status_code == 200
    assert 'name="username"' in response.text
    assert 'name="password"' in response.text
    assert 'name="password_confirm"' in response.text


def test_setup_creates_an_admin_and_logs_them_in(anon_client: TestClient, session: Session):
    response = anon_client.post(
        "/setup",
        data={"username": "alice", "password": "long enough", "password_confirm": "long enough"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/wishlist"

    user = session.exec(select(User)).one()
    assert user.username == "alice"
    assert user.is_admin
    assert user.password_hash != "long enough"

    assert anon_client.get("/wishlist", headers=HTML, follow_redirects=False).status_code == 200


def test_setup_rejects_mismatched_passwords(anon_client: TestClient, session: Session):
    response = anon_client.post(
        "/setup", data={"username": "alice", "password": "long enough", "password_confirm": "different!!"}
    )
    assert response.status_code == 400
    assert "match" in response.text
    assert session.exec(select(User)).first() is None


def test_setup_rejects_a_too_short_password(anon_client: TestClient, session: Session):
    response = anon_client.post("/setup", data={"username": "alice", "password": "short", "password_confirm": "short"})
    assert response.status_code == 400
    assert session.exec(select(User)).first() is None


def test_setup_page_redirects_to_login_once_a_user_exists(anon_client: TestClient, session: Session):
    _make_user(session)
    response = anon_client.get("/setup", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_setup_cannot_create_a_second_admin_once_a_user_exists(anon_client: TestClient, session: Session):
    _make_user(session)
    response = anon_client.post(
        "/setup",
        data={"username": "mallory", "password": "long enough", "password_confirm": "long enough"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert [u.username for u in session.exec(select(User)).all()] == ["alice"]


# --- the gate ---

def test_health_stays_public(anon_client: TestClient, session: Session):
    """Docker's HEALTHCHECK calls it with no credentials."""
    assert anon_client.get("/health").status_code == 200
    _make_user(session)
    assert anon_client.get("/health").status_code == 200


def test_logged_out_page_request_redirects_to_login_with_next(anon_client: TestClient, session: Session):
    _make_user(session)
    response = anon_client.get("/settings", headers=HTML, follow_redirects=False)
    assert response.status_code == 303
    location = urlsplit(response.headers["location"])
    assert location.path == "/login"
    assert parse_qs(location.query)["next"] == ["/settings"]


def test_logged_out_json_api_request_gets_401(anon_client: TestClient, session: Session):
    _make_user(session)
    response = anon_client.get("/media-items", headers={"Accept": "application/json"})
    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_logged_out_htmx_request_gets_hx_redirect_instead_of_a_login_page(anon_client: TestClient, session: Session):
    """Swapping a whole login page into a fragment target would be
    garbage - htmx follows HX-Redirect with a full page navigation."""
    _make_user(session)
    response = anon_client.post("/ui/media-items", data={"tmdb_id": 1}, headers={"HX-Request": "true"})
    assert response.status_code == 401
    assert urlsplit(response.headers["HX-Redirect"]).path == "/login"


def test_logged_out_poster_request_is_gated(anon_client: TestClient, session: Session):
    _make_user(session)
    assert anon_client.get("/posters/abc.jpg").status_code == 401


def test_session_for_a_deleted_user_is_logged_out(anon_client: TestClient, session: Session):
    user = _make_user(session)
    _make_user(session, "bob")
    _log_in(anon_client)
    session.delete(user)
    session.commit()

    response = anon_client.get("/wishlist", headers=HTML, follow_redirects=False)
    assert response.status_code == 303
    assert urlsplit(response.headers["location"]).path == "/login"


# --- login ---

def test_login_page_renders_the_form_with_next(anon_client: TestClient, session: Session):
    _make_user(session)
    response = anon_client.get("/login?next=/settings")
    assert response.status_code == 200
    assert 'name="username"' in response.text
    assert 'name="password"' in response.text
    assert 'name="next" value="/settings"' in response.text


def test_login_page_has_no_app_sidebar(anon_client: TestClient, session: Session):
    _make_user(session)
    assert 'id="nav-links"' not in anon_client.get("/login").text


def test_login_with_correct_credentials_redirects_to_next(anon_client: TestClient, session: Session):
    _make_user(session)
    response = _log_in(anon_client, next="/settings")
    assert response.status_code == 303
    assert response.headers["location"] == "/settings"
    assert anon_client.get("/settings", headers=HTML, follow_redirects=False).status_code == 200


def test_login_without_next_goes_to_the_wishlist(anon_client: TestClient, session: Session):
    _make_user(session)
    assert _log_in(anon_client).headers["location"] == "/wishlist"


def test_login_ignores_an_off_site_next(anon_client: TestClient, session: Session):
    _make_user(session)
    assert _log_in(anon_client, next="https://evil.example/").headers["location"] == "/wishlist"


def test_login_username_is_case_insensitive(anon_client: TestClient, session: Session):
    _make_user(session, "Alice")
    assert _log_in(anon_client, username="alice").status_code == 303


@pytest.mark.parametrize("username,password", [("alice", "wrong password"), ("nobody", "long enough")])
def test_login_with_bad_credentials_fails_with_the_same_message(
    anon_client: TestClient, session: Session, username, password
):
    """Same message for a wrong password and an unknown user, so the form
    doesn't reveal which usernames exist."""
    _make_user(session)
    response = _log_in(anon_client, username=username, password=password)
    assert response.status_code == 401
    assert "Invalid username or password" in response.text
    assert anon_client.get("/wishlist", headers=HTML, follow_redirects=False).status_code == 303


def test_login_is_rate_limited_after_repeated_failures(anon_client: TestClient, session: Session):
    _make_user(session)
    for _ in range(auth.login_limiter.max_failures):
        assert _log_in(anon_client, password="wrong password").status_code == 401

    blocked = _log_in(anon_client)  # even the right password, while blocked
    assert blocked.status_code == 429
    assert anon_client.get("/wishlist", headers=HTML, follow_redirects=False).status_code == 303


def test_successful_login_clears_earlier_failures(anon_client: TestClient, session: Session):
    _make_user(session)
    for _ in range(auth.login_limiter.max_failures - 1):
        _log_in(anon_client, password="wrong password")
    assert _log_in(anon_client).status_code == 303
    anon_client.post("/logout", follow_redirects=False)

    assert _log_in(anon_client, password="wrong password").status_code == 401
    assert _log_in(anon_client).status_code == 303


def test_login_page_redirects_when_already_logged_in(anon_client: TestClient, session: Session):
    _make_user(session)
    _log_in(anon_client)
    response = anon_client.get("/login?next=/library", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/library"


def test_session_cookie_is_httponly_samesite_lax_and_lasts_30_days(anon_client: TestClient, session: Session):
    _make_user(session)
    cookie = _log_in(anon_client).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert f"max-age={30 * 24 * 60 * 60}" in cookie


# --- logout ---

def test_logout_ends_the_session(anon_client: TestClient, session: Session):
    _make_user(session)
    _log_in(anon_client)

    response = anon_client.post("/logout", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert anon_client.get("/wishlist", headers=HTML, follow_redirects=False).status_code == 303


def test_pages_show_who_is_signed_in_and_a_logout_button(anon_client: TestClient, session: Session):
    _make_user(session)
    _log_in(anon_client)
    response = anon_client.get("/wishlist", headers=HTML)
    assert "alice" in response.text
    assert 'action="/logout"' in response.text


# --- cross-site request protection ---

def test_cross_origin_write_is_rejected(anon_client: TestClient, session: Session):
    _make_user(session)
    _log_in(anon_client)
    response = anon_client.post(
        "/ui/settings/jobs/backup_database/run", headers={"Origin": "http://evil.example"}
    )
    assert response.status_code == 403


def test_same_origin_write_is_allowed(anon_client: TestClient, session: Session, monkeypatch):
    from app import scheduler

    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", lambda: None)
    _make_user(session)
    _log_in(anon_client)
    response = anon_client.post(
        "/ui/settings/jobs/backup_database/run", headers={"Origin": "http://testserver"}
    )
    assert response.status_code == 200


def test_cross_origin_login_is_rejected(anon_client: TestClient, session: Session):
    """Login CSRF: a hostile page could otherwise log a visitor into an
    attacker-controlled account."""
    _make_user(session)
    response = anon_client.post(
        "/login",
        data={"username": "alice", "password": "long enough"},
        headers={"Origin": "http://evil.example"},
        follow_redirects=False,
    )
    assert response.status_code == 403


def test_cross_origin_check_falls_back_to_referer(anon_client: TestClient, session: Session):
    _make_user(session)
    _log_in(anon_client)
    response = anon_client.post(
        "/ui/settings/jobs/backup_database/run", headers={"Referer": "http://evil.example/page"}
    )
    assert response.status_code == 403


def test_same_origin_allowed_via_x_forwarded_host(anon_client: TestClient, session: Session, monkeypatch):
    """A reverse proxy that rewrites Host (e.g. Traefik/NPM in front of the
    container) means the request's Host header is internal, not the public
    name the browser's Origin actually names - X-Forwarded-Host covers that
    case instead of every proxied instance failing this check."""
    from app import scheduler

    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", lambda: None)
    _make_user(session)
    _log_in(anon_client)
    response = anon_client.post(
        "/ui/settings/jobs/backup_database/run",
        headers={"Origin": "https://wishlist.example.com", "X-Forwarded-Host": "wishlist.example.com"},
    )
    assert response.status_code == 200
