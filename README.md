# dbd-input-overlay

Kleines, transparentes Input-Overlay für Dead by Daylight unter KDE Plasma Wayland.

![Vorschau](docs/preview.png)

Das Overlay liegt als Layer-Shell-Fläche über dem Spiel, nimmt keinen Fokus und lässt Mausklicks durch. Ein kleines X oben rechts beendet es. Die Einstellungen laufen in einem eigenen GTK-Fenster, das ebenfalls über dem Vollbildspiel liegt. Das Overlay liest Tastatur und Maus direkt aus `/dev/input/event*`, ohne Root, ohne Injection und ohne Zugriff auf den Spielprozess. GPU Screen Recorder nimmt es bei einer Monitor-Aufnahme mit auf.

![Einstellungen](docs/settings-preview.png)

## Funktionen

- WASD, E, F, Space, Shift, 1 bis 5
- Maus: links, rechts, Mitte, Zurück/Vorwärts (M4/M5)
- Mausbewegungsrichtung als kleiner Kompass mit auslaufendem Zeiger
- Mausrad-Richtung als kurzer Pfeil
- Einstellungs-GUI für Monitor, Position, Größe, Farbe und Transparenz
- Optionales zweites Layer-Shell-Overlay für die Entity-Tracker-Match-History („Recent form“-Zellen in Website-Farben, farblos/monochrom oder CVD-Palette; API-Token im System-Keyring via `libsecret`)
- Optionales drittes Layer-Shell-Overlay für einen manuellen Chase-Timer samt Chase-History (`F1` Start/Stop, `F2` Abbrechen, `F3` History-Reset — frei auf `F1`–`F12` belegbar)
- Optionales viertes Layer-Shell-Overlay für Match-Recording via GPU Screen Recorder (`F4` Start/Stop, Farbwechsel auf Amber ab 10 Min., Pulsier-Erinnerung nach 2 Min. ohne Aufnahme, Dual-Track-Audio inkl. Discord + Mikrofon & reinem DBD-Sound, automatischer `rclone move`-Upload nach Google Drive inkl. MD5-Validierung)
- Neun Ankerpositionen plus Randabstand
- Klick-durchlässig bis auf das kleine X zum Beenden
- Kein Fokusklau, kein Tray
- Demo-Modus ohne Spiel
- Kein Root, kein Spiel-Hook

## Voraussetzungen

- KDE Plasma 6 auf Wayland (getestet mit KWin 6.8)
- `gtk4`, `gtk4-layer-shell`, `python-gobject`, `python-evdev`, optional `libsecret` (für den Entity-Tracker-API-Key im System-Keyring)

Installation unter CachyOS/Arch:

```bash
sudo pacman -S --needed gtk4 gtk4-layer-shell python-gobject python-evdev
```

Dein Benutzer braucht Lesezugriff auf die Eingabegeräte. Bei einer aktiven Sitzung setzt logind die ACL normalerweise selbst. Alternativ:

```bash
sudo usermod -aG input "$USER"
```

Danach neu einloggen.

## Starten

```bash
./run.sh
```

Beim Start öffnet sich zusätzlich das Einstellungsfenster. Schließen mit `×` oder `Escape`, das Overlay läuft weiter. Ein erneuter Start über das Anwendungsmenü öffnet die Einstellungen wieder.

Nur das Overlay, ohne Einstellungsfenster:

```bash
./run.sh --no-settings
```

Ohne Spiel testen:

```bash
./run.sh --demo
```

Overlay beenden: Klick auf das kleine `×` oben rechts im Overlay, `Strg+C` im Terminal oder

```bash
pkill -f 'dbd_overlay'
```

Im Einstellungsfenster beendet der Knopf „Beenden“ die App komplett.

## Einstellungen

- Monitor: „Aktiver Monitor“, `DP-1`, `DP-2`, `HDMI-A-1`
- Position: 3x3-Raster mit neun Ankern, plus Randabstand
- Größe: Scale von 0.6 bis 2.0
- Farbe: zehn Presets oder freier Hex-Wert, plus Panel-Deckkraft
- Anzeige: Zahlenreihe und Mauscluster ein- oder ausblenden, dazu M4 und M5 einzeln
- Match-History (Entity Tracker): eigenes klick-durchlässiges Overlay-Fenster mit eigenem Anker/Größe, Farbstil (`website`, `mono`, `cvd`), Anzahl (`5–45`) und optionaler `Recent form · W–L`-Kopfzeile. Der Personal Token (`et_…`, Scope `read:matches`) landet ausschließlich im System-Keyring (`org.freedesktop.secrets`), nie in `config.toml` (Fallback: Env-Var `ENTITY_TRACKER_TOKEN`).
- Chase-Timer: drittes unabhängiges, klick-durchlässiges Overlay-Fenster mit Live-Stoppuhr (`0:00.0`), letzten `1–15` Chases als Chips, optionaler Statistikzeile (`# · Ø · Best`) und frei wählbaren globalen F-Tasten-Hotkeys (`F1`–`F12`, Standard `F1` Start/Stop, `F2` Abbrechen, `F3` Reset).
- Match-Recording (GSR → Google Drive): viertes Overlay-Fenster (`IDLE · F4` / `● AUTO · F4` / `REC 04:12`), das ab `record_warn_minutes` (Standard `10` Min.) auf Amber wechselt und im manuellen Modus nach `record_idle_remind_sec` (Standard `120` Sek. ohne Aufnahme) pulsiert (`NO REC · F4`). Nimmt in `hevc_10bit` (`-bm qp -q ultra`, 1080p60) mit zwei Audiospuren auf (Spur 1: DBD + Discord `WEBRTC VoiceEngine` + Mikrofon; Spur 2: isolierter DBD-Spielsound), verschiebt fertige MP4s per Hook nach `~/Videos/DBD/queue/` und lädt sie via `systemd --user` + `rclone move` (inkl. MD5-Check & `--bwlimit`) nach Google Drive (`./scripts/setup-gdrive-wizard.sh`). Mit aktiviertem **`record_auto_audio`** überwacht das Overlay alle PipeWire-Streams von DBD (inkl. Alt-Tab-Fokus-Schutz), startet die Aufnahme automatisch nach 6 Sek. digitaler Ladebildschirm-Stille (~15–25 Sek. vor Rundenstart) und stoppt erst nach ≥2,5 Sek. Entlade-Stille beim Verlassen der Endgame-Lobby (Spectate & Chat bleiben komplett drauf).

