"""
Shared pytest fixtures.

Tests run against an in-memory SQLite DB, injected via a dependency
override, so they never touch the real ./data (or /config) database file.

TODO 5: every test run emits two deprecation warnings from FastAPI/Starlette's
TestClient itself (not our code): its httpx-based transport ("deprecated,
install httpx2") and the anyio.abc.BlockingPortal alias. Revisit once
resolved upstream or an alternative test client is available.
"""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.database import get_session
from app.main import app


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
