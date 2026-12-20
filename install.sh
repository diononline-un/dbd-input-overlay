#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin/entity-tracker-hud"
LEGACY_BIN="$HOME/.local/bin/dbd-input-overlay"
DESKTOP="$HOME/.local/share/applications/entity-tracker-hud.desktop"
LEGACY_DESKTOP="$HOME/.local/share/applications/dbd-input-overlay.desktop"
ICON_SVG_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
ICON_PNG_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"
CFG_NEW="$HOME/.config/entity-tracker-hud"
CFG_OLD="$HOME/.config/dbd-input-overlay"
SYSTEMD_DIR="$HOME/.config/systemd/user"

_print_distro_pkg_hint() {
    if command -v pacman >/dev/null 2>&1; then
        echo "  sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-cairo python-evdev tesseract tesseract-data-eng grim" >&2
    elif command -v apt-get >/dev/null 2>&1; then
        echo "  sudo apt-get update && sudo apt-get install -y gir1.2-gtk-4.0 libgtk4-layer-shell0 gir1.2-gtk4layershell-1.0 python3-gi python3-gi-cairo python3-cairo python3-evdev tesseract-ocr tesseract-ocr-eng grim" >&2
    elif command -v dnf >/dev/null 2>&1; then
        echo "  sudo dnf install -y gtk4 gtk4-layer-shell python3-gobject python3-cairo python3-evdev tesseract tesseract-langpack-eng grim" >&2
    else
        echo "  Install GTK4, gtk4-layer-shell (for Wayland), PyGObject, pycairo, python-evdev, and optional tesseract + grim via your distro package manager." >&2
    fi
}

if ! python3 -c "import cairo, evdev, gi; gi.require_version('Gtk', '4.0')" >/dev/null 2>&1; then
    echo "Required Python/GTK4 packages are missing. Install them first:" >&2
    _print_distro_pkg_hint
    exit 1
fi

if ! ldconfig -p 2>/dev/null | grep -q 'libgtk4-layer-shell\.so' && [[ ! -d "$HOME/.local/opt/gtk4-layer-shell/usr/lib" ]]; then
    echo "Note: gtk4-layer-shell was not detected; Wayland compositors without it will use GTK4/X11 fallback mode." >&2
    echo "For native Wayland layer-shell overlays (KDE, niri, Hyprland, Sway), install:" >&2
    _print_distro_pkg_hint
fi

chmod +x "$ROOT/scripts/dbd-post-save.sh" \
         "$ROOT/scripts/dbd-upload-worker.sh" \
         "$ROOT/scripts/dbd-audio-inspect.py" \
         "$ROOT/scripts/setup-gdrive-wizard.sh"

mkdir -p "$(dirname "$BIN")" "$(dirname "$DESKTOP")" "$ICON_SVG_DIR" "$ICON_PNG_DIR" "$CFG_NEW" "$SYSTEMD_DIR" \
         "$HOME/Videos/DBD/recording" "$HOME/Videos/DBD/queue"

# Non-destructively migrate legacy ~/.config/dbd-input-overlay settings & upload.env
if [[ -d "$CFG_OLD" ]]; then
    for fname in config.toml upload.env; do
        if [[ -f "$CFG_OLD/$fname" && ! -f "$CFG_NEW/$fname" ]]; then
            cp -p "$CFG_OLD/$fname" "$CFG_NEW/$fname"
        fi
    done
fi

cp -f "$ROOT/dbd_overlay/data/logo.svg" "$ICON_SVG_DIR/entity-tracker-hud.svg"
if [[ -f "$ROOT/docs/logo.png" ]]; then
    cp -f "$ROOT/docs/logo.png" "$ICON_PNG_DIR/entity-tracker-hud.png"
fi

cat > "$BIN" <<EOF
#!/usr/bin/env bash
exec "$ROOT/run.sh" "\$@"
EOF
chmod +x "$BIN"

# Keep legacy CLI alias working seamlessly
cat > "$LEGACY_BIN" <<EOF
#!/usr/bin/env bash
exec "$ROOT/run.sh" "\$@"
EOF
chmod +x "$LEGACY_BIN"

rm -f "$LEGACY_DESKTOP"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Entity Tracker HUD
Comment=Click-through Dead by Daylight HUD, Callout Maps, Chase Timer & Auto-Recorder
Exec=$BIN
Icon=entity-tracker-hud
StartupWMClass=io.github.entitytracker.EntityTrackerHud
Terminal=false
Categories=Game;Utility;
Actions=Stop;

[Desktop Action Stop]
Name=Entity Tracker HUD beenden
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
echo "  $BIN (Alias: $LEGACY_BIN)"
echo "  $DESKTOP"
echo "  $ICON_SVG_DIR/entity-tracker-hud.svg"
echo "  $SYSTEMD_DIR/dbd-drive-upload.{service,path,timer}"
echo
echo "Start über Anwendungsmenü ('Entity Tracker HUD') oder: entity-tracker-hud"
echo "Einmaliges Google-Drive-Setup:  $ROOT/scripts/setup-gdrive-wizard.sh"
