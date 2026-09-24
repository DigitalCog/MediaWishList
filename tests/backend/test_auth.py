"""
Tests for app/auth.py's building blocks (password hashing, user creation,
the login rate limiter, the persisted session secret, safe post-login
redirects) and app/reset_password.py's CLI. The HTTP-level gate and the
/setup, /login, /logout routes are in tests/web/test_auth_web.py.
"""
import pytest
from sqlmodel import Session, SQLModel, create_engine, select
from sqlmodel.pool import StaticPool

from app import auth, database, reset_password
from app.models import User


# --- password hashing ---

def test_hash_password_never_stores_the_plaintext():
    hashed = auth.hash_password("correct horse")
    assert hashed != "correct horse"
    assert hashed.startswith("$argon2")


def test_verify_password_accepts_the_right_password():
    assert auth.verify_password(auth.hash_password("correct horse"), "correct horse")


def test_verify_password_rejects_the_wrong_password():
    assert not auth.verify_password(auth.hash_password("correct horse"), "wrong horse")


def test_verify_password_rejects_a_user_with_no_password():
    """SSO-created accounts (TODO 76/77) will have no password hash at
    all - the password form must never let them in."""
    assert not auth.verify_password(None, "anything")


def test_verify_password_rejects_a_malformed_hash():
    assert not auth.verify_password("not-a-real-hash", "anything")


# --- user creation ---

def test_create_user_stores_a_hashed_password(session):
    user = auth.create_user(session, "alice", "long enough", is_admin=True)
    assert user.id is not None
    assert user.is_admin
    assert auth.verify_password(user.password_hash, "long enough")


def test_create_user_strips_the_username(session):
    assert auth.create_user(session, "  alice  ", "long enough").username == "alice"


def test_create_user_defaults_to_not_admin(session):
    assert not auth.create_user(session, "alice", "long enough").is_admin


def test_create_user_rejects_a_blank_username(session):
    with pytest.raises(ValueError):
        auth.create_user(session, "   ", "long enough")


def test_create_user_rejects_a_too_short_password(session):
    with pytest.raises(ValueError):
        auth.create_user(session, "alice", "short")


def test_create_user_rejects_a_duplicate_username_case_insensitively(session):
    auth.create_user(session, "Alice", "long enough")
    with pytest.raises(ValueError):
        auth.create_user(session, "alice", "long enough")


def test_user_count(session):
    assert auth.user_count(session) == 0
    auth.create_user(session, "alice", "long enough")
    assert auth.user_count(session) == 1


# --- authenticate ---

def test_authenticate_returns_the_user_for_correct_credentials(session):
    created = auth.create_user(session, "alice", "long enough")
    assert auth.authenticate(session, "alice", "long enough").id == created.id


def test_authenticate_matches_the_username_case_insensitively(session):
    created = auth.create_user(session, "Alice", "long enough")
    assert auth.authenticate(session, "ALICE", "long enough").id == created.id


def test_authenticate_returns_none_for_a_wrong_password(session):
    auth.create_user(session, "alice", "long enough")
    assert auth.authenticate(session, "alice", "wrong password") is None


def test_authenticate_returns_none_for_an_unknown_user(session):
    assert auth.authenticate(session, "nobody", "long enough") is None


# --- safe_next ---

@pytest.mark.parametrize("target", ["/settings", "/wishlist?sort=title", "/library"])
def test_safe_next_keeps_a_local_path(target):
    assert auth.safe_next(target) == target


@pytest.mark.parametrize(
    "target", [None, "", "https://evil.example/", "//evil.example/", "/\\evil.example", "javascript:alert(1)", "settings"]
)
def test_safe_next_falls_back_to_the_wishlist_for_anything_else(target):
    """An open redirect after login would let a crafted /login?next= link
    bounce a freshly-logged-in user to an attacker's site."""
    assert auth.safe_next(target) == "/wishlist"


# --- session secret ---

def test_session_secret_is_generated_once_and_persisted(tmp_path):
    first = auth.get_or_create_session_secret(tmp_path)
    second = auth.get_or_create_session_secret(tmp_path)
    assert first == second
    assert len(first) >= 32
    assert (tmp_path / auth.SESSION_SECRET_FILENAME).read_text().strip() == first


