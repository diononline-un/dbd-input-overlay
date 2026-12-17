# Changelog

## 2026-12-18 — Entity-Tracker-Match-History und manueller Chase-Timer
- Zweites unabhängiges, klick-durchlässiges Layer-Shell-Overlay für die Entity-Tracker-Match-History (`GET /api/v1/matches`), mit Survivor-/Killer-`RoleMark`, abgeschnittener Loss-Ecke, Tagestrennlinie, drei Farbstilen (`website`, `mono`, `cvd`) und optionaler `Recent form · W–L`-Kopfzeile
- Personal API-Token (`et_…`) wird über `libsecret` ausschließlich im System-Keyring (`org.freedesktop.secrets`) gespeichert, nie in `config.toml` (Fallback: `ENTITY_TRACKER_TOKEN`)
- Drittes unabhängiges Layer-Shell-Overlay für einen manuellen Chase-Timer samt Session-History (`# · Ø · Best` und letzte `1–15` Chases als Chips), gesteuert über globale evdev-F-Tasten (`F1` Start/Stop, `F2` Abbrechen, `F3` Reset; frei auf `F1`–`F12` belegbar, funktioniert im `Shift+WASD`-Sprint)
- 57 Unit-Tests grün; live mit DBD verifiziert

## 2026-12-10 — M4/M5 einzeln im Overlay ausblendbar
- Einstellungsfenster: eigene Schalter für die Seitentasten M4 und M5, unabhängig vom Mauscluster
- Config `show_m4` / `show_m5`, CLI `--no-m4` / `--no-m5`; Layout lässt den Platz frei, Karte bleibt gleich groß
- Bugfix dabei: die Schalter für Zahlenreihe und Mauscluster schrieben in falsche Config-Felder und bewirkten nichts
- Einstellungsfenster headless geprüft (4 Schalter, Config-Abgleich, Zurücksetzen); 1 neuer Test
- Ausblenden ist reine Anzeige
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
