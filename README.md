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
- Neun Ankerpositionen plus Randabstand
- Klick-durchlässig bis auf das kleine X zum Beenden
- Kein Fokusklau, kein Tray
- Demo-Modus ohne Spiel
- Optionales Moonwalk-Makro: M4+M5 einmal drücken, während W liegt (A/D-Wechsel läuft weiter, eigener A/D-Druck beendet ihn)
- Kein Root, kein Spiel-Hook

## Voraussetzungen

- KDE Plasma 6 auf Wayland (getestet mit KWin 6.8)
- `gtk4`, `gtk4-layer-shell`, `python-gobject`, `python-evdev`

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

## Moonwalk-Makro (optional)

Standardmäßig aus. Mit `--moonwalk` bzw. `moonwalk = true` in der Config. Vier Modi, umschaltbar über `--moonwalk-mode`:

**`latch` (Default)** – ein Trigger, dann hält es sich selbst:

1. Du hältst `W`, drückst einmal `M4+M5`.
2. Das Makro wechselt `A` und `D` im Wechsel, Default 100 ms je Taste und 10 ms Pause. Die ersten Wechsel sind das Eindrehen.
3. `M4+M5` kannst du loslassen: der Wechsel läuft weiter, solange `W` liegt. Das ist der Halte-Teil.
4. Beenden: einmal selbst `A` oder `D` drücken, `W` loslassen, oder `M4+M5` noch einmal drücken. Beim Beenden geht alles sauber hoch.

Eigene Tastendrücke erkennt das Makro daran, dass sie vom echten Keyboard kommen; die eigenen Injectionen laufen über das virtuelle ydotoold-Gerät. Ein eigener `A`/`D`-Druck beendet also den Spam, die Injection beendet ihn nicht.

```bash
./run.sh --moonwalk                                   # latch, Default
./run.sh --moonwalk --moonwalk-pulse 130 --moonwalk-gap 1
./run.sh --moonwalk --moonwalk-hold a --moonwalk-tap d      # gespiegelt
```

**`enter`** – WASD-Eindreher, dann A/D-Wechsel, solange die Combo liegt:

1. `W` halten, dann `M4+M5`.
2. Das Makro blendet `W` für das Spiel aus und dreht die Bewegungsrichtung einmal durch: `A` → `S` → `D`, Default 45 ms je Schritt. Die nächste Taste geht runter, bevor die vorige hochgeht, damit die Drehung über die Diagonalen läuft und nicht ruckt.
3. Danach wechseln sich `A` und `D` ab.
4. Combo loslassen: alles hoch, `W` wird wieder gedrückt.

Drehrichtung und Tempo: `moonwalk_turn` (Buchstaben, Default `"asd"`; `"dsa"` dreht andersherum, `"asdw"` ist eine volle Runde) und `moonwalk_turn_ms` (Default 45 ms je Schritt). `moonwalk_turn = ""` schaltet ihn ab. Weil der Eindreher `W` braucht, blendet das Makro `W` für die Laufzeit aus und drückt es beim Loslassen wieder.

**Maus-Drehung zusätzlich** (`moonwalk_spin`, Default 0 = aus): Nur wenn du beim Einstieg auch die Kamera mitdrehen willst, schickt das Makro vor dem WASD-Eindreher eine relative X-Bewegung in 8 kleinen Schritten über `moonwalk_spin_ms` (Default 60 ms).

```bash
./run.sh --moonwalk --moonwalk-mode enter --moonwalk-spin 400
```

Die Zahl sind REL_X-Counts, keine Grad: wie viel Grad 400 Counts sind, hängt von deiner DBD-Empfindlichkeit ab. Kalibrieren: Wert setzen, einmal auslösen, Drehung anschauen, dann `neuer Wert = alter Wert × (gewünschte Grad ÷ beobachtete Grad)`. Negativ dreht andersherum.

**`spam`** – nur der A/D-Wechsel, solange die Combo liegt, ohne Eindreher und ohne Latch.

**`hold`** – `A` und `D` kurz gleichzeitig, dann bleibt `D` dauerhaft gehalten. Für diesen Modus ist `--suppress-w` sinnvoll, sonst läufst du `W+D` diagonal.

Ohne gehaltenes `W` startet nichts; beim `latch` beendet ein losgelassenes `W` den Spam wieder. Die Combo bremst dich beim normalen Gehen also nicht aus.

Alle Dauern streuen zufällig: `moonwalk_pulse_ms`, `moonwalk_gap_ms` und `moonwalk_turn_ms` mal `1 ± moonwalk_jitter` (Default 0.2). Gemessen: Spam-Pulse 81–118 ms, Eindreher-Schritte 36–54 ms. Jeder Puls zieht neu, kein Metronom.

