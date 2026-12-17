---
status: in-development
progress: 92
version: "0.3.0"
tags: [overlay, kde, wayland, dead-by-daylight, gaming]
scope: "Kleines transparentes Input-Overlay für Dead by Daylight unter KDE Wayland: Tastatur/Maus-Overlay, optionale Entity-Tracker-Match-History (Keyring-Token) und manueller F-Tasten-Chase-Timer als drei unabhängige Layer-Shell-Fenster."
last_updated: "2026-12-18"
next_steps:
  - Optional: Branch feat/entity-tracker-history in main mergen
  - gtk4-layer-shell systemweit installieren (falls noch lokaler Fallback aktiv)
---

# Aktueller Stand
- Drei unabhängig positionierbare, klick-durchlässige Layer-Shell-Overlays über DBD-Vollbild: Input-Overlay (mit kleinem Beenden-X), Entity-Tracker-Match-History (`website` / `mono` / `cvd`) und manueller Chase-Timer mit Chase-History
- API-Token-Speicherung im System-Keyring via `libsecret` (`org.freedesktop.secrets`), globale F-Tasten-Hotkeys (`F1`–`F12`) via `evdev`
- Einstellungs-GUI mit Live-Rebuild, Config-Speicherung, Reset und Escape/× zum Schließen
- 57 Unit-Tests grün; live in DBD verifiziert
- GitHub: https://github.com/diononline-un/dbd-input-overlay (privat)
- Offen: echter Klick-/Tastaturtest, Systempaket
