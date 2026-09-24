"""
Shared pytest fixtures.

Tests run against an in-memory SQLite DB, injected via a dependency
override, so they never touch the real ./data (or /config) database file.
"""
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from argon2 import PasswordHasher
from fastapi import Request
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app import auth, database, library, main as main_module, scheduler, web
from app.database import get_session
from app.main import app
from app.models import User


@pytest.fixture(autouse=True)
def _no_real_library_clients(monkeypatch):
    """Tests must never depend on a real Plex/Jellyfin server being
    reachable - .env commonly holds real PLEX_HOST/PLEX_TOKEN for local
    manual testing (see app/plex.py), and library.get_configured_clients()
    reads them directly, so without this every test that adds a wishlist
    item would otherwise try to hit that real server. Also blanks
    library.PLEX_URL/PLEX_TOKEN directly so library.is_plex_configured()
    defaults to False too - a separate module-level binding from
    get_configured_clients() itself, so needs its own patch (same reason
    live_server below separately blanks web.PLEX_URL/PLEX_TOKEN). Tests
    that actually exercise library-check behavior override these
    themselves via their own monkeypatch.setattr(library, ...)."""
    monkeypatch.setattr(library, "get_configured_clients", lambda: [])
    monkeypatch.setattr(library, "PLEX_URL", None)
    monkeypatch.setattr(library, "PLEX_TOKEN", None)


@pytest.fixture(name="session")
def session_fixture():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture(autouse=True)
def _fast_auth(monkeypatch):
    """argon2's default cost is deliberately slow (tens of ms per hash) -
    fine for a real login, wasteful across a test suite. Also resets the
    in-memory login rate limiter so failed attempts never leak between
    tests."""
    monkeypatch.setattr(auth, "password_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
    auth.login_limiter.clear()


def _log_in_as(user: User):
    """Stand-in for auth.require_user: every request is authenticated as
    user, the same way the real gate would after a login."""

    def require_user_override(request: Request) -> User:
        request.state.user = user
        return user

    return require_user_override


@pytest.fixture(name="client")
def client_fixture(session: Session):
    """Logged in as an admin, so tests of the app's own behavior don't all
    have to log in first - the auth gate itself is tested through
    anon_client below."""
    user = User(username="tester", is_admin=True)
    session.add(user)
    session.commit()

    def get_session_override():
        return session

    app.dependency_overrides[get_session] = get_session_override
    app.dependency_overrides[auth.require_user] = _log_in_as(user)
    # Not used as a context manager, so FastAPI's lifespan (and its call to
    # init_db against the real database) never runs.
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture(name="member_client")
def member_client_fixture(session: Session):
    """Like client, but logged in as a regular (non-admin) user - for
    checking what admin-only pages and actions refuse."""
    user = User(username="member", is_admin=False)
    session.add(user)
    session.commit()

    def get_session_override():
        return session

    app.dependency_overrides[get_session] = get_session_override
    app.dependency_overrides[auth.require_user] = _log_in_as(user)
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture(name="anon_client")
def anon_client_fixture(session: Session):
    """Same in-memory DB as client, but not logged in and with the real
    auth.require_user gate in place - no users exist until a test creates
    one."""

    def get_session_override():
        return session

    app.dependency_overrides[get_session] = get_session_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_server(tmp_path, monkeypatch):
    """Runs the real app on a real TCP port against an isolated temp SQLite
    DB, for Playwright browser tests - unlike the client fixture above,
    a real browser can't be driven by TestClient's in-process ASGI
    transport, so this needs an actual HTTP server and (unlike the client
    fixture) the app's real lifespan (migrations, scheduler, posters dir)
    does run.

    database.engine/main.engine/scheduler.engine are three separate names
    each bound via `from app.database import engine` at their own module's
    import time - each needs patching individually; patching database.engine
    alone leaves the other two pointing at the original real engine.

    Also blanks web.PLEX_URL/PLEX_TOKEN: unlike client_fixture's tests, this
    fixture runs the app's real lifespan and a real browser really loads
    /settings, whose Plex status indicator (hx-trigger="load") would
    otherwise fire a live request against whatever real Plex server .env
    happens to have configured on the machine running the tests - the
    same real-server risk _no_real_library_clients guards against for
    library.get_configured_clients(), just via a different code path
    (app.web reads PLEX_URL/TOKEN directly, not through that function).

    Logged in the same way as client_fixture (auth.require_user
    overridden), since these browser tests exercise the app's pages, not
    the login flow."""
    temp_engine = create_engine(
        f"sqlite:///{tmp_path / 'e2e.db'}", connect_args={"check_same_thread": False}
    )
    monkeypatch.setattr(database, "engine", temp_engine)
    monkeypatch.setattr(main_module, "engine", temp_engine)
    monkeypatch.setattr(scheduler, "engine", temp_engine)
    monkeypatch.setattr(web, "PLEX_URL", None)
    monkeypatch.setattr(web, "PLEX_TOKEN", None)
    app.dependency_overrides[auth.require_user] = _log_in_as(User(id=1, username="e2e", is_admin=True))

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            httpx.get(f"{base_url}/health", timeout=0.5)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        raise RuntimeError("live_server did not start listening in time")

    yield base_url

    server.should_exit = True
    thread.join(timeout=10)
    app.dependency_overrides.pop(auth.require_user, None)
