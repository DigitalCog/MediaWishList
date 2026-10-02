"""
Server-rendered HTML UI, backed by the same business logic as the JSON API
(app/services.py). Uses HTMX for partial-page updates without a JS build step.

TODO 12: add filters to the Search page (e.g. "filter unowned" to hide
results already on the wishlist; more filters likely to follow).
TODO 17: replace the sidebar's placeholder emoji + text branding with a
proper logo.
TODO 68: add a "Buy Me a Coffee" (or similar) support/donation link -
natural home is the sidebar alongside the "API Docs" secondary link
(base.html's nav-link-secondary), though the Settings page is also a
reasonable spot. Needs an actual link URL (not decided here) and
probably a small icon, same "no real branding assets yet" gap as
TODO 17 - worth doing together if both land around the same time.
TODO 18: add a movie detail view (e.g. a modal or dedicated page) showing
the synopsis/overview when a card is clicked, for both wishlist and
search-result items. MediaItem.overview is already fetched/stored from TMDB
but never displayed anywhere in the UI.
TODO 22: extend the detail view (TODO 18) with a "similar movies" section,
via TMDB's similar/recommendations endpoint.
TODO 78: a "Factory reset" action on the Settings page that puts the
instance back to a fresh install. Admin-only (auth.require_admin), and
behind a strong confirmation (e.g. typing the instance name
or "RESET", not a single click) since it's irreversible from the UI.
Likely scope: delete every MediaItem, reset the Settings row to its
defaults (env-locked fields stay env-driven, as always), clear the
poster cache (app.posters.POSTER_DIR), delete all User rows and
regenerate the session secret - so everyone is signed out and the next
visit lands on /setup again - and re-apply scheduler state from the
fresh defaults without a restart. Take an automatic backup first
(app.scheduler._backup_database) as a safety net. Decided with the
user (2026-09-24): existing backups in /config/backups survive the reset;
wiping them is its own separate action (same admin-only + strong
confirmation), never part of the reset itself. Partial resets are wanted
too (e.g. wipe the list but keep accounts/settings) - which pieces get
their own checkbox or button is still to be designed.
TODO 79: show more detail per scheduled job on the Settings page.
Today each job's row (_settings_form.html's {% for job_id in
toggleable_jobs %} loop) only shows a checkbox, its cron field, and the
next scheduled run time (job_next_run_iso) - nothing about what actually
happened last time. A scheduled run's failure is only ever logged
(app/scheduler.py's various logger.error calls), never surfaced in the
UI; the "Run now" button's result (_job_run_result.html's "Done"/"Failed
- see logs") is shown once, right after clicking, then gone on the next
page load. Needs a persisted last-run record per job (e.g. a small table
or a JSON column keyed by job_id: timestamp + success/failure + a short
message) that both the real scheduled run and "Run now" write to, so a
normal Settings-page load shows each job's last outcome alongside its
next-run time, not just immediately after a manual click.
TODO 62: the format-toggle buttons on an owned card (see
_media_item_card.html) are a fixed set (Blu-ray/DVD/Digital), not true
free-text entry - app.models.MediaItem.media_formats itself is still a
free-text JSON array (set_media_formats accepts any string, see
tests/api/test_media_items.py), so a custom value is only reachable via the
JSON API today. Revisit with an actual text-input/tag-entry UI if fixed
options prove too limiting.
TODO 70: the poster-card (_media_item_card.html) still looks "off" in
compact grid density (TODO 16) even after the density-scale rework -
per user (2026-09-17), the deeper issue isn't the scaling math, it's
that the card leans on a full-width stacked <button> for every action
(Mark Owned/Owned, Remove, plus up to 3 more format-toggle buttons when
owned) - a UI pattern that doesn't have anywhere
good to go as the card gets smaller, no matter how the numbers are
tuned. Suggests separating the card into its own more self-contained/
localized component (clearer internal structure, e.g. a Jinja macro
with parameters instead of a plain include, possibly less reliant on
stacking full-width buttons for every action - icons, a menu, etc.) so
this kind of layout work is easier to iterate on in isolation from the
rest of the page's CSS. Explicitly not resolved now - current density
implementation (base.html's --density-scale) stays as-is; this is about
a future redesign of the card itself, not another density tuning pass.
TODO 66: let a wishlist (not-yet-owned) entry also carry a desired
media_formats selection (e.g. "I specifically want this on Blu-ray"),
shown as a badge/label on its wishlist card - today the format-toggle
buttons (TODO 62) only ever render `{% if item.owned %}`. (Naming note:
the ask was phrased as "media type," but that name is already taken by
MediaItem.media_type, movie vs TV - this is about media_formats, the
field TODO 54 added.) Needs:
  - app.services.set_media_formats currently rejects setting formats on
    a non-owned item (422 "media_formats can only be set on an owned
    item") - that check would need to change.
  - app.services.set_owned(owned=False) currently clears media_formats
    back to [] whenever an item is unmarked owned - if a format
    selection is meant to persist as a standing preference regardless of
    owned status, that clear-on-unmark can't keep firing unconditionally.
  - _media_item_card.html's format-toggle buttons would need to also
    render for a wishlisted (not owned) item, presumably the same fixed
    Blu-ray/DVD/Digital set.
  - Open question, not resolved here - needs a user decision before
    building this, since it changes the data model rather than just the
    UI: is "desired format while wishlisted" and "actual format once
    owned" the same media_formats value carried straight through (you
    buy what you wanted, so no separate concept needed), or two distinct
    fields (a wishlist-time preference vs. a purchase-time record that
    could legitimately differ)?
TODO 67: let a Search-page result be added directly as owned, skipping
the wishlist step entirely - e.g. picking up a DVD in a store, no need
to Add then separately Mark Owned after. _search_result_item.html's
"Add" button (hx-post="/ui/media-items") only ever creates a MediaItem
with owned=False (services.create_media_item's default) today. Needs:
  - app.schemas.MediaItemCreate gains an `owned: bool = False` field (or
    a parallel "add as owned" param/endpoint), threaded through to
    services.create_media_item so the created row starts owned=True
    directly instead of needing a follow-up PATCH/POST .../owned call.
  - A second button on the search result card (e.g. "Already Own It")
    alongside the existing Add button, posting owned=true. Should
    probably let a format be picked at the same time via the same
    fixed toggle set as owned cards elsewhere (TODO 62) - tightly
    related to TODO 66's "desired/actual format" question, likely worth
    resolving together rather than separately.
  - in_library detection (library.check_in_library, already run
    unconditionally inside create_media_item) doesn't need to change -
    owned and in_library already are, and should stay, independent
    booleans.
  - Conceptually the same "create a MediaItem already owned=True" path
    TODO 64's Plex auto-import needs too - worth sharing implementation
    between the two rather than building it twice.
TODO 56: the Search page's Movies/TV/All dropdown (TODO 51) doesn't push
its selection into the browser's URL/history when changed via htmx -
only a direct /search?media_type= link or reload reflects it, matching
the Wishlist page's ?sort= in that one respect but not when live-
switching the filter. Fixing that properly needs /ui/search folded into
/search itself (checking the HX-Request header to return either the
fragment or the full page from one route), the way wishlist_page already
does - only then can hx-push-url="true" push a URL that's safe to reload,
since /ui/search and /search are currently separate routes.
"""
import logging
from typing import Literal
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Session, select

