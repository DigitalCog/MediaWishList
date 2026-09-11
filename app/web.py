"""
Server-rendered HTML UI, backed by the same business logic as the JSON API
(app/services.py). Uses HTMX for partial-page updates without a JS build step.

TODO 12: add filters to the Search page (e.g. "filter unowned" to hide
results already on the wishlist; more filters likely to follow).
TODO 15: Settings page — add a Theme option (Light/Dark, possibly more)
that overrides the current prefers-color-scheme-only behavior. Backend
settings storage now exists (app.models.Settings, app.services.get_settings/
update_settings) - add a theme field there rather than localStorage/cookies.
TODO 16: Settings page — add a grid density option ("Compact"/"Comfy",
etc.) controlling the padding/sizing of the poster grid used by both the
Search page and the wishlist.
TODO 17: replace the sidebar's placeholder emoji + text branding with a
proper logo.
TODO 18: add a movie detail view (e.g. a modal or dedicated page) showing
the synopsis/overview when a card is clicked, for both wishlist and
search-result items. MediaItem.overview is already fetched/stored from TMDB
but never displayed anywhere in the UI.
TODO 22: extend the detail view (TODO 18) with a "similar movies" section,
via TMDB's similar/recommendations endpoint.
TODO 25: Settings page — add a way to enable/disable individual scheduled
jobs, alongside the check-interval control that already exists there. The
SQLite backup job (TODO 24) already exists and is toggleable today;
Plex/Jellyfin checks (TODO 38/41) still need their clients built first.
TODO 51: TV series in the Search UI, now that TODO 50 (app/tmdb.py) has
TMDB TV lookups. A three-way filter on the Search page - Movies / TV /
All, defaulting to All - re-triggers /ui/search via htmx same as the query
input does today. "All" should use a new tmdb.search_multi (TMDB's
/search/multi, filtering out media_type="person") rather than merging two
separate search_movies/search_tv calls, since TMDB already ranks/
interleaves them. Each result needs normalizing to common title/year/
media_type keys before reaching the template (movie: title/release_date,
TV: name/first_air_date), and _search_result_item.html's Add/Remove flow
needs to pass media_type through to POST /ui/media-items so
app.services.create_media_item knows whether to call tmdb.get_movie or
tmdb.get_tv. Also needs app.schemas.MediaItemCreate to gain a media_type
field, and both _wishlist_tmdb_map (app/web.py) and create_media_item's
duplicate check (app/services.py) to key on (tmdb_id, media_type) instead
of tmdb_id alone - a movie and a TV show can share the same TMDB id. The
wishlist grid itself (_media_items.html) needs no changes - it already
just renders whatever MediaItem rows app.services.list_media_items
returns, regardless of media_type.
TODO 53: a Library page/section showing every MediaItem the user owns
(owned=True) - the "shopping list already bought" counterpart to the
Wishlist page. Section movies and TV apart and/or offer the same
Movies/TV/All filter as TODO 51's Search page. Likely reuses the same
poster-grid components as Wishlist/Search (_media_items.html or a variant
of it), showing each entry's media_formats (app.models.MediaItem,
TODO 54) alongside it.
"""
import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from app import posters, services, tmdb
from app.database import get_session
from app.schemas import MediaItemCreate

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _wishlist_tmdb_map(session: Session) -> dict[int, int]:
    """tmdb_id -> internal wishlist item id, for entries that came from TMDB."""
    return {m.tmdb_id: m.id for m in services.list_media_items(session) if m.tmdb_id is not None}


def _render_search_item(*, result_id: int, title: str, year: int | None, poster_path: str | None, wishlist_id: int | None) -> str:
    """Renders a single search-result card as an out-of-band swap, so a
    visible search result can flip between Add/Remove without re-searching."""
    template = templates.get_template("_search_result_item.html")
    # str(...): a macro's return value is markupsafe.Markup, and concatenating
    # a plain str with Markup via `+` HTML-escapes the plain str (Markup's
    # __radd__ takes priority over str.__add__). Converting to a plain str
    # here avoids silently double-escaping the wishlist-list HTML it's joined with.
    return str(template.module.render(
        result_id=result_id, title=title, year=year, poster_path=poster_path, wishlist_id=wishlist_id, oob=True
    ))


def _render_wishlist_oob(session: Session) -> str:
    """Renders the wishlist grid as an out-of-band swap. Applied only if
    #wishlist exists on the page the request came from (e.g. the Wishlist
    page itself), and silently skipped otherwise — so Add/Remove buttons
    don't need #wishlist to exist as their primary hx-target."""
    items = services.list_media_items(session)
    items_html = templates.get_template("_media_items.html").render(items=items)
    return f'<div id="wishlist" hx-swap-oob="innerHTML">{items_html}</div>'


