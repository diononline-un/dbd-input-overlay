from __future__ import annotations

import time
from dataclasses import dataclass

F_KEYS = ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12")
MIN_CHASE_SECONDS = 0.2


def format_duration(seconds: float) -> str:
    tenths = max(0, int(round(seconds * 10.0)))
    minutes, rem_tenths = divmod(tenths, 600)
    secs, tenth = divmod(rem_tenths, 10)
    return f"{minutes}:{secs:02d}.{tenth}"


@dataclass(frozen=True)
class ChaseSnapshot:
    running: bool = False
    elapsed: float = 0.0
    last_duration: float = 0.0
    chases: tuple[float, ...] = ()

    @property
    def count(self) -> int:
        return len(self.chases)

    @property
    def average(self) -> float:
        return sum(self.chases) / len(self.chases) if self.chases else 0.0

    @property
    def best(self) -> float:
        return max(self.chases) if self.chases else 0.0


class ChaseState:
    """Manual chase stopwatch and session history driven by global evdev F-keys."""

    def __init__(self) -> None:
        self._started_at: float | None = None
        self._last_duration: float = 0.0
        self._chases: list[float] = []
        self._hotkey_sources: dict[str, set[str]] = {}
        self._mod_sources: dict[str, set[str]] = {}

    def handle_modifier(self, name: str, pressed: bool, source: str = "default") -> None:
        if pressed:
            self._mod_sources.setdefault(name, set()).add(source)
            return
        sources = self._mod_sources.get(name)
        if sources is None:
            return
        sources.discard(source)
        if not sources:
            self._mod_sources.pop(name, None)

    def handle_hotkey(
        self,
        key: str,
        pressed: bool,
        source: str = "default",
        *,
        toggle_key: str = "F1",
        cancel_key: str = "F2",
        reset_key: str = "F3",
        now: float | None = None,
    ) -> str | None:
        if key not in F_KEYS:
            return None
        if not pressed:
            sources = self._hotkey_sources.get(key)
            if sources is not None:
                sources.discard(source)
                if not sources:
                    self._hotkey_sources.pop(key, None)
            return None

        sources = self._hotkey_sources.setdefault(key, set())
        was_down = bool(sources)
        sources.add(source)
        if was_down or self._mod_sources:
            return None

        ts = time.monotonic() if now is None else now
        if key == toggle_key:
            return self.toggle(now=ts)
        if key == cancel_key:
            return self.cancel()
        if key == reset_key:
            return self.reset()
        return None

    def toggle(self, now: float | None = None) -> str:
        ts = time.monotonic() if now is None else now
        if self._started_at is None:
            self._started_at = ts
            return "start"
        duration = max(0.0, ts - self._started_at)
        self._started_at = None
        if duration >= MIN_CHASE_SECONDS:
            self._last_duration = duration
            self._chases.insert(0, duration)
            return "stop"
        return "cancel"

    def cancel(self) -> str | None:
        if self._started_at is None:
            return None
        self._started_at = None
        return "cancel"

    def reset(self) -> str:
        self._started_at = None
        self._last_duration = 0.0
        self._chases.clear()
        return "reset"

    def seed_demo(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self._chases = [48.2, 74.5, 21.0, 36.8]
        self._last_duration = 48.2
        self._started_at = ts - 12.4

    def snapshot(self, now: float | None = None) -> ChaseSnapshot:
        ts = time.monotonic() if now is None else now
        running = self._started_at is not None
        elapsed = max(0.0, ts - self._started_at) if self._started_at is not None else 0.0
        return ChaseSnapshot(
            running=running,
            elapsed=elapsed,
            last_duration=self._last_duration,
            chases=tuple(self._chases),
        )
