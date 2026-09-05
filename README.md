# MoviesWishList
A plex and jellyfin movie manager for wishlisting movies

## Configuration

Copy `.env.example` to `.env` and fill in a TMDB API key (get one at
https://www.themoviedb.org/settings/api). `.env` is gitignored and is read
both by the app locally (via python-dotenv) and by `docker-compose.yml` (via
`env_file`), so it's the one place to set it regardless of how you run this.

Two more variables are optional (see `.env.example` for defaults):
`LOG_LEVEL` controls log verbosity, and `SCHEDULER_INTERVAL_MINUTES`
controls how often the app's background scheduler runs its jobs.

## Running

**Docker Compose (recommended):**

```
docker compose up --build
```

Serves the API at http://localhost:8000, with the SQLite database persisted
to `./config`.

**Docker, without Compose:**

```
docker build -t movieswishlist .
docker run -p 8000:8000 --env-file .env -v ./config:/config movieswishlist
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

## Unraid

A Community Applications template lives at
[`unraid-templates/movieswishlist.xml`](unraid-templates/movieswishlist.xml),
pointing at the image published by `.github/workflows/publish.yml` on every
push to `main`. It exposes `TMDB_API_KEY` as a required template variable
(get a key at https://www.themoviedb.org/settings/api), plus the WebUI port
and a `/config` path for the persistent SQLite database.

To use it before it's submitted to the public CA feed: in Unraid, go to
**Docker → Add Container**, switch to template mode, and paste the raw URL
to `movieswishlist.xml` from this repo — or add this repo's
`unraid-templates/` folder as a Template Repository in the Community
Applications plugin settings.
