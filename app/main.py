"""
Movie Wishlist - main FastAPI application entry point.

TODO 3: Plex/Jellyfin integration. Core goal: a working shopping list for
buying blu-rays, distinguishing three states per entry — wishlisted (not
owned), owned but not yet added to the library, and confirmed in the
library (checked against a configured Plex/Jellyfin library). TODO 21
(notify on library match) is a nice-to-have, not the core requirement.
TODO 13: "Complete Collection" feature — use TMDB's belongs_to_collection
data to show whether every entry in a franchise/collection is on the
wishlist and prompt to add the missing ones.
TODO 14: extend "Complete Collection" (TODO 13) to check actual Plex/Jellyfin
library ownership of the complete collection once TODO 3 exists, not just
wishlist membership.
TODO 19: add logging (e.g. Python's logging module, configured to write to
stdout so Docker/Unraid captures it in the container logs) to help diagnose
connection issues at runtime — especially outbound TMDB API failures/
timeouts in app/tmdb.py, which currently raise an HTTPException with no
server-side log record of the underlying network error.
TODO 21 (optional/nice-to-have, not core): notify (e.g. webhook to
ntfy/Discord) when a wishlisted movie is detected in the Plex/Jellyfin
library once TODO 3 exists, instead of requiring a manual check.
TODO 23: add sorting for the wishlist (title, year, rating) and/or a
manual priority order, instead of the current fixed newest-added-first.
TODO 30: user accounts / auth integration. The wishlist stays a single
shared list per instance (not per-user data) — auth is a login gate
controlling who can view/edit that one shared list, not multi-tenancy.
Auth provider/method still undecided; placeholder until scoped out.
TODO 28 depends on this.
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlmodel import Session

from app import services, tmdb
from app.database import get_session, init_db
from app.models import Movie
from app.schemas import MovieCreate
from app.web import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Runs once on startup: creates tables if they don't exist yet.
    init_db()
    yield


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


@app.delete("/movies/{movie_id}", status_code=204)
def delete_movie(movie_id: int, session: Session = Depends(get_session)):
    services.delete_movie(movie_id, session)
