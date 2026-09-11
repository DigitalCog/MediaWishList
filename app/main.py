"""
Media Wishlist - main FastAPI application entry point.

TODO 3: Plex/Jellyfin integration — the app's core goal (a working shopping
list for buying blu-rays, distinguishing wishlisted / owned-not-in-library /
confirmed-in-library per entry). Broken into sub-TODOs 36, 38, 41 below.
The scheduled library check (app/scheduler.py's check_library job) already
runs every cycle via app.library.get_configured_clients/check_in_library -
it's just a no-op until a real client exists to configure.
TODO 36: surface MediaItem.owned/in_library as badges on wishlist cards in
app/web.py's templates. Distinct from TODO 55's movie-vs-TV badge, though
they could share implementation effort if built around the same time.
TODO 38: Plex client implementing app.library.LibraryClient (has_item),
constructed in app.library.get_configured_clients from PLEX_URL/PLEX_TOKEN
when both are set. Match on TMDB ID first (Plex's Guid entries, formatted
"tmdb://<id>"), falling back to title/year. Verify exact Plex API
endpoints/response shapes against current docs during implementation.
Testable against a real local Plex server today. has_item already takes a
media_type param, so even if this first pass only implements the movie
branch, TODO 52 (TV matching) can be a follow-on rather than needing an
interface change later.
TODO 41: Jellyfin client implementing the same app.library.LibraryClient
interface as TODO 38, constructed from JELLYFIN_URL/JELLYFIN_API_KEY,
matching via each item's ProviderIds.Tmdb. Lower priority — no Jellyfin
server available yet to verify against; likely mock-only tests until one
exists. Plugs into the existing check_library job automatically, same as
TODO 38 - no separate wiring needed.
TODO 52: extend TODO 38/41's Plex/Jellyfin matching to TV series - the
has_item interface (app/library.py) already carries media_type, so this
is about the actual client implementations looking in the right library
sections, not an interface change. Plex/Jellyfin each keep TV libraries
separate from movies (Plex's "show" section type vs "movie"; Jellyfin's TV
vs Movies library).
TODO 13: "Complete Collection" feature — use TMDB's belongs_to_collection
data to show whether every entry in a franchise/collection is on the
wishlist and prompt to add the missing ones.
TODO 14: extend "Complete Collection" (TODO 13) to check actual Plex/Jellyfin
library ownership of the complete collection once TODO 3 exists, not just
wishlist membership.
TODO 21 (optional/nice-to-have, not core): notify (e.g. webhook to
ntfy/Discord) when a wishlisted movie is detected in the Plex/Jellyfin
library once TODO 3 exists, instead of requiring a manual check.
TODO 23: manual drag-and-drop priority ordering for the wishlist (sorting
by title/year/rating/newest-added is done, via app.services.SORT_OPTIONS
and the Sort dropdown on the Wishlist page) - needs a persisted order
column plus reordering UI, materially bigger than the dropdown sorts.
TODO 30: user accounts / auth integration. The wishlist stays a single
shared list per instance (not per-user data) — auth is a login gate
controlling who can view/edit that one shared list, not multi-tenancy.
Auth provider/method still undecided; placeholder until scoped out.
TODO 42: toggleable wishlist filter to exclude owned entries. A movie can be
in any of four states independent of each other: wishlisted only, owned
physically but not in Plex/Jellyfin, in Plex/Jellyfin but no physical copy,
or both — MediaItem.owned and MediaItem.in_library are separate booleans (see TODO
3/36/38/41) so the filter needs its own toggle rather than assuming
owned == in_library.
"""
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI
from sqlmodel import Session

from app import posters, services, tmdb
from app.database import engine, get_session, init_db
from app.logging_config import configure_logging, set_log_level
from app.models import MediaItem
from app.scheduler import shutdown_scheduler, start_scheduler
from app.schemas import MediaItemCreate, MediaItemFormatsUpdate, MediaItemOwnedUpdate
from app.web import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()  # env-var/default only, so logging works before the DB is ready
    # Runs once on startup: creates tables if they don't exist yet.
    init_db()
    with Session(engine) as session:
        settings = services.get_settings(session)
    set_log_level(settings.log_level)
    posters.set_asset_dir(settings.asset_dir)
    start_scheduler(settings.scheduler_interval_minutes)
    yield
    shutdown_scheduler()


app = FastAPI(title="Media Wishlist", lifespan=lifespan)
app.include_router(web_router)


@app.get("/health")
def health_check():
    """Basic liveness check used by Docker HEALTHCHECK and manual testing."""
    return {"status": "ok"}


@app.get("/media-items", response_model=list[MediaItem])
def list_media_items(session: Session = Depends(get_session)):
    return services.list_media_items(session)


@app.get("/tmdb/search")
def search_tmdb(query: str, media_type: Literal["movie", "tv", "all"] = "all"):
    """Search TMDB by title; use a result's `id`/`media_type` as
    `tmdb_id`/`media_type` in POST /media-items."""
    return tmdb.search(query, media_type)


@app.post("/media-items", response_model=MediaItem, status_code=201)
def add_media_item(item: MediaItemCreate, session: Session = Depends(get_session)):
    return services.create_media_item(item, session)


@app.get("/media-items/{item_id}", response_model=MediaItem)
def get_media_item(item_id: int, session: Session = Depends(get_session)):
    return services.get_media_item(item_id, session)


@app.patch("/media-items/{item_id}", response_model=MediaItem)
def resync_media_item(item_id: int, session: Session = Depends(get_session)):
    """Re-fetches this entry's title/year/poster/overview from TMDB via its
    stored tmdb_id. Only applies to TMDB-linked entries."""
    return services.resync_media_item(item_id, session)


@app.get("/media-items/{item_id}/watch-providers")
def get_watch_providers(item_id: int, session: Session = Depends(get_session)):
    """On-demand US-region where-to-watch lookup (TODO 20). Not part of the
    wishlist listing itself - see app.services.get_watch_providers."""
    return services.get_watch_providers(item_id, session)


@app.patch("/media-items/{item_id}/owned", response_model=MediaItem)
def set_owned(item_id: int, body: MediaItemOwnedUpdate, session: Session = Depends(get_session)):
    """Manually flags whether a wishlisted movie has been bought, independent
    of in_library (which is only ever set by a future automatic library check)."""
    return services.set_owned(item_id, body.owned, session)


@app.patch("/media-items/{item_id}/media-formats", response_model=MediaItem)
def set_media_formats(item_id: int, body: MediaItemFormatsUpdate, session: Session = Depends(get_session)):
    """Which physical/digital format(s) an owned item was bought in (TODO
    54) - an item can be owned in more than one at once (e.g. Blu-ray and
    DVD). Only settable while owned is True; unmarking owned clears this
    back to [] - see app.services.set_owned/set_media_formats."""
    return services.set_media_formats(item_id, body.media_formats, session)


@app.delete("/media-items/{item_id}", status_code=204)
def delete_media_item(item_id: int, session: Session = Depends(get_session)):
    services.delete_media_item(item_id, session)
