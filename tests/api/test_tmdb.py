"""
Tests for the TMDB-backed endpoints. Outbound calls (httpx.get inside
app.tmdb) are monkeypatched so these never hit the real TMDB API.
"""
import logging

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import library, tmdb
from app.models import MediaItem


class FakeResponse:
    def __init__(self, status_code: int, json_data: dict):
        self.status_code = status_code
        self._json_data = json_data

    def json(self):
        return self._json_data

    def raise_for_status(self):
        pass


def test_search_tmdb_defaults_to_all_media_types(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [
        {"id": 693134, "title": "Dune: Part Two", "media_type": "movie"},
        {"id": 1396, "name": "Breaking Bad", "media_type": "tv"},
        {"id": 42, "name": "Someone Famous", "media_type": "person"},
    ]
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results}))

    response = client.get("/tmdb/search", params={"query": "Dune"})
    assert response.status_code == 200
    assert response.json() == results[:2]


def test_search_tmdb_movie_only(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [{"id": 693134, "title": "Dune: Part Two", "release_date": "2024-02-27"}]
    monkeypatch.setattr(
        tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results})
    )

    response = client.get("/tmdb/search", params={"query": "Dune", "media_type": "movie"})
    assert response.status_code == 200
    assert response.json() == [{**results[0], "media_type": "movie"}]


def test_search_tmdb_tv_only(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [{"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"}]
    monkeypatch.setattr(
        tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results})
    )

    response = client.get("/tmdb/search", params={"query": "Breaking Bad", "media_type": "tv"})
    assert response.status_code == 200
    assert response.json() == [{**results[0], "media_type": "tv"}]


def test_search_tmdb_rejects_invalid_media_type(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")

    response = client.get("/tmdb/search", params={"query": "Dune", "media_type": "bogus"})
    assert response.status_code == 422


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

    response = client.post("/media-items", json={"tmdb_id": 693134})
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

    first = client.post("/media-items", json={"tmdb_id": 693134})
    assert first.status_code == 201

    response = client.post("/media-items", json={"tmdb_id": 693134})
    assert response.status_code == 409
    assert len(client.get("/media-items").json()) == 1


def test_add_tv_from_tmdb_id(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {
        "id": 1396,
        "name": "Breaking Bad",
        "first_air_date": "2008-01-20",
        "poster_path": "/poster.jpg",
        "overview": "A chemistry teacher turns to crime...",
    }
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))

    response = client.post("/media-items", json={"tmdb_id": 1396, "media_type": "tv"})
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Breaking Bad"
    assert data["year"] == 2008
    assert data["tmdb_id"] == 1396
    assert data["media_type"] == "tv"
    assert data["poster_path"] == "/poster.jpg"
    assert data["overview"] == details["overview"]


def test_add_tv_rejects_duplicate_tmdb_id(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))

    first = client.post("/media-items", json={"tmdb_id": 1396, "media_type": "tv"})
    assert first.status_code == 201

    response = client.post("/media-items", json={"tmdb_id": 1396, "media_type": "tv"})
    assert response.status_code == 409


class FakeLibraryClient:
    def __init__(self, has_it: bool):
        self.has_it = has_it
        self.calls = []

    def has_item(self, *, tmdb_id, title, year, media_type) -> bool:
        self.calls.append({"tmdb_id": tmdb_id, "title": title, "year": year, "media_type": media_type})
        return self.has_it


def test_add_movie_checks_library_immediately_and_sets_in_library_true(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 693134, "title": "Dune: Part Two", "release_date": "2024-02-27"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))
    client_fake = FakeLibraryClient(has_it=True)
    monkeypatch.setattr(library, "get_configured_clients", lambda: [client_fake])

    response = client.post("/media-items", json={"tmdb_id": 693134})
    assert response.status_code == 201
    assert response.json()["in_library"] is True
    assert client_fake.calls == [
        {"tmdb_id": 693134, "title": "Dune: Part Two", "year": 2024, "media_type": "movie"}
    ]


