"""Pure mapping helpers for the pynput backend.

Kept free of any pynput import so they can be tested on every OS, including
headless CI machines where pynput cannot start.
"""

from __future__ import annotations

import sys

# Windows hardware scan codes (physical key position, independent of layout).
WINDOWS_SCAN = {
    0x11: "W",
    0x1E: "A",
    0x1F: "S",
    0x20: "D",
    0x12: "E",
    0x21: "F",
    0x02: "1",
    0x03: "2",
    0x04: "3",
    0x05: "4",
    0x06: "5",
    0x39: "SPACE",
    0x2A: "SHIFT_L",
    0x36: "SHIFT_R",
}

# Windows virtual-key codes (fallback when no scan code is available).
WINDOWS_VK = {
    0x57: "W",
    0x41: "A",
    0x53: "S",
    0x44: "D",
    0x45: "E",
    0x46: "F",
    0x31: "1",
    0x32: "2",
    0x33: "3",
    0x34: "4",
    0x35: "5",
    0x20: "SPACE",
    0x10: "SHIFT_L",
    0xA0: "SHIFT_L",
    0xA1: "SHIFT_R",
}

# macOS virtual key codes (kVK_ANSI_*), which follow the physical position.
MACOS_VK = {
    13: "W",
    0: "A",
    1: "S",
    2: "D",
    14: "E",
    3: "F",
    18: "1",
    19: "2",
    20: "3",
    21: "4",
    23: "5",
    49: "SPACE",
    56: "SHIFT_L",
    60: "SHIFT_R",
}

SPECIAL_KEYS = {
    "space": "SPACE",
    "shift": "SHIFT_L",
    "shift_l": "SHIFT_L",
    "shift_r": "SHIFT_R",
}

CHAR_KEYS = {
    "w": "W",
    "a": "A",
    "s": "S",
    "d": "D",
    "e": "E",
    "f": "F",
    "1": "1",
    "2": "2",
    "3": "3",
    "4": "4",
    "5": "5",
    " ": "SPACE",
}

BUTTONS = {
    "left": "M1",
    "right": "M2",
    "middle": "M3",
    "x1": "M4",
    "button8": "M4",
    "x2": "M5",
    "button9": "M5",
}


def _key_code(key):
    """Return the KeyCode behind a pynput ``Key`` enum member or the key itself."""
    value = getattr(key, "value", None)
    if value is not None and hasattr(value, "vk"):
        return value
    return key


def key_name(key, platform: str | None = None) -> str | None:
    """Translate a pynput key into an overlay key name, or ``None``."""
    platform = platform or sys.platform

    special = SPECIAL_KEYS.get(getattr(key, "name", None) or "")
    if special is not None:
        return special

    code = _key_code(key)
    if platform == "win32":
        scan = getattr(code, "_scan", None)
        if scan in WINDOWS_SCAN:
            return WINDOWS_SCAN[scan]
        vk = getattr(code, "vk", None)
        if vk in WINDOWS_VK:
            return WINDOWS_VK[vk]
    elif platform == "darwin":
        vk = getattr(code, "vk", None)
        if vk in MACOS_VK:
            return MACOS_VK[vk]

    char = getattr(code, "char", None)
    if char:
        return CHAR_KEYS.get(char.lower())
    return None


def button_name(button) -> str | None:
    return BUTTONS.get(getattr(button, "name", None) or "")


class MotionTracker:
    """Turn absolute cursor positions into relative motion.

    Jumps larger than ``max_jump`` are treated as cursor warps (for example a
    game re-centering the pointer) and dropped instead of drawn as motion.
    """

    def __init__(self, max_jump: float = 600.0) -> None:
        self.max_jump = max_jump
        self._last: tuple[float, float] | None = None

    def update(self, x: float, y: float) -> tuple[float, float] | None:
        last = self._last
        self._last = (x, y)
        if last is None:
            return None
        dx = x - last[0]
        dy = y - last[1]
        if abs(dx) > self.max_jump or abs(dy) > self.max_jump:
            return None
        if dx == 0 and dy == 0:
            return None
        return dx, dy
