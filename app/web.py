"""
Server-rendered HTML UI, backed by the same business logic as the JSON API
(app/services.py). Uses HTMX for partial-page updates without a JS build step.
"""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from app import services, tmdb
from app.database import get_session
from app.schemas import MovieCreate

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/")
def index(request: Request, session: Session = Depends(get_session)):
    movies = services.list_movies(session)
    return templates.TemplateResponse(request=request, name="index.html", context={"movies": movies})


@router.get("/ui/search")
def ui_search(request: Request, query: str = ""):
    results = tmdb.search_movies(query) if query else []
    return templates.TemplateResponse(
        request=request, name="_search_results.html", context={"results": results, "query": query}
    )


@router.post("/ui/movies")
def ui_add_movie(request: Request, tmdb_id: int = Form(...), session: Session = Depends(get_session)):
    services.create_movie(MovieCreate(tmdb_id=tmdb_id), session)
    movies = services.list_movies(session)
    return templates.TemplateResponse(request=request, name="_movie_list.html", context={"movies": movies})


@router.delete("/ui/movies/{movie_id}")
def ui_delete_movie(request: Request, movie_id: int, session: Session = Depends(get_session)):
    services.delete_movie(movie_id, session)
    movies = services.list_movies(session)
    return templates.TemplateResponse(request=request, name="_movie_list.html", context={"movies": movies})
