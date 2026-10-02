"""
Common interface Plex/Jellyfin clients implement (Plex/TODO 38, done;
Jellyfin/TODO 41, open), so the scheduled library check and the check run
on add (app.services.create_media_item) can both treat either server the
same way - and eventually movie or TV alike, once TODO 52 extends matching
to TV.
"""
from typing import Protocol

from app.plex import PlexClient

# The effective Plex connection - set by configure_plex, at startup and
# whenever the Settings page saves it (app.services.apply_plex_config), so
# everything below reads it without needing a DB session.
_plex_url: str | None = None
_plex_token: str | None = None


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
        connection status (e.g. the Settings page's Plex status indicator)
        without paying for a full library scan."""
        ...


def check_in_library(
    clients: list[LibraryClient], *, tmdb_id: int | None, title: str, year: int | None, media_type: str
) -> bool:
    """True if any configured library client reports the item present."""
    return any(
        client.has_item(tmdb_id=tmdb_id, title=title, year=year, media_type=media_type) for client in clients
    )


def configure_plex(url: str | None, token: str | None) -> None:
    global _plex_url, _plex_token
    _plex_url = url or None
    _plex_token = token or None


def get_configured_clients() -> list[LibraryClient]:
    """Builds the list of LibraryClients from whichever media servers are
    configured (Plex via configure_plex, JELLYFIN_URL/JELLYFIN_API_KEY). Each
    media server is independent - Jellyfin (TODO 41) isn't built yet, so
    only Plex can ever be configured today. Used by the immediate on-add
    check (app.services.create_media_item), which checks every configured
    server together - app.scheduler's per-server scheduled jobs use
    is_plex_configured/get_plex_client below instead, since each of those
    must only ever evaluate its own server."""
    clients: list[LibraryClient] = []
    if is_plex_configured():
        clients.append(PlexClient(_plex_url, _plex_token))
    return clients


def is_plex_configured() -> bool:
    return bool(_plex_url and _plex_token)


def get_plex_client() -> LibraryClient | None:
    """Just the Plex client, if configured - separate from
    get_configured_clients() since app.scheduler's check_plex job must
    only ever evaluate Plex, never another server, once more than one can
    be configured (TODO 41)."""
    return PlexClient(_plex_url, _plex_token) if is_plex_configured() else None
