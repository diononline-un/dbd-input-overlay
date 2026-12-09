---
status: in-development
progress: 95
version: "0.3.0"
tags: [overlay, kde, wayland, dead-by-daylight, gaming]
scope: "Transparentes Input-Overlay für Dead by Daylight unter Wayland: WASD, E, F, Space, Shift, 1-5, Maustasten inkl. Seitentasten und Bewegungsrichtung, always-on-top, GPU-Recorder-kompatibel, mit Einstellungs-GUI und optionalem Moonwalk-Makro (M4+M5) über ydotoold."
last_updated: "2026-12-09"
next_steps:
  - Moonwalk im echten DBD-Offline-Lauf prüfen (Eindreher-Reihenfolge und -Tempo, Spam 100/10 ms, M4+M5-Erkennung)
  - gtk4-layer-shell systemweit installieren (aktuell lokaler Fallback in ~/.local/opt)
  - optional: Moonwalk-Schalter im Einstellungsfenster
---

# Aktueller Stand
- Overlay oben rechts, klick-durchlässig bis auf das kleine X, über DBD-Vollbild sichtbar
- Einstellungs-GUI für Monitor, 9 Anker, Randabstand, Größe, Akzentfarbe, Panel-Deckkraft und Anzeige-Schalter (Zahlen, Mauscluster, M4, M5 einzeln)
- Live-Rebuild ohne Neustart, Config-Speicherung, Reset, Escape/× zum Schließen
- evdev-Reader für Keychron V5 und YJX-Maus, inkl. Seitentasten und Bewegungsrichtung
- Moonwalk-Makro (default aus): M4+M5 bei gehaltenem W, Default-Modus `enter` (WASD-Eindreher `asd`/45 ms, dann A/D-Wechsel 100/10 ms), `spam` und `hold` als Alternativen, ±20 % Zeitstreuung, optionale Maus-Drehung beim Einstieg (`moonwalk_spin`), W wird für den Eindreher kurz ausgeblendet und danach wieder gedrückt, Shift bleibt unberührt, Injection über ydotoold
- 68 Unit-Tests; alle drei Moonwalk-Modi, der WASD-Eindreher und die Maus-Drehung end-to-end über ydotoold verifiziert; GUI, Ankerpositionen und GPU-Screen-Recorder-Aufnahme verifiziert
- GitHub: https://github.com/diononline-un/dbd-input-overlay (privat)
- Offen: echter Klick-/Tastaturtest, Systempaket
