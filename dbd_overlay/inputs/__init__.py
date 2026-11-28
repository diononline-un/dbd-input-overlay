"""Input backends.

Every backend pushes ``(source, action)`` tuples into a queue. Actions are:

- ``("key", name, pressed)``
- ``("button", name, pressed)``
- ``("motion", dx, dy)``
- ``("scroll", direction)``

Backends:

- ``evdev``: Linux only. Reads ``/dev/input/event*`` directly, works on X11 and
  Wayland, and reports true relative mouse motion.
- ``pynput``: Windows, macOS and Linux X11. Uses the OS input hooks.
"""

from __future__ import annotations

import importlib.util
import queue
import sys

from .. import system

BACKENDS = ("auto", "evdev", "pynput")


class InputBackendError(RuntimeError):
    pass


def module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def pick_backend(
    requested: str,
    platform: str,
    evdev_available: bool,
    evdev_has_devices: bool,
    pynput_usable: bool,
) -> str:
    """Decide which backend to use. Pure function so it can be unit-tested."""
    if requested not in BACKENDS:
        raise InputBackendError(f"unknown input backend {requested!r}")
    if requested != "auto":
        return requested
    if platform.startswith("linux"):
        if evdev_available and evdev_has_devices:
            return "evdev"
        if pynput_usable:
            return "pynput"
        if evdev_available:
            return "evdev"
        raise InputBackendError(
            "no input backend available: install python-evdev (Wayland or X11) or pynput (X11)"
        )
    return "pynput"


def _evdev_has_devices() -> bool:
    from .evdev_devices import discover_devices

    try:
        selection, _ = discover_devices()
    except OSError:
        return False
    found = bool(selection.keyboards) or selection.pointer is not None
    selection.close()
    return found


def resolve_backend(requested: str = "auto") -> str:
    platform = sys.platform
    evdev_available = platform.startswith("linux") and module_available("evdev")
    has_devices = evdev_available and requested == "auto" and _evdev_has_devices()
    pynput_usable = module_available("pynput") and (
        not platform.startswith("linux")
        or (system.has_x11_display() and not system.is_wayland_session())
    )
    return pick_backend(requested, platform, evdev_available, has_devices, pynput_usable)


def create_reader(
    events: queue.Queue,
    backend: str = "auto",
    keyboard_hint: str = "",
    mouse_hint: str = "",
):
    """Create (but do not start) an input reader. Returns ``(name, reader)``."""
    name = resolve_backend(backend)
    if name == "evdev":
        if not module_available("evdev"):
            raise InputBackendError("the evdev backend needs the 'evdev' package (Linux only)")
        from .evdev_devices import InputReader

        return name, InputReader(events, keyboard_hint=keyboard_hint, mouse_hint=mouse_hint)

    if not module_available("pynput"):
        raise InputBackendError("the pynput backend needs the 'pynput' package")
    from .pynput_reader import PynputReader

    return name, PynputReader(events, keyboard_hint=keyboard_hint, mouse_hint=mouse_hint)
