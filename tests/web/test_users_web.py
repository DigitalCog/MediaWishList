"""
Tests for the admin role (admin-only Settings and user management) and the
/account page, where any user changes their own password. client is an
admin, member_client a regular user; the session-ending tests go through
anon_client and real logins, since they depend on the real session cookie.
"""
import re

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import auth, scheduler
from app.main import app
from app.models import User

HTML = {"Accept": "text/html,application/xhtml+xml"}


def _user(session: Session, username: str) -> User:
    session.expire_all()
    return session.exec(select(User).where(User.username == username)).one()


def _users_section(html: str) -> str:
    match = re.search(r'<section id="users-section".*?</section>', html, re.S)
    assert match is not None
    return match.group(0)


# --- admin-only ---

def test_member_gets_403_for_the_settings_page(member_client: TestClient):
    response = member_client.get("/settings", headers=HTML)
    assert response.status_code == 403
    assert "admin" in response.text.lower()


def test_member_cannot_save_settings(member_client: TestClient):
    assert member_client.post("/ui/settings", data={"theme": "dark"}).status_code == 403


def test_member_cannot_run_a_job(member_client: TestClient, monkeypatch):
    calls = []
    monkeypatch.setitem(scheduler.JOB_FUNCTIONS, "backup_database", lambda: calls.append("ran"))
    assert member_client.post("/ui/settings/jobs/backup_database/run").status_code == 403
    assert calls == []


def test_member_cannot_check_plex_status(member_client: TestClient):
    assert member_client.get("/ui/settings/plex-status").status_code == 403


def test_member_cannot_manage_users(member_client: TestClient, session: Session):
    other = auth.create_user(session, "other", "long enough")
    assert member_client.post("/ui/users", data={"username": "x", "password": "long enough"}).status_code == 403
    assert member_client.post(f"/ui/users/{other.id}/admin", data={"is_admin": "true"}).status_code == 403
    assert member_client.post(f"/ui/users/{other.id}/password", data={"password": "long enough"}).status_code == 403
    assert member_client.delete(f"/ui/users/{other.id}").status_code == 403
    assert not _user(session, "other").is_admin


def test_member_can_still_use_the_list(member_client: TestClient):
    assert member_client.get("/wishlist", headers=HTML).status_code == 200
    assert member_client.get("/library", headers=HTML).status_code == 200
    assert member_client.get("/search", headers=HTML).status_code == 200


def test_sidebar_hides_settings_from_members(member_client: TestClient):
    assert 'href="/settings"' not in member_client.get("/wishlist", headers=HTML).text


def test_sidebar_shows_settings_to_admins(client: TestClient):
    assert 'href="/settings"' in client.get("/wishlist", headers=HTML).text


def test_sidebar_username_links_to_account(member_client: TestClient):
    assert 'href="/account"' in member_client.get("/wishlist", headers=HTML).text


# --- users section on Settings ---

def test_settings_lists_users_with_admin_badge_and_you_marker(client: TestClient, session: Session):
    auth.create_user(session, "bob", "long enough")
    section = _users_section(client.get("/settings").text)
    assert "tester" in section and "bob" in section
    assert "Admin" in section
    assert "(you)" in section


def test_add_user(client: TestClient, session: Session):
    response = client.post("/ui/users", data={"username": "bob", "password": "long enough"})
    assert response.status_code == 200
    assert "bob" in _users_section(response.text)
    bob = _user(session, "bob")
    assert not bob.is_admin
    assert auth.verify_password(bob.password_hash, "long enough")


def test_add_user_as_admin(client: TestClient, session: Session):
    client.post("/ui/users", data={"username": "bob", "password": "long enough", "is_admin": "true"})
    assert _user(session, "bob").is_admin


def test_add_user_shows_an_error_for_a_taken_username(client: TestClient, session: Session):
    auth.create_user(session, "bob", "long enough")
    response = client.post("/ui/users", data={"username": "BOB", "password": "long enough"})
    # 200 so htmx swaps the section in and shows the message.
    assert response.status_code == 200
    assert "already taken" in _users_section(response.text)
    assert auth.user_count(session) == 2


def test_add_user_shows_an_error_for_a_short_password(client: TestClient, session: Session):
    response = client.post("/ui/users", data={"username": "bob", "password": "short"})
    assert "at least" in _users_section(response.text)
    assert auth.find_user(session, "bob") is None


def test_promote_and_demote_a_user(client: TestClient, session: Session):
    bob = auth.create_user(session, "bob", "long enough")

    client.post(f"/ui/users/{bob.id}/admin", data={"is_admin": "true"})
    assert _user(session, "bob").is_admin
    client.post(f"/ui/users/{bob.id}/admin", data={"is_admin": "false"})
    assert not _user(session, "bob").is_admin


def test_demoting_the_last_admin_shows_an_error(client: TestClient, session: Session):
    me = _user(session, "tester")
    response = client.post(f"/ui/users/{me.id}/admin", data={"is_admin": "false"})
    assert "at least one admin" in _users_section(response.text)
    assert _user(session, "tester").is_admin


def test_delete_a_user(client: TestClient, session: Session):
    bob = auth.create_user(session, "bob", "long enough")
    response = client.delete(f"/ui/users/{bob.id}")
    assert response.status_code == 200
    assert "<strong>bob</strong>" not in _users_section(response.text)
    assert auth.find_user(session, "bob") is None