from app import auth, library, posters, scheduler, services, tmdb
from app.database import get_session
from app.models import User
from app.schemas import MediaItemCreate

logger = logging.getLogger(__name__)

# HTML pages and htmx fragment routes aren't an API - kept out of /docs.
router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory="app/templates")

NAV_LABELS = {"wishlist": "Wishlist", "library": "Library", "search": "Search", "settings": "Settings"}
JOB_LABELS = {
    "check_plex": "Plex library check",
    "backup_database": "Database backup",
    "maintain_database": "Database maintenance (VACUUM)",
    "cleanup_posters": "Poster cache cleanup",
}
# Per user: checkboxes weren't enough, then a per-job "Every <amount>
# <unit>" interval still wasn't the ask - each toggleable job gets a full
# crontab expression instead (app.scheduler.parse_cron/DEFAULT_CRON),
# rather than sharing scheduler_interval_minutes (heartbeat-only now).
JOB_CRON_FIELDS = {
    "check_plex": {"field": "check_plex_cron"},
    "backup_database": {"field": "backup_cron"},
    "maintain_database": {"field": "maintain_database_cron"},
    "cleanup_posters": {"field": "poster_cleanup_cron"},
}


def _job_next_run_iso(job_id: str) -> str | None:
    """Raw ISO timestamp for base.html's JS to localize into the viewer's
    own timezone/locale (Intl.DateTimeFormat) - server-side formatting
    would only ever show the server's own timezone, per user."""
    next_run = scheduler.get_next_run_time(job_id)
    return next_run.isoformat() if next_run is not None else None


