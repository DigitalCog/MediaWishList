# MediaWishList
A Plex and Jellyfin manager for wishlisting movies

See [docs/](docs/README.md) for backups/restore, how poster caching works,
database migration details, and the full Unraid setup guide.

## Configuration

Copy `.env.example` to `.env` and fill in a TMDB API key (get one at
https://www.themoviedb.org/settings/api). `.env` is gitignored and is read
both by the app locally (via python-dotenv) and by `docker-compose.yml` (via
`env_file`), so it's the one place to set it regardless of how you run this.

Required: `TMDB_API_KEY`. Everything else in `.env.example` is optional -
`LOG_LEVEL`/`SCHEDULER_INTERVAL_MINUTES`/`ASSET_DIR` are also editable from
the app's Settings page once it's running (only set them here to pin/lock a
value); the Plex connection is set on the Settings page, or pinned with
`PLEX_HOST`/`PLEX_PORT`/`PLEX_TOKEN`, which lock those fields;
`JELLYFIN_URL`/`JELLYFIN_API_KEY` are reserved for the upcoming Jellyfin
client and don't do anything yet.

## Running

**Docker Compose (recommended):**

```
docker compose up --build
```

Serves the app at http://localhost:8000 (the Wishlist page, plus Search and
Settings) and its JSON API (documented at `/docs`), with the SQLite database
persisted to `./config` and cached poster images to `./assets`.

The first visit asks you to create an admin account. After that, every
page and the API require signing in. See
[docs/Authentication.md](docs/Authentication.md), which also covers
resetting a forgotten password.

The container runs the app as a non-root user (`PUID`/`PGID`, default
`99`/`100`) and chowns `/config` and `/assets` to it on startup. On a Linux
host, set `PUID`/`PGID` in `.env` to your own `id -u`/`id -g` so those
folders stay owned by you.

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

**Unraid:** see [docs/Unraid.md](docs/Unraid.md). Template:
[`unraid-templates/mediawishlist.xml`](unraid-templates/mediawishlist.xml).

## Testing

```
pytest
```

Tests run against an in-memory database and never touch TMDB or your real
wishlist data.
