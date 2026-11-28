# Changelog

## 0.3.0 — Cross-platform and English
- Overlay and settings window rebuilt on Qt 6 (PySide6) instead of GTK4 and gtk4-layer-shell; runs on Windows, macOS and Linux
- Input backends: `evdev` on Linux (X11 and Wayland), `pynput` on Windows, macOS and Linux X11, selected automatically or with `--input-backend`
- Physical key positions on Windows (scan codes) and macOS (virtual key codes), so WASD works with any keyboard layout
- On Linux Wayland the overlay runs through XWayland as an unmanaged window to stay above fullscreen games; `--native-wayland` opts out
- Clickable close button via an XShape input region on X11; fully click-through overlay on Windows and macOS
- System tray icon with Settings and Quit; single instance, so a second launch opens the running instance's settings
- Config stored in the OS config directory (`%APPDATA%`, `~/Library/Application Support`, `$XDG_CONFIG_HOME`)
- `pyproject.toml` packaging with a `dbd-input-overlay` command; removed the Arch-only `install.sh` and `run.sh`
- New `--list-monitors`, `--no-tray` and `input_backend` config option; default font is now the system sans-serif font
- All documentation, UI text and messages in English
- Tests for platform paths, backend selection, key mapping and offscreen GUI rendering; CI on Linux, Windows and macOS

## 0.2.0 — Settings window and close button
- Layer-shell settings window with monitor selection, 9 anchor positions, edge margin, scale, accent color and panel opacity
- All changes apply live and are saved automatically; reset, and Escape/× to close
- Small clickable X in the overlay quits the app; the rest stays click-through
- Overlay position is computed from the monitor area, window size and anchor
- 43 unit tests; GUI and live rebuild verified with DBD

## 0.1.0 — Initial DBD input overlay
- GTK4 layer-shell overlay in the top-right corner, click-through and without stealing focus
- evdev reader for keyboard and mouse, including side buttons and movement direction
- Compact glass card with keycaps, mouse cluster, scroll indicator and demo mode
- CLI and TOML configuration, device selection, system package check, installer
- 36 unit tests; visibility over DBD fullscreen and in GPU Screen Recorder verified
