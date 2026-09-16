"""
Common interface Plex/Jellyfin clients implement (Plex/TODO 38, done;
Jellyfin/TODO 41, open), so the scheduled library check and the check run
on add (app.services.create_media_item) can both treat either server the
same way - and eventually movie or TV alike, once TODO 52 extends matching
to TV.
"""
from typing import Protocol

from app.config import PLEX_TOKEN, PLEX_URL
from app.plex import PlexClient


class LibraryClient(Protocol):
    def has_item(self, *, tmdb_id: int | None, title: str, year: int | None, media_type: str) -> bool:
        """True if this server's library already has the item. Implementations
        should match on tmdb_id first when available (Plex's Guid entries,
        Jellyfin's ProviderIds.Tmdb), falling back to title/year - the exact
        matching logic is server-specific, so it lives in each implementation,
        not here. media_type ("movie"/"tv") tells the implementation which
        library sections to look in - Plex/Jellyfin both keep TV separate
        from movies."""
        ...

    def check_connection(self) -> bool:
        """True if this server is reachable and the configured credentials
        are valid - a cheap check distinct from has_item, for surfacing
        connection status (e.g. the Settings page, TODO 59) without paying
        for a full library scan."""
        ...


def check_in_library(
    clients: list[LibraryClient], *, tmdb_id: int | None, title: str, year: int | None, media_type: str
) -> bool:
    """True if any configured library client reports the item present."""
    return any(
        client.has_item(tmdb_id=tmdb_id, title=title, year=year, media_type=media_type) for client in clients
    )


def get_configured_clients() -> list[LibraryClient]:
    """Builds the list of LibraryClients from whichever media servers are
    configured (PLEX_URL/PLEX_TOKEN, JELLYFIN_URL/JELLYFIN_API_KEY). Each
    media server is independent - Jellyfin (TODO 41) isn't built yet, so
    only Plex can ever be configured today."""
    clients: list[LibraryClient] = []
    if PLEX_URL and PLEX_TOKEN:
        clients.append(PlexClient(PLEX_URL, PLEX_TOKEN))
    return clients