Änderungen werden live übernommen und automatisch in `~/.config/dbd-input-overlay/config.toml` gespeichert. Das Einstellungsfenster liegt als Layer-Shell-Fläche über dem Spiel und erscheint deshalb auch in Aufnahmen, solange es offen ist.

## Monitor wählen

Standardmäßig landet das Overlay auf dem aktiven Monitor. Monitor im Einstellungsfenster wählen oder per CLI:

```bash
./run.sh --output DP-2
```

Monitor-Namen anzeigen:

```bash
kscreen-doctor -o
```

## GPU Screen Recorder

Das Overlay ist nur in der Aufnahme, wenn der **Monitor** aufgenommen wird, nicht ein einzelnes Fenster.

```bash
gpu-screen-recorder -w DP-1 -o dbd.mp4 -f 60 -a default_output -c mp4
```

## Konfiguration

`~/.config/dbd-input-overlay/config.toml` anlegen. Alle Werte sind optional.

```toml
output = "DP-1"
anchor = "top-right"
scale = 1.0
margin = 16
panel_alpha = 0.28
accent = "#c2414b"
font = "Sans"
show_numbers = true
show_mouse = true
show_m4 = true
show_m5 = true

# Optional: Gerät per Namensausschnitt festnageln
# keyboard_device = "Keychron"
# mouse_device = "YJX"
```

Anker: `top-left`, `top-center`, `top-right`, `center-left`, `center`, `center-right`, `bottom-left`, `bottom-center`, `bottom-right`.

CLI-Optionen überschreiben die Datei, werden aber nicht gespeichert:

```bash
./run.sh --scale 0.85 --panel-alpha 0.2 --no-numbers
./run.sh --anchor bottom-left --margin 24
./run.sh --list-devices
```

`--panel-alpha 0.0` zeigt nur noch die Keycaps ohne Karte. `--no-mouse` blendet den Mauscluster aus, `--no-m4` und `--no-m5` nur die jeweilige Seitentaste. Das Ausblenden betrifft nur die Anzeige, das Moonwalk-Makro reagiert weiter auf beide Tasten.

## Tasten-Mapping

| Anzeige | Taste |
|---|---|
| 1-5 | 1-5 |
| W A S D | W A S D |
| E F | E F |
| SHIFT | linke oder rechte Shift |
| SPACE | Leertaste |
| M4 / M5 | Seitentasten der Maus (BTN_SIDE/BTN_EXTRA, je nach Maustreiber auch BTN_BACK/BTN_FORWARD) |

Die mittlere Maustaste wird als Rad-Klick im Mauscluster angezeigt.

## Warum kein fertiges Tool?

- `showmethekey`: gut für Tastatur unter Wayland, aber keine Mausbewegung.
- `Keyviz`: unter Linux nur X11.
- OBS `input-overlay`: Tastatur/Maus unter Wayland nicht zuverlässig.
- `KeyOverlay`/`Seekey`: jung, keine Bewegungsrichtung, KDE-Fallback wackelig.

Dieses Projekt kombiniert einen schlanken evdev-Reader mit einer GTK4-Layer-Shell-Fläche. Die Layer-Shell-Unterstützung von KWin übernimmt das Always-on-top über Vollbild.

## Anti-Cheat

Das Programm liest ausschließlich Kernel-Eingabeereignisse und zeichnet ein separates Overlay-Fenster. Es injiziert nichts in den Spielprozess, liest keinen Spielspeicher und sendet keine Eingaben ans Spiel. Es verarbeitet nur die oben genannten Tastencodes und schreibt keine Logs. Ohne aktivierte Entity-Tracker-Match-History macht es keinerlei Netzwerkaufrufe (mit aktivierter History pollt es ausschließlich lesend `GET /api/v1/matches`). Das entspricht dem üblichen Vorgehen von Streaming-Overlays. Eine Garantie für EAC-Verhalten gibt es trotzdem nicht.

## Entwicklung

```bash
python -m unittest discover -s tests -v
./run.sh --demo
```

Die Kernlogik (Tastenzustand, Geräte-Mapping, Layout, Anker, Konfiguration) ist mit 43 Unit-Tests abgedeckt. Overlay, Einstellungsfenster, Live-Rebuild, DBD-Vollbild und GPU Screen Recorder wurden manuell verifiziert.

## Bekannte Grenzen

- Nur KDE Plasma Wayland mit Layer-Shell. GNOME funktioniert nicht.
- Es wird ein Mauszeiger-Gerät gelesen. Bei mehreren Mäusen per `mouse_device` auswählen.
- Kein Tray. Start und Stop erfolgen über Kommando, Anwendungsmenü oder das X im Overlay.
- Das Einstellungsfenster erscheint in Aufnahmen, solange es offen ist.
- Direct-Scanout kann das Overlay in seltenen Fällen verdecken. Falls das passiert, DBD im randlosen Fenstermodus starten.
