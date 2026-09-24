[← Docs index](README.md)

# Unraid

A Community Applications template lives at
[`unraid-templates/mediawishlist.xml`](../unraid-templates/mediawishlist.xml),
pointing at the image published by `.github/workflows/publish.yml` on every
push to `main`.

The template exposes:

- `TMDB_API_KEY` — required. Get a key at
  https://www.themoviedb.org/settings/api.
- WebUI port.
- `Config Path` — a `/config` path for the persistent SQLite database.
- `Posters Path` — a separate `/assets` path for cached poster images.
  Since posters are a disposable cache rather than data worth protecting
  (see [Posters](Posters.md)), this path can point at any share — it
  doesn't need to live on the appdata share used for `/config`.
- `PUID` / `PGID` (advanced) — the user/group the app runs as, default
  `99`/`100` (Unraid's `nobody`/`users`). The container never runs the app
  as root: on startup it chowns the Config and Posters paths to
  `PUID:PGID` and then drops to that user, which also fixes up appdata left
  root-owned by older image versions.
- `Plex Host` / `Plex Port` / `Plex Token` — optional. The simplest
  setup is to leave them blank and enter the Plex connection on the
  app's **Settings** page. Anything you fill in here takes precedence and
  locks that field in Settings. A blank port means Plex's default, 32400.

## Installing before it's in the public CA feed

In Unraid, go to **Docker → Add Container**, switch to template mode, and
paste the raw URL to `mediawishlist.xml` from this repo — or add this
repo's `unraid-templates/` folder as a Template Repository in the
Community Applications plugin settings.
