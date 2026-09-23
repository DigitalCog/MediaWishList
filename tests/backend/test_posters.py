"""
Tests for app/posters.py's local-first poster caching: check the local
cache before ever hitting TMDB, and cache the result when a fetch was
needed. Mirrors tests/api/test_tmdb.py's FakeResponse/monkeypatch pattern.
"""
import httpx
import pytest

from app import posters


class FakeResponse:
    def __init__(self, status_code: int, content: bytes = b""):
        self.status_code = status_code
        self.content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=self)


@pytest.fixture(autouse=True)
def _poster_dir(tmp_path, monkeypatch):
    """Never touch the real ./data/posters directory."""
    monkeypatch.setattr(posters, "POSTER_DIR", tmp_path)


def test_ensure_cached_fetches_and_writes_when_not_cached(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        return FakeResponse(200, content=b"fake-image-bytes")

    monkeypatch.setattr(posters.httpx, "get", fake_get)

    cache_path = posters.ensure_cached("/abc123.jpg")

    assert cache_path.exists()
    assert cache_path.read_bytes() == b"fake-image-bytes"
    assert calls == ["https://image.tmdb.org/t/p/w200/abc123.jpg"]


def test_ensure_cached_skips_tmdb_when_already_cached(monkeypatch):
    cache_path = posters.get_cache_path("/abc123.jpg")
    cache_path.write_bytes(b"already-here")

    def fail_if_called(*args, **kwargs):
        raise AssertionError("should not call TMDB when already cached")

    monkeypatch.setattr(posters.httpx, "get", fail_if_called)

    result = posters.ensure_cached("/abc123.jpg")

    assert result == cache_path
    assert result.read_bytes() == b"already-here"


def test_ensure_cached_raises_on_tmdb_connection_failure(monkeypatch):
    def raise_connect_error(*args, **kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(posters.httpx, "get", raise_connect_error)

    with pytest.raises(httpx.HTTPError):
        posters.ensure_cached("/unreachable.jpg")