def _base_context(session: Session) -> dict:
    """Shared by every full-page route - base.html renders the sidebar
    (nav_order/nav_labels) and applies the theme/grid_density preference on
    all of them. _settings_context folds this in too, since the Settings
    page's own widgets (nav-order drag list, theme/density dropdowns) reuse
    the same values."""
    settings = services.get_settings(session)
    return {
        "nav_order": services.resolve_nav_order(settings.nav_order),
        "nav_labels": NAV_LABELS,
        "theme": settings.theme,
        "grid_density": settings.grid_density,
    }


def _wishlist_tmdb_map(session: Session) -> dict[tuple[int, str], int]:
    """(tmdb_id, media_type) -> internal wishlist item id, for entries that
    came from TMDB. Keyed on the pair, not tmdb_id alone, since a movie and
    a TV show can share the same TMDB id."""
    return {(m.tmdb_id, m.media_type): m.id for m in services.list_media_items(session) if m.tmdb_id is not None}


def _normalize_search_result(result: dict) -> dict:
    """Maps a raw, media_type-tagged TMDB search result (from tmdb.search)
    onto the common id/title/year/media_type/poster_path shape the search
    templates render, regardless of whether it came from a movie or TV
    lookup (movie: title/release_date, TV: name/first_air_date)."""
    media_type = result.get("media_type", "movie")
    if media_type == "tv":
        title = result.get("name")
        date = result.get("first_air_date") or ""
    else:
        title = result.get("title")
        date = result.get("release_date") or ""
    return {
        "id": result["id"],
        "title": title,
        "year": int(date[:4]) if date else None,
        "media_type": media_type,
        "poster_path": result.get("poster_path"),
    }


def _render_search_item(
    *,
    result_id: int,
    media_type: str,
    title: str,
    year: int | None,
    poster_path: str | None,
    wishlist_id: int | None,
) -> str:
    """Renders a single search-result card as an out-of-band swap, so a
    visible search result can flip between Add/Remove without re-searching."""
    template = templates.get_template("_search_result_item.html")
    # str(...): a macro's return value is markupsafe.Markup, and concatenating
    # a plain str with Markup via `+` HTML-escapes the plain str (Markup's
    # __radd__ takes priority over str.__add__). Converting to a plain str
    # here avoids silently double-escaping the wishlist-list HTML it's joined with.
    return str(template.module.render(
        result_id=result_id,
        media_type=media_type,
        title=title,
        year=year,
        poster_path=poster_path,
        wishlist_id=wishlist_id,
        oob=True,
    ))


