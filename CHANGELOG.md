# Changelog

## v0.6.1 (2026-12-20) — Possible Exit Gate Perimeter Spawn Ticks Across All 59 Map Variants
- **Accurate Procedural & Fixed Exit Gate Spawns (`maps_callouts.json`):** Replaced arbitrary 3/9 o'clock placeholder gate markers on procedural maps with all valid perimeter `Escape`-tile spawn slots across all 46 maps and 59 variants (respecting corner clearances, `>= 4 T` wall lengths, flush Main/Shack obstructions, and Azarov's North/South zone split), while pinning the 5 fixed-gate indoor maps (*Midwich*, *The Game* Upper, *Hawkins*, *RPD East Wing*, *RPD West Wing*) to their exact 2 permanent doors
- **Clean Green Perimeter Border Ticks (`MapCalloutRenderer`):** Rendered Exit Gate spawn slots as sharp `0 px` `--good` (`#4fd08a`) border bars flush along the outer perimeter wall instead of numbered badges

## v0.6.0 (2026-12-20) — Rebrand to Entity Tracker HUD (`entity-tracker-hud`) & Tactical Clairvoyance Sigil
- **Entity Tracker HUD Rebrand (`entity-tracker-hud`):** Renamed repository, package, Linux `.desktop` launcher, and primary CLI entrypoint from `dbd-input-overlay` to **`Entity Tracker HUD` (`entity-tracker-hud`)**, keeping `dbd-input-overlay` as a compatibility CLI shim
- **Tactical Clairvoyance × Entity Tracker Logo:** Added sharp `0 px` vector sigil (`dbd_overlay/data/logo.svg`, `docs/logo.svg`, multi-size Windows `icon.ico`, Linux hicolor desktop icons, and live Cairo `draw_hud_sigil` rendering in Callout Map headers and Settings topbar) combining the Entity Tracker hexagon containment ring, `12/3/6/9` Comp-Clock cardinal ticks, angular Clairvoyance eye contour, and `--blood` (`#ff334b`) diamond iris with vertical Entity slit pupil
- **Zero-Loss Automatic Migration:** `resolve_default_config_path()` and `install.sh` non-destructively copy existing `~/.config/dbd-input-overlay/{config.toml,upload.env}` (and `%APPDATA%\dbd-input-overlay` on Windows) into `entity-tracker-hud/`, while `load_api_token()` reads `io.github.entitytracker.EntityTrackerHud` with seamless fallback to `io.github.diononline.DbdInputOverlay`

