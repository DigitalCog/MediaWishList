"""
Built-in login: password hashing, user accounts, the gate every
request passes through (require_user, installed app-wide in app.main),
cross-site request protection, the login rate limiter and the persisted
session-signing secret. The /setup, /login and /logout pages themselves
live in app/web.py with the other pages.

Sessions are Starlette's signed-cookie SessionMiddleware (see app.main):
the cookie only holds the logged-in user's id and session_version, and
every request re-loads that user - so deleting an account logs it out
everywhere, a password change (which bumps session_version) ends its
other sessions, and a promotion/demotion applies on the very next request.
"""
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import quote, urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy import func
from sqlmodel import Session, select

from app import services
from app.database import get_session
from app.models import User

MIN_PASSWORD_LENGTH = 8
MAX_USERNAME_LENGTH = 64

SESSION_COOKIE = "mediawishlist_session"
# 30 days; SessionMiddleware re-sends the cookie on every response while
# logged in, so this is a sliding expiry - only 30 days of *inactivity*
# logs someone out.
SESSION_MAX_AGE = 30 * 24 * 60 * 60
SESSION_SECRET_FILENAME = "session_secret"

# Reachable without logging in. /logout is harmless logged out, and must
# work even for a session whose user no longer exists.
PUBLIC_PATHS = frozenset({"/health", "/login", "/setup", "/logout"})
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# The API key (X-Api-Key) only ever unlocks the JSON API and its docs -
# never an HTML page or a /ui action, which always need a login session.
API_KEY_HEADER = "X-Api-Key"
API_KEY_PATH_PREFIXES = ("/media-items", "/tmdb/")
API_DOCS_PATHS = frozenset({"/docs", "/redoc", "/openapi.json"})
DEFAULT_LANDING = "/wishlist"

password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """False for a wrong password, a malformed hash, or an account with no
    password at all (e.g. SSO-created, TODO 76/77) - never raises."""
    if not password_hash:
        return False
    try:
        return password_hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def _validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")


def find_user(session: Session, username: str) -> User | None:
    """Case-insensitive - "Alice" and "alice" are the same account."""
    return session.exec(select(User).where(func.lower(User.username) == username.strip().lower())).first()


def user_count(session: Session) -> int:
    return session.exec(select(func.count()).select_from(User)).one()


def create_user(session: Session, username: str, password: str, *, is_admin: bool = False) -> User:
    """Raises ValueError, with a message fit to show the user, for a blank
    or too-long username, a too-short password, or a taken username."""
    username = username.strip()
    if not username:
        raise ValueError("Username is required.")
    if len(username) > MAX_USERNAME_LENGTH:
        raise ValueError(f"Username must be at most {MAX_USERNAME_LENGTH} characters.")
    _validate_password(password)
    if find_user(session, username) is not None:
        raise ValueError("That username is already taken.")

    user = User(username=username, password_hash=hash_password(password), is_admin=is_admin)
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def set_password(session: Session, user: User, password: str) -> None:
    """Also ends every existing session for this account (session_version)
    - call log_in again afterwards to keep the current one."""
    _validate_password(password)
    user.password_hash = hash_password(password)
    user.session_version += 1
    session.add(user)
    session.commit()


def change_own_password(session: Session, user: User, current_password: str, new_password: str) -> None:
    if not verify_password(user.password_hash, current_password):
        raise ValueError("Current password is incorrect.")
    set_password(session, user, new_password)


def admin_count(session: Session) -> int:
    return session.exec(select(func.count()).select_from(User).where(User.is_admin)).one()


def set_admin(session: Session, user: User, is_admin: bool) -> None:
    if user.is_admin and not is_admin and admin_count(session) <= 1:
        raise ValueError("There must always be at least one admin.")
    user.is_admin = is_admin
    session.add(user)
    session.commit()


def delete_user(session: Session, user: User, *, acting_user: User) -> None:
    if user.id == acting_user.id:
        raise ValueError("You can't delete your own account.")
    if user.is_admin and admin_count(session) <= 1:
        raise ValueError("There must always be at least one admin.")
    session.delete(user)
    session.commit()


def authenticate(session: Session, username: str, password: str) -> User | None:
    user = find_user(session, username)
    if user is None:
        # Spend the same hashing time as a real check, so response timing
        # doesn't reveal which usernames exist.
        password_hasher.hash(password)
        return None
    return user if verify_password(user.password_hash, password) else None


def log_in(request: Request, user: User) -> None:
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["session_version"] = user.session_version


def current_user(request: Request, session: Session) -> User | None:
    """None if not logged in, the account is gone, or its password has
    changed since this session logged in."""
    user_id = request.session.get("user_id")
    user = session.get(User, user_id) if user_id is not None else None
    if user is None or request.session.get("session_version", 0) != user.session_version:
        return None
    return user


def safe_next(target: str | None) -> str:
    """Where to send someone after logging in: only ever a path on this
    site, never an absolute or protocol-relative URL - otherwise a crafted
    /login?next= link would be an open redirect."""
    if not target or not target.startswith("/") or target.startswith(("//", "/\\")):
        return DEFAULT_LANDING
    return target


