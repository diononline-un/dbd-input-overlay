---
status: in-development
progress: 95
version: "0.3.0"
tags: [overlay, kde, wayland, dead-by-daylight, gaming]
scope: "Transparentes Input-Overlay für Dead by Daylight unter Wayland: WASD, E, F, Space, Shift, 1-5, Maustasten inkl. Seitentasten und Bewegungsrichtung, always-on-top, GPU-Recorder-kompatibel, mit Einstellungs-GUI und optionalem Moonwalk-Makro (M4+M5) über ydotoold."
last_updated: "2026-12-09"
next_steps:
  - Moonwalk im echten DBD-Offline-Lauf prüfen (Eindreher-Länge, Strafe-Richtung, Stopp per eigenem A/D)
  - Assist im echten Spiel prüfen: fühlt sich der 100-ms-Puls beim Eindrehen und Halten richtig an
  - gtk4-layer-shell systemweit installieren (aktuell lokaler Fallback in ~/.local/opt)
  - optional: Moonwalk-Schalter im Einstellungsfenster
---

# Aktueller Stand
- Overlay oben rechts, klick-durchlässig bis auf das kleine X, über DBD-Vollbild sichtbar
- Einstellungs-GUI für Monitor, 9 Anker, Randabstand, Größe, Akzentfarbe, Panel-Deckkraft und Anzeige-Schalter (Zahlen, Mauscluster, M4, M5 einzeln)
- Live-Rebuild ohne Neustart, Config-Speicherung, Reset, Escape/× zum Schließen
- evdev-Reader für Keychron V5 und YJX-Maus, inkl. Seitentasten und Bewegungsrichtung
- Moonwalk-Makro (default aus): M4+M5 einmal drücken bei gehaltenem W, Default `hold` + `moonwalk_latch` (Eindreher D+A, dann bleibt D liegen und läuft nach Loslassen weiter; eigener A/D-Druck oder W los beendet), `spam`/`enter` als Alternativen, ±20 % Zeitstreuung, optionale Maus-Drehung (`moonwalk_spin`), Injection über ydotoold
- Optionaler A/D-Timing-Assistent (default aus): `M4` halten greift die Tastatur, A/D werden zu sauberen Pulsen (100 ms, ±15 %) geformt, Rest 1:1 durch, M4 los = Grab weg
- 94 Unit-Tests; Latch, Hold, Spam, WASD-Eindreher und Maus-Drehung end-to-end über ydotoold verifiziert; GUI, Ankerpositionen und GPU-Screen-Recorder-Aufnahme verifiziert
- GitHub: https://github.com/diononline-un/dbd-input-overlay (privat)
- Offen: echter Klick-/Tastaturtest, Systempaket
