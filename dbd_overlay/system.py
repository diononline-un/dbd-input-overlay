"""Platform helpers that keep OS-specific details out of the rest of the app."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

APP_NAME = "dbd-input-overlay"


def default_config_path(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Return the per-user config file location for the current OS.

    - Windows: ``%APPDATA%\\dbd-input-overlay\\config.toml``
    - macOS:   ``~/Library/Application Support/dbd-input-overlay/config.toml``
    - other:   ``$XDG_CONFIG_HOME/dbd-input-overlay/config.toml`` (default ``~/.config``)
    """
    platform = platform or sys.platform
    env = os.environ if env is None else env
    home = Path.home() if home is None else home

    if platform == "win32":
        appdata = env.get("APPDATA")
        base = Path(appdata) if appdata else home / "AppData" / "Roaming"
    elif platform == "darwin":
        base = home / "Library" / "Application Support"
    else:
        xdg = env.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else home / ".config"
    return base / APP_NAME / "config.toml"


def is_wayland_session(env: Mapping[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return bool(env.get("WAYLAND_DISPLAY")) or env.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def has_x11_display(env: Mapping[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return bool(env.get("DISPLAY"))


def choose_qt_platform(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    native_wayland: bool = False,
) -> str | None:
    """Return a ``QT_QPA_PLATFORM`` override, or ``None`` to keep Qt's default.

    Plain Wayland gives clients no way to stay above a fullscreen game or to
    pick their own position. On Linux Wayland sessions that also run XWayland,
    the overlay therefore uses the X11 backend, where an override-redirect
    window can be placed freely and is stacked above fullscreen windows.
    """
    platform = platform or sys.platform
    env = os.environ if env is None else env
    if not platform.startswith("linux") or native_wayland:
        return None
    if env.get("QT_QPA_PLATFORM"):
        return None
    if is_wayland_session(env) and has_x11_display(env):
        return "xcb"
    return None


def kwin_active_output() -> str:
    """Name of the monitor with the active window on KDE Plasma, or ``""``."""
    if not sys.platform.startswith("linux"):
        return ""
    for command in ("qdbus6", "qdbus"):
        try:
            result = subprocess.run(
                [command, "org.kde.KWin", "/KWin", "org.kde.KWin.activeOutputName"],
                capture_output=True,
                text=True,
                timeout=0.7,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            continue
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    return ""


class _XRectangle(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_ushort),
        ("height", ctypes.c_ushort),
    ]


class X11InputShape:
    """Restrict the clickable area of an X11 window via the XShape extension.

    Qt has no portable API for an input-only region on X11, so this talks to
    libX11/libXext directly. Construction raises ``OSError`` when the
    libraries or the display are unavailable.
    """

    _SHAPE_INPUT = 2
    _SHAPE_SET = 0
    _UNSORTED = 0

    def __init__(self) -> None:
        x11_name = ctypes.util.find_library("X11")
        xext_name = ctypes.util.find_library("Xext")
        if not x11_name or not xext_name:
            raise OSError("libX11 or libXext not found")
        self._x11 = ctypes.CDLL(x11_name)
        self._xext = ctypes.CDLL(xext_name)

        self._x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self._x11.XOpenDisplay.restype = ctypes.c_void_p
        self._x11.XFlush.argtypes = [ctypes.c_void_p]
        self._x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self._xext.XShapeCombineRectangles.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(_XRectangle),
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]

        self._display = self._x11.XOpenDisplay(None)
        if not self._display:
            raise OSError("cannot open X display")

    def apply(self, window_id: int, rects: list[tuple[int, int, int, int]]) -> None:
        array = (_XRectangle * max(1, len(rects)))(
            *(_XRectangle(x, y, w, h) for x, y, w, h in rects)
        )
        self._xext.XShapeCombineRectangles(
            self._display,
            window_id,
            self._SHAPE_INPUT,
            0,
            0,
            array,
            len(rects),
            self._SHAPE_SET,
            self._UNSORTED,
        )
        self._x11.XFlush(self._display)

    def close(self) -> None:
        if self._display:
            self._x11.XCloseDisplay(self._display)
            self._display = None
