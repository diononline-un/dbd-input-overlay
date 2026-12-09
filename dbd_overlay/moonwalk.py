"""M4+M5 auf der Maus: Moonwalk, solange die Combo liegt und W gehalten wird.

Zwei Modi:

``hold`` (Default) - einmal Eindrehen, dann Strafe halten:
  1. W wird fuer das Spiel losgelassen ("W ignorieren")
  2. Strafe-Taste (Default D) runter, Gegen-Taste (Default A) gleichzeitig runter
  3. nach der Pulsdauer geht die Gegen-Taste hoch -> reine Strafe
  4. beim Loslassen der Combo: Strafe hoch, W wieder runter -> wieder geradeaus

``spam`` - klassischer Moonwalk aus den ueblichen Makro-Skripten: waehrend die
Combo liegt, wechseln sich A und D staendig ab (Default 100 ms je Taste, 10 ms
Pause dazwischen, wie Razer-Synapse- und AHK-Versionen es machen).

``enter`` (Default) - erst der WASD-Eindreher (Default ``asd``, also die
Bewegungsrichtung in 90-Grad-Schritten drehen), dann der A/D-Wechsel, solange
die Combo liegt. Den Eindreher braucht der Moonwalk: ohne die Drehung steht der
Charakter falsch zur Kamera.

Fuer den Eindreher muss W kurz aus dem Spiel raus, sonst wird aus der Drehung
ein Diagonalhuepfer. Das Makro blendet W deshalb waehrend des Makros aus
(Down/Up-Paar) und drueckt es beim Loslassen wieder. Shift bleibt immer beim
Spieler.

Alle Dauern streuen zufaellig (Default +-20 %, uniform), damit sich die
Bewegung nicht wie ein Metronom anhoert.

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
MOVE_CODES = {
    "w": ecodes.KEY_W,
    "a": ecodes.KEY_A,
    "s": ecodes.KEY_S,
    "d": ecodes.KEY_D,
}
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

    def move(self, dx: int) -> None:
        if not dx:
            return
        self._send(ecodes.EV_REL, ecodes.REL_X, dx)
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
        suppress_w: bool = False,
        jitter: float = 0.2,
        mode: str = "enter",
        pulse_ms: int = 100,
        gap_ms: int = 10,
        spin: int = 0,
        spin_ms: int = 60,
        turn: str = "asd",
        turn_ms: int = 45,
        latch: bool = False,
        sink=None,
        schedule=None,
        rng: random.Random | None = None,
    ) -> None:
        if hold == tap:
            raise ValueError("hold and tap must differ")
        if mode not in ("hold", "spam", "enter"):
            raise ValueError("mode must be 'hold', 'spam' or 'enter'")
        self.mode = mode
        self.latch = latch
        self.pulse = max(10, pulse_ms) / 1000.0
        self.gap = max(0, gap_ms) / 1000.0
        self.spin = spin
        self.spin_ms = max(0, spin_ms) / 1000.0
        self.turn_keys = [key for key in turn.lower() if key in MOVE_CODES]
        self.turn_step = max(5, turn_ms) / 1000.0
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
        self._stop_event: threading.Event | None = None
        self._thread: threading.Thread | None = None
        self._combo_released = False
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

    def _write_rel(self, dx: int) -> None:
        if self.sink is None:
            return
        self.sink.move(dx)
        self.state.add_motion(dx, 0)

    def _mirror(self, name: str, down: bool) -> None:
        if down:
            self.state.press_key(name, SOURCE)
        else:
            self.state.release_key(name, SOURCE)

    # -- Zeitverhalten -------------------------------------------------------
    def _spread(self, base: float) -> float:
        """Dauer mit menschlicher Streuung (uniform, wie uebliche Humanizer)."""
        if not self.jitter:
            return base
        return max(0.001, base * self.rng.uniform(1.0 - self.jitter, 1.0 + self.jitter))

    def tap_duration(self) -> float:
        return self._spread(self.overlap)

    def _sanitize(self) -> None:
        """Nach einem harten Absturz koennen W/A/D auf dem virtuellen Geraet haengen."""
        self._write(ecodes.KEY_W, 0)
        self._write(ecodes.KEY_S, 0)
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
        self._combo_released = False
        wants_w_free = self.suppress_w or (self.mode == "enter" and bool(self.turn_keys))
        self.w_hidden = wants_w_free and self.state.is_active("W")
        if self.w_hidden:
            self._w_hide()
            self.w_asserted = False
        if self.mode != "hold":
            self._stop_event = threading.Event()
            target = self._enter_loop if self.mode == "enter" else self._spam_loop
            self._thread = threading.Thread(target=target, name="moonwalk-spam", daemon=True)
            self._thread.start()
            return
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

    def _spin(self) -> None:
        """Kamera-Drehung als REL_X-Bewegung, in kleinen Schritten wie eine Hand."""
        if not self.spin:
            return
        chunks = 8
        base, rest = divmod(self.spin, chunks)
        step = self.spin_ms / chunks if self.spin_ms else 0.0
        for index in range(chunks):
            self._write_rel(base + (rest if index == chunks - 1 else 0))
            if step and self._stop_event.wait(self._spread(step)):
                return
        if not step:
            self._stop_event.wait(0.001)

    def _rotate(self) -> None:
        """WASD-Eindreher: Richtung in Schritten drehen, W ist dabei ausgeblendet.

        Die naechste Taste geht runter, bevor die vorige hochgeht, so dreht die
        Bewegung ueber die Diagonalen statt zu rucken.
        """
        stop = self._stop_event
        previous = None
        for key in self.turn_keys:
            self._write(MOVE_CODES[key], 1)
            self._mirror(key.upper(), True)
            if previous is not None:
                self._write(MOVE_CODES[previous], 0)
                self._mirror(previous.upper(), False)
            previous = key
            if stop.wait(self._spread(self.turn_step)):
                break
        if previous is not None:
            self._write(MOVE_CODES[previous], 0)
            self._mirror(previous.upper(), False)

    def _enter_loop(self) -> None:
        """Erst optional Maus-Drehung, dann WASD-Eindreher, dann A/D-Wechsel."""
        stop = self._stop_event
        self._spin()
        if stop.is_set():
            return
        self._rotate()
        if stop.is_set():
            return
        if stop.wait(self._spread(self.gap)):
            return
        self._spam_loop()

    def _spam_loop(self) -> None:
        """A und D abwechseln, bis stop() das Event setzt."""
        stop = self._stop_event
        while not stop.is_set():
            for code, name in ((self.tap_code, self.tap_name), (self.hold_code, self.hold_name)):
                self._write(code, 1)
                self._mirror(name, True)
                if stop.wait(self._spread(self.pulse)):
                    return
                self._write(code, 0)
                self._mirror(name, False)
                if stop.wait(self._spread(self.gap)):
                    return

    def stop(self) -> None:
        self.started = False
        if self.mode != "hold":
            if self._stop_event is not None:
                self._stop_event.set()
            if self._thread is not None:
                self._thread.join(timeout=0.5)
                self._thread = None
            self._stop_event = None
            for code, name in ((self.tap_code, self.tap_name), (self.hold_code, self.hold_name)):
                self._write(code, 0)
                self._mirror(name, False)
            for key in self.turn_keys:
                if key in ("a", "d"):
                    continue  # oben schon freigegeben
                self._write(MOVE_CODES[key], 0)
                self._mirror(key.upper(), False)
            self._restore_w()
            return
        if self.tap_active:
            if self._timer_handle is not None and hasattr(self._timer_handle, "cancel"):
                self._timer_handle.cancel()
            self._end_tap()
        self._timer_handle = None
        self._write(self.hold_code, 0)
        self._mirror(self.hold_name, False)
        self._restore_w()

    def _restore_w(self) -> None:
        if self.w_hidden and self.state.is_active("W"):
            self._write(ecodes.KEY_W, 1)
            self.w_asserted = True
        self.w_hidden = False

    def tick(self) -> None:
        combo = self.state.is_active("M4") and self.state.is_active("M5")
        if combo and not self.started and self.state.is_active("W"):
            self.start()
            return
        if not self.started:
            return
        if not combo:
            self._combo_released = True
        if not self.latch:
            if not combo:
                self.stop()
            return
        # latch: einmal getriggert, laeuft weiter, bis der Spieler eingreift
        if combo and self._combo_released:
            self.stop()
        elif not self.state.is_active("W"):
            self.stop()
        elif self._player_broke_in():
            self.stop()

    def _player_broke_in(self) -> bool:
        """Eigene A/D-Taste des Spielers beendet den Latch (Injection zaehlt nicht)."""
        return self.state.is_active_excluding("A", SOURCE) or self.state.is_active_excluding("D", SOURCE)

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
