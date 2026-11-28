# dbd-input-overlay

Small, transparent input overlay for Dead by Daylight. Runs on Windows, macOS and Linux (X11 and Wayland).

![Preview](docs/preview.png)

The overlay is a frameless, always-on-top window that never takes focus and lets mouse clicks pass through. It shows the keys and mouse buttons you press, the direction you move the mouse and the scroll direction. It only reads input events from the operating system. It never touches the game process.

![Settings](docs/settings-preview.png)

## Features

- WASD, E, F, Space, Shift, 1 to 5
- Mouse: left, right, middle, back/forward (M4/M5)
- Mouse movement direction as a small compass with a fading pointer
- Scroll direction as a short arrow
- Settings window for monitor, position, size, color and transparency
- Nine anchor positions plus an edge margin
- Click-through overlay, no focus stealing
- System tray icon with Settings and Quit (where the desktop provides a tray)
- Demo mode without the game
- No admin/root rights, no game hooks

## Requirements

- Python 3.11 or newer
- [PySide6](https://pypi.org/project/PySide6-Essentials/) (Qt 6), installed automatically
- Input backend, installed automatically for your OS:
  - Linux: [`evdev`](https://pypi.org/project/evdev/) (works on X11 and Wayland)
  - Windows and macOS: [`pynput`](https://pypi.org/project/pynput/)

## Installation

```bash
python -m pip install .
```

Or install it as an isolated app with [pipx](https://pipx.pypa.io/):

```bash
pipx install .
```

Both install the `dbd-input-overlay` command. Without installing, run it from the repository with `python -m dbd_overlay` after installing the dependencies.

### Platform notes

**Windows**: works without extra setup. Run Dead by Daylight in *borderless windowed* mode. No overlay window can draw on top of exclusive fullscreen.

**macOS**: grant your terminal (or Python) access under *System Settings → Privacy & Security → Input Monitoring* and *Accessibility*, otherwise no input is seen. Use windowed or borderless mode in the game.

**Linux**: the `evdev` backend reads `/dev/input/event*` directly. On most desktops the active session already has read access through logind ACLs. If `dbd-input-overlay --list-devices` finds nothing, add yourself to the `input` group and log in again:

```bash
sudo usermod -aG input "$USER"
```

On Wayland the overlay runs through XWayland by default. Plain Wayland gives an app no way to choose its own position or stay above a fullscreen game, but an unmanaged XWayland window can do both. Pass `--native-wayland` to use Qt's Wayland backend instead. The compositor then decides where the overlay goes and whether it stays on top.

On X11 without access to `/dev/input`, the overlay falls back to `pynput` when it is installed (`python -m pip install ".[x11]"`).

## Usage

```bash
dbd-input-overlay
```

The settings window opens alongside the overlay. Close it with `Close` or `Escape`; the overlay keeps running. Starting the command again (or clicking the tray icon) reopens the settings of the running instance.

Overlay only, without the settings window:

```bash
dbd-input-overlay --no-settings
```

Test without the game:

```bash
dbd-input-overlay --demo
```

To quit the overlay, use any of these:

- Click the small `×` in its top-right corner (Linux X11/XWayland and native Wayland, where the rest of the overlay stays click-through)
- Click `Quit` in the settings window or the tray menu
- Press `Ctrl+C` in the terminal

On Windows and macOS the whole overlay is click-through, so the `×` is hidden there.

## Settings

- Monitor: "Active monitor" or a specific monitor
- Position: 3x3 grid with nine anchors, plus edge margin
- Size: scale from 0.6 to 2.0
- Color: ten presets or any hex value, plus panel opacity
- Display: show or hide the number row and the mouse cluster

Changes apply live and are saved automatically to the config file:

| OS | Config file |
|---|---|
| Windows | `%APPDATA%\dbd-input-overlay\config.toml` |
| macOS | `~/Library/Application Support/dbd-input-overlay/config.toml` |
| Linux | `$XDG_CONFIG_HOME/dbd-input-overlay/config.toml` (default `~/.config/...`) |

## Choosing a monitor

By default the overlay goes to the active monitor: the one with the active window on KDE Plasma, otherwise the one under the mouse pointer. Pick a monitor in the settings window or on the command line:

```bash
dbd-input-overlay --output DP-2
```

List monitor names:

```bash
dbd-input-overlay --list-monitors
```

## Recording

The overlay is a normal on-screen window, so screen recorders (OBS display capture, GPU Screen Recorder, the Windows Game Bar, macOS screen recording) pick it up when they record the whole **monitor**. It does not show up when only the game window is captured.

## Configuration

All values are optional. See [`config.example.toml`](config.example.toml).

```toml
output = "DP-1"
anchor = "top-right"
scale = 1.0
margin = 16
panel_alpha = 0.28
accent = "#c2414b"
font = ""              # empty = system sans-serif font
show_numbers = true
show_mouse = true
input_backend = "auto" # auto, evdev (Linux) or pynput

# evdev only: pin devices by a part of their name
# keyboard_device = "Keychron"
# mouse_device = "Logitech"
```

Anchors: `top-left`, `top-center`, `top-right`, `center-left`, `center`, `center-right`, `bottom-left`, `bottom-center`, `bottom-right`.

Command-line options override the file but are not saved:

```bash
dbd-input-overlay --scale 0.85 --panel-alpha 0.2 --no-numbers
dbd-input-overlay --anchor bottom-left --margin 24
dbd-input-overlay --input-backend pynput
dbd-input-overlay --list-devices
```

`--panel-alpha 0.0` shows only the keycaps without the card. `--no-mouse` hides the mouse cluster. `--no-tray` hides the tray icon. Run `dbd-input-overlay --help` for all options.

## Key mapping

| Shown | Key |
|---|---|
| 1-5 | 1-5 |
| W A S D | W A S D |
| E F | E F |
| SHIFT | left or right Shift |
| SPACE | Space bar |
| M4 / M5 | Mouse side buttons (back/forward) |

The middle mouse button is shown as a wheel click in the mouse cluster. Keys are matched by their physical position where the OS reports it (evdev, Windows scan codes, macOS key codes), so WASD stays WASD on AZERTY or other layouts.

## Input backends

| Backend | OS | Mouse direction | Notes |
|---|---|---|---|
| `evdev` | Linux (X11 and Wayland) | true relative motion | needs read access to `/dev/input/event*`; device filters supported |
| `pynput` | Windows, macOS, Linux X11 | derived from cursor position | games that lock or re-center the cursor can make the direction less precise |

`auto` (default) uses `evdev` on Linux when devices are readable, and `pynput` everywhere else.

## Anti-cheat

The program only reads OS input events and draws a separate overlay window. It injects nothing into the game process, reads no game memory and sends no input to the game. It only processes the key codes listed above, writes no logs and has no network features. This matches what streaming overlays usually do. There is still no guarantee about how Easy Anti-Cheat treats it.

## Development

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
dbd-input-overlay --demo
```

The core logic (key state, input mapping, backend selection, layout, anchors, config, platform paths) is covered by unit tests that run on every OS. The GUI tests render the overlay and drive the settings window offscreen; they are skipped when PySide6 is not installed. CI runs the suite on Linux, Windows and macOS.

Regenerate the screenshots in `docs/`:

```bash
python scripts/render_previews.py
```

Set `DBD_OVERLAY_DEBUG=1` for debug output on stderr.

## Known limitations

- Exclusive fullscreen hides the overlay on every OS. Use borderless windowed mode.
- On Wayland the overlay relies on XWayland to stay on top and keep its position; with `--native-wayland` both are up to the compositor.
- With `pynput`, mouse direction comes from cursor positions and keys cannot be limited to a single device.
- With `evdev`, one pointer device is read. With several mice, choose one with `mouse_device`.
- The tray icon needs a desktop with a system tray (on GNOME, an AppIndicator extension).
- The settings window is a normal window and may sit behind a fullscreen game; open it before starting the game or alt-tab to it.
