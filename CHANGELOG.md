# Changelog

## 2026-12-10 — A/D-Timing-Assistent (Grab + Shaper)
- Neuer optionaler Assist (`--assist`, `assist = true`): solange `M4` liegt, greift das Overlay die Tastatur und schickt alle Tasten über ydotoold zurück
- `A`/`D` werden zu festen Pulsen geformt (`assist_pulse_ms`, Default 100 ms, ±15 %), Gegen-Taste beendet den laufenden Puls, Doppeltipps und Überlappung fallen weg; alle anderen Tasten 1:1 durch
- M4 los = Grab weg; ydotoold-Fehler oder Busy-Geräte werden abgefangen, `kill -9` gibt den Grab über den Kernel frei
- Spike-Ergebnis: physikalische Keychron-Knoten sind von `handy` gegriffen (EBUSY), nur das `handy-keys passthrough`-Gerät trägt Tasten und lässt sich greifen
- 16 neue Tests (94 gesamt), end-to-end über ydotoold verifiziert: W roh durchgereicht, A/D als Pulse, Gegen-Taste beendet sofort, Grab danach wieder frei
- Nicht zusammen mit dem Moonwalk-Makro nutzen (beide schreiben A/D); Warnung beim Start

## 2026-12-09 — Latch auf Strafe-Halten statt A/D-Spam
- Default zurück auf `moonwalk_mode = "hold"`: Eindreher aus `D`+`A`, danach bleibt `D` liegen — der Charakter läuft seitwärts statt auf der Stelle zu stehen
- Latch ist jetzt eigenes Feld `moonwalk_latch` (Default an) statt eigener Modus: läuft nach dem Loslassen von `M4/M5` weiter, bis eigener `A`/`D`-Druck, `W` los oder erneutes `M4+M5`
- `--no-moonwalk-latch` für das alte Verhalten (nur solange die Maustasten liegen)
- Alte Configs mit `moonwalk_mode = "latch"` werden auf `hold` + Latch abgebildet
- `spam` und `enter` bleiben als Alternativen, `spam` steht dokumentiert als „läuft eher auf der Stelle"
- 2 Tests angepasst, 9 Latch-Tests auf `hold` umgestellt (77 gesamt); end-to-end über ydotoold: D bleibt liegen, kein Wechsel, eigenes A beendet und D geht hoch
- Offen: im Spiel prüfen, ob 35 ms Eindreher reichen und `D` als Strafe die richtige Richtung ist

## 2026-12-09 — Latch-Modus: ein Trigger, dann läuft der Moonwalk
- Neuer Default `moonwalk_mode = "latch"`: `M4+M5` einmal drücken startet den A/D-Wechsel, danach können beide Maustasten losgelassen werden
- Der Wechsel läuft weiter, solange `W` liegt; ein eigener `A`- oder `D`-Druck beendet ihn, ebenso `W` loslassen oder `M4+M5` erneut
- Eigene Tastendrücke werden von den Injectionen unterschieden (`OverlayState.is_active_excluding`), die eigene Injection beendet den Spam also nicht
- `enter`/`spam`/`hold` bleiben als Alternativen, `enter` mit WASD-Eindreher
- 7 neue Tests (75 gesamt), Latch end-to-end über ydotoold verifiziert: Wechsel läuft nach Loslassen der Maustasten weiter, eigenes `A` stoppt, nichts bleibt hängen
- Offen: im Spiel prüfen, ob der Wechsel schnell genug „eindreht" (dann `moonwalk_pulse_ms` senken)

