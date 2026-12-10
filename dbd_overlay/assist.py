"""A/D-Timing-Assistent: Tastatur greifen, solange M4 liegt.

Grundlage: Auf dieser Maschine erreichen die Tasten das Spiel ueber das
``handy-keys passthrough``-Geraet (die physikalischen Keychron-Knoten sind
durch die Diktier-App gegriffen). Genau dieses Passthrough-Geraet laesst sich
greifen.

Waehrend der Assistent aktiv ist, liest das Overlay die Tasten selbst und
schickt sie ueber ydotoold zurueck:

* ``A`` und ``D`` werden zu festen Pulsen geformt: feste Haltedauer, keine
  Ueberlappung (die Gegen-Taste beendet den laufenden Puls), keine
  Doppeltipps. Der Mensch entscheidet, *welche* Taste *wann* kommt, der
  Assistent begradigt nur das Timing.
* Alles andere (W, S, Shift, E, F, Space, ...) geht 1:1 durch.

Faellt ydotoold weg, wird der Grab sofort aufgehoben, damit die Tastatur
nicht tot bleibt. Ein Prozessende gibt den Grab ebenfalls frei (der Kernel
raeumt ihn beim Schliessen des Deskriptors ab).
"""
from __future__ import annotations

import random
import threading

from evdev import ecodes

SHAPED_CODES = (ecodes.KEY_A, ecodes.KEY_D)


class Shaper:
    """Formt A/D-Pressen zu sauberen Pulsen."""

    def __init__(
        self,
        sink=None,
        pulse_ms: int = 100,
        jitter: float = 0.15,
        schedule=None,
        rng: random.Random | None = None,
    ) -> None:
        self.sink = sink
        self.pulse = max(10, pulse_ms) / 1000.0
        self.jitter = max(0.0, min(0.9, jitter))
        self.rng = rng or random.Random()
        self._schedule = schedule or self._timer
        self._held: int | None = None
        self._handle = None
        self._lock = threading.Lock()

    def _timer(self, delay: float, callback):
        handle = threading.Timer(delay, callback)
        handle.daemon = True
        handle.start()
        return handle

    def _duration(self) -> float:
        if not self.jitter:
            return self.pulse
        return max(0.01, self.pulse * self.rng.uniform(1.0 - self.jitter, 1.0 + self.jitter))

    def feed(self, event) -> bool:
        """Ein Tastenereignis behandeln. True = nicht roh weiterleiten."""
        if event.type != ecodes.EV_KEY or event.code not in SHAPED_CODES:
            return False
        if event.value != 1:  # Loslassen und Auto-Repeat ignorieren: wir geben selbst frei
            return True
        self._press(event.code)
        return True

    def _press(self, code: int) -> None:
        with self._lock:
            if self._held == code:
                return
            self._release_locked()
            self._write(code, 1)
            self._held = code
            self._handle = self._schedule(self._duration(), self._expire)

    def _expire(self) -> None:
        with self._lock:
            self._release_locked()

    def _release_locked(self) -> None:
        if self._handle is not None and hasattr(self._handle, "cancel"):
            self._handle.cancel()
        self._handle = None
        code, self._held = self._held, None
        if code is not None:
            self._write(code, 0)

    def reset(self) -> None:
        """Alles loslassen (Assistent aus, Grab weg, Fehler)."""
        with self._lock:
            self._release_locked()

    def _write(self, code: int, value: int) -> None:
        if self.sink is not None:
            self.sink.key(code, value)


class KeyboardAssist:
    """Grab der Tastatur plus Weitergabe: A/D geformt, alles andere roh."""

    def __init__(self, sink, pulse_ms: int = 100, jitter: float = 0.15) -> None:
        self.sink = sink
        self.shaper = Shaper(sink=sink, pulse_ms=pulse_ms, jitter=jitter)
        self.devices: list = []
        self.active = False

    def engage(self, keyboards) -> None:
        if self.active or not keyboards:
            return
        grabbed, skipped = [], 0
        for device in keyboards:
            try:
                device.grab()
            except OSError:
                # physikalische Knoten sind z.B. von der Diktier-App gegriffen:
                # die liefern ohnehin keine Events, also weiter mit dem Rest
                skipped += 1
                continue
            grabbed.append(device)
        if not grabbed:
            print(
                "dbd-input-overlay: assist cannot grab any keyboard "
                f"({skipped} device(s) busy)",
                flush=True,
            )
            return
        self.devices = grabbed
        self.active = True
        extra = f", {skipped} busy skipped" if skipped else ""
        print(f"dbd-input-overlay: assist on (keyboard grabbed, A/D shaped{extra})", flush=True)

    def release(self) -> None:
        if not self.active:
            return
        self.shaper.reset()
        for device in self.devices:
            try:
                device.ungrab()
            except OSError:
                pass
        self.devices = []
        self.active = False
        print("dbd-input-overlay: assist off (keyboard released)", flush=True)

    def feed(self, event) -> bool:
        """Ein Ereignis des gegriffenen Geraets verarbeiten (nicht roh weiter)."""
        if not self.active:
            return False
        if event.type != ecodes.EV_KEY:
            return True  # SYN/MSC: ydotoold setzt eigene SYN-Marker
        if event.code in SHAPED_CODES:
            return self.shaper.feed(event)
        try:
            self.sink.key(event.code, event.value)
        except OSError as exc:
            self.release()
            print(f"dbd-input-overlay: assist stopped, ydotoold write failed: {exc}", flush=True)
            return True
        return True
