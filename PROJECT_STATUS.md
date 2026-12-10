---
status: in-development
progress: 92
version: "0.2.1"
tags: [overlay, kde, wayland, dead-by-daylight, gaming]
scope: "Kleines transparentes Input-Overlay für Dead by Daylight unter KDE Wayland: WASD, E, F, Space, Shift, 1-5, Maustasten inkl. Seitentasten und Bewegungsrichtung, always-on-top, GPU-Screen-Recorder-kompatibel, mit Einstellungs-GUI."
last_updated: "2026-12-10"
next_steps:
  - Mausklick auf das Overlay-X und Tastaturfokus im Einstellungsfenster am echten Gerät prüfen
  - gtk4-layer-shell systemweit installieren (aktuell lokaler Fallback in ~/.local/opt)
  - optional: Tray oder globaler Shortcut zum Ein-/Ausschalten
---

# Aktueller Stand
- Overlay oben rechts, klick-durchlässig bis auf das kleine X, über DBD-Vollbild sichtbar
- Einstellungs-GUI für Monitor, 9 Anker, Randabstand, Größe, Akzentfarbe, Panel-Deckkraft und Anzeige-Schalter (Zahlen, Mauscluster, M4, M5 einzeln)
- Live-Rebuild ohne Neustart, Config-Speicherung, Reset, Escape/× zum Schließen
- evdev-Reader für Keychron V5 und YJX-Maus, inkl. Seitentasten und Bewegungsrichtung
- 44 Unit-Tests; GUI, Ankerpositionen und GPU-Screen-Recorder-Aufnahme verifiziert
- GitHub: https://github.com/diononline-un/dbd-input-overlay (privat)
- Offen: echter Klick-/Tastaturtest, Systempaket
