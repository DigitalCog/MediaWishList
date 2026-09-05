"""
Common interface Plex/Jellyfin clients implement (TODO 34/35), so a future
scheduled library check can treat both the same way.
"""
from typing import Protocol


class LibraryClient(Protocol):
    def has_movie(self, *, tmdb_id: int | None, title: str, year: int | None) -> bool:
        """True if this server's library already has the movie. Implementations
        should match on tmdb_id first when available (Plex's Guid entries,
        Jellyfin's ProviderIds.Tmdb), falling back to title/year - the exact
        matching logic is server-specific, so it lives in each implementation,
        not here."""
        ...


def check_in_library(
    clients: list[LibraryClient], *, tmdb_id: int | None, title: str, year: int | None
) -> bool:
    """True if any configured library client reports the movie present."""
    return any(client.has_movie(tmdb_id=tmdb_id, title=title, year=year) for client in clients)