def test_session_secret_differs_per_data_dir(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert auth.get_or_create_session_secret(tmp_path / "a") != auth.get_or_create_session_secret(tmp_path / "b")


# --- login rate limiter ---

def test_rate_limiter_blocks_after_max_failures():
    limiter = auth.LoginRateLimiter(max_failures=3, window_seconds=60, clock=lambda: 1000.0)
    for _ in range(2):
        limiter.record_failure("1.2.3.4")
        assert not limiter.is_blocked("1.2.3.4")
    limiter.record_failure("1.2.3.4")
    assert limiter.is_blocked("1.2.3.4")


def test_rate_limiter_is_per_ip():
    limiter = auth.LoginRateLimiter(max_failures=1, window_seconds=60, clock=lambda: 1000.0)
    limiter.record_failure("1.2.3.4")
    assert limiter.is_blocked("1.2.3.4")
    assert not limiter.is_blocked("5.6.7.8")


def test_rate_limiter_forgets_failures_outside_the_window():
    now = [1000.0]
    limiter = auth.LoginRateLimiter(max_failures=1, window_seconds=60, clock=lambda: now[0])
    limiter.record_failure("1.2.3.4")
    assert limiter.is_blocked("1.2.3.4")
    now[0] += 61
    assert not limiter.is_blocked("1.2.3.4")


def test_rate_limiter_reset_clears_an_ip():
    limiter = auth.LoginRateLimiter(max_failures=1, window_seconds=60, clock=lambda: 1000.0)
    limiter.record_failure("1.2.3.4")
    limiter.reset("1.2.3.4")
    assert not limiter.is_blocked("1.2.3.4")


# --- reset_password CLI ---

@pytest.fixture
def cli_engine(monkeypatch):
    """app.reset_password opens its own Session(database.engine), like
    app.restore - point that at an in-memory DB."""
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(database, "engine", engine)
    return engine


def _answer_getpass(monkeypatch, *answers: str):
    replies = iter(answers)
    monkeypatch.setattr(reset_password.getpass, "getpass", lambda prompt="": next(replies))


def test_reset_password_sets_a_new_password(cli_engine, monkeypatch, capsys):
    with Session(cli_engine) as session:
        auth.create_user(session, "alice", "old password")
    _answer_getpass(monkeypatch, "new password", "new password")

    assert reset_password.main(["alice"]) == 0

    with Session(cli_engine) as session:
        user = session.exec(select(User)).one()
        assert auth.verify_password(user.password_hash, "new password")
        assert not auth.verify_password(user.password_hash, "old password")
    assert "alice" in capsys.readouterr().out


def test_reset_password_matches_the_username_case_insensitively(cli_engine, monkeypatch):
    with Session(cli_engine) as session:
        auth.create_user(session, "Alice", "old password")
    _answer_getpass(monkeypatch, "new password", "new password")

    assert reset_password.main(["alice"]) == 0


def test_reset_password_rejects_mismatched_passwords(cli_engine, monkeypatch):
    with Session(cli_engine) as session:
        auth.create_user(session, "alice", "old password")
    _answer_getpass(monkeypatch, "new password", "different password")

    assert reset_password.main(["alice"]) == 1

    with Session(cli_engine) as session:
        assert auth.verify_password(session.exec(select(User)).one().password_hash, "old password")


def test_reset_password_rejects_a_too_short_password(cli_engine, monkeypatch):
    with Session(cli_engine) as session:
        auth.create_user(session, "alice", "old password")
    _answer_getpass(monkeypatch, "short", "short")

    assert reset_password.main(["alice"]) == 1


def test_reset_password_lists_users_when_the_name_is_unknown(cli_engine, capsys):
    with Session(cli_engine) as session:
        auth.create_user(session, "alice", "old password")
        auth.create_user(session, "bob", "old password")

    assert reset_password.main(["carol"]) == 1
    out = capsys.readouterr().out
    assert "alice" in out and "bob" in out


def test_reset_password_points_to_setup_when_no_users_exist(cli_engine, capsys):
    assert reset_password.main(["alice"]) == 1
    assert "/setup" in capsys.readouterr().out


# --- admin role / user management ---

def test_admin_count(session):
    auth.create_user(session, "alice", "long enough", is_admin=True)
    auth.create_user(session, "bob", "long enough")
    assert auth.admin_count(session) == 1


def test_set_admin_promotes_and_demotes(session):
    auth.create_user(session, "alice", "long enough", is_admin=True)
    bob = auth.create_user(session, "bob", "long enough")

    auth.set_admin(session, bob, True)
    assert bob.is_admin
    auth.set_admin(session, bob, False)
    assert not bob.is_admin


def test_set_admin_refuses_to_demote_the_last_admin(session):
    alice = auth.create_user(session, "alice", "long enough", is_admin=True)
    auth.create_user(session, "bob", "long enough")

    with pytest.raises(ValueError):
        auth.set_admin(session, alice, False)
    assert alice.is_admin


def test_delete_user_removes_another_account(session):
    alice = auth.create_user(session, "alice", "long enough", is_admin=True)
    bob = auth.create_user(session, "bob", "long enough")

    auth.delete_user(session, bob, acting_user=alice)
    assert [u.username for u in session.exec(select(User)).all()] == ["alice"]


def test_delete_user_refuses_to_delete_yourself(session):
    alice = auth.create_user(session, "alice", "long enough", is_admin=True)
    auth.create_user(session, "bob", "long enough", is_admin=True)

    with pytest.raises(ValueError):
        auth.delete_user(session, alice, acting_user=alice)
    assert auth.user_count(session) == 2


def test_delete_user_refuses_to_delete_the_last_admin(session):
    alice = auth.create_user(session, "alice", "long enough", is_admin=True)
    # Not reachable through the UI (only admins can delete, and they can't
    # delete themselves), but the rule shouldn't depend on that.
    bob = auth.create_user(session, "bob", "long enough")

    with pytest.raises(ValueError):
        auth.delete_user(session, alice, acting_user=bob)


# --- passwords end other sessions ---

def test_set_password_bumps_the_session_version(session):
    alice = auth.create_user(session, "alice", "long enough")
    before = alice.session_version

    auth.set_password(session, alice, "a new password")
    assert alice.session_version == before + 1


def test_change_own_password_requires_the_current_password(session):
    alice = auth.create_user(session, "alice", "long enough")

    with pytest.raises(ValueError):
        auth.change_own_password(session, alice, "wrong current", "a new password")
    assert auth.verify_password(alice.password_hash, "long enough")


def test_change_own_password_sets_the_new_password(session):
    alice = auth.create_user(session, "alice", "long enough")

    auth.change_own_password(session, alice, "long enough", "a new password")
    assert auth.verify_password(alice.password_hash, "a new password")


def test_reset_password_cli_ends_existing_sessions(cli_engine, monkeypatch):
    with Session(cli_engine) as session:
        auth.create_user(session, "alice", "old password")
    _answer_getpass(monkeypatch, "new password", "new password")

    reset_password.main(["alice"])

    with Session(cli_engine) as session:
        assert session.exec(select(User)).one().session_version == 1
