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
- Optionales Moonwalk-Makro: M4+M5 einmal drücken, während W liegt (Eindrehen + Strafe halten, läuft nach Loslassen weiter, eigener A/D-Druck beendet es)
- Optionaler A/D-Timing-Assistent: M4 halten, Tastatur wird gegriffen, deine A/D werden zu sauberen Pulsen geformt, alles andere geht 1:1 durch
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

Standardmäßig aus. Mit `--moonwalk` bzw. `moonwalk = true` in der Config. Drei Muster über `--moonwalk-mode`, dazu ein Latch (`moonwalk_latch`, Default an).

**`hold` (Default) + Latch** – einmal eindrehen, dann Strafe halten:

1. Du hältst `W`, drückst `M4+M5`.
2. Kurz `D` und `A` gleichzeitig (Default 35 ms), dann geht `A` hoch: das ist der Eindreher. `D` bleibt liegen.
3. `M4+M5` kannst du loslassen: `D` bleibt gedrückt und du läufst weiter seitwärts. Keine A/D-Wechsel, also kein Stehenbleiben auf der Stelle.
4. Ende: einmal selbst `A` oder `D` drücken, `W` loslassen, oder `M4+M5` noch einmal drücken. Dann geht `D` sauber hoch.

Eigene Tastendrücke erkennt das Makro daran, dass sie vom echten Keyboard kommen; die eigenen Injectionen laufen über das virtuelle ydotoold-Gerät. Ein eigener `A`/`D`-Druck beendet den Latch also, die Injection nicht.

Ohne Latch (`--no-moonwalk-latch` bzw. `moonwalk_latch = false`) endet der Moonwalk, sobald du `M4+M5` loslässt.

```bash
./run.sh --moonwalk                                   # hold + latch, Default
./run.sh --moonwalk --no-moonwalk-latch               # nur solange M4+M5 liegen
./run.sh --moonwalk --moonwalk-hold a --moonwalk-tap d      # gespiegelt
./run.sh --moonwalk --moonwalk-overlap 50             # laengerer Eindreher
```

**`spam`** – wechselt `A` und `D` (100/10 ms). Dreht den Charakter, bewegt ihn aber netto kaum: du läufst dabei eher auf der Stelle.

**`enter`** – WASD-Eindreher (`A` → `S` → `D`, Default 45 ms je Schritt), dann der A/D-Wechsel. `W` wird dafür kurz ausgeblendet und beim Loslassen wieder gedrückt. Drehrichtung und Tempo: `moonwalk_turn` (`"dsa"` andersherum, `"asdw"` volle Runde, `""` aus) und `moonwalk_turn_ms`.

**Maus-Drehung zusätzlich** (`moonwalk_spin`, Default 0 = aus): Nur wenn du beim Einstieg auch die Kamera mitdrehen willst, schickt das Makro vor dem Eindreher eine relative X-Bewegung in 8 kleinen Schritten über `moonwalk_spin_ms` (Default 60 ms).

```bash
./run.sh --moonwalk --moonwalk-mode enter --moonwalk-spin 400
```

Die Zahl sind REL_X-Counts, keine Grad: wie viel Grad 400 Counts sind, hängt von deiner DBD-Empfindlichkeit ab. Kalibrieren: Wert setzen, einmal auslösen, Drehung anschauen, dann `neuer Wert = alter Wert × (gewünschte Grad ÷ beobachtete Grad)`. Negativ dreht andersherum.

Ohne gehaltenes `W` startet nichts; beim Latch beendet ein losgelassenes `W` den Moonwalk wieder.

Alle Dauern streuen zufällig: `moonwalk_overlap_ms`, `moonwalk_pulse_ms`, `moonwalk_gap_ms` und `moonwalk_turn_ms` mal `1 ± moonwalk_jitter` (Default 0.2). Gemessen: Eindreher 29–40 ms, Spam-Pulse 81–118 ms. Jeder Puls zieht neu, kein Metronom.