```toml
moonwalk = true
moonwalk_mode = "latch"
moonwalk_hold = "d"
moonwalk_tap = "a"
moonwalk_overlap_ms = 35
moonwalk_turn = "asd"
moonwalk_turn_ms = 45
moonwalk_pulse_ms = 100
moonwalk_gap_ms = 10
moonwalk_jitter = 0.2
moonwalk_suppress_w = false
moonwalk_spin = 0
moonwalk_spin_ms = 60
```

Voraussetzungen und Grenzen:

- Ein laufender `ydotoold` ist Pflicht (`systemctl --user start ydotool.service`, Autostart: `systemctl --user enable ydotool.service`). Der Daemon läuft als root und schreibt nach `/dev/uinput`; direkte uinput-Writes aus dem Userspace kommen auf diesem Kernel nicht beim Spiel an.
- Tasten laufen über das virtuelle Gerät `ydotoold virtual device`. Das Overlay ignoriert virtuelle Geräte, es gibt also keine Rückkopplung.
- Die Maus-Drehung per Injection (optional) ist deutlich auffälliger als Tastendrücke und kann von Spielen mit Raw-Input ignoriert werden.
- `W` ausblenden funktioniert über ein Down/Up-Paar (ydotoold verwirft ein Release ohne vorheriges Down). Das wirkt, weil Spiele den letzten Tastenzustand auswerten; wertet ein Spiel pro Gerät aus, bleibt `W` liegen. Der Eindreher blendet `W` automatisch aus, `--suppress-w` macht dasselbe zusätzlich für `spam`.
- Nach `kill -9` kann `A` oder `D` auf dem virtuellen Gerät hängen. Einmal `dbd-input-overlay` neu starten, der Start räumt `W`, `A` und `D` auf.

## Warum kein fertiges Tool?

- `showmethekey`: gut für Tastatur unter Wayland, aber keine Mausbewegung.
- `Keyviz`: unter Linux nur X11.
- OBS `input-overlay`: Tastatur/Maus unter Wayland nicht zuverlässig.
- `KeyOverlay`/`Seekey`: jung, keine Bewegungsrichtung, KDE-Fallback wackelig.

Dieses Projekt kombiniert einen schlanken evdev-Reader mit einer GTK4-Layer-Shell-Fläche. Die Layer-Shell-Unterstützung von KWin übernimmt das Always-on-top über Vollbild.

## Anti-Cheat

Das Overlay selbst liest ausschließlich Kernel-Eingabeereignisse und zeichnet ein separates Fenster. Es injiziert nichts in den Spielprozess, liest keinen Spielspeicher und hat keine Netzwerkfunktion. Das entspricht dem üblichen Vorgehen von Streaming-Overlays.

Das optionale Moonwalk-Makro (aus per Default) ist etwas anderes: es sendet echte Tastendrücke über ydotoold an das System, genau wie ein Makro es täte. Nutze es nur offline bzw. in privaten Runden, in denen Makros erlaubt sind. In öffentlichen Runden ist das ein Verstoß gegen die DBD-Regeln, unabhängig davon, was EAC technisch erkennt. Eine Garantie gibt es in keine Richtung.

## Entwicklung

```bash
python -m unittest discover -s tests -v
./run.sh --demo
```

Die Kernlogik (Tastenzustand, Geräte-Mapping, Layout, Anker, Konfiguration, Moonwalk-Ablauf) ist mit 75 Unit-Tests abgedeckt. Overlay, Einstellungsfenster, Live-Rebuild, DBD-Vollbild und GPU Screen Recorder wurden manuell verifiziert.

## Bekannte Grenzen

- Nur KDE Plasma Wayland mit Layer-Shell. GNOME funktioniert nicht.
- Es wird ein Mauszeiger-Gerät gelesen. Bei mehreren Mäusen per `mouse_device` auswählen.
- Kein Tray. Start und Stop erfolgen über Kommando, Anwendungsmenü oder das X im Overlay.
- Das Einstellungsfenster erscheint in Aufnahmen, solange es offen ist.
- Das Moonwalk-Makro hängt an einem laufenden `ydotoold` und hat keinen Schalter im Einstellungsfenster; an/aus läuft über `--moonwalk` oder die Config. Weder `latch` noch die Eindreh-Varianten sind im Spiel getestet, nur die Injection selbst.
- Direct-Scanout kann das Overlay in seltenen Fällen verdecken. Falls das passiert, DBD im randlosen Fenstermodus starten.