def test_add_movie_sets_in_library_false_when_not_found_in_any_configured_client(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 693134, "title": "Dune: Part Two", "release_date": "2024-02-27"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))
    monkeypatch.setattr(library, "get_configured_clients", lambda: [FakeLibraryClient(has_it=False)])

    response = client.post("/media-items", json={"tmdb_id": 693134})
    assert response.json()["in_library"] is False


def test_add_movie_sets_in_library_false_when_no_clients_configured(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 693134, "title": "Dune: Part Two", "release_date": "2024-02-27"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))
    monkeypatch.setattr(library, "get_configured_clients", lambda: [])

    response = client.post("/media-items", json={"tmdb_id": 693134})
    assert response.json()["in_library"] is False


def test_add_tv_checks_library_with_tv_media_type(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))
    client_fake = FakeLibraryClient(has_it=True)
    monkeypatch.setattr(library, "get_configured_clients", lambda: [client_fake])

    response = client.post("/media-items", json={"tmdb_id": 1396, "media_type": "tv"})
    assert response.json()["in_library"] is True
    assert client_fake.calls == [
        {"tmdb_id": 1396, "title": "Breaking Bad", "year": 2008, "media_type": "tv"}
    ]


def test_add_movie_and_tv_with_same_tmdb_id_can_coexist(client: TestClient, monkeypatch):
    """TMDB movie and TV ids are separate namespaces - a movie and a TV
    series can share the same numeric id without being the same title."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(
        tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"id": 1396, "title": "Movie With Shared Id"})
    )
    movie_response = client.post("/media-items", json={"tmdb_id": 1396})
    assert movie_response.status_code == 201

    monkeypatch.setattr(
        tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"id": 1396, "name": "Breaking Bad"})
    )
    tv_response = client.post("/media-items", json={"tmdb_id": 1396, "media_type": "tv"})
    assert tv_response.status_code == 201

    assert len(client.get("/media-items").json()) == 2


def test_add_media_item_rejects_invalid_media_type(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")

    response = client.post("/media-items", json={"tmdb_id": 1, "media_type": "bogus"})
    assert response.status_code == 422


def test_add_movie_tmdb_not_found(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(404, {}))

    response = client.post("/media-items", json={"tmdb_id": 999999999})
    assert response.status_code == 404


def test_add_movie_requires_tmdb_id(client: TestClient):
    response = client.post("/media-items", json={})
    assert response.status_code == 422


def test_resync_movie_pulls_latest_tmdb_data(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    original = {
        "id": 693134,
        "title": "Dune: Part Two",
        "release_date": "2024-02-27",
        "poster_path": "/old-poster.jpg",
        "overview": "Old overview.",
    }
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, original))
    created = client.post("/media-items", json={"tmdb_id": 693134}).json()

    corrected = {
        "id": 693134,
        "title": "Dune: Part Two (Corrected)",
        "release_date": "2024-03-01",
        "poster_path": "/new-poster.jpg",
        "overview": "Corrected overview.",
    }
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, corrected))

    response = client.patch(f"/media-items/{created['id']}")
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Dune: Part Two (Corrected)"
    assert data["year"] == 2024
    assert data["poster_path"] == "/new-poster.jpg"
    assert data["overview"] == "Corrected overview."


def test_resync_tv_pulls_latest_tmdb_data(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(
        tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"})
    )
    created = client.post("/media-items", json={"tmdb_id": 1396, "media_type": "tv"}).json()

    monkeypatch.setattr(
        tmdb.httpx,
        "get",
        lambda *a, **k: FakeResponse(200, {"id": 1396, "name": "Breaking Bad (Remastered)", "first_air_date": "2009-01-01"}),
    )

    response = client.patch(f"/media-items/{created['id']}")
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Breaking Bad (Remastered)"
    assert data["year"] == 2009


def test_resync_movie_not_found(client: TestClient):
    response = client.patch("/media-items/999")
    assert response.status_code == 404


def test_resync_movie_without_tmdb_id_rejected(client: TestClient, session):
    # Every movie added through the API now requires a tmdb_id, so a
    # tmdb_id-less entry (e.g. legacy data) is inserted directly here.
    item = MediaItem(title="No TMDB Link")
    session.add(item)
    session.commit()
    session.refresh(item)

    response = client.patch(f"/media-items/{item.id}")
    assert response.status_code == 400


def test_get_watch_providers_returns_us_region(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    response_data = {
        "results": {
            "US": {"flatrate": [{"provider_name": "Netflix"}], "link": "https://tmdb.org/watch"},
            "GB": {"flatrate": [{"provider_name": "Some Other Service"}]},
        }
    }
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, response_data))

    providers = tmdb.get_watch_providers(693134)
    assert providers == {"flatrate": [{"provider_name": "Netflix"}], "link": "https://tmdb.org/watch"}


def test_get_watch_providers_returns_empty_when_no_us_region(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": {}}))

    assert tmdb.get_watch_providers(693134) == {}


def test_search_tv(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [{"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"}]
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results}))

    assert tmdb.search_tv("Breaking Bad") == results


def test_get_tv(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    details = {"id": 1396, "name": "Breaking Bad", "first_air_date": "2008-01-20"}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))

    assert tmdb.get_tv(1396) == details


def test_get_tv_not_found(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(404, {}))

    with pytest.raises(HTTPException) as exc_info:
        tmdb.get_tv(999999999)
    assert exc_info.value.status_code == 404


def test_get_tv_watch_providers_returns_us_region(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    response_data = {
        "results": {
            "US": {"flatrate": [{"provider_name": "Netflix"}], "link": "https://tmdb.org/watch"},
            "GB": {"flatrate": [{"provider_name": "Some Other Service"}]},
        }
    }
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, response_data))

    providers = tmdb.get_tv_watch_providers(1396)
    assert providers == {"flatrate": [{"provider_name": "Netflix"}], "link": "https://tmdb.org/watch"}


def test_get_tv_watch_providers_returns_empty_when_no_us_region(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": {}}))

    assert tmdb.get_tv_watch_providers(1396) == {}


def test_search_multi_returns_raw_tmdb_results(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [
        {"id": 693134, "title": "Dune: Part Two", "media_type": "movie"},
        {"id": 1396, "name": "Breaking Bad", "media_type": "tv"},
        {"id": 42, "name": "Someone Famous", "media_type": "person"},
    ]
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results}))

    assert tmdb.search_multi("dune") == results


def test_search_movie_only_tags_each_result_media_type_movie(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [{"id": 693134, "title": "Dune: Part Two"}]
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results}))

    assert tmdb.search("dune", media_type="movie") == [{"id": 693134, "title": "Dune: Part Two", "media_type": "movie"}]


def test_search_tv_only_tags_each_result_media_type_tv(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [{"id": 1396, "name": "Breaking Bad"}]
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results}))

    assert tmdb.search("breaking bad", media_type="tv") == [{"id": 1396, "name": "Breaking Bad", "media_type": "tv"}]


def test_search_all_uses_search_multi_and_drops_people(monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    results = [
        {"id": 693134, "title": "Dune: Part Two", "media_type": "movie"},
        {"id": 1396, "name": "Breaking Bad", "media_type": "tv"},
        {"id": 42, "name": "Someone Famous", "media_type": "person"},
    ]
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"results": results}))

    assert tmdb.search("dune") == results[:2]


def test_tmdb_connection_failure_is_logged_and_returns_502(client: TestClient, monkeypatch, caplog):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")

    def raise_connect_error(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(tmdb.httpx, "get", raise_connect_error)

    with caplog.at_level(logging.ERROR):
        response = client.get("/tmdb/search", params={"query": "Dune"})

    assert response.status_code == 502
    assert any("TMDB request" in record.message for record in caplog.records)