def test_cannot_delete_yourself(client: TestClient, session: Session):
    me = _user(session, "tester")
    response = client.delete(f"/ui/users/{me.id}")
    assert "your own account" in _users_section(response.text)
    assert auth.find_user(session, "tester") is not None


def test_no_delete_button_for_your_own_row(client: TestClient, session: Session):
    me = _user(session, "tester")
    bob = auth.create_user(session, "bob", "long enough")
    section = _users_section(client.get("/settings").text)
    assert f'hx-delete="/ui/users/{bob.id}"' in section
    assert f'hx-delete="/ui/users/{me.id}"' not in section


def test_admin_sets_another_users_password(client: TestClient, session: Session):
    bob = auth.create_user(session, "bob", "long enough")
    response = client.post(f"/ui/users/{bob.id}/password", data={"password": "brand new pw"})
    assert response.status_code == 200
    assert auth.verify_password(_user(session, "bob").password_hash, "brand new pw")


def test_admin_set_password_rejects_a_short_password(client: TestClient, session: Session):
    bob = auth.create_user(session, "bob", "long enough")
    response = client.post(f"/ui/users/{bob.id}/password", data={"password": "short"})
    assert "at least" in _users_section(response.text)
    assert auth.verify_password(_user(session, "bob").password_hash, "long enough")


def test_user_actions_404_for_an_unknown_user(client: TestClient):
    assert client.post("/ui/users/999/admin", data={"is_admin": "true"}).status_code == 404
    assert client.post("/ui/users/999/password", data={"password": "long enough"}).status_code == 404
    assert client.delete("/ui/users/999").status_code == 404


# --- /account ---

def test_account_page_renders_the_change_password_form(member_client: TestClient):
    response = member_client.get("/account", headers=HTML)
    assert response.status_code == 200
    for field in ("current_password", "new_password", "new_password_confirm"):
        assert f'name="{field}"' in response.text


def test_change_password_rejects_a_wrong_current_password(member_client: TestClient, session: Session):
    auth.set_password(session, _user(session, "member"), "long enough")
    response = member_client.post(
        "/account/password",
        data={"current_password": "wrong one", "new_password": "a new password", "new_password_confirm": "a new password"},
    )
    assert response.status_code == 400
    assert "incorrect" in response.text
    assert auth.verify_password(_user(session, "member").password_hash, "long enough")


def test_change_password_rejects_mismatched_new_passwords(member_client: TestClient, session: Session):
    auth.set_password(session, _user(session, "member"), "long enough")
    response = member_client.post(
        "/account/password",
        data={"current_password": "long enough", "new_password": "a new password", "new_password_confirm": "different pw"},
    )
    assert response.status_code == 400
    assert "match" in response.text


def test_change_password_succeeds(member_client: TestClient, session: Session):
    auth.set_password(session, _user(session, "member"), "long enough")
    response = member_client.post(
        "/account/password",
        data={"current_password": "long enough", "new_password": "a new password", "new_password_confirm": "a new password"},
    )
    assert response.status_code == 200
    assert "Password changed" in response.text
    assert auth.verify_password(_user(session, "member").password_hash, "a new password")


# --- changing a password ends other sessions ---

def _log_in(client: TestClient, username: str, password: str):
    response = client.post("/login", data={"username": username, "password": password}, follow_redirects=False)
    assert response.status_code == 303


def _is_logged_in(client: TestClient) -> bool:
    return client.get("/wishlist", headers=HTML, follow_redirects=False).status_code == 200


def test_changing_your_password_ends_your_other_sessions_but_keeps_this_one(anon_client: TestClient, session: Session):
    auth.create_user(session, "alice", "long enough", is_admin=True)
    other_device = TestClient(app)
    _log_in(anon_client, "alice", "long enough")
    _log_in(other_device, "alice", "long enough")

    anon_client.post(
        "/account/password",
        data={"current_password": "long enough", "new_password": "a new password", "new_password_confirm": "a new password"},
    )

    assert _is_logged_in(anon_client)
    assert not _is_logged_in(other_device)


def test_admin_setting_a_password_signs_that_user_out(anon_client: TestClient, session: Session):
    auth.create_user(session, "alice", "long enough", is_admin=True)
    bob = auth.create_user(session, "bob", "long enough")
    bobs_browser = TestClient(app)
    _log_in(anon_client, "alice", "long enough")
    _log_in(bobs_browser, "bob", "long enough")

    anon_client.post(f"/ui/users/{bob.id}/password", data={"password": "brand new pw"})

    assert not _is_logged_in(bobs_browser)
    assert _is_logged_in(anon_client)


def test_demoted_admin_loses_settings_access_immediately(anon_client: TestClient, session: Session):
    auth.create_user(session, "alice", "long enough", is_admin=True)
    bob = auth.create_user(session, "bob", "long enough", is_admin=True)
    bobs_browser = TestClient(app)
    _log_in(anon_client, "alice", "long enough")
    _log_in(bobs_browser, "bob", "long enough")
    assert bobs_browser.get("/settings", headers=HTML).status_code == 200

    anon_client.post(f"/ui/users/{bob.id}/admin", data={"is_admin": "false"})

    assert bobs_browser.get("/settings", headers=HTML).status_code == 403
