"""
Tests for app/library.py's LibraryClient interface and check_in_library
aggregator. No real Plex/Jellyfin client exists yet (TODO 34/35), so these
use minimal fakes implementing the Protocol.
"""
from app.library import check_in_library


class FakeLibraryClient:
    def __init__(self, has_it: bool):
        self.has_it = has_it
        self.calls = []

    def has_movie(self, *, tmdb_id, title, year) -> bool:
        self.calls.append({"tmdb_id": tmdb_id, "title": title, "year": year})
        return self.has_it


def test_check_in_library_false_with_no_clients():
    assert check_in_library([], tmdb_id=1, title="Dune", year=2021) is False


def test_check_in_library_true_when_one_client_has_it():
    client = FakeLibraryClient(has_it=True)
    assert check_in_library([client], tmdb_id=1, title="Dune", year=2021) is True
    assert client.calls == [{"tmdb_id": 1, "title": "Dune", "year": 2021}]


def test_check_in_library_false_when_no_client_has_it():
    clients = [FakeLibraryClient(has_it=False), FakeLibraryClient(has_it=False)]
    assert check_in_library(clients, tmdb_id=1, title="Dune", year=2021) is False


def test_check_in_library_true_if_any_client_has_it():
    clients = [FakeLibraryClient(has_it=False), FakeLibraryClient(has_it=True)]
    assert check_in_library(clients, tmdb_id=1, title="Dune", year=2021) is True
