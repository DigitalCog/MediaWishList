"""
Tests for app/plex.py's PlexClient (TODO 38), which implements
app.library.LibraryClient. Outbound calls (httpx.get inside app.plex) are
monkeypatched so these never hit a real Plex server.
"""
import json
import logging

import httpx
import pytest

from app import plex


class FakeResponse:
    def __init__(self, status_code: int, json_data: dict = None, json_error: Exception = None):
        self.status_code = status_code
        self._json_data = json_data
        self._json_error = json_error

    def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=self)


SECTIONS_RESPONSE = {
    "MediaContainer": {
        "Directory": [
            {"key": "1", "type": "movie", "title": "Movies"},
            {"key": "2", "type": "show", "title": "TV Shows"},
        ]
    }
}

MOVIES_RESPONSE = {
    "MediaContainer": {
        "Metadata": [
            {
                "title": "Dune: Part Two",
                "year": 2024,
                "Guid": [{"id": "imdb://tt15239678"}, {"id": "tmdb://693134"}],
            },
            {
                "title": "No TMDB Guid",
                "year": 2020,
                "Guid": [{"id": "imdb://tt0000000"}],
            },
        ]
    }
}


def _fake_get(*, sections=SECTIONS_RESPONSE, movies=MOVIES_RESPONSE, show_calls=None):
    def get(url, **kwargs):
        if "/library/sections/" in url:
            if show_calls is not None:
                show_calls.append(url)
            return FakeResponse(200, movies)
        if url.endswith("/library/sections"):
            return FakeResponse(200, sections)
        raise AssertionError(f"unexpected Plex URL: {url}")

    return get


def test_has_item_matches_by_tmdb_id(monkeypatch):
    monkeypatch.setattr(plex.httpx, "get", _fake_get())
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.has_item(tmdb_id=693134, title="Something Else", year=None, media_type="movie") is True


def test_has_item_falls_back_to_title_year_when_no_tmdb_guid(monkeypatch):
    monkeypatch.setattr(plex.httpx, "get", _fake_get())
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.has_item(tmdb_id=None, title="No TMDB Guid", year=2020, media_type="movie") is True
    assert client.has_item(tmdb_id=999, title="no tmdb guid", year=2020, media_type="movie") is True


def test_has_item_false_when_nothing_matches(monkeypatch):
    monkeypatch.setattr(plex.httpx, "get", _fake_get())
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.has_item(tmdb_id=1, title="Not In Plex", year=1999, media_type="movie") is False


def test_has_item_ignores_non_movie_sections(monkeypatch):
    calls = []
    monkeypatch.setattr(plex.httpx, "get", _fake_get(show_calls=calls))
    client = plex.PlexClient("http://plex.local:32400", "token")

    client.has_item(tmdb_id=1, title="x", year=None, media_type="movie")

    assert calls == ["http://plex.local:32400/library/sections/1/all"]


def test_movie_listing_requests_include_guids(monkeypatch):
    """Confirmed against a real Plex server: without includeGuids=1, the
    bulk section listing omits the Guid array entirely, silently breaking
    tmdb_id matching for every item."""
    calls = []

    def get(url, **kwargs):
        if "/library/sections/" in url:
            calls.append(kwargs.get("params"))
            return FakeResponse(200, MOVIES_RESPONSE)
        return FakeResponse(200, SECTIONS_RESPONSE)

    monkeypatch.setattr(plex.httpx, "get", get)
    client = plex.PlexClient("http://plex.local:32400", "token")

    client.has_item(tmdb_id=693134, title="x", year=None, media_type="movie")

    assert calls == [{"includeGuids": 1}]


def test_has_item_handles_multiple_movie_sections(monkeypatch):
    sections = {
        "MediaContainer": {
            "Directory": [
                {"key": "1", "type": "movie", "title": "Movies"},
                {"key": "3", "type": "movie", "title": "4K Movies"},
            ]
        }
    }
    section_movies = {
        "1": MOVIES_RESPONSE,
        "3": {
            "MediaContainer": {
                "Metadata": [
                    {"title": "Only In 4K", "year": 2022, "Guid": [{"id": "tmdb://42"}]},
                ]
            }
        },
    }

    def get(url, **kwargs):
        if url.endswith("/library/sections"):
            return FakeResponse(200, sections)
        for key, response in section_movies.items():
            if url.endswith(f"/library/sections/{key}/all"):
                return FakeResponse(200, response)
        raise AssertionError(f"unexpected Plex URL: {url}")

    monkeypatch.setattr(plex.httpx, "get", get)
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.has_item(tmdb_id=693134, title="x", year=None, media_type="movie") is True
    assert client.has_item(tmdb_id=42, title="x", year=None, media_type="movie") is True


