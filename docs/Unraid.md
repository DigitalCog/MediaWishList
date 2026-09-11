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
- `Plex Host` / `Plex Port` / `Plex Token` — optional, enable the Plex
  library check. Host and port are separate fields (rather than one
  combined URL) so each is individually documented in the template UI.

## Installing before it's in the public CA feed

In Unraid, go to **Docker → Add Container**, switch to template mode, and
paste the raw URL to `mediawishlist.xml` from this repo — or add this
repo's `unraid-templates/` folder as a Template Repository in the
Community Applications plugin settings.
