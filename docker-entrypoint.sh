#!/bin/sh
# Starts as root only long enough to hand DATA_DIR/ASSET_DIR (/config and
# /assets) to PUID:PGID, then drops to that user to run the app - the
# PUID/PGID convention Unraid and other self-hosting setups expect. The
# chown also migrates volumes from before the image stopped running as
# root, whose files are still root-owned. Only files not already owned by
# PUID:PGID are touched, so a normal restart does no work.
#
# Already started as non-root (e.g. `docker run --user`): nothing to chown
# or drop, just run the command.
if [ "$(id -u)" = "0" ]; then
    PUID="${PUID:-99}"
    PGID="${PGID:-100}"
    for dir in "$DATA_DIR" "$ASSET_DIR"; do
        mkdir -p "$dir"
        # Some bind mounts (e.g. Docker Desktop's Windows/macOS file
        # sharing) don't support chown - warn rather than refuse to start,
        # since those mounts are typically writable by anyone anyway.
        find "$dir" \( ! -user "$PUID" -o ! -group "$PGID" \) -exec chown "$PUID:$PGID" {} + \
            || echo "docker-entrypoint: couldn't chown $dir to $PUID:$PGID" >&2
    done
    exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups -- "$@"
fi
exec "$@"
