"""
Plex library client implementing app.library.LibraryClient (TODO 38).
Plain httpx against Plex's HTTP API - no plexapi dependency, matching the
"thin client" style of app.tmdb.

TODO 57: the movie index is rebuilt from scratch on every PlexClient
instance, and app.library.get_configured_clients() constructs a fresh
instance on every call - originally just a per-scheduled-run cost, but
app.services.create_media_item now also calls it on every single "Add to
wishlist" (to set in_library immediately - TODO 38 follow-up), so a
library with many movie sections now pays a full Plex re-scan (1 request
for sections + 1 per movie-type section) on every add, not just once per
scheduler_interval_minutes. Worth caching the built index across calls
(e.g. module-level, with a short TTL) rather than per-instance only.
TODO 58: only the modern Guid array ("tmdb://<id>") is read for TMDB
matching. Libraries still using Plex's legacy metadata agent (pre-"New
Plex Movie Agent") don't populate Guid at all - only a differently
formatted singular guid field - so those items silently fall through to
the title/year fallback match instead. Not observed against the one real
server this was tested against (see TODO 38), but a known gap for
libraries that haven't been migrated to the modern agent.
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
