#!/usr/bin/env bash
set -euo pipefail

# Called by gpu-screen-recorder (-sc) only after the video container is finalized:
#   $1 = saved filepath
#   $2 = recording type ("regular", "replay", "screenshot")

FILE="${1:-}"
TYPE="${2:-regular}"

if [[ -z "$FILE" || ! -s "$FILE" || "$TYPE" == "screenshot" ]]; then
    exit 0
fi

QUEUE_DIR="${DBD_QUEUE_DIR:-$HOME/Videos/DBD/queue}"
mkdir -p "$QUEUE_DIR"

TARGET="$QUEUE_DIR/$(basename "$FILE")"
if [[ "$(realpath -m "$FILE")" != "$(realpath -m "$TARGET")" ]]; then
    mv -f "$FILE" "$TARGET"
fi

systemctl --user start --no-block dbd-drive-upload.service >/dev/null 2>&1 || true
