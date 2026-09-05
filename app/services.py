"""
Wishlist business logic shared by the JSON API (app/main.py) and the HTML
UI (app/web.py), so both talk to the database the same way.
"""
from fastapi import HTTPException
from sqlalchemy import func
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


def create_movie(movie: MovieCreate, session: Session) -> Movie:
    if movie.tmdb_id is not None:
        if session.exec(select(Movie).where(Movie.tmdb_id == movie.tmdb_id)).first():
            raise HTTPException(status_code=409, detail="This movie is already on your wishlist")

        details = tmdb.get_movie(movie.tmdb_id)
        release_date = details.get("release_date") or ""
        db_movie = Movie(
            title=details["title"],
            year=int(release_date[:4]) if release_date else None,
            tmdb_id=details["id"],
            poster_path=details.get("poster_path"),
            overview=details.get("overview"),
        )
    elif movie.title:
        title = movie.title.strip()
        existing = session.exec(
            select(Movie).where(func.lower(Movie.title) == title.lower())
        ).first()
        if existing:
            raise HTTPException(status_code=409, detail="This movie is already on your wishlist")
        db_movie = Movie(title=title, year=movie.year)
    else:
        raise HTTPException(status_code=422, detail="Either title or tmdb_id is required")

    session.add(db_movie)
    session.commit()
    session.refresh(db_movie)
    return db_movie


def delete_movie(movie_id: int, session: Session) -> None:
    movie = get_movie(movie_id, session)
    session.delete(movie)
    session.commit()
