"""
Plex library client implementing app.library.LibraryClient (TODO 38).
Plain httpx against Plex's HTTP API - no plexapi dependency, matching the
"thin client" style of app.tmdb.

TODO 57: stop hitting Plex live on every "Add to wishlist" - go local-first
instead, matching posters.py's local-first caching (docs/Posters.md).
Direction (per user, 2026-09-11): persist the library scan's result
locally (e.g. a table of known tmdb_ids/title-years per configured
server) rather than an
in-memory/TTL cache on PlexClient. Adding an item checks that local
snapshot only - no live Plex call, no added latency, works even if Plex is
briefly unreachable. app.scheduler's existing check_library job (or a
dedicated refresh job) becomes the only thing that actually calls Plex,
periodically refreshing the local snapshot; check_library itself would
then also just diff MediaItem rows against the snapshot instead of
calling has_item per item. Maybe/nice-to-have, not the priority: a
Plex webhook or other push-based API as a supplementary trigger to refresh
sooner than the next scheduled interval - still local-first, Plex's API
as a fallback/accelerant rather than the thing every add depends on.
TODO 58: only the modern Guid array ("tmdb://<id>") is read for TMDB
matching; Plex's legacy metadata agent (pre-"New Plex Movie Agent") only
populated a differently-formatted singular guid field instead. Per user
(2026-09-11): legacy agents aren't really in use anymore, so this may not
be a real-world concern - flagged here rather than fixed, revisit if it
ever actually comes up rather than treating it as a real gap to close.
TODO 61: _build_movie_index's except clause only catches httpx.HTTPError
(network/HTTP-status failures), but _get's response.json() call can raise
json.JSONDecodeError (a plain ValueError, not an httpx exception) if Plex
ever returns non-JSON despite the Accept header - an old Plex Media Server
version, a misconfigured reverse proxy, or a captive-portal-style redirect
could all trigger this. That's not caught today, contradicting this
method's own docstring ("any failure... is logged and treated as an empty
library, rather than raising"). Worse than it sounds: check_in_library's
any(...) (app/library.py) doesn't isolate exceptions per-client either, so
an uncaught error here crashes the *entire* check_library cycle (every
wishlist item skipped that run, not just this client's check) or fails an
"Add to wishlist" request outright. Fix: broaden the except to
(httpx.HTTPError, ValueError) here at minimum; consider also making
check_in_library defensive per-client so one misbehaving client (Plex,
and eventually Jellyfin) can't prevent checking the others.
"""
import logging

import httpx

logger = logging.getLogger(__name__)


class PlexClient:
    def __init__(self, url: str, token: str):
        self._url = url.rstrip("/")
        self._token = token
        # Built lazily on first has_item call and cached for this client's
        # lifetime (one scheduler cycle - app.library.get_configured_clients
        # constructs a fresh client every time _check_library runs), so N
        # wishlist items only cost one Plex library scan, not N.
        self._movie_tmdb_ids: set[int] | None = None
        self._movie_title_years: set[tuple[str, int | None]] | None = None

    def has_item(self, *, tmdb_id: int | None, title: str, year: int | None, media_type: str) -> bool:
        if media_type != "movie":
            # TV library matching isn't implemented yet - see TODO 52.
            return False

        tmdb_ids, title_years = self._movie_index()
        if tmdb_id is not None and tmdb_id in tmdb_ids:
            return True
        return (title.lower(), year) in title_years

    def _movie_index(self) -> tuple[set[int], set[tuple[str, int | None]]]:
        if self._movie_tmdb_ids is None:
            self._movie_tmdb_ids, self._movie_title_years = self._build_movie_index()
        return self._movie_tmdb_ids, self._movie_title_years

    def _get(self, path: str, params: dict | None = None) -> dict:
        response = httpx.get(
            f"{self._url}{path}",
            headers={"Accept": "application/json", "X-Plex-Token": self._token},
            params=params,
            timeout=10,
        )
        response.raise_for_status()
        return response.json()

    def _build_movie_index(self) -> tuple[set[int], set[tuple[str, int | None]]]:
        """Scans every "movie"-type library section, indexing each item by
        TMDB id (from its Guid entries, formatted "tmdb://<id>" by Plex's
        modern agent) and by (lowercased title, year) as a fallback for
        items with no TMDB guid. Any failure (network, unexpected response
        shape) is logged and treated as an empty library, rather than
        raising - a Plex hiccup shouldn't crash the whole scheduled
        check_library job over every other configured client/item."""
        tmdb_ids: set[int] = set()
        title_years: set[tuple[str, int | None]] = set()
        try:
            sections = self._get("/library/sections").get("MediaContainer", {}).get("Directory", [])
            for section in sections:
                if section.get("type") != "movie":
                    continue
                # includeGuids=1 is required - without it, Plex's bulk
                # listing omits the Guid array entirely (confirmed against a
                # real server; not obvious from the docs), which would make
                # every item fall through to the title/year fallback match.
                items = self._get(
                    f"/library/sections/{section['key']}/all", params={"includeGuids": 1}
                ).get("MediaContainer", {}).get("Metadata", [])
                for item in items:
                    for guid in item.get("Guid", []):
                        guid_id = guid.get("id", "")
                        if guid_id.startswith("tmdb://"):
                            try:
                                tmdb_ids.add(int(guid_id.removeprefix("tmdb://")))
                            except ValueError:
                                logger.warning("Plex Guid with non-numeric TMDB id: %r", guid_id)
                    title = item.get("title")
                    if title:
                        title_years.add((title.lower(), item.get("year")))
        except httpx.HTTPError as exc:
            logger.error("Plex library scan failed: %s", exc)
            return set(), set()
        return tmdb_ids, title_years
