# Changelog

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
