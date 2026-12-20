#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${HOME}/.config/entity-tracker-hud/upload.env"
if [[ ! -f "$ENV_FILE" && -f "${HOME}/.config/dbd-input-overlay/upload.env" ]]; then
    ENV_FILE="${HOME}/.config/dbd-input-overlay/upload.env"
fi
if [[ -f "$ENV_FILE" ]]; then
    # shellcheck disable=SC1090
    source "$ENV_FILE"
fi

QUEUE_DIR="${DBD_QUEUE_DIR:-$HOME/Videos/DBD/queue}"
REMOTE="${DBD_RCLONE_REMOTE:-gdrive:DBD-Matches}"
# 18M (~145 Mbit/s) leaves >100 Mbit/s headroom on a 250 Mbit/s fiber upload for DBD + Discord.
BWLIMIT="${DBD_UPLOAD_BWLIMIT:-18M}"
LOCK_FILE="${XDG_RUNTIME_DIR:-/tmp}/dbd-drive-upload.lock"

mkdir -p "$QUEUE_DIR"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
    exit 0
fi

RCLONE_BIN="$(command -v rclone || true)"
if [[ -z "$RCLONE_BIN" && -x "$HOME/.local/bin/rclone" ]]; then
    RCLONE_BIN="$HOME/.local/bin/rclone"
fi
if [[ -z "$RCLONE_BIN" ]]; then
    echo "dbd-upload: rclone nicht gefunden; Dateien bleiben sicher in $QUEUE_DIR" >&2
    exit 1
fi

REMOTE_NAME="${REMOTE%%:*}:"
if ! "$RCLONE_BIN" listremotes 2>/dev/null | grep -Fxq "$REMOTE_NAME"; then
    echo "dbd-upload: Remote '$REMOTE_NAME' noch nicht eingerichtet (scripts/setup-gdrive-wizard.sh ausführen). Dateien bleiben in $QUEUE_DIR." >&2
    exit 0
fi

shopt -s nullglob
files=("$QUEUE_DIR"/*.mp4 "$QUEUE_DIR"/*.mkv "$QUEUE_DIR"/*.mov "$QUEUE_DIR"/*.webm)
if (( ${#files[@]} == 0 )); then
    exit 0
fi

IFS=$'\n' sorted=($(ls -1tr "${files[@]}"))
unset IFS

for file in "${sorted[@]}"; do
    [[ -f "$file" ]] || continue
    base="$(basename "$file")"
    if [[ "$base" =~ ([0-9]{4}-[0-9]{2})-[0-9]{2} ]]; then
        month="${BASH_REMATCH[1]}"
    else
        month="$(date -r "$file" +%Y-%m)"
    fi
    dest="${REMOTE%/}/${month}/"
    echo "dbd-upload: Starte Upload $base -> $dest (bwlimit=$BWLIMIT)"
    # Google Drive backend verifies remote file size + MD5 checksum before unlinking local file.
    "$RCLONE_BIN" move "$file" "$dest" \
        --bwlimit "$BWLIMIT" \
        --transfers 1 \
        --drive-chunk-size 64M \
        --retries 3 \
        --low-level-retries 10 \
        --stats 15s \
        --stats-one-line \
        -v
    echo "dbd-upload: Validiert & lokal gelöscht: $base"
done
