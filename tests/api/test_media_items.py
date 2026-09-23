import pytest
from fastapi.testclient import TestClient

from app import services, tmdb
from app.models import MediaItem


class FakeResponse:
    def __init__(self, status_code: int, json_data: dict):
        self.status_code = status_code
        self._json_data = json_data

    def json(self):
        return self._json_data

    def raise_for_status(self):
        pass


def _add_movie(
    client: TestClient,
    monkeypatch,
    *,
    tmdb_id: int,
    title: str,
    year: int | None = None,
    vote_average: float | None = None,
):
    """Creates a movie via the JSON API's tmdb_id path, standing in for
    fixture data in tests that aren't themselves about TMDB response
    mapping (that's covered by tests/api/test_tmdb.py)."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    release_date = f"{year}-01-01" if year else ""
    details = {"id": tmdb_id, "title": title, "release_date": release_date, "vote_average": vote_average}
    monkeypatch.setattr(tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, details))
    return client.post("/media-items", json={"tmdb_id": tmdb_id})


def test_health_check(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_media_items_empty(client: TestClient):
    response = client.get("/media-items")
    assert response.status_code == 200
    assert response.json() == []


def test_media_item_added_at_default_is_timezone_aware():
    """SQLite itself has no timezone-aware datetime type, so this stays a
    round-trip-free unit test of the model's default_factory rather than
    an API-level assertion (the value loses tzinfo once stored/reloaded)."""
    item = MediaItem(title="Dune")
    assert item.added_at.tzinfo is not None


def test_media_item_media_type_defaults_to_movie():
    assert MediaItem(title="Dune").media_type == "movie"


def test_media_item_media_formats_defaults_to_empty_list():
    assert MediaItem(title="Dune").media_formats == []


def test_media_item_owned_and_in_library_default_to_false(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    assert created["owned"] is False
    assert created["in_library"] is False


def test_media_item_added_via_api_has_media_type_movie(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    assert created["media_type"] == "movie"


def test_set_owned_updates_media_item(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()

    response = client.patch(f"/media-items/{created['id']}/owned", json={"owned": True})
    assert response.status_code == 200
    assert response.json()["owned"] is True

    unset = client.patch(f"/media-items/{created['id']}/owned", json={"owned": False})
    assert unset.json()["owned"] is False


def test_set_owned_not_found(client: TestClient):
    response = client.patch("/media-items/999/owned", json={"owned": True})
    assert response.status_code == 404


def test_set_owned_requires_boolean_body(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()

    response = client.patch(f"/media-items/{created['id']}/owned", json={})
    assert response.status_code == 422


def test_media_item_added_via_api_has_no_media_formats(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    assert created["media_formats"] == []


def test_set_media_formats_requires_owned_item(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()

    response = client.patch(f"/media-items/{created['id']}/media-formats", json={"media_formats": ["Blu-ray"]})
    assert response.status_code == 422
    assert client.get(f"/media-items/{created['id']}").json()["media_formats"] == []


def test_set_media_formats_updates_owned_media_item(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    client.patch(f"/media-items/{created['id']}/owned", json={"owned": True})

    response = client.patch(f"/media-items/{created['id']}/media-formats", json={"media_formats": ["Blu-ray"]})
    assert response.status_code == 200
    assert response.json()["media_formats"] == ["Blu-ray"]


def test_set_media_formats_allows_multiple_values(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    client.patch(f"/media-items/{created['id']}/owned", json={"owned": True})

    response = client.patch(
        f"/media-items/{created['id']}/media-formats", json={"media_formats": ["Blu-ray", "DVD", "mp3 (other)"]}
    )
    assert response.status_code == 200
    assert response.json()["media_formats"] == ["Blu-ray", "DVD", "mp3 (other)"]


def test_set_media_formats_can_clear_to_empty_while_owned(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    client.patch(f"/media-items/{created['id']}/owned", json={"owned": True})
    client.patch(f"/media-items/{created['id']}/media-formats", json={"media_formats": ["DVD"]})

    response = client.patch(f"/media-items/{created['id']}/media-formats", json={"media_formats": []})
    assert response.status_code == 200
    assert response.json()["media_formats"] == []


def test_unmarking_owned_clears_media_formats(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    client.patch(f"/media-items/{created['id']}/owned", json={"owned": True})
    client.patch(f"/media-items/{created['id']}/media-formats", json={"media_formats": ["DVD"]})

    response = client.patch(f"/media-items/{created['id']}/owned", json={"owned": False})
    assert response.status_code == 200
    assert response.json()["media_formats"] == []


def test_set_media_formats_not_found(client: TestClient):
    response = client.patch("/media-items/999/media-formats", json={"media_formats": ["Digital"]})
    assert response.status_code == 404


def test_set_media_formats_requires_media_formats_key(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()

    response = client.patch(f"/media-items/{created['id']}/media-formats", json={})
    assert response.status_code == 422


def test_get_watch_providers(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=693134, title="Dune").json()

    monkeypatch.setattr(
        tmdb.httpx,
        "get",
        lambda *a, **k: FakeResponse(200, {"results": {"US": {"flatrate": [{"provider_name": "Netflix"}]}}}),
    )

    response = client.get(f"/media-items/{created['id']}/watch-providers")
    assert response.status_code == 200
    assert response.json() == {"flatrate": [{"provider_name": "Netflix"}]}


def test_get_watch_providers_for_tv_item(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(
        tmdb.httpx, "get", lambda *a, **k: FakeResponse(200, {"id": 1396, "name": "Breaking Bad"})
    )
    created = client.post("/media-items", json={"tmdb_id": 1396, "media_type": "tv"}).json()

    monkeypatch.setattr(
        tmdb.httpx,
        "get",
        lambda *a, **k: FakeResponse(200, {"results": {"US": {"flatrate": [{"provider_name": "Netflix"}]}}}),
    )

    response = client.get(f"/media-items/{created['id']}/watch-providers")
    assert response.status_code == 200
    assert response.json() == {"flatrate": [{"provider_name": "Netflix"}]}


def test_get_watch_providers_item_without_tmdb_id_returns_empty(client: TestClient, session):
    item = MediaItem(title="No TMDB Link")
    session.add(item)
    session.commit()
    session.refresh(item)

    response = client.get(f"/media-items/{item.id}/watch-providers")
    assert response.status_code == 200
    assert response.json() == {}


def test_get_watch_providers_not_found(client: TestClient):
    response = client.get("/media-items/999/watch-providers")
    assert response.status_code == 404


def test_list_media_items_returns_newest_first(client: TestClient, monkeypatch):
    _add_movie(client, monkeypatch, tmdb_id=1, title="First")
    _add_movie(client, monkeypatch, tmdb_id=2, title="Second")

    titles = [item["title"] for item in client.get("/media-items").json()]
    assert titles == ["Second", "First"]


def test_list_media_items_sort_by_title(client: TestClient, session, monkeypatch):
    _add_movie(client, monkeypatch, tmdb_id=1, title="Zebra")
    _add_movie(client, monkeypatch, tmdb_id=2, title="Apple")

    titles = [m.title for m in services.list_media_items(session, sort="title")]
    assert titles == ["Apple", "Zebra"]


def test_list_media_items_sort_by_year(client: TestClient, session, monkeypatch):
    _add_movie(client, monkeypatch, tmdb_id=1, title="Older", year=2001)
    _add_movie(client, monkeypatch, tmdb_id=2, title="Newer", year=2020)

    titles = [m.title for m in services.list_media_items(session, sort="year")]
    assert titles == ["Newer", "Older"]


def test_list_media_items_sort_by_rating(client: TestClient, session, monkeypatch):
    _add_movie(client, monkeypatch, tmdb_id=1, title="Mediocre", vote_average=5.0)
    _add_movie(client, monkeypatch, tmdb_id=2, title="Great", vote_average=9.0)

    titles = [m.title for m in services.list_media_items(session, sort="rating")]
    assert titles == ["Great", "Mediocre"]


def test_list_media_items_unrecognized_sort_falls_back_to_newest_first(client: TestClient, session, monkeypatch):
    _add_movie(client, monkeypatch, tmdb_id=1, title="First")
    _add_movie(client, monkeypatch, tmdb_id=2, title="Second")

    titles = [m.title for m in services.list_media_items(session, sort="not-a-real-sort")]
    assert titles == ["Second", "First"]


def test_list_owned_media_items_returns_only_owned(client: TestClient, session, monkeypatch):
    owned = _add_movie(client, monkeypatch, tmdb_id=1, title="Owned").json()
    _add_movie(client, monkeypatch, tmdb_id=2, title="Not Owned")
    client.patch(f"/media-items/{owned['id']}/owned", json={"owned": True})

    titles = [m.title for m in services.list_owned_media_items(session)]
    assert titles == ["Owned"]


def test_list_owned_media_items_empty_when_nothing_owned(client: TestClient, session, monkeypatch):
    _add_movie(client, monkeypatch, tmdb_id=1, title="Not Owned")

    assert services.list_owned_media_items(session) == []


def test_list_owned_media_items_respects_sort(client: TestClient, session, monkeypatch):
    zebra = _add_movie(client, monkeypatch, tmdb_id=1, title="Zebra").json()
    apple = _add_movie(client, monkeypatch, tmdb_id=2, title="Apple").json()
    client.patch(f"/media-items/{zebra['id']}/owned", json={"owned": True})
    client.patch(f"/media-items/{apple['id']}/owned", json={"owned": True})

    titles = [m.title for m in services.list_owned_media_items(session, sort="title")]
    assert titles == ["Apple", "Zebra"]


def test_toggle_media_format_adds_then_removes(client: TestClient, session, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    client.patch(f"/media-items/{created['id']}/owned", json={"owned": True})

    added = services.toggle_media_format(created["id"], "Blu-ray", session)
    assert added.media_formats == ["Blu-ray"]

    removed = services.toggle_media_format(created["id"], "Blu-ray", session)
    assert removed.media_formats == []


def test_toggle_media_format_preserves_other_formats(client: TestClient, session, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()
    client.patch(f"/media-items/{created['id']}/owned", json={"owned": True})

    services.toggle_media_format(created["id"], "Blu-ray", session)
    result = services.toggle_media_format(created["id"], "DVD", session)
    assert sorted(result.media_formats) == ["Blu-ray", "DVD"]


def test_toggle_media_format_requires_owned_item(client: TestClient, session, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()

    with pytest.raises(Exception):
        services.toggle_media_format(created["id"], "Blu-ray", session)


def test_get_media_item(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()

    response = client.get(f"/media-items/{created['id']}")
    assert response.status_code == 200
    assert response.json()["title"] == "Dune"


def test_get_media_item_not_found(client: TestClient):
    response = client.get("/media-items/999")
    assert response.status_code == 404


def test_delete_media_item(client: TestClient, monkeypatch):
    created = _add_movie(client, monkeypatch, tmdb_id=1, title="Dune").json()

    response = client.delete(f"/media-items/{created['id']}")
    assert response.status_code == 204
    assert client.get(f"/media-items/{created['id']}").status_code == 404


def test_delete_media_item_not_found(client: TestClient):
    response = client.delete("/media-items/999")
    assert response.status_code == 404
