[← Docs index](README.md)

# Releases

Every push to `main` publishes `ghcr.io/digitalcog/mediawishlist:latest`
and `:<git-sha>` (`.github/workflows/publish.yml`) - convenient for
tracking `main` directly, but with no way to pin to or roll back to a
specific reviewed version.

## Cutting a versioned release

Push a tag matching `vX.Y.Z` (semver - starting at `v0.x.y` while the app
is still pre-1.0/beta):

```
git tag v0.1.0
git push origin v0.1.0
```

This triggers `.github/workflows/release.yml`, which builds and pushes:

- `ghcr.io/digitalcog/mediawishlist:0.1.0` - the exact version
- `ghcr.io/digitalcog/mediawishlist:0.1` - rolling, always the latest 0.1.x
- `ghcr.io/digitalcog/mediawishlist:0` - rolling, always the latest 0.x.y

`:latest`/`:<git-sha>` are untouched by this - both publishing paths run
side by side. The Unraid template (`unraid-templates/mediawishlist.xml`)
tracks the rolling major-version tag (`:0` for now, `:1` once a `v1.0.0`
release is cut), so installs from it stay on reviewed releases rather
than unreviewed `main`-branch builds.
