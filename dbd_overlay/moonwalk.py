"""M4+M5 auf der Maus: einmal Eindrehen, dann Strafe halten.

Ablauf, solange die Seitentasten-Combo liegt und W gehalten wird:

1. W wird fuer das Spiel losgelassen ("W ignorieren")
2. Strafe-Taste (Default D) runter, Gegen-Taste (Default A) gleichzeitig runter
3. nach der Pulsdauer geht die Gegen-Taste hoch -> reine Strafe (Moonwalk)
4. beim Loslassen der Combo: Strafe hoch, W wieder runter -> wieder geradeaus

Die Pulsdauer streut zufaellig (Default +-20 %, uniform), damit sich die
Eindreher nicht wie ein Metronom wiederholen.

Injiziert wird ueber ydotoold: uinput-Writes aus dem Userspace kommen auf
diesem Kern nicht beim Spiel an, der ydotoold-Daemon (root) schon.
"""
from __future__ import annotations

import atexit
import os
import random
import socket
import struct
import threading

from evdev import ecodes

STRAFE_CODES = {"a": ecodes.KEY_A, "d": ecodes.KEY_D}
SOURCE = "moonwalk"
EVENT = struct.Struct("llHHi")  # input_event: timeval, type, code, value


class YdotoolSink:
    """Schreibt Tastenereignisse an ydotoold (Unix-Datagram, 24 Byte je Event)."""

    def __init__(self, path: str = "") -> None:
        self.path = path or os.environ.get("YDOTOOL_SOCKET") or (
            f"/run/user/{os.getuid()}/.ydotool_socket"
        )
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self._sock.connect(self.path)
        self._lock = threading.Lock()

    def _send(self, etype: int, code: int, value: int) -> None:
        with self._lock:
            self._sock.send(EVENT.pack(0, 0, etype, code, value))

    def key(self, code: int, value: int) -> None:
        self._send(ecodes.EV_KEY, code, value)
        self._send(ecodes.EV_SYN, ecodes.SYN_REPORT, 0)

    def close(self) -> None:
        self._sock.close()


class Moonwalk:
    def __init__(
        self,
        state,
        hold: str = "d",
        tap: str = "a",
        overlap_ms: int = 35,
        suppress_w: bool = True,
        jitter: float = 0.2,
        sink=None,
        schedule=None,
        rng: random.Random | None = None,
    ) -> None:
        if hold == tap:
            raise ValueError("hold and tap must differ")
        self.state = state
        self.hold_code = STRAFE_CODES[hold]
        self.hold_name = hold.upper()
        self.tap_code = STRAFE_CODES[tap]
        self.tap_name = tap.upper()
        self.overlap = max(0, overlap_ms) / 1000.0
        self.jitter = max(0.0, min(0.9, jitter))
        self.rng = rng or random.Random()
        self.suppress_w = suppress_w
        self.sink = sink
        self._schedule = schedule or self._timer
        self.started = False
        self.tap_active = False
        self.w_hidden = False
        self.w_asserted = False
        self._timer_handle = None
        self._closed = False
        atexit.register(self.close)
        self._sanitize()

    def _timer(self, delay: float, callback):
        handle = threading.Timer(delay, callback)
        handle.daemon = True
        handle.start()
        return handle

    # -- Injection -----------------------------------------------------------
    def _write(self, code: int, value: int) -> None:
        if self.sink is not None:
            self.sink.key(code, value)

    def _mirror(self, name: str, down: bool) -> None:
        if down:
            self.state.press_key(name, SOURCE)
        else:
            self.state.release_key(name, SOURCE)

    # -- Zeitverhalten -------------------------------------------------------
    def tap_duration(self) -> float:
        """Pulsdauer mit menschlicher Streuung (uniform, wie uebliche Humanizer)."""
        if not self.jitter:
            return self.overlap
        return max(0.001, self.overlap * self.rng.uniform(1.0 - self.jitter, 1.0 + self.jitter))

    def _sanitize(self) -> None:
        """Nach einem harten Absturz koennen W/A/D auf dem virtuellen Geraet haengen."""
        self._write(ecodes.KEY_W, 0)
        self._write(self.hold_code, 0)
        self._write(self.tap_code, 0)

    # -- Zustandsmaschine ----------------------------------------------------
    def _w_hide(self) -> None:
        """W fuer das Spiel loslassen.

        ydotoold verwirft ein Release fuer eine Taste, die auf seinem virtuellen
        Geraet nicht gedrueckt ist, deshalb erst Down, dann Up. Das Paar liegt
        unter einer Millisekunde auseinander.
        """
        self._write(ecodes.KEY_W, 1)
        self._write(ecodes.KEY_W, 0)

    def start(self) -> None:
        self.started = True
        self.w_hidden = self.suppress_w and self.state.is_active("W")
        if self.w_hidden:
            self._w_hide()
            self.w_asserted = False
        self._write(self.hold_code, 1)
        self._mirror(self.hold_name, True)
        self._write(self.tap_code, 1)
        self._mirror(self.tap_name, True)
        self.tap_active = True
        self._timer_handle = self._schedule(self.tap_duration(), self._end_tap)

    def _end_tap(self) -> None:
        if not self.tap_active:
            return
        self.tap_active = False
        self._write(self.tap_code, 0)
        self._mirror(self.tap_name, False)

    def stop(self) -> None:
        self.started = False
        if self.tap_active:
            if self._timer_handle is not None and hasattr(self._timer_handle, "cancel"):
                self._timer_handle.cancel()
            self._end_tap()
        self._timer_handle = None
        self._write(self.hold_code, 0)
        self._mirror(self.hold_name, False)
        if self.w_hidden and self.state.is_active("W"):
            self._write(ecodes.KEY_W, 1)
            self.w_asserted = True
        self.w_hidden = False

    def tick(self) -> None:
        combo = self.state.is_active("M4") and self.state.is_active("M5")
        if combo and not self.started and self.state.is_active("W"):
            self.start()
        elif not combo and self.started:
            self.stop()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.started:
            self.stop()
        if self.w_asserted:
            self._write(ecodes.KEY_W, 0)
            self.w_asserted = False
        if isinstance(self.sink, YdotoolSink):
            self.sink.close()
