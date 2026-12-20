# <img src="docs/logo.svg" width="32" height="32" align="top" alt="Entity Tracker HUD Sigil" /> Entity Tracker HUD (`entity-tracker-hud`)

[![Latest Release](https://img.shields.io/github/v/release/diononline-un/entity-tracker-hud?label=release&color=ff334b)](https://github.com/diononline-un/entity-tracker-hud/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%2010%2F11-18181c)](https://github.com/diononline-un/entity-tracker-hud/releases/latest)
[![Python](https://img.shields.io/badge/python-3.11%2B-18181c)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-232328)](LICENSE)

Click-through, zero-hook desktop HUD suite for **Dead by Daylight** on **Linux (Wayland & X11)** and **Windows 10/11**, built around the [Entity Tracker](https://entity-tracker.com) design system.

![Entity Tracker Desktop HUD Suite](docs/callout-preview.png)

Every widget renders onto an independent click-through overlay surface (`gtk4-layer-shell` on Wayland, X11 input-shape fallback on GNOME/X11, and Win32 `UpdateLayeredWindow` on Windows) without stealing focus, grabbing input devices, or touching the game process.

---

## Quick Install

### Windows 10 / 11

1. Download **[`entity-tracker-hud-windows-x64.zip`](https://github.com/diononline-un/entity-tracker-hud/releases/latest/download/entity-tracker-hud-windows-x64.zip)** (or standalone `.exe` when built via CI) from [GitHub Releases](https://github.com/diononline-un/entity-tracker-hud/releases/latest) ([`SHA256SUMS.txt`](https://github.com/diononline-un/entity-tracker-hud/releases/latest/download/SHA256SUMS.txt)).
2. Extract the archive, keep Dead by Daylight in **Borderless Windowed** mode (DBD's default), and double-click `run-windows.bat` (auto-installs isolated dependencies on first launch and runs windowless via `pythonw`).
3. Optional: enable **OBS WebSocket v5** (`Tools → WebSocket Server Settings`, port `4455`) if you want automatic audio-triggered trial recording on Windows.

### Linux (Arch / CachyOS / Ubuntu / Debian / Fedora / SteamOS)

```bash
# Arch / CachyOS
sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-cairo python-evdev grim tesseract tesseract-data-eng

# Ubuntu / Debian
sudo apt-get install -y python3-gi python3-gi-cairo gir1.2-gtk-4.0 libgtk4-layer-shell0 python3-evdev grim tesseract-ocr tesseract-ocr-eng

# Fedora
sudo dnf install -y gtk4 gtk4-layer-shell python3-gobject python3-cairo python3-evdev grim tesseract tesseract-langpack-eng
```

Install the desktop launcher, icon, and CLI entrypoint (`~/.local/bin/entity-tracker-hud`):

```bash
git clone https://github.com/diononline-un/entity-tracker-hud.git
cd entity-tracker-hud
./install.sh
entity-tracker-hud
```

> **Linux input device access:** Active `systemd-logind` seats usually grant `/dev/input/event*` ACLs automatically. If `entity-tracker-hud --list-devices` finds no readable keyboard/mouse, add your user to the `input` group (`sudo usermod -aG input "$USER"`) and re-login.

---

## Five Modular HUD Elements

All five elements can be toggled independently, positioned freely on a live **16:9 drag-and-drop monitor canvas** (with 9 magnetic snap anchors; hold `Shift` for free placement), and scaled globally (`Master scale`) or individually.

| HUD Element | Purpose | Controls / Data Source |
|---|---|---|
| **1. Input & Mouse Compass** | `1–5`, `WASD`, `E`, `F`, `SHIFT`, `SPACE`, `M1–M5`, scroll direction, and live mouse movement vector compass | Kernel `evdev` (Linux) / Win32 Raw Input `WM_INPUT` (Windows) |
| **2. Recent Form Strip** | Live match outcomes (`website`, `cvd` colour-blind, or `mono` palette) with Survivor/Killer role glyph, cut-corner losses, and day dividers | `GET /api/v1/matches` (`et_…` token stored in OS keyring via `libsecret` / Windows Credential Locker) |
| **3. Chase Stopwatch** | Split-tenth chase timer with session summary (`# · avg · best`) and recent chase chips | Global `F1` Start/Stop · `F2` Cancel · `F3` Reset (rebindable across `F1–F12`) |
| **4. Automatic Trial Recorder** | Silence-gated full-trial recording (`prelobby` or `loadscreen` start → post-scoreboard unload stop), `>10m` amber cue, idle reminder, and verified `rclone` cloud queue | `F4` manual override · PipeWire + `gpu-screen-recorder` (Linux) / WASAPI + OBS WebSocket v5 (Windows) |
| **5. Comp Clock Callout Maps** | Vector `1–12` o'clock tactical schematics for **all 22 Realms, 46 Maps & 59 Comp/Custom Variants** (including 2-floor `LOWER \| UPPER` indoor maps, Main Building, and Killer Shack window/pallet orientation) | Automatic **3-Shot Spawn OCR** (`+0.7s / +1.8s / +3.0s`) + **Numpad Blind-Grid** + `F5` Type-to-Filter |

---

## In-Game Map Selection (Zero Focus Steal)

1. **Automatic 3-Shot Spawn Detection:** When the silent match loading screen (`< -62 dBFS` for `≥ 6 s`) transitions into trial audio (`> -55 dBFS`), the overlay crops the bottom-left map banner three times (`+0.7 s`, `+1.8 s`, `+3.0 s`) and fuzzy-matches English and German map/realm titles locally. When post-trial unload silence returns you to the lobby, the card collapses back to `CALLOUTS · Waiting · F5`.
2. **Numpad Blind-Grid (NumLock-independent hardware scancodes):** Dead by Daylight leaves the Numpad unbound, allowing instant single-handed control even mid-chase — ideal for switching to Custom/Comp variants (`Var II–V`) right after Auto-OCR:

```text
┌─────────────────┬─────────────────┬─────────────────┐
│  KP 7           │  KP 8           │  KP 9           │
│  ◀ Prev Realm   │  Re-Scan OCR    │  Next Realm ▶   │
├─────────────────┼─────────────────┼─────────────────┤
│  KP 4           │  KP 5           │  KP 6           │
│  ◀ Prev Map     │  180° Flip      │  Next Map ▶     │
├─────────────────┼─────────────────┼─────────────────┤
│  KP 1           │  KP 2           │  KP 3           │
│  ◀ Prev Variant │  Lobby Idle     │  Next Variant ▶ │
├─────────────────┴─────────────────┼─────────────────┤
│  KP 0                             │  KP . / Enter   │
│  Hide / Show Map in Match         │  Filter Picker  │
└───────────────────────────────────┴─────────────────┘
```

3. **Tenkeyless Fallback (`F5` Type-to-Filter):** Opens a 4-second inline filter drawer (`A–Z` fuzzy search across map names, German aliases, and realms; `1–5` selects immediately; `Esc` cancels).

---

## Cross-Platform Architecture

Domain logic, vector layout geometry, and Cairo rendering are shared across platforms; thin OS adapters provide passive system signals:

| Subsystem | Shared Core (`dbd_overlay/`) | Linux Adapter | Windows 10/11 Adapter |
|---|---|---|---|
| **Vector Rendering** | `render.py` + `layout.py` (`pycairo` + Entity Tracker v1.21 tokens) | `Gtk.DrawingArea` + `PangoCairo` | `cairo.ImageSurface` → Win32 `UpdateLayeredWindow` |
| **Window Surface** | `position.py` (9 anchors + normalized `0..1` canvas ratios) | `gtk4-layer-shell` (`OVERLAY`, empty `cairo.Region`) + X11 fallback | `WS_EX_LAYERED \| WS_EX_TRANSPARENT \| WS_EX_TOPMOST \| WS_EX_NOACTIVATE` |
| **Global Input** | `state.py`, `chase.py`, `map_callout.py` | `/dev/input/event*` (`evdev`, no grab) | Win32 Raw Input `WM_INPUT` (`RIDEV_INPUTSINK`, no `WH_KEYBOARD_LL` hook) |
| **Audio Silence Gate** | `AutoRecordEngine` (`< -62 dBFS` / `> -55 dBFS` state machine) | PipeWire `parec --monitor-stream` | WASAPI `IAudioMeterInformation::GetPeakValue` (`pycaw`) |
| **Spawn Banner OCR** | `match_ocr_banner()` + [`maps_callouts.json`](dbd_overlay/data/maps_callouts.json) | `grim` / KDE / X11 crop → `tesseract --psm 6` | `mss` crop → built-in `Windows.Media.Ocr` |
| **Trial Recording** | `RecordState` | `gpu-screen-recorder` (dual-track HEVC 10-bit) + `rclone` queue | `obs_recorder.py` (OBS WebSocket v5 `127.0.0.1:4455`) |

---

## Anti-Cheat & Security Posture

Dead by Daylight runs under **Easy Anti-Cheat (EAC)**. `entity-tracker-hud` is engineered strictly as an external passive desktop utility:

- **No process or memory access:** Does not open handles to `DeadByDaylight`, read process memory, inject DLLs, hook DXGI/Vulkan swapchains, or attempt to decrypt DBD's encrypted `DeadByDaylight.log`.
- **No synthetic input or device grabs:** Reads input events passively without `EVIOCGRAB` or low-level global hook chains (`WH_KEYBOARD_LL`).
- **Secret hygiene:** Personal Entity Tracker tokens (`et_…`, scope `read:matches`) are stored exclusively in the OS keyring (`libsecret` / Windows Credential Manager) or read from `ENTITY_TRACKER_TOKEN` — never persisted in `config.toml`.

*(As with any third-party desktop utility, use at your own discretion; no software outside Behaviour Interactive can guarantee anti-cheat decisions.)*

---

## CLI & Development

```bash
# Start normally (opens HUD + settings window; press Esc to hide settings)
./run.sh

# Start HUD only (headless / autostart)
./run.sh --no-settings

# Preview all 5 overlays with scripted demo state (no game required)
./run.sh --demo --map --chase --history --recording

# List detected physical keyboards and pointers
./run.sh --list-devices

# Run the full cross-platform unit & headless Cairo test suite (76 tests)
python3 -m unittest discover -s tests -v
```

Coding agents and contributors: read **[`AGENTS.md`](AGENTS.md)** before modifying domain modules, design tokens, or `maps_callouts.json`.

## License

Released under the [MIT License](LICENSE). Built for [entity-tracker.com](https://entity-tracker.com) — not affiliated with Behaviour Interactive.
