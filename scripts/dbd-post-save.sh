#!/usr/bin/env bash
set -euo pipefail

# Called by gpu-screen-recorder (-sc) only after the video container is finalized:
#   $1 = saved filepath
#   $2 = recording type ("regular", "replay", "screenshot")

FILE="${1:-}"
TYPE="${2:-regular}"
DISCARD_MARKER="${FILE}.discard"

if [[ -n "$FILE" && -e "$DISCARD_MARKER" ]]; then
    rm -f -- "$FILE" "$DISCARD_MARKER"
    exit 0
fi

if [[ -z "$FILE" || ! -s "$FILE" || "$TYPE" == "screenshot" ]]; then
    exit 0
fi

MIN_SEC="${DBD_MIN_DURATION_SEC:-0}"
if [[ "$TYPE" == "regular" && "$MIN_SEC" =~ ^[0-9]+$ ]] && (( MIN_SEC > 0 )); then
    if command -v ffprobe >/dev/null 2>&1; then
        DUR_RAW="$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$FILE" 2>/dev/null || true)"
        DUR_INT="${DUR_RAW%%.*}"
        if [[ "$DUR_INT" =~ ^[0-9]+$ ]] && (( DUR_INT < MIN_SEC )); then
            rm -f -- "$FILE" "$DISCARD_MARKER"
            exit 0
        fi
    fi
fi

QUEUE_DIR="${DBD_QUEUE_DIR:-$HOME/Videos/DBD/queue}"
mkdir -p "$QUEUE_DIR"

TARGET="$QUEUE_DIR/$(basename "$FILE")"
if [[ "$(realpath -m "$FILE")" != "$(realpath -m "$TARGET")" ]]; then
    mv -f "$FILE" "$TARGET"
fi

systemctl --user start --no-block dbd-drive-upload.service >/dev/null 2>&1 || true
