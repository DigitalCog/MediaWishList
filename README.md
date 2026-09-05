# MoviesWishList
A plex and jellyfin movie manager for wishlisting movies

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