def get_api_key(session: Session) -> str:
    """The instance's API key, generated (and saved) the first time it's
    asked for."""
    settings = services.get_settings(session)
    if not settings.api_key:
        return regenerate_api_key(session)
    return settings.api_key


def regenerate_api_key(session: Session) -> str:
    """Replaces the API key - anything still using the old one gets a 401."""
    settings = services.get_settings(session)
    settings.api_key = secrets.token_urlsafe(32)
    session.add(settings)
    session.commit()
    return settings.api_key


def accepts_api_key(path: str) -> bool:
    return path in API_DOCS_PATHS or path.startswith(API_KEY_PATH_PREFIXES)


def get_or_create_session_secret(data_dir: Path) -> str:
    """The key that signs session cookies. Generated once and kept in
    DATA_DIR (/config in Docker) so logins survive restarts and image
    updates; deleting the file logs everyone out."""
    path = Path(data_dir) / SESSION_SECRET_FILENAME
    if path.exists():
        existing = path.read_text().strip()
        if existing:
            return existing
    secret = secrets.token_urlsafe(48)
    path.write_text(secret)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return secret


class LoginRateLimiter:
    """Blocks an IP after max_failures failed logins within window_seconds.
    In-memory, so it resets on restart - enough to stop an online password
    guesser, not meant as account lockout. Behind a reverse proxy every
    request shares the proxy's IP until TODO 77's TRUSTED_PROXIES exists."""

    def __init__(self, max_failures: int = 5, window_seconds: float = 300, clock=time.monotonic):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, ip: str) -> deque:
        failures = self._failures[ip]
        cutoff = self._clock() - self.window_seconds
        while failures and failures[0] <= cutoff:
            failures.popleft()
        return failures

    def is_blocked(self, ip: str) -> bool:
        with self._lock:
            return len(self._recent(ip)) >= self.max_failures

    def record_failure(self, ip: str) -> None:
        with self._lock:
            self._recent(ip).append(self._clock())

    def reset(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


login_limiter = LoginRateLimiter()


class AuthRedirect(Exception):
    """Raised by require_user; auth_redirect_response turns it into the
    right kind of "go log in" response for the request."""

    def __init__(self, target: str):
        self.target = target


def check_same_origin(request: Request) -> None:
    """Rejects a state-changing request whose Origin (or, failing that,
    Referer) names a different site - defense in depth on top of the
    SameSite=Lax session cookie against cross-site request forgery,
    including login CSRF. Requests with neither header (curl, scripts) pass;
    browsers always send Origin on a cross-site POST."""
    if request.method not in UNSAFE_METHODS:
        return
    source = request.headers.get("origin") or request.headers.get("referer")
    if source is None:
        return
    # X-Forwarded-Host covers a reverse proxy that rewrites Host; a forged
    # one doesn't help an attacker, since a cross-site page can't set
    # custom headers on the victim's request.
    allowed = {request.headers.get("host"), request.headers.get("x-forwarded-host")} - {None}
    if urlsplit(source).netloc not in allowed:
        raise HTTPException(status_code=403, detail="Cross-site request blocked")


def _login_url(request: Request) -> str:
    """/login?next=<where they were going>. For an htmx request that's the
    page it came from (HX-Current-URL), not the fragment endpoint."""
    if request.headers.get("HX-Request") == "true" and request.headers.get("HX-Current-URL"):
        current = urlsplit(request.headers["HX-Current-URL"])
        target = current.path + (f"?{current.query}" if current.query else "")
    else:
        target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    return f"/login?next={quote(target, safe='/')}"


def require_user(request: Request, session: Session = Depends(get_session)) -> User | None:
    """The gate, installed on every route (app.main). Returns the logged-in
    user (also set as request.state.user for templates); None on a
    PUBLIC_PATHS route, or a JSON API/docs request authenticated by a
    valid X-Api-Key; and otherwise raises AuthRedirect - to /setup while
    no account exists yet, else to /login. A wrong API key is a 401 even
    if a login session is also present."""
    check_same_origin(request)
    path = request.url.path
    if path in PUBLIC_PATHS:
        return None

    provided_key = request.headers.get(API_KEY_HEADER)
    if provided_key is not None and accepts_api_key(path):
        if secrets.compare_digest(provided_key.encode(), get_api_key(session).encode()):
            return None
        raise HTTPException(status_code=401, detail="Invalid API key")

    user = current_user(request, session)
    if user is not None:
        request.state.user = user
        return user

    if user_count(session) == 0:
        raise AuthRedirect("/setup")
    raise AuthRedirect(_login_url(request))


def auth_redirect_response(request: Request, exc: AuthRedirect) -> Response:
    """htmx requests get HX-Redirect (a full-page navigation, rather than a
    login page swapped into a fragment); browser page loads get a normal
    redirect; everything else - the JSON API, images - gets a plain 401."""
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=401, headers={"HX-Redirect": exc.target})
    if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(exc.target, status_code=303)
    return JSONResponse({"detail": "Not authenticated"}, status_code=401)


def require_admin(user: User | None = Depends(require_user)) -> User:
    """For admin-only actions (Settings, jobs, user management). A 403
    rather than a redirect - the user is logged in, just not allowed."""
    if user is None or not user.is_admin:
        raise HTTPException(status_code=403, detail="Admins only")
    return user
