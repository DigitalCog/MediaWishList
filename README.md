# MediaWishList
A Plex and Jellyfin manager for wishlisting movies

## Configuration

Copy `.env.example` to `.env` and fill in a TMDB API key (get one at
https://www.themoviedb.org/settings/api). `.env` is gitignored and is read
both by the app locally (via python-dotenv) and by `docker-compose.yml` (via
`env_file`), so it's the one place to set it regardless of how you run this.

`LOG_LEVEL` and `SCHEDULER_INTERVAL_MINUTES` are also both editable from the
app's Settings page. Only set them in `.env` if you want to pin a value via
docker-compose/environment instead — when set, that always wins over the
Settings page and locks the corresponding field there.

`PLEX_HOST`/`PLEX_PORT`/`PLEX_TOKEN` enable the Plex library check (TODO
38) - `PLEX_HOST` is an IP/hostname only (no scheme or port), and
`PLEX_PORT` defaults to Plex's own default (32400) if unset. Host/port are
split rather than one combined URL so the Unraid template can expose them
as separate fields. `JELLYFIN_URL`/`JELLYFIN_API_KEY` are reserved for the
upcoming Jellyfin client (TODO 41) — setting them doesn't do anything yet.

## Running

**Docker Compose (recommended):**

```
docker compose up --build
```

Serves the app at http://localhost:8000 (the Wishlist page, plus Search and
Settings) and its JSON API (documented at `/docs`), with the SQLite database
persisted to `./config` and cached poster images to `./assets` — kept
separate since posters are just a disposable image cache re-downloadable
from TMDB, not data worth backing up alongside the database.

**Docker, without Compose:**

```
docker build -t mediawishlist .
docker run -p 8000:8000 --env-file .env -v ./config:/config -v ./assets:/assets mediawishlist
```

**Locally, for development:**

```
python -m venv .venv
.venv/Scripts/activate   # .venv/bin/activate on macOS/Linux
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Interactive API docs are served at `/docs` once the app is running.

## Testing

```
pytest
```

Tests run against an in-memory database and never touch TMDB or your real
wishlist data.

## Database migrations

Schema changes are managed by [Alembic](https://alembic.sqlalchemy.org/)
(`migrations/`) and applied automatically on every startup - no manual step
needed for Docker/Unraid deployments. If you change a model in
`app/models.py`, generate the migration against your local dev DB and
commit the result:

```
alembic revision --autogenerate -m "describe the change"
```

Check the generated script under `migrations/versions/` before committing -
autogenerate is a starting point, not a guarantee.

## Unraid

A Community Applications template lives at
[`unraid-templates/mediawishlist.xml`](unraid-templates/mediawishlist.xml),
pointing at the image published by `.github/workflows/publish.yml` on every
push to `main`. It exposes `TMDB_API_KEY` as a required template variable
(get a key at https://www.themoviedb.org/settings/api), the WebUI port, a
`/config` path for the persistent SQLite database, and a separate `/assets`
path for cached poster images — since posters are a disposable cache rather
than data worth protecting, that path can point at any share, not
necessarily the appdata share used for `/config`.

To use it before it's submitted to the public CA feed: in Unraid, go to
**Docker → Add Container**, switch to template mode, and paste the raw URL
to `mediawishlist.xml` from this repo — or add this repo's
`unraid-templates/` folder as a Template Repository in the Community
Applications plugin settings.
