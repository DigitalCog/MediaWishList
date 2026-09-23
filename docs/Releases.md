[← Docs index](README.md)

# Releases

Every push to `main` publishes `ghcr.io/digitalcog/mediawishlist:latest`
and `:<git-sha>` (`.github/workflows/publish.yml`) - convenient for
tracking `main` directly, but with no way to pin to or roll back to a
specific reviewed version.

## Cutting a versioned release

Push a tag matching `vX.Y.Z` (semver):

```
git tag v1.2.3
git push origin v1.2.3
```

This triggers `.github/workflows/release.yml`, which builds and pushes:

- `ghcr.io/digitalcog/mediawishlist:1.2.3` - the exact version
- `ghcr.io/digitalcog/mediawishlist:1.2` - rolling, always the latest 1.2.x
- `ghcr.io/digitalcog/mediawishlist:1` - rolling, always the latest 1.x.x

`:latest`/`:<git-sha>` are untouched by this - both publishing paths run
side by side. The Unraid template (`unraid-templates/mediawishlist.xml`)
tracks the rolling `:1` tag, so installs from it stay on reviewed releases
rather than unreviewed `main`-branch builds.
