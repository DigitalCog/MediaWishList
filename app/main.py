"""
Movie Wishlist - main FastAPI application entry point.

TODO 3: Plex/Jellyfin integration — the app's core goal (a working shopping
list for buying blu-rays, distinguishing wishlisted / owned-not-in-library /
confirmed-in-library per entry). Broken into sub-TODOs 36-41 below.
TODO 37: Plex config — PLEX_URL/PLEX_TOKEN env vars, optional, same pattern
as TMDB_API_KEY.
TODO 38: Plex client implementing app.library.LibraryClient (has_movie).
Match on TMDB ID first (Plex's Guid entries, formatted "tmdb://<id>"),
falling back to title/year. Verify exact Plex API endpoints/response
shapes against current docs during implementation. Testable against a
real local Plex server today. Depends on TODO 37.
TODO 39: wire a scheduled job (app/scheduler.py) that checks each
wishlisted movie against the configured LibraryClients (app.library.
check_in_library) and updates Movie.in_library when it changes. Generic
infra, not Plex-specific - built alongside TODO 38 since that's the first
real client to test it against, but TODO 41's Jellyfin client plugs into
this same job for free once it exists. Depends on TODO 38.
TODO 40: Jellyfin config — JELLYFIN_URL/JELLYFIN_API_KEY env vars, same
pattern as TODO 37.
TODO 41: Jellyfin client implementing the same app.library.LibraryClient
interface as TODO 38, matching via each item's ProviderIds.Tmdb. Lower
priority — no Jellyfin server available yet to verify against; likely
mock-only tests until one exists. Depends on TODO 40; reuses TODO 39's
scheduler job rather than needing its own wiring.
TODO 36: surface Movie.owned/in_library as badges on wishlist cards in
app/web.py's templates.
TODO 13: "Complete Collection" feature — use TMDB's belongs_to_collection
data to show whether every entry in a franchise/collection is on the
wishlist and prompt to add the missing ones.
TODO 14: extend "Complete Collection" (TODO 13) to check actual Plex/Jellyfin
library ownership of the complete collection once TODO 3 exists, not just
wishlist membership.
TODO 21 (optional/nice-to-have, not core): notify (e.g. webhook to
ntfy/Discord) when a wishlisted movie is detected in the Plex/Jellyfin
library once TODO 3 exists, instead of requiring a manual check.
TODO 23: add sorting for the wishlist (title, year, rating) and/or a
manual priority order, instead of the current fixed newest-added-first.
TODO 30: user accounts / auth integration. The wishlist stays a single
shared list per instance (not per-user data) — auth is a login gate
controlling who can view/edit that one shared list, not multi-tenancy.
Auth provider/method still undecided; placeholder until scoped out.
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlmodel import Session

from app import services, tmdb
from app.database import engine, get_session, init_db
from app.logging_config import configure_logging, set_log_level
from app.models import Movie
from app.scheduler import shutdown_scheduler, start_scheduler
from app.schemas import MovieCreate, MovieOwnedUpdate
from app.web import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()  # env-var/default only, so logging works before the DB is ready
    # Runs once on startup: creates tables if they don't exist yet.
    init_db()
    with Session(engine) as session:
        settings = services.get_settings(session)
    set_log_level(settings.log_level)
    start_scheduler(settings.scheduler_interval_minutes)
    yield
    shutdown_scheduler()


app = FastAPI(title="Movie Wishlist", lifespan=lifespan)
app.include_router(web_router)


@app.get("/health")
def health_check():
    """Basic liveness check used by Docker HEALTHCHECK and manual testing."""
    return {"status": "ok"}


@app.get("/movies", response_model=list[Movie])
def list_movies(session: Session = Depends(get_session)):
    return services.list_movies(session)


@app.get("/tmdb/search")
def search_tmdb(query: str):
    """Search TMDB by title; use a result's `id` as `tmdb_id` in POST /movies."""
    return tmdb.search_movies(query)


@app.post("/movies", response_model=Movie, status_code=201)
def add_movie(movie: MovieCreate, session: Session = Depends(get_session)):
    return services.create_movie(movie, session)


@app.get("/movies/{movie_id}", response_model=Movie)
def get_movie(movie_id: int, session: Session = Depends(get_session)):
    return services.get_movie(movie_id, session)


@app.patch("/movies/{movie_id}", response_model=Movie)
def resync_movie(movie_id: int, session: Session = Depends(get_session)):
    """Re-fetches this entry's title/year/poster/overview from TMDB via its
    stored tmdb_id. Only applies to TMDB-linked entries."""
    return services.resync_movie(movie_id, session)


@app.patch("/movies/{movie_id}/owned", response_model=Movie)
def set_owned(movie_id: int, body: MovieOwnedUpdate, session: Session = Depends(get_session)):
    """Manually flags whether a wishlisted movie has been bought, independent
    of in_library (which is only ever set by a future automatic library check)."""
    return services.set_owned(movie_id, body.owned, session)


@app.delete("/movies/{movie_id}", status_code=204)
def delete_movie(movie_id: int, session: Session = Depends(get_session)):
    services.delete_movie(movie_id, session)
