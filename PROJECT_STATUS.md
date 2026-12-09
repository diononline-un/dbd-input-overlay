---
status: in-development
progress: 95
version: "0.3.0"
tags: [overlay, kde, wayland, dead-by-daylight, gaming]
scope: "Transparentes Input-Overlay für Dead by Daylight unter Wayland: WASD, E, F, Space, Shift, 1-5, Maustasten inkl. Seitentasten und Bewegungsrichtung, always-on-top, GPU-Recorder-kompatibel, mit Einstellungs-GUI und optionalem Moonwalk-Makro (M4+M5) über ydotoold."
last_updated: "2026-12-09"
next_steps:
  - Moonwalk im echten DBD-Offline-Lauf prüfen (W-Release, Impulslänge, Rückkehr zu W)
  - gtk4-layer-shell systemweit installieren (aktuell lokaler Fallback in ~/.local/opt)
  - optional: Moonwalk-Schalter im Einstellungsfenster
---

# Aktueller Stand
- Overlay oben rechts, klick-durchlässig bis auf das kleine X, über DBD-Vollbild sichtbar
- Einstellungs-GUI für Monitor, 9 Anker, Randabstand, Größe, Akzentfarbe, Panel-Deckkraft und Anzeige-Schalter
- Live-Rebuild ohne Neustart, Config-Speicherung, Reset, Escape/× zum Schließen
- evdev-Reader für Keychron V5 und YJX-Maus, inkl. Seitentasten und Bewegungsrichtung
- Moonwalk-Makro (default aus): M4+M5 bei gehaltenem W, zwei Modi (`hold`: Eindrehen + Strafe halten, `spam`: A/D abwechselnd 100/10 ms), ±20 % Zeitstreuung, Injection über ydotoold
- 59 Unit-Tests; beide Moonwalk-Modi end-to-end über ydotoold verifiziert; GUI, Ankerpositionen und GPU-Screen-Recorder-Aufnahme verifiziert
- GitHub: https://github.com/diononline-un/dbd-input-overlay (privat)
- Offen: echter Klick-/Tastaturtest, Systempaket
