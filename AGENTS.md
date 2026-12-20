# AGENTS.md — Entity Tracker Desktop Overlays (`dbd-input-overlay`)

Operational reference for coding agents working in this repository.

## Passive OS boundary (Easy Anti-Cheat)

Keep every feature strictly on passive, documented user-mode OS surfaces:
- **Input:** Read kernel `/dev/input/event*` via `evdev` without `EVIOCGRAB` on Linux; register Win32 `WM_INPUT` (`RIDEV_INPUTSINK`) without `WH_KEYBOARD_LL` hooks on Windows.
- **Audio trigger:** Monitor per-app audio levels via PipeWire (`parec --monitor-stream`) on Linux and WASAPI `IAudioMeterInformation::GetPeakValue` on Windows.
- **Screen banner OCR:** Capture only the bottom-left map banner region on trial spawn (`+0.7s / +1.8s / +3.0s` after `>= 6.0s` loadscreen silence ends) via compositor screen copy (`grim`, KDE/X11 fallback, or `mss` + `Windows.Media.Ocr`).
- **Credentials & network:** Store `et_…` personal tokens in the OS keyring (`libsecret` / `keyring`) or `ENTITY_TRACKER_TOKEN`, never in `config.toml`. Network access is limited to read-only `GET /api/v1/matches` against `entity-tracker.com` and loopback `ws://127.0.0.1:4455` for OBS-WebSocket v5.
- Never attach to, inject into, read memory from, or decrypt logs of `DeadByDaylight`.

## Architecture boundaries

Keep domain logic, rendering, and OS adapters separated along three seams:

1. **OS-agnostic core** (`config.py`, `state.py`, `position.py`, `layout.py`, `chase.py`, `history.py`, `map_callout.py`, and `AutoRecordEngine` / `RecordState` in `recorder.py`):
   - Import only Python stdlib (plus `cairo` where pure geometry/surface tests require it). Keep `gi`, `evdev`, and `ctypes.windll` out of these modules so the entire test suite runs on both Linux and Windows CI.
   - Inject timestamps (`now: float`) into state machines so time-dependent transitions (`AutoRecordEngine`, `ChaseState`, `RecordState`, `MapCalloutState` picker timeouts) remain deterministically testable without `sleep`.
2. **Shared Cairo renderer** (`render.py`):
   - All five HUD renderers (`OverlayRenderer`, `HistoryRenderer`, `ChaseRenderer`, `RecordRenderer`, `MapCalloutRenderer`) run on both Linux (`Gtk.DrawingArea`) and Windows (`cairo.ImageSurface` blitted to Win32 `UpdateLayeredWindow`).
   - Route all text measurement and drawing through `_measure_layout_text` and `_draw_layout_text` so Linux uses `PangoCairo` and Windows automatically falls back to pure `cairo.Context.show_text` when `gi` is absent.
3. **Platform adapters**:
   - Linux: `app.py`, `settings.py`, `devices.py`, `events.py`, `platform_linux.py` (GTK4 + `gtk4-layer-shell` with X11/XWayland fallback, multi-compositor monitor/focus/crop adapters for `niri`, KDE `KWin`, `Hyprland`, `Sway`, and X11, plus `GsrRecorder`).
   - Windows: `win_app.py`, `platform_windows.py`, `obs_recorder.py` (Win32 `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE` surfaces, Raw Input PS/2 scancodes for NumLock-independent Numpad, WASAPI audio peak monitor, `Windows.Media.Ocr`, `tkinter` settings, and OBS-WebSocket v5 recording).

## Design system binding (Entity Tracker `DESIGN.md` v1.21 — Seamless Tiling Architecture)

Bind every HUD surface, callout map, and settings control to Entity Tracker's `0 px` Seamless Tiling tokens:

| Role | Token | Hex | Rule |
|---|---|---|---|
| Ground / Surface | `--bg` / `--panel` / `--panel-2` / `--panel-hi` | `#09090b` / `#111114` / `#18181c` / `#232328` | Luminance steps carry elevation; **`0 px` border-radius** across all panels, tiles, controls, switches, swatches & pins; flush `1 px` `--border` seams instead of floating cards |
| Ink | `--text-bright` / `--text` / `--text-dim` | `#f7f7f9` / `#dedee3` / `#9d9da9` | Text contrast `>= 4.5:1`; `tabular-nums` on timers, clock hours, and stats; two-tone `ENTITY` (`#f7f7f9`) + `TRACKER` (`#ff334b`) wordmark |
| Lines | `--border` / `--border-strong` | `#26262c` / `#666670` | Shared `1 px` space seams vs. `>= 3:1` control & map perimeter strokes; active segment marked by `2 px` `--blood` bottom bar on `#3d1018` |
| Brand & Main | `--blood` + `--on-signal` | `#ff334b` + `#0b0b0d` | Text on `--blood` is always `#0b0b0d` (`5.46:1`), never white; Main Building border & `12` dial badge |
| Semantic accents | `--survivor` / `--good` / `--corrected` / `--hub-learn` | `#7fb2ff` / `#4fd08a` / `#f0b243` / `#2ccfb8` | Color-coded POIs (Main `#ff334b`, Shack `#7fb2ff` + window/pallet bars, Exit Gate `#4fd08a`) carry only compact clock numbers so only smaller orientation landmarks need written text pins |

## Canonical map callout catalog (`dbd_overlay/data/maps_callouts.json`)

This JSON file (`version: "1.0"`) is shared byte-for-byte with `entity-tracker` (`web/public/dbd-info/maps_callouts.json`). When adding or updating maps:
- Keep coordinates normalized inside `[0.08, 0.92]` for `structures` and `[0.12, 0.88]` for `callouts`.
- Maintain pairwise distance `math.hypot(dx, dy) >= 0.12` between callouts on the same floor so HUD pills never collide.
- Place `gate` coordinates directly on the `outline` polygon perimeter and define `window` / `pallet` cardinal sides (`N`/`S`/`E`/`W`) on every `shack`.
- Leave unmeasured indoor map sizes (`size_sqt`, `size_m2`) as `null` rather than inventing estimates.

## Verification gate

A change is complete when all checks pass:

1. **Unit & headless Cairo suite:** `python3 -m unittest discover -s tests -v` passes with zero failures (covers pure-Cairo Windows text fallback, catalog integrity, noisy OCR matching, Numpad/picker state machines, and loopback OBS-WebSocket v5).
2. **Package build:** `pyproject.toml` version matches `dbd_overlay/__init__.py` (`__version__`).
3. **Display smoke test (when `WAYLAND_DISPLAY` or `DISPLAY` is active):** `./run.sh --demo --map --chase --history --recording --no-settings --quit-after 0.45` exits `0`.