def _wishlist_view(request: Request) -> tuple[str, bool]:
    """The (sort, hide_owned) the Wishlist page is currently showing, read
    from htmx's HX-Current-URL header - an out-of-band refresh triggered
    from that page (e.g. Mark Owned) must re-render the same view the user
    is looking at, not the unsorted/unfiltered default. Defaults when the
    request came from any other page."""
    current = urlsplit(request.headers.get("HX-Current-URL", ""))
    if current.path != "/wishlist":
        return "added_at", False
    params = parse_qs(current.query)
    sort = params.get("sort", ["added_at"])[0]
    hide_owned = params.get("hide_owned", [""])[0].lower() in ("1", "true", "on")
    return sort, hide_owned


def _render_wishlist_oob(session: Session, request: Request) -> str:
    """Renders the wishlist grid as an out-of-band swap. Applied only if
    #wishlist exists on the page the request came from (e.g. the Wishlist
    page itself), and silently skipped otherwise — so Add/Remove buttons
    don't need #wishlist to exist as their primary hx-target."""
    sort, hide_owned = _wishlist_view(request)
    items = services.list_media_items(session, sort=sort, hide_owned=hide_owned)
    items_html = templates.get_template("_media_items.html").render(items=items)
    return f'<div id="wishlist" hx-swap-oob="innerHTML">{items_html}</div>'


def _group_owned_items(items: list, group_by: str) -> list[tuple[str, list]]:
    """Splits owned items into (section label, items) pairs for the Library
    page, per the Settings-configurable library_group_by. Empty sections are
    dropped by the caller-facing helpers below, not here, so this stays a
    pure grouping function."""
    if group_by == "format":
        by_format: dict[str, list] = {}
        unspecified = []
        for item in items:
            if not item.media_formats:
                unspecified.append(item)
            for media_format in item.media_formats:
                by_format.setdefault(media_format, []).append(item)
        sections = [(media_format, by_format[media_format]) for media_format in sorted(by_format)]
        if unspecified:
            sections.append(("Unspecified", unspecified))
        return sections

    movies = [item for item in items if item.media_type == "movie"]
    tv_shows = [item for item in items if item.media_type == "tv"]
    return [("Movies", movies), ("TV", tv_shows)]


def _library_sections(session: Session, sort: str = "added_at") -> list[tuple[str, list]]:
    items = services.list_owned_media_items(session, sort=sort)
    group_by = services.get_settings(session).library_group_by
    sections = _group_owned_items(items, group_by)
    return [(label, section_items) for label, section_items in sections if section_items]


def _render_library_oob(session: Session) -> str:
    """Renders the Library page's grouped sections as an out-of-band swap -
    same #wishlist-applied-only-if-present pattern as _render_wishlist_oob,
    so marking/unmarking Owned or toggling a format elsewhere keeps the
    Library grid in sync if it's the page currently open."""
    sections_html = templates.get_template("_library_sections.html").render(sections=_library_sections(session))
    return f'<div id="library" hx-swap-oob="innerHTML">{sections_html}</div>'


@router.get("/")
def index():
    return RedirectResponse(url="/wishlist")


def _auth_page(request: Request, session: Session, name: str, status_code: int = 200, **context):
    """setup.html/login.html - full pages without the app sidebar, but
    still themed like the rest of the app."""
    return templates.TemplateResponse(
        request=request, name=name, context={**_base_context(session), **context}, status_code=status_code
    )


@router.get("/setup")
def setup_page(request: Request, session: Session = Depends(get_session)):
    """First-run only: creates the admin account. Once any account exists
    this is closed for good - more users come from an admin later."""
    if auth.user_count(session) > 0:
        return RedirectResponse("/login", status_code=303)
    return _auth_page(request, session, "setup.html")


