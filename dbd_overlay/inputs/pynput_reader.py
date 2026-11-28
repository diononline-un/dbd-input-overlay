from __future__ import annotations

import queue

from .pynput_keymap import MotionTracker, button_name, key_name

SOURCE = "pynput"


class PynputReader:
    """Global keyboard and mouse hooks via pynput (Windows, macOS, Linux X11).

    pynput reports absolute cursor positions, so the mouse direction is derived
    from position changes. Device filters are not supported by this backend.
    """

    def __init__(self, events: queue.Queue, keyboard_hint: str = "", mouse_hint: str = "") -> None:
        self.events = events
        self._motion = MotionTracker()
        self._keyboard = None
        self._mouse = None

    def start(self) -> None:
        from pynput import keyboard, mouse

        self._keyboard = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self._mouse = mouse.Listener(
            on_move=self._on_move,
            on_click=self._on_click,
            on_scroll=self._on_scroll,
        )
        self._keyboard.daemon = True
        self._mouse.daemon = True
        self._keyboard.start()
        self._mouse.start()

    def stop(self) -> None:
        for listener in (self._keyboard, self._mouse):
            if listener is not None:
                listener.stop()

    def join(self, timeout: float | None = None) -> None:
        for listener in (self._keyboard, self._mouse):
            if listener is not None and listener.is_alive():
                listener.join(timeout)

    def _put(self, action: tuple) -> None:
        self.events.put((SOURCE, action))

    def _on_press(self, key) -> None:
        name = key_name(key)
        if name is not None:
            self._put(("key", name, True))

    def _on_release(self, key) -> None:
        name = key_name(key)
        if name is not None:
            self._put(("key", name, False))

    def _on_move(self, x: float, y: float) -> None:
        delta = self._motion.update(x, y)
        if delta is not None:
            self._put(("motion", delta[0], delta[1]))

    def _on_click(self, x: float, y: float, button, pressed: bool) -> None:
        name = button_name(button)
        if name is not None:
            self._put(("button", name, pressed))

    def _on_scroll(self, x: float, y: float, dx: float, dy: float) -> None:
        if dy > 0:
            self._put(("scroll", 1))
        elif dy < 0:
            self._put(("scroll", -1))