def test_has_item_returns_false_for_tv_media_type_without_querying_plex(monkeypatch):
    """TV matching isn't implemented yet (TODO 52) - has_item should short
    circuit for media_type="tv" rather than pretending to check."""
    def get(url, **kwargs):
        raise AssertionError("should not query Plex for media_type=tv yet")

    monkeypatch.setattr(plex.httpx, "get", get)
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.has_item(tmdb_id=1396, title="Breaking Bad", year=2008, media_type="tv") is False


def test_movie_index_is_built_once_and_reused(monkeypatch):
    calls = []
    monkeypatch.setattr(plex.httpx, "get", _fake_get(show_calls=calls))
    client = plex.PlexClient("http://plex.local:32400", "token")

    client.has_item(tmdb_id=693134, title="x", year=None, media_type="movie")
    client.has_item(tmdb_id=1, title="y", year=None, media_type="movie")
    client.has_item(tmdb_id=2, title="z", year=None, media_type="movie")

    assert len(calls) == 1


def test_plex_connection_failure_is_logged_and_treated_as_empty(monkeypatch, caplog):
    def raise_connect_error(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(plex.httpx, "get", raise_connect_error)
    client = plex.PlexClient("http://plex.local:32400", "token")

    with caplog.at_level(logging.ERROR):
        result = client.has_item(tmdb_id=1, title="x", year=None, media_type="movie")

    assert result is False
    assert any("Plex" in record.message for record in caplog.records)


def test_has_item_treats_invalid_json_as_empty_library(monkeypatch, caplog):
    """TODO 61: response.json() can raise json.JSONDecodeError (a plain
    ValueError, not an httpx exception) if Plex ever returns non-JSON -
    that must be caught the same way an httpx.HTTPError is, not left to
    crash the caller."""
    def get(url, **kwargs):
        return FakeResponse(200, json_error=json.JSONDecodeError("Expecting value", "", 0))

    monkeypatch.setattr(plex.httpx, "get", get)
    client = plex.PlexClient("http://plex.local:32400", "token")

    with caplog.at_level(logging.ERROR):
        result = client.has_item(tmdb_id=1, title="x", year=None, media_type="movie")

    assert result is False
    assert any("Plex" in record.message for record in caplog.records)


def test_check_connection_true_when_library_sections_reachable(monkeypatch):
    monkeypatch.setattr(plex.httpx, "get", _fake_get())
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.check_connection() is True


def test_check_connection_only_hits_library_sections_not_a_full_scan(monkeypatch):
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        if url.endswith("/library/sections"):
            return FakeResponse(200, SECTIONS_RESPONSE)
        raise AssertionError(f"unexpected Plex URL during check_connection: {url}")

    monkeypatch.setattr(plex.httpx, "get", get)
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.check_connection() is True
    assert calls == ["http://plex.local:32400/library/sections"]


def test_check_connection_false_and_logged_on_connect_error(monkeypatch, caplog):
    def raise_connect_error(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(plex.httpx, "get", raise_connect_error)
    client = plex.PlexClient("http://plex.local:32400", "token")

    with caplog.at_level(logging.ERROR):
        result = client.check_connection()

    assert result is False
    assert any("Plex" in record.message for record in caplog.records)


def test_check_connection_false_on_http_error_status(monkeypatch):
    """A wrong X-Plex-Token 401s - that must read as False (Error), not
    crash or silently pass as reachable."""
    def get(url, **kwargs):
        return FakeResponse(401, {})

    monkeypatch.setattr(plex.httpx, "get", get)
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.check_connection() is False


def test_check_connection_false_on_invalid_json(monkeypatch):
    def get(url, **kwargs):
        return FakeResponse(200, json_error=json.JSONDecodeError("Expecting value", "", 0))

    monkeypatch.setattr(plex.httpx, "get", get)
    client = plex.PlexClient("http://plex.local:32400", "token")

    assert client.check_connection() is False
