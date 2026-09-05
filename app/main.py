"""
Movie Wishlist - main FastAPI application entry point.

TODO 2: PATCH /movies/{movie_id} to edit an existing wishlist entry's title/year.
TODO 3: Plex/Jellyfin integration — check a configured library for wishlisted
titles and mark matching entries as watched/acquired.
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


@app.delete("/movies/{movie_id}", status_code=204)
def delete_movie(movie_id: int, session: Session = Depends(get_session)):
    services.delete_movie(movie_id, session)
