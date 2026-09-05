"""
Movie Wishlist - main FastAPI application entry point.
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from sqlmodel import Session, select

from app.database import get_session, init_db
from app.models import Movie
from app.schemas import MovieCreate


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Runs once on startup: creates tables if they don't exist yet.
    init_db()
    yield


app = FastAPI(title="Movie Wishlist", lifespan=lifespan)


@app.get("/health")
def health_check():
    """Basic liveness check used by Docker HEALTHCHECK and manual testing."""
    return {"status": "ok"}


@app.get("/")
def root():
    return {"message": "Movie Wishlist API is running. See /docs for the interactive API."}


@app.get("/movies", response_model=list[Movie])
def list_movies(session: Session = Depends(get_session)):
    return session.exec(select(Movie).order_by(Movie.added_at.desc())).all()


@app.post("/movies", response_model=Movie, status_code=201)
def add_movie(movie: MovieCreate, session: Session = Depends(get_session)):
    # TODO: reject duplicate titles (case-insensitive) instead of allowing repeats.
    db_movie = Movie.model_validate(movie)
    session.add(db_movie)
    session.commit()
    session.refresh(db_movie)
    return db_movie


@app.get("/movies/{movie_id}", response_model=Movie)
def get_movie(movie_id: int, session: Session = Depends(get_session)):
    movie = session.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return movie


@app.delete("/movies/{movie_id}", status_code=204)
def delete_movie(movie_id: int, session: Session = Depends(get_session)):
    movie = session.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    session.delete(movie)
    session.commit()


# TODO: PATCH /movies/{movie_id} to edit an existing wishlist entry's title/year.


# TODO: Plex/Jellyfin integration — check a configured library for wishlisted
# titles and mark matching entries as watched/acquired.