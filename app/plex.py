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
TODO 64: auto-import a Plex server's existing movie library into the app
the first time a configured Plex connection succeeds, instead of only
ever checking already-wishlisted titles against it (today's has_item
direction) - part of the TODO 3 umbrella. Core rule (per user,
2026-09-16): every movie Plex reports is considered owned - Plex having
it *is* the ownership signal, not a hint to go double check some other
way. Plan, not yet built:
  - Trigger: needs a persisted "already imported for this server" flag
    (new Settings column, e.g. plex_import_completed) so it fires once,
    not on every scheduler cycle or every Settings-page connection check.
    Likely hooks into app.scheduler's check_library job (or a dedicated
    one-off job) once that flag is unset and check_connection() succeeds.
    Reconfiguring PLEX_HOST/TOKEN to point at a different server later
    does NOT re-trigger this automatically in v1 - a full resync would be
    a separate, deliberate action (see UX note below), not automatic.
  - Matching/dedup: for each Plex movie's tmdb_id, look up an existing
    MediaItem the same way app.services.create_media_item already does
    (tmdb_id + media_type) - if found, set owned=True/in_library=True on
    it (upgrades an existing wishlist entry) rather than creating a
    second row; if not found, create a new MediaItem via the same
    tmdb.get_movie/_movie_fields_from_tmdb path create_media_item uses,
    so an imported entry looks identical to a manually-added one (poster,
    overview, rating) - it's owned=True/in_library=True from creation,
    not just wishlisted.
  - PlexClient gap: has_item/_build_movie_index only ever collapse to a
    *set* of tmdb_ids/title-years - importing needs the actual per-item
    (tmdb_id, title, year) list, which today's index throws away. Needs
    either a new method (e.g. list_library_movies()) or a refactor of
    _build_movie_index to preserve per-item structure.
  - Items with no TMDB guid at all (TODO 58's legacy-agent gap) can't be
    matched to a tmdb_id - v1 should skip and log them, not silently drop
    them without a trace; fuzzy title/year-only matching against TMDB
    search is unreliable enough not to be worth it here.
  - Scale/rate limits: a real library can be hundreds of movies, meaning
    hundreds of tmdb.get_movie calls in one batch - must run as a
    background/scheduler job (never inline in a request), needs pacing
    against TMDB's rate limit, and needs per-item error handling so one
    bad TMDB lookup doesn't abort the whole import (same graceful-
    degradation approach as the TODO 61 fix).
  - Movie-only for v1, matching has_item's current scope - TV import is
    blocked on TODO 52 (Plex/Jellyfin TV matching isn't implemented yet).
  - Overlaps TODO 57's local-first snapshot direction - if 57 lands
    first, import should read from that local snapshot instead of
    scanning Plex live a second time; if this lands first, it can start
    from a live scan and fold into 57's snapshot table later.
  - UX open question, not resolved here: should this run fully silently
    in the background, or prompt/confirm first (e.g. "Found 340 movies in
    your Plex library - import them?") given it can take a while and adds
    a lot of entries at once. Needs a user decision before building this,
    not assumed.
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
        except (httpx.HTTPError, ValueError) as exc:
            # ValueError also catches json.JSONDecodeError from _get's
            # response.json() call - a non-JSON response (old Plex Media
            # Server version, misconfigured reverse proxy, captive-portal
            # redirect) shouldn't crash the whole check_library cycle any
            # more than an httpx.HTTPError should.
            logger.error("Plex library scan failed: %s", exc)
            return set(), set()
        return tmdb_ids, title_years

    def check_connection(self) -> bool:
        """Cheap reachability + token-validity check for the Settings page's
        Plex status indicator (TODO 59) - a single /library/sections call,
        not a full library scan like has_item/_build_movie_index. An
        invalid X-Plex-Token 401s, so this also confirms the token, not just
        that the host is up."""
        try:
            self._get("/library/sections")
        except (httpx.HTTPError, ValueError) as exc:
            logger.error("Plex connectivity check failed: %s", exc)
            return False
        return True