## 2026-12-09 — Eindrehen per WASD statt per Maus
- Einstieg neu: `moonwalk_turn` (Default `"asd"`) dreht die Bewegungsrichtung in Schritten durch A → S → D, `moonwalk_turn_ms` (Default 45) ist die Haltedauer je Schritt; nächste Taste geht runter, bevor die vorige hochgeht
- `W` wird dafür automatisch für die Makro-Laufzeit ausgeblendet und beim Loslassen wieder gedrückt; `--suppress-w` gilt jetzt nur noch zusätzlich für `spam`
- Der alte A+D-Impuls steckt nur noch in `hold`; `enter` = Eindreher + A/D-Wechsel
- Maus-Drehung (`moonwalk_spin`) bleibt als optionaler Zusatz, Default 0
- 68 Tests grün, Eindreher end-to-end über ydotoold verifiziert (W-Paar, A↓ S↓ A↑ D↓ S↑ D↑, Spam, W zurück)
- Offen: im echten Spiel prüfen, wie viele Schritte/Richtung sich richtig anfühlen (`asd` vs. `dsa` vs. `asdw`)

## 2026-12-09 — Maus-Drehung beim Moonwalk-Einstieg
- `moonwalk_spin` / `--moonwalk-spin`: relative X-Bewegung (REL_X) vor dem Tastendreher, in 8 Schritten über `moonwalk_spin_ms`, damit der Charakter in die Moonwalk-Richtung dreht
- Nur im Modus `enter`; Default 0, also aus. Werte sind Counts, keine Grad; Kalibrier-Anleitung im README
- Injection über das ydotoold-Gerät, Drehung wird zusätzlich an die Kompassanzeige gespiegelt
- 2 neue Tests (66 gesamt), REL_X-Events end-to-end über ydotoold verifiziert (400 Counts = 8 × 50, danach Tastendreher)
- Offen: im echten Spiel prüfen, ob DBD die injizierte Mausbewegung als Kamera übernimmt

## 2026-12-09 — M4/M5 einzeln im Overlay ausblendbar
- Einstellungsfenster: eigene Schalter für die Seitentasten M4 und M5, unabhängig vom Mauscluster
- Config `show_m4` / `show_m5`, CLI `--no-m4` / `--no-m5`; Layout lässt den Platz frei, Karte bleibt gleich groß
- Bugfix dabei: die Schalter für Zahlenreihe und Mauscluster schrieben in falsche Config-Felder und bewirkten nichts
- Einstellungsfenster headless geprüft (4 Schalter, Config-Abgleich, Zurücksetzen); 1 neuer Test (64 gesamt)
- Ausblenden ist reine Anzeige, das Moonwalk-Makro reagiert weiter auf M4+M5

## 2026-12-09 — Moonwalk-Makro (M4+M5)
- Neues Modul `dbd_overlay/moonwalk.py`: hält man M4+M5 bei gehaltenem W, gibt es ein W-Release, einen kurzen A+D-Impuls und danach gehaltenes D; beim Loslassen geht D hoch und W wieder runter
- Drei Modi: `enter` (Default: Eindreher, dann A/D abwechselnd), `spam` (nur Wechsel) und `hold` (Eindreher + gehaltene Strafe), schaltbar über `--moonwalk-mode`
- `W` und `Shift` bleiben per Default unberührt; Ausblenden von `W` nur noch opt-in über `--suppress-w` / `moonwalk_suppress_w`
- Dauern streuen uniform mit ±20 % (`moonwalk_overlap_ms`, `moonwalk_pulse_ms`, `moonwalk_gap_ms`, `moonwalk_jitter`), damit sich Wiederholungen nicht gleichen
- Injection über ydotoold statt eigenem uinput: direkte Userspace-uinput-Writes kamen auf diesem Kernel nicht beim Spiel an
- CLI `--moonwalk`, `--moonwalk-hold/-tap/-overlap/-jitter`, `--no-w-suppress`; Config-Keys und Start-Aufräumen hängender W/A/D
- 20 neue Tests (63 gesamt), alle Modi end-to-end über ydotoold verifiziert; Turn 29–40 ms (Soll 35), Spam-Pulse 81–118 ms (Soll 100)
- Offen: Test im echten Offline-Lauf, Schalter im Einstellungsfenster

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