@router.post("/setup")
def setup_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    password_confirm: str = Form(""),
    session: Session = Depends(get_session),
):
    if auth.user_count(session) > 0:
        return RedirectResponse("/login", status_code=303)
    if password != password_confirm:
        return _auth_page(request, session, "setup.html", 400, error="Passwords don't match.", username=username)
    try:
        user = auth.create_user(session, username, password, is_admin=True)
    except ValueError as exc:
        return _auth_page(request, session, "setup.html", 400, error=str(exc), username=username)
    auth.log_in(request, user)
    return RedirectResponse(auth.DEFAULT_LANDING, status_code=303)


@router.get("/login")
def login_page(request: Request, next_url: str = Query("", alias="next"), session: Session = Depends(get_session)):
    if auth.user_count(session) == 0:
        return RedirectResponse("/setup", status_code=303)
    if auth.current_user(request, session) is not None:
        return RedirectResponse(auth.safe_next(next_url), status_code=303)
    return _auth_page(request, session, "login.html", next=next_url)


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next_url: str = Form("", alias="next"),
    session: Session = Depends(get_session),
):
    ip = request.client.host if request.client else "unknown"
    context = {"next": next_url, "username": username}
    if auth.login_limiter.is_blocked(ip):
        return _auth_page(
            request, session, "login.html", 429,
            error="Too many failed sign-in attempts. Try again in a few minutes.", **context,
        )
    user = auth.authenticate(session, username, password)
    if user is None:
        auth.login_limiter.record_failure(ip)
        return _auth_page(request, session, "login.html", 401, error="Invalid username or password.", **context)
    auth.login_limiter.reset(ip)
    auth.log_in(request, user)
    return RedirectResponse(auth.safe_next(next_url), status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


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
def wishlist_page(
    request: Request, sort: str = "added_at", hide_owned: bool = False, session: Session = Depends(get_session)
):
    items = services.list_media_items(session, sort=sort, hide_owned=hide_owned)
    if request.headers.get("HX-Request") == "true":
        # The sort/Hide owned controls re-request this same URL via htmx,
        # targeting #wishlist - just the fragment, not the full page around it.
        return HTMLResponse(templates.get_template("_media_items.html").render(items=items))
    return templates.TemplateResponse(
        request=request,
        name="wishlist.html",
        context={
            "items": items,
            "active": "wishlist",
            "sort": sort,
            "hide_owned": hide_owned,
            **_base_context(session),
        },
    )


@router.get("/library")
def library_page(request: Request, sort: str = "added_at", session: Session = Depends(get_session)):
    sections = _library_sections(session, sort)
    if request.headers.get("HX-Request") == "true":
        return HTMLResponse(templates.get_template("_library_sections.html").render(sections=sections))
    return templates.TemplateResponse(
        request=request,
        name="library.html",
        context={"sections": sections, "active": "library", "sort": sort, **_base_context(session)},
    )


@router.get("/search")
def search_page(
    request: Request, media_type: Literal["movie", "tv", "all"] = "all", session: Session = Depends(get_session)
):
    return templates.TemplateResponse(
        request=request,
        name="search.html",
        context={"active": "search", "media_type": media_type, **_base_context(session)},
    )


def _settings_context(session: Session) -> dict:
    return {
        "settings": services.get_settings(session),
        "log_level_locked": services.LOG_LEVEL is not None,
        "scheduler_interval_locked": services.SCHEDULER_INTERVAL_MINUTES is not None,
        "asset_dir_locked": services.ASSET_DIR is not None,
        "toggleable_jobs": scheduler.configured_toggleable_jobs(),
        "job_labels": JOB_LABELS,
        "job_cron_fields": JOB_CRON_FIELDS,
        "job_next_run_iso": {
            job_id: _job_next_run_iso(job_id) for job_id in scheduler.configured_toggleable_jobs()
        },
        **_base_context(session),
    }


@router.get("/settings")
def settings_page(
    request: Request, user: User = Depends(auth.require_user), session: Session = Depends(get_session)
):
    if not user.is_admin:
        return templates.TemplateResponse(
            request=request, name="forbidden.html", context=_base_context(session), status_code=403
        )
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context={
            "active": "settings",
            **_settings_context(session),
            **_users_context(session, user),
            "api_key": auth.get_api_key(session),
            "plex": services.get_plex_config(session),
        },
    )


