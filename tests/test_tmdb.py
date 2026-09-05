"""
Tests for the TMDB-backed endpoints. Outbound calls (httpx.get inside
app.tmdb) are monkeypatched so these never hit the real TMDB API.
"""
from fastapi.testclient import TestClient

from app import tmdb


class FakeResponse:
    def __init__(self, status_code: int, json_data: dict):
        self.status_code = status_code
        self._json_data = json_data

    def json(self):
        return self._json_data

    def raise_for_status(self):
        pass


def test_search_tmdb(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [{"id": 693134, "title": "Dune: Part Two", "release_date": "2024-02-27"}]
    monkeypatch.setattr(
        tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results})
    )

    response = client.get("/tmdb/search", params={"query": "Dune"})
    assert response.status_code == 200
    assert response.json() == results


def test_search_tmdb_without_api_key(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", None)

    response = client.get("/tmdb/search", params={"query": "Dune"})
    assert response.status_code == 500


def test_add_movie_from_tmdb_id(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {
        "id": 693134,
        "title": "Dune: Part Two",
        "release_date": "2024-02-27",
        "poster_path": "/poster.jpg",
        "overview": "Paul Atreides unites with Chani...",
    }
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))

    response = client.post("/movies", json={"tmdb_id": 693134})
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Dune: Part Two"
    assert data["year"] == 2024
    assert data["tmdb_id"] == 693134
    assert data["poster_path"] == "/poster.jpg"
    assert data["overview"] == details["overview"]


def test_add_movie_rejects_duplicate_tmdb_id(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 693134, "title": "Dune: Part Two", "release_date": "2024-02-27"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))

    first = client.post("/movies", json={"tmdb_id": 693134})
    assert first.status_code == 201

    response = client.post("/movies", json={"tmdb_id": 693134})
    assert response.status_code == 409
    assert len(client.get("/movies").json()) == 1


def test_add_movie_tmdb_not_found(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(404, {}))

    response = client.post("/movies", json={"tmdb_id": 999999999})
    assert response.status_code == 404


def test_add_movie_requires_title_or_tmdb_id(client: TestClient):
    response = client.post("/movies", json={})
    assert response.status_code == 422
