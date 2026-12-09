# Changelog

## 2026-12-09 — Moonwalk-Makro (M4+M5)
- Neues Modul `dbd_overlay/moonwalk.py`: hält man M4+M5 bei gehaltenem W, gibt es ein W-Release, einen kurzen A+D-Impuls und danach gehaltenes D; beim Loslassen geht D hoch und W wieder runter
- Zwei Modi: `hold` (Eindreher + gehaltene Strafe) und `spam` (A/D abwechselnd, Default 100 ms je Taste, 10 ms Pause), schaltbar über `--moonwalk-mode`
- Dauern streuen uniform mit ±20 % (`moonwalk_overlap_ms`, `moonwalk_pulse_ms`, `moonwalk_gap_ms`, `moonwalk_jitter`), damit sich Wiederholungen nicht gleichen
- Injection über ydotoold statt eigenem uinput: direkte Userspace-uinput-Writes kamen auf diesem Kernel nicht beim Spiel an
- CLI `--moonwalk`, `--moonwalk-hold/-tap/-overlap/-jitter`, `--no-w-suppress`; Config-Keys und Start-Aufräumen hängender W/A/D
- 16 neue Tests (59 gesamt), beide Modi end-to-end über ydotoold verifiziert; Puls 29–40 ms (Soll 35) bzw. 94–111 ms (Soll 100)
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