@router.post("/ui/settings/api-key", dependencies=[Depends(auth.require_admin)])
def ui_regenerate_api_key(session: Session = Depends(get_session)):
    html = templates.get_template("_api_key_section.html").render(
        api_key=auth.regenerate_api_key(session),
        api_key_message="New key generated - update anything that used the old one.",
    )
    return HTMLResponse(html)


def _users_context(session: Session, current_user: User, error: str | None = None, message: str | None = None):
    return {
        "users": session.exec(select(User).order_by(User.username)).all(),
        "current_user": current_user,
        "users_error": error,
        "users_message": message,
    }


def _render_users_section(session: Session, current_user: User, error: str | None = None, message: str | None = None):
    """The Users section is re-rendered whole after every user action. Always
    a 200, error or not - htmx doesn't swap 4xx responses, and the error
    message has to reach the page."""
    html = templates.get_template("_users_section.html").render(
        **_users_context(session, current_user, error, message)
    )
    return HTMLResponse(html)


def _get_user_or_404(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/ui/users")
def ui_add_user(
    username: str = Form(""),
    password: str = Form(""),
    is_admin: bool = Form(False),
    admin: User = Depends(auth.require_admin),
    session: Session = Depends(get_session),
):
    try:
        created = auth.create_user(session, username, password, is_admin=is_admin)
    except ValueError as exc:
        return _render_users_section(session, admin, error=str(exc))
    return _render_users_section(session, admin, message=f"Added {created.username}.")


@router.post("/ui/users/{user_id}/admin")
def ui_set_user_admin(
    user_id: int,
    is_admin: bool = Form(...),
    admin: User = Depends(auth.require_admin),
    session: Session = Depends(get_session),
):
    target = _get_user_or_404(session, user_id)
    try:
        auth.set_admin(session, target, is_admin)
    except ValueError as exc:
        return _render_users_section(session, admin, error=str(exc))
    return _render_users_section(session, admin)


@router.post("/ui/users/{user_id}/password")
def ui_set_user_password(
    request: Request,
    user_id: int,
    password: str = Form(""),
    admin: User = Depends(auth.require_admin),
    session: Session = Depends(get_session),
):
    """Also signs that user out everywhere (auth.set_password). If an admin
    resets their own password here, their current session is kept."""
    target = _get_user_or_404(session, user_id)
    try:
        auth.set_password(session, target, password)
    except ValueError as exc:
        return _render_users_section(session, admin, error=str(exc))
    if target.id == admin.id:
        auth.log_in(request, target)
    return _render_users_section(session, admin, message=f"Password set for {target.username}.")


@router.delete("/ui/users/{user_id}")
def ui_delete_user(user_id: int, admin: User = Depends(auth.require_admin), session: Session = Depends(get_session)):
    target = _get_user_or_404(session, user_id)
    username = target.username
    try:
        auth.delete_user(session, target, acting_user=admin)
    except ValueError as exc:
        return _render_users_section(session, admin, error=str(exc))
    return _render_users_section(session, admin, message=f"Deleted {username}.")


@router.get("/account")
def account_page(request: Request, session: Session = Depends(get_session)):
    return templates.TemplateResponse(
        request=request, name="account.html", context={"active": "account", **_base_context(session)}
    )


@router.post("/account/password")
def account_change_password(
    request: Request,
    current_password: str = Form(""),
    new_password: str = Form(""),
    new_password_confirm: str = Form(""),
    user: User = Depends(auth.require_user),
    session: Session = Depends(get_session),
):
    """Ends the account's other sessions (auth.set_password) but keeps this
    one, by logging it back in with the new session_version."""
    context = {"active": "account", **_base_context(session)}
    error = None
    if new_password != new_password_confirm:
        error = "New passwords don't match."
    else:
        try:
            auth.change_own_password(session, user, current_password, new_password)
        except ValueError as exc:
            error = str(exc)
    if error:
        return templates.TemplateResponse(
            request=request, name="account.html", context={**context, "error": error}, status_code=400
        )
    auth.log_in(request, user)
    return templates.TemplateResponse(
        request=request, name="account.html", context={**context, "message": "Password changed."}
    )


@router.post("/ui/settings", dependencies=[Depends(auth.require_admin)])
def ui_update_settings(
    log_level: str | None = Form(None),
    scheduler_interval_minutes: int | None = Form(None),
    asset_dir: str | None = Form(None),
    library_group_by: str | None = Form(None),
    nav_order: str | None = Form(None),
    theme: str | None = Form(None),
    grid_density: str | None = Form(None),
    enabled_jobs: list[str] = Form([]),
    check_plex_cron: str | None = Form(None),
    backup_cron: str | None = Form(None),
    maintain_database_cron: str | None = Form(None),
    poster_cleanup_cron: str | None = Form(None),
    session: Session = Depends(get_session),
):
    current = services.get_settings(session)
    disabled_jobs = [job_id for job_id in scheduler.configured_toggleable_jobs() if job_id not in enabled_jobs]
    services.update_settings(
        session,
        log_level=log_level if log_level is not None else current.log_level,
        scheduler_interval_minutes=(
            scheduler_interval_minutes if scheduler_interval_minutes is not None else current.scheduler_interval_minutes
        ),
        asset_dir=asset_dir if asset_dir is not None else current.asset_dir,
        library_group_by=library_group_by if library_group_by is not None else current.library_group_by,
        nav_order=nav_order.split(",") if nav_order is not None else current.nav_order,
        theme=theme if theme is not None else current.theme,
        grid_density=grid_density if grid_density is not None else current.grid_density,
        disabled_jobs=disabled_jobs,
        check_plex_cron=check_plex_cron if check_plex_cron is not None else current.check_plex_cron,
        backup_cron=backup_cron if backup_cron is not None else current.backup_cron,
        maintain_database_cron=(
            maintain_database_cron if maintain_database_cron is not None else current.maintain_database_cron
        ),
        poster_cleanup_cron=(
            poster_cleanup_cron if poster_cleanup_cron is not None else current.poster_cleanup_cron
        ),
    )
    html = templates.get_template("_settings_form.html").render(**_settings_context(session))
    return HTMLResponse(html)


@router.get("/ui/settings/plex-status", dependencies=[Depends(auth.require_admin)])
def ui_plex_status():
    """Lazily loaded by the Settings page (hx-trigger="load") rather than
    computed while rendering /settings itself, so a slow/unreachable Plex
    host can't block the whole page. Follows the saved Plex settings live."""
    client = library.get_plex_client()
    if client is None:
        status = "not_configured"
    elif client.check_connection():
        status = "connected"
    else:
        status = "error"
    html = templates.get_template("_plex_status.html").render(status=status)
    return HTMLResponse(html)


@router.post("/ui/settings/plex", dependencies=[Depends(auth.require_admin)])
def ui_update_plex_settings(
    plex_host: str = Form(""),
    plex_port: str = Form(""),
    plex_token: str = Form(""),
    clear_plex_token: bool = Form(False),
    session: Session = Depends(get_session),
):
    """Re-renders the whole Plex section (including a fresh status check).
    Always a 200, error or not - htmx doesn't swap 4xx responses."""
    error = message = None
    try:
        services.update_plex_settings(
            session, host=plex_host, port=plex_port, token=plex_token, clear_token=clear_plex_token
        )
        message = "Plex settings saved."
    except ValueError as exc:
        error = str(exc)
    html = templates.get_template("_plex_section.html").render(
        plex=services.get_plex_config(session), plex_error=error, plex_message=message
    )
    return HTMLResponse(html)


@router.post("/ui/settings/jobs/{job_id}/run", dependencies=[Depends(auth.require_admin)])
def ui_run_job_now(job_id: str):
    """Backs each scheduled job's "Run now" button on the Settings page.
    Runs synchronously within the request so the outcome can be shown
    inline next to the button; a failure is logged and rendered as an
    error rather than a 500, the same way a failed scheduled run only
    ever gets logged."""
    if job_id not in scheduler.configured_toggleable_jobs():
        raise HTTPException(status_code=404, detail=f"Unknown job: {job_id}")
    try:
        scheduler.run_job_now(job_id)
        ok = True
    except Exception:
        logger.exception("Run now failed for job %s", job_id)
        ok = False
    html = templates.get_template("_job_run_result.html").render(ok=ok)
    return HTMLResponse(html)


@router.get("/ui/search")
def ui_search(
    request: Request,
    query: str = "",
    media_type: Literal["movie", "tv", "all"] = "all",
    session: Session = Depends(get_session),
):
    raw_results = tmdb.search(query, media_type) if query else []
    results = [_normalize_search_result(result) for result in raw_results]
    wishlist_map = _wishlist_tmdb_map(session)
    return templates.TemplateResponse(
        request=request,
        name="_search_results.html",
        context={"results": results, "query": query, "wishlist_map": wishlist_map},
    )


@router.post("/ui/media-items")
def ui_add_media_item(
    request: Request,
    tmdb_id: int = Form(...),
    media_type: Literal["movie", "tv"] = Form("movie"),
    session: Session = Depends(get_session),
):
    item = services.create_media_item(MediaItemCreate(tmdb_id=tmdb_id, media_type=media_type), session)
    item_html = _render_search_item(
        result_id=tmdb_id,
        media_type=item.media_type,
        title=item.title,
        year=item.year,
        poster_path=item.poster_path,
        wishlist_id=item.id,
    )
    return HTMLResponse(_render_wishlist_oob(session, request) + item_html)


@router.post("/ui/media-items/{item_id}/owned")
def ui_set_owned(
    item_id: int, request: Request, owned: bool = Form(...), session: Session = Depends(get_session)
):
    services.set_owned(item_id, owned, session)
    return HTMLResponse(_render_wishlist_oob(session, request) + _render_library_oob(session))


@router.post("/ui/media-items/{item_id}/media-formats")
def ui_toggle_media_format(item_id: int, format: str = Form(...), session: Session = Depends(get_session)):
    """Backs each owned card's format toggle buttons (Blu-ray/DVD/Digital -
    see _media_item_card.html, TODO 62 on the fixed set). Re-renders just the
    clicked card directly (works on the Wishlist page, which has no
    #library), plus a #library out-of-band refresh for correctness when
    Format grouping is active - a multi-format item can appear in more than
    one section, which a single-card swap alone can't account for."""
    item = services.toggle_media_format(item_id, format, session)
    card_html = templates.get_template("_media_item_card.html").render(item=item)
    return HTMLResponse(card_html + _render_library_oob(session))


@router.delete("/ui/media-items/{item_id}")
def ui_delete_media_item(item_id: int, request: Request, session: Session = Depends(get_session)):
    item = services.get_media_item(item_id, session)
    # Captured before delete: the ORM object is expired once the row is gone.
    tmdb_id, media_type, title, year, poster_path = (
        item.tmdb_id, item.media_type, item.title, item.year, item.poster_path
    )

    services.delete_media_item(item_id, session)
    wishlist_oob = _render_wishlist_oob(session, request)
    library_oob = _render_library_oob(session)

    if tmdb_id is None:
        return HTMLResponse(wishlist_oob + library_oob)

    item_html = _render_search_item(
        result_id=tmdb_id, media_type=media_type, title=title, year=year, poster_path=poster_path, wishlist_id=None
    )
    return HTMLResponse(wishlist_oob + library_oob + item_html)
