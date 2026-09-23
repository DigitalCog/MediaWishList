[← Docs index](README.md)

# Posters

Poster images are cached locally under `/assets/posters` the first time
they're requested (e.g. when a wishlist or search page renders a card),
and served from that local cache on every later request — the local cache
is always checked before ever hitting TMDB, and a fetch's result is cached
so it's never fetched again. TMDB is never a hard dependency for loading
the wishlist itself: if TMDB is unreachable and a poster isn't cached yet,
the app serves a 404 for that image rather than failing the page.

## Why the poster cache lives in its own directory

`ASSET_DIR` (the poster cache's root) is deliberately separate from
`DATA_DIR` (the SQLite database's location). Posters are a disposable,
TMDB-re-downloadable image cache — not data worth protecting the same way
as the wishlist database. On Unraid, for example, the database can stay on
the appdata share (`/config`) while posters point at any other share
(`/assets`), since losing the poster cache just means posters get
re-fetched from TMDB on next view, not any real data loss.

`ASSET_DIR` is configurable from the app's Settings page (or pinned via the
`ASSET_DIR` environment variable, which locks the Settings field).

## Cleanup

A scheduled job (`cleanup_posters`, its own cron schedule on the Settings
page, default daily at 3am) prunes `POSTER_DIR` of anything no longer
useful: a cached file no longer referenced by any wishlist entry (nothing
else ever removes a poster when its entry is deleted), and any
referenced-but-zero-byte file (a corrupted or partial write from an
interrupted TMDB fetch, which would otherwise stick around forever since
the cache is only ever checked for existence, not validity). A removed
file is simply re-fetched from TMDB the next time it's requested.