## v0.5.1 (2026-12-20) — DESIGN.md v1.21 0px Tiling Overhaul, Corrected 59-Variant Map Geometry, `< 3m` Short-Recording Auto-Delete & Steam Overlay Mute Fix
- **Entity Tracker `DESIGN.md` v1.21 `0 px` Seamless Tiling Architecture:** Overhauled all 5 HUD Cairo renderers (`OverlayRenderer`, `HistoryRenderer`, `ChaseRenderer`, `RecorderRenderer`, `MapCalloutRenderer`) as well as Linux GTK4 and Windows Settings (`ENTITY` `#f7f7f9` + `TRACKER` `#ff334b` wordmark, docked 2nd-row `HubDockNav` tab bar with `2 px` `#ff334b` indicator on `#3d1018`, flush Space-Boards, sharp `0 px` corners, and WCAG `5.46:1 AA` `--on-signal` `#0b0b0d` ink on `--blood`)
- **Corrected 59-Variant Comp Map Geometry & Web Parity:** Synced the reworked physical perimeter, Main Building, Killer Shack, and Exit Gate geometry across all 46 maps and 59 variants (fixing missing `9` o'clock West Gates on *Fractured Cowshed* & *Toba Landing*), switched to `1:1` square arena coordinates matching `CalloutMapSvg.jsx`, and rendered Main (`#ff334b`), Shack (`#7fb2ff`), and Gates (`#4fd08a`) as color-coded anchor markers with written pills restricted to smaller landmarks and stairs
- **Short-Recording Auto-Discard (`record_min_seconds = 180`):** Automatically deletes cancelled lobbies, crashes, and test clips shorter than the configured threshold (`0.0–10.0 min` slider in Settings → `Recording`, `DEL <3M` HUD badge) across Linux `gpu-screen-recorder` (`dbd-post-save.sh` + `ffprobe` fallback) and Windows/Linux OBS-WebSocket v5
- **Steam Overlay (`Shift+Tab` / `"View Profile"`) Audio Mute Immunity:** Added `SteamOverlayTracker` tailing `Steam/logs/webhelper.txt` across Linux PipeWire and Windows WASAPI monitors so Steam Overlay game-audio mutes never trigger false auto-starts or false auto-stops
- **Expanded Verification:** Added full 59-variant schema, gate-contact, duplicate-gate, spacing, and headless Cairo (`0°` + `180°`) regression tests (**81 unit & Cairo tests** passing)

## v0.5.0 (2026-12-19) — Comp Clock Callout Maps (22 Realms · 59 Variants), Numpad Grid, Auto-OCR & Windows/Universal-Linux Release
- **5th Overlay Element — Comp Clock Callout Maps (`--map`):** Vector `1–12` o'clock tactical schematics for all 22 Realms, 46 playable 1v4 Maps, and 59 Standard + Custom/Comp Variants up to Patch `10.3.0` (including dual-floor `LOWER | UPPER` / `SURFACE | DUNGEON` indoor maps, Main Building, Killer Shack window & pallet wall markers, and fixed Exit Gates), sharing the canonical `maps_callouts.json` (`v1.0`) schema with `entity-tracker.com/learn/maps`
- **Zero-Focus-Steal Map Selection:** Automatic 3-shot bottom-left banner OCR burst (`+0.7 s / +1.8 s / +3.0 s` after loadscreen silence ends, works independently of video recording and resets to `Waiting` on lobby return), NumLock-independent **Numpad Blind-Grid** (`KP 7/9` Realm · `KP 4/6` Map · `KP 1/3` Variant · `KP 5` 180° Flip · `KP 0` Hide/Show · `KP 8` Re-Scan · `KP 2` Lobby), and `F5` Type-to-Filter fallback (`A–Z` + `1–5`)
- **Settings Integration:** 5th draggable `Map` element (`--hub-learn` `#2ccfb8`) on the 16:9 display canvas plus dedicated `Callouts` tab with live map/variant preview & override controls
- **Universal Linux & Windows 10/11 Multiplatform Support:** PEP 621 `pyproject.toml`, multi-distro `install.sh` (`pacman`/`apt`/`dnf`), multi-compositor Linux adapters (`niri`, KDE `KWin`, `Hyprland`, `Sway`, X11/XWayland fallback), and pure-Python Windows 10/11 backend (`UpdateLayeredWindow` sharing all 5 Cairo renderers, Win32 Raw Input `WM_INPUT`, WASAPI audio peak monitor, `Windows.Media.Ocr`, OBS-WebSocket v5 recording, and automated GitHub Releases `.exe` builds)
- **Portfolio & Agent Readiness:** Added `AGENTS.md` / `CLAUDE.md`, GitHub Actions Linux + Windows CI (`ci.yml`), automated multi-platform GitHub Release pipeline (`release.yml`), and expanded test suite to **76 unit & headless Cairo tests**

## 2026-12-18 — Settings-GUI-Overhaul (Freies Drag-&-Drop-Canvas, Master-Scale, Scroll-Fix) & Pre-Lobby-Auto-Start
- Einstellungs-GUI komplett aufgeräumt in 4 Tabs (`Layout & Größe`, `Recording`, `Input & Chase`, `Match-History`)
- Interaktive 16:9-Bildschirmvorschau: alle vier Overlays frei per Drag-&-Drop in Echtzeit (60 FPS `set_margin`) verschiebbar oder per Klick/Magnet auf 9 Snap-Punkte (`Shift` für freies Ziehen ohne Magnet)
- Gemeinsamer `Gesamtgröße (Alle)`-Regler (`master_scale`) plus Einzelgrößen-Feintuning & `Alle angleichen`-Button
- GTK4-Slider-Scroll-Fix (`PropagationPhase.CAPTURE`): Mausrad-Scrollen über aktiven/fokussierten Slidern verstellt keine Größen/Werte mehr
- Auto-Record Startzeitpunkt wählbar (`record_auto_start`): `"prelobby"` (startet schon beim Beitritt in die Pre-Game-Lobby nach `1.25 s` Übergangsstille inkl. Chat & Offerings) oder `"loadscreen"` (`6.0 s` Match-Ladebildschirm)

## 2026-12-18 — Kalibrierter Auto-Record-Modus (Ladebildschirm → Endgame-Verlassen)
- `AutoRecordEngine` + Multi-Stream-PipeWire-Monitor (`AudioAutoMonitor` mit `--latency-msec=40` über alle DBD-Sink-Inputs und `niri`-Fokus-Schutz gegen Alt-Tab-Mutes): startet `gpu-screen-recorder` automatisch nach `6.0 s` digitaler Ladebildschirm-Stille (`< -62 dBFS`, ~15–28 s vor Spawn) und stoppt nach `≥ 2.5 s` Map-Entlade-Stille beim Verlassen der Endgame-Lobby (inkl. vollem Spectate & Post-Game-Chat; `F4` übersteuert jederzeit manuell)
- Grünes `● AUTO · F4`-Status-Pill im Overlay, sobald die DBD-Audiospuren verbunden und scharfgeschaltet sind
- Gegen 2 reale komplette 16-Minuten-Matches (Dual-Track) sowie 63 Unit-Tests verifiziert

## 2026-12-18 — Match-Recording-Overlay, Google-Drive-Queue und Audio-Experiment
- Viertes unabhängiges Layer-Shell-Overlay für Match-Aufnahmen via `gpu-screen-recorder` (`F4` Start/Stop, parallel zum `gsr-ui`-Replay-Buffer nutzbar): Rot unter 10 Min., Amber-Farbwechsel ab 10 Min. (`record_warn_minutes`), pulsierende `NO REC`-Erinnerung nach 2 Min. ohne Aufnahme (`record_idle_remind_sec`) sowie Live-Badge für offene Cloud-Uploads (`↑ N UP`)
- Dual-Track-Audio in `hevc_10bit` (`-bm qp -q ultra`, 1080p60): Spur 1 mischt `Dead by Daylight` + Discord (`WEBRTC VoiceEngine` + `discord`) + Mikrofon (`record_mic`); Spur 2 speichert isolierten DBD-Spielsound für Audio-Trigger-Kalibrierung und späteres Highlight-Cutting
- Post-Save-Hook (`scripts/dbd-post-save.sh`) + `systemd --user`-Uploader (`scripts/dbd-upload-worker.sh`, `rclone move` mit Größen-/MD5-Validierung und `--bwlimit 18M`) + interaktiver Google-Drive-OAuth-Wizard (`scripts/setup-gdrive-wizard.sh`)
- Experimenteller passiver PipeWire-Audio-Monitor (`record_audio_experiment`) und `scripts/dbd-audio-inspect.py` zur Auswertung markierter Test-Matches
- 62 Unit-Tests grün; End-to-End mit `gpu-screen-recorder` auf `DP-1` verifiziert

## 2026-12-18 — Entity-Tracker-Match-History und manueller Chase-Timer
- Zweites unabhängiges, klick-durchlässiges Layer-Shell-Overlay für die Entity-Tracker-Match-History (`GET /api/v1/matches`), mit Survivor-/Killer-`RoleMark`, abgeschnittener Loss-Ecke, Tagestrennlinie, drei Farbstilen (`website`, `mono`, `cvd`) und optionaler `Recent form · W–L`-Kopfzeile
- Personal API-Token (`et_…`) wird über `libsecret` ausschließlich im System-Keyring (`org.freedesktop.secrets`) gespeichert, nie in `config.toml` (Fallback: `ENTITY_TRACKER_TOKEN`)
- Drittes unabhängiges Layer-Shell-Overlay für einen manuellen Chase-Timer samt Session-History (`# · Ø · Best` und letzte `1–15` Chases als Chips), gesteuert über globale evdev-F-Tasten (`F1` Start/Stop, `F2` Abbrechen, `F3` Reset; frei auf `F1`–`F12` belegbar, funktioniert im `Shift+WASD`-Sprint)
- 57 Unit-Tests grün; live mit DBD verifiziert

## 2026-12-10 — M4/M5 einzeln im Overlay ausblendbar
- Einstellungsfenster: eigene Schalter für die Seitentasten M4 und M5, unabhängig vom Mauscluster
- Config `show_m4` / `show_m5`, CLI `--no-m4` / `--no-m5`; Layout lässt den Platz frei, Karte bleibt gleich groß
- Bugfix dabei: die Schalter für Zahlenreihe und Mauscluster schrieben in falsche Config-Felder und bewirkten nichts
- Einstellungsfenster headless geprüft (4 Schalter, Config-Abgleich, Zurücksetzen); 1 neuer Test
- Ausblenden ist reine Anzeige
## 2026-10-19 — Einstellungs-GUI und Beenden-X
- Layer-Shell-Einstellungsfenster mit Monitorwahl, 9 Ankerpositionen, Randabstand, Scale, Akzentfarbe und Panel-Deckkraft
- Live-Übernahme aller Änderungen, automatisches Speichern, Zurücksetzen und Escape/× zum Schließen
- Kleines klickbares X im Overlay beendet die App; der Rest bleibt klick-durchlässig
- Overlay-Position wird aus Monitorfläche, Fenstergröße und Anker berechnet
- 43 Unit-Tests; GUI und Live-Rebuild mit DBD verifiziert
- Offen: echter Klick-/Tastaturtest, gtk4-layer-shell systemweit

## 2026-10-19 — Initiales DBD-Input-Overlay
- GTK4-Layer-Shell-Overlay oben rechts, klick-durchlässig und ohne Fokusklau
- evdev-Reader für Keychron V5 und YJX-Maus, inkl. Seitentasten und Bewegungsrichtung
- Kompakte Glaskarte mit Keycaps, Mauscluster, Scroll-Indikator und Demo-Modus
- CLI- und TOML-Konfiguration, Geräteauswahl, Systempaket-Prüfung, Installer
- 36 Unit-Tests; Sichtbarkeit über DBD-Vollbild und GPU Screen Recorder verifiziert
- Offen: gtk4-layer-shell systemweit installieren, echter Live-Input-Test
