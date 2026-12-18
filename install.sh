#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin/dbd-input-overlay"
DESKTOP="$HOME/.local/share/applications/dbd-input-overlay.desktop"
SYSTEMD_DIR="$HOME/.config/systemd/user"

if ! pacman -Q gtk4-layer-shell >/dev/null 2>&1 && [[ ! -d "$HOME/.local/opt/gtk4-layer-shell/usr/lib" ]]; then
    echo "gtk4-layer-shell fehlt. Zuerst ausführen:" >&2
    echo "  sudo pacman -S --needed gtk4-layer-shell python-gobject python-evdev" >&2
    exit 1
fi

chmod +x "$ROOT/scripts/dbd-post-save.sh" \
         "$ROOT/scripts/dbd-upload-worker.sh" \
         "$ROOT/scripts/dbd-audio-inspect.py" \
         "$ROOT/scripts/setup-gdrive-wizard.sh"

mkdir -p "$(dirname "$BIN")" "$(dirname "$DESKTOP")" "$SYSTEMD_DIR" \
         "$HOME/Videos/DBD/recording" "$HOME/Videos/DBD/queue"

cat > "$BIN" <<EOF
#!/usr/bin/env bash
exec "$ROOT/run.sh" "\$@"
EOF
chmod +x "$BIN"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=DBD Input Overlay
Comment=Transparentes Input-Overlay für Dead by Daylight
Exec=$BIN
Icon=input-keyboard
Terminal=false
Categories=Utility;
Actions=Stop;

[Desktop Action Stop]
Name=Overlay beenden
Exec=pkill -f dbd_overlay
EOF

cat > "$SYSTEMD_DIR/dbd-drive-upload.service" <<EOF
[Unit]
Description=Upload queued DBD match recordings to Google Drive and delete after MD5 check
After=network-online.target

[Service]
Type=oneshot
ExecStart=$ROOT/scripts/dbd-upload-worker.sh
Nice=10
IOSchedulingClass=idle
EOF

cat > "$SYSTEMD_DIR/dbd-drive-upload.path" <<EOF
[Unit]
Description=Watch DBD recording queue for finished matches

[Path]
DirectoryNotEmpty=%h/Videos/DBD/queue
MakeDirectory=true

[Install]
WantedBy=default.target
EOF

cat > "$SYSTEMD_DIR/dbd-drive-upload.timer" <<EOF
[Unit]
Description=Retry queued DBD Google Drive uploads every 10 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=10min

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload >/dev/null 2>&1 || true
systemctl --user enable --now dbd-drive-upload.path dbd-drive-upload.timer >/dev/null 2>&1 || true

echo "Installiert:"
echo "  $BIN"
echo "  $DESKTOP"
echo "  $SYSTEMD_DIR/dbd-drive-upload.{service,path,timer}"
echo
echo "Start über Anwendungsmenü oder: dbd-input-overlay"
echo "Einmaliges Google-Drive-Setup:  $ROOT/scripts/setup-gdrive-wizard.sh"