@router.get("/")
def index():
    return RedirectResponse(url="/wishlist")


@router.get("/posters/{poster_path:path}")
def get_poster(poster_path: str):
    """Serves a poster from the local cache, fetching and caching it from
    TMDB first if needed. Returns 404 (not a 500) if TMDB is unreachable and
    nothing is cached yet, so a page load never breaks over a missing image."""
    try:
        cache_path = posters.ensure_cached(f"/{poster_path}")
    except httpx.HTTPError:
        raise HTTPException(status_code=404, detail="Poster not available")
    return FileResponse(cache_path)


@router.get("/wishlist")
def wishlist_page(request: Request, sort: str = "added_at", session: Session = Depends(get_session)):
    items = services.list_media_items(session, sort=sort)
    if request.headers.get("HX-Request") == "true":
        # The sort dropdown re-requests this same URL via htmx, targeting
        # #wishlist - just the fragment, not the full page around it.
        return HTMLResponse(templates.get_template("_media_items.html").render(items=items))
    return templates.TemplateResponse(
        request=request, name="wishlist.html", context={"items": items, "active": "wishlist", "sort": sort}
    )


@router.get("/search")
def search_page(request: Request):
    return templates.TemplateResponse(request=request, name="search.html", context={"active": "search"})


def _settings_context(session: Session) -> dict:
    return {
        "settings": services.get_settings(session),
        "log_level_locked": services.LOG_LEVEL is not None,
        "scheduler_interval_locked": services.SCHEDULER_INTERVAL_MINUTES is not None,
        "asset_dir_locked": services.ASSET_DIR is not None,
    }


@router.get("/settings")
def settings_page(request: Request, session: Session = Depends(get_session)):
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={"active": "settings", **_settings_context(session)},
    )


@router.post("/ui/settings")
def ui_update_settings(
    log_level: str | None = Form(None),
    scheduler_interval_minutes: int | None = Form(None),
    asset_dir: str | None = Form(None),
    session: Session = Depends(get_session),
):
    current = services.get_settings(session)
    services.update_settings(
        session,
        log_level=log_level if log_level is not None else current.log_level,
        scheduler_interval_minutes=(
            scheduler_interval_minutes if scheduler_interval_minutes is not None else current.scheduler_interval_minutes
        ),
        asset_dir=asset_dir if asset_dir is not None else current.asset_dir,
    )
    html = templates.get_template("_settings_form.html").render(**_settings_context(session))
    return HTMLResponse(html)


@router.get("/ui/search")
def ui_search(request: Request, query: str = "", session: Session = Depends(get_session)):
    results = tmdb.search_movies(query) if query else []
    wishlist_map = _wishlist_tmdb_map(session)
    return templates.TemplateResponse(
        request=request,
        name="_search_results.html",
        context={"results": results, "query": query, "wishlist_map": wishlist_map},
    )


@router.post("/ui/media-items")
def ui_add_media_item(tmdb_id: int = Form(...), session: Session = Depends(get_session)):
    item = services.create_media_item(MediaItemCreate(tmdb_id=tmdb_id), session)
    item_html = _render_search_item(
        result_id=tmdb_id, title=item.title, year=item.year, poster_path=item.poster_path, wishlist_id=item.id
    )
    return HTMLResponse(_render_wishlist_oob(session) + item_html)


@router.get("/ui/media-items/{item_id}/watch-providers")
def ui_watch_providers(item_id: int, session: Session = Depends(get_session)):
    """Lazily loaded on click (see the "Where to watch?" button in
    _media_items.html) rather than on every wishlist page load - a live
    TMDB call per movie would violate the local-first principle posters.py
    established (TODO 27/29)."""
    providers = services.get_watch_providers(item_id, session)
    html = templates.get_template("_watch_providers.html").render(providers=providers)
    return HTMLResponse(html)


@router.post("/ui/media-items/{item_id}/owned")
def ui_set_owned(item_id: int, owned: bool = Form(...), session: Session = Depends(get_session)):
    services.set_owned(item_id, owned, session)
    return HTMLResponse(_render_wishlist_oob(session))


@router.delete("/ui/media-items/{item_id}")
def ui_delete_media_item(item_id: int, session: Session = Depends(get_session)):
    item = services.get_media_item(item_id, session)
    # Captured before delete: the ORM object is expired once the row is gone.
    tmdb_id, title, year, poster_path = item.tmdb_id, item.title, item.year, item.poster_path

    services.delete_media_item(item_id, session)
    wishlist_oob = _render_wishlist_oob(session)

    if tmdb_id is None:
        return HTMLResponse(wishlist_oob)

    item_html = _render_search_item(
        result_id=tmdb_id, title=title, year=year, poster_path=poster_path, wishlist_id=None
    )
    return HTMLResponse(wishlist_oob + item_html)
