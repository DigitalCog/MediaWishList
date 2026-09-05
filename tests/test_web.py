"""
Tests for the HTML UI (app/web.py). Checks that search results show
Add/Remove correctly based on wishlist membership, and that adding/removing
flips the button state via HTMX out-of-band swaps.

TODO 6: add test coverage for GET /settings (currently untested).
TODO 7: add test coverage confirming GET / and GET /search render expected
content with a 200, not just indirectly via the name="query" regression
tests.
TODO 8: add test coverage for sidebar active-link highlighting (the correct
nav-link has class="active" on each of /, /search, /settings).
TODO 9: add test coverage for the empty-wishlist message and the
"No results for ..." search message.
TODO 10: add test coverage for poster-image vs. poster-placeholder rendering
based on whether poster_path is present.
TODO 11: add a test confirming that adding/removing a movie while on the
Search page re-renders the wishlist correctly, and that the out-of-band
search-result-item fragment never leaks into the visible wishlist markup.
"""
import re

from fastapi.testclient import TestClient

from app import tmdb

DUNE_PART_TWO = {
    "id": 693134,
    "title": "Dune: Part Two",
    "release_date": "2024-02-27",
    "poster_path": None,
}


class FakeResponse:
    def __init__(self, status_code: int, json_data: dict):
        self.status_code = status_code
        self._json_data = json_data

    def json(self):
        return self._json_data

    def raise_for_status(self):
        pass


def fake_tmdb_get(url, **kwargs):
    if "/search/movie" in url:
        return FakeResponse(200, {"results": [DUNE_PART_TWO]})
    return FakeResponse(200, DUNE_PART_TWO)


def test_search_page_input_has_name_query(client: TestClient):
    response = client.get("/search")
    match = re.search(r'<input[^>]*hx-target="#search-results"[^>]*>', response.text)
    assert match is not None, "search page input not found"
    assert 'name="query"' in match.group(0)


def test_search_shows_add_button_when_not_on_wishlist(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.get("/ui/search", params={"query": "Dune"})
    assert response.status_code == 200
    assert 'hx-post="/ui/movies"' in response.text
    assert "hx-delete" not in response.text


def test_search_result_buttons_never_target_wishlist_directly(client: TestClient, monkeypatch):
    """Regression test: the Add/Remove buttons used to hx-target="#wishlist",
    an element that only exists on the Wishlist page (/). On any other page
    (e.g. /search, where these buttons actually live) htmx can't find that
    target and throws htmx:targetError without ever sending the request —
    silently breaking Add/Remove everywhere except the Wishlist page itself."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    response = client.get("/ui/search", params={"query": "Dune"})
    assert 'hx-target="#wishlist"' not in response.text
    assert 'hx-target="this"' in response.text


def test_add_then_search_shows_remove_button(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    add_response = client.post("/ui/movies", data={"tmdb_id": 693134})
    assert add_response.status_code == 200
    # The add response includes an out-of-band update flipping the search card too.
    assert 'id="search-result-693134"' in add_response.text
    assert "hx-delete" in add_response.text
    # ...and a second out-of-band update to the wishlist grid itself, applied
    # only if #wishlist exists on the current page.
    assert '<div id="wishlist" hx-swap-oob="innerHTML">' in add_response.text
    assert "Dune: Part Two" in add_response.text

    search_response = client.get("/ui/search", params={"query": "Dune"})
    assert 'hx-delete="/ui/movies/1"' in search_response.text
    assert "hx-post" not in search_response.text


def test_delete_then_search_shows_add_button_again(client: TestClient, monkeypatch):
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)

    client.post("/ui/movies", data={"tmdb_id": 693134})

    delete_response = client.delete("/ui/movies/1")
    assert delete_response.status_code == 200
    assert 'id="search-result-693134"' in delete_response.text
    assert 'hx-post="/ui/movies"' in delete_response.text
    assert '<div id="wishlist" hx-swap-oob="innerHTML">' in delete_response.text

    search_response = client.get("/ui/search", params={"query": "Dune"})
    assert 'hx-post="/ui/movies"' in search_response.text
    assert "hx-delete" not in search_response.text


def test_wishlist_page_remove_button_does_not_target_wishlist_directly(client: TestClient, monkeypatch):
    """The Wishlist page's own Remove button previously relied on hx-target="#wishlist"
    to re-render the list. It's switched to the same this/none + out-of-band
    pattern as the search-result buttons, for consistency and so the fix
    above doesn't leave two different targeting strategies in the codebase."""
    monkeypatch.setattr(tmdb, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(tmdb.httpx, "get", fake_tmdb_get)
    client.post("/ui/movies", data={"tmdb_id": 693134})

    response = client.get("/")
    assert 'hx-target="#wishlist"' not in response.text
    assert 'hx-target="this"' in response.text
