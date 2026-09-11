"""
Shared pytest fixtures.

Tests run against an in-memory SQLite DB, injected via a dependency
override, so they never touch the real ./data (or /config) database file.

TODO 5: every test run still emits one deprecation warning from Starlette's
TestClient itself (not our code): its testclient.py references the
anyio.abc.BlockingPortal alias directly at module level. Confirmed still
present as of Starlette 1.6.0 (the latest release); revisit once fixed
upstream or an alternative test client is available. (The other warning
this used to cover, TestClient preferring httpx2 over httpx, is resolved —
httpx2 is now a dev dependency.)
"""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app import library
from app.database import get_session
from app.main import app


@pytest.fixture(autouse=True)
def _no_real_library_clients(monkeypatch):
    """Tests must never depend on a real Plex/Jellyfin server being
    reachable - .env commonly holds real PLEX_HOST/PLEX_TOKEN for local
    manual testing (see app/plex.py), and library.get_configured_clients()
    reads them directly, so without this every test that adds a wishlist
    item would otherwise try to hit that real server. Tests that actually
    exercise library-check behavior override this themselves via their own
    monkeypatch.setattr(library, "get_configured_clients", ...)."""
    monkeypatch.setattr(library, "get_configured_clients", lambda: [])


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


@pytest.fixture(name="client")
def client_fixture(session: Session):
    def get_session_override():
        return session

    app.dependency_overrides[get_session] = get_session_override
    # Not used as a context manager, so FastAPI's lifespan (and its call to
    # init_db against the real database) never runs.
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()