```toml
moonwalk = true
moonwalk_mode = "hold"
moonwalk_latch = true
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

## A/D-Timing-Assistent (optional, experimentell)

Standardmäßig aus. An: `--assist` bzw. `assist = true`. Braucht einen laufenden `ydotoold`.

Idee: du spielst selbst, der Assistent begradigt nur dein Timing. Solange du `M4` hältst:

1. Das Overlay **greift deine Tastatur** (`EVIOCGRAB` auf dem Gerät, das das Spiel liest).
2. Deine `A`/`D`-Tasten kommen nicht mehr roh beim Spiel an, sondern als saubere Pulse: feste Haltedauer (`assist_pulse_ms`, Default 100 ms, ±15 % Streuung), keine Überlappung (die Gegen-Taste beendet den laufenden Puls sofort), keine Doppeltipps.
3. Alles andere — `W`, `S`, `Shift`, `E`, `F`, `Space`, Zahlen — geht 1:1 durch.
4. `M4` loslassen: Grab weg, deine Tasten laufen wieder direkt, nichts bleibt hängen.

Du entscheidest also weiter, *welche* Taste *wann* kommt, und drehst selbst ein. Der Assistent räumt nur die schlechten Timings auf.

```bash
./run.sh --assist
./run.sh --assist --assist-pulse 120
```

```toml
assist = true
assist_pulse_ms = 100
```

Was auf dieser Maschine dahintersteckt (gemessen):

- Die physikalischen Keychron-Knoten sind durch die Diktier-App (`handy`) gegriffen und liefern keine Events. Lesbar ist das `handy-keys passthrough`-Gerät — das ist auch das Gerät, das das Spiel sieht.
- Genau dieses Passthrough-Gerät lässt sich greifen; belegte Geräte werden übersprungen.
- Ein `kill -9` gibt den Grab frei (Kernel räumt ihn beim Prozessende ab), die Tastatur ist danach sofort wieder da.
- Fällt `ydotoold` weg, hebt der Assistent den Grab sofort selbst auf.

Grenzen, ehrlich:

- Der Spielzustand ist von außen nicht messbar. Der Assistent garantiert sauberes Timing, nicht „du bist im Moonwalk". Zu schnell, zu langsam oder gar nicht getippt wird nicht erfunden.
- Solange `M4` liegt, laufen **alle** Tasten über ydotoold (1–2 ms Extra-Latenz). Das betrifft auch Tippen außerhalb des Spiels, absichtlich nur so lange wie du `M4` hältst.
- Nicht mit dem Moonwalk-Makro kombinieren, beide schreiben `A`/`D`.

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

Die Kernlogik (Tastenzustand, Geräte-Mapping, Layout, Anker, Konfiguration, Moonwalk-Ablauf) ist mit 77 Unit-Tests abgedeckt. Overlay, Einstellungsfenster, Live-Rebuild, DBD-Vollbild und GPU Screen Recorder wurden manuell verifiziert.

## Bekannte Grenzen

- Nur KDE Plasma Wayland mit Layer-Shell. GNOME funktioniert nicht.
- Es wird ein Mauszeiger-Gerät gelesen. Bei mehreren Mäusen per `mouse_device` auswählen.
- Kein Tray. Start und Stop erfolgen über Kommando, Anwendungsmenü oder das X im Overlay.
- Das Einstellungsfenster erscheint in Aufnahmen, solange es offen ist.
- Assist und Moonwalk-Makro hängen an einem laufenden `ydotoold` und hat keinen Schalter im Einstellungsfenster; an/aus läuft über `--moonwalk` oder die Config. Weder `latch` noch die Eindreh-Varianten sind im Spiel getestet, nur die Injection selbst.
- Direct-Scanout kann das Overlay in seltenen Fällen verdecken. Falls das passiert, DBD im randlosen Fenstermodus starten.
