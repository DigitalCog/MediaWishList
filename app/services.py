"""
Wishlist business logic shared by the JSON API (app/main.py) and the HTML
UI (app/web.py), so both talk to the database the same way.
"""
from fastapi import HTTPException
from sqlmodel import Session, select

from app import tmdb
from app.models import Movie
from app.schemas import MovieCreate


def list_movies(session: Session) -> list[Movie]:
    return session.exec(select(Movie).order_by(Movie.added_at.desc())).all()


def get_movie(movie_id: int, session: Session) -> Movie:
    movie = session.get(Movie, movie_id)
    if movie is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return movie


def _movie_fields_from_tmdb(details: dict) -> dict:
    """Maps a raw TMDB movie details response onto Movie's fields."""
    release_date = details.get("release_date") or ""
    return {
        "title": details["title"],
        "year": int(release_date[:4]) if release_date else None,
        "poster_path": details.get("poster_path"),
        "overview": details.get("overview"),
    }


def create_movie(movie: MovieCreate, session: Session) -> Movie:
    if session.exec(select(Movie).where(Movie.tmdb_id == movie.tmdb_id)).first():
        raise HTTPException(status_code=409, detail="This movie is already on your wishlist")

    details = tmdb.get_movie(movie.tmdb_id)
    db_movie = Movie(tmdb_id=details["id"], **_movie_fields_from_tmdb(details))

    session.add(db_movie)
    session.commit()
    session.refresh(db_movie)
    return db_movie


def resync_movie(movie_id: int, session: Session) -> Movie:
    """Re-fetches a TMDB-linked entry's title/year/poster/overview from TMDB
    via its stored tmdb_id, pulling in any TMDB-side correction."""
    movie = get_movie(movie_id, session)
    if movie.tmdb_id is None:
        raise HTTPException(status_code=400, detail="This entry has no tmdb_id to re-sync from")

    details = tmdb.get_movie(movie.tmdb_id)
    for field, value in _movie_fields_from_tmdb(details).items():
        setattr(movie, field, value)

    session.add(movie)
    session.commit()
    session.refresh(movie)
    return movie


def delete_movie(movie_id: int, session: Session) -> None:
    movie = get_movie(movie_id, session)
    session.delete(movie)
    session.commit()
