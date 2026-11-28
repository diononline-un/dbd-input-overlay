from __future__ import annotations

import argparse
import getpass
import os
import queue
import re
import signal
import sys
import time
from pathlib import Path

from . import __version__, system
from .config import INPUT_BACKENDS, Config, load_config, save_config
from .position import ANCHORS
from .system import APP_NAME


def _debug(message: str) -> None:
    if os.environ.get("DBD_OVERLAY_DEBUG"):
        print(f"{APP_NAME}: {message}", file=sys.stderr, flush=True)


def _error(message: str) -> None:
    print(f"{APP_NAME}: {message}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description="Small transparent input overlay for Dead by Daylight on Windows, macOS and Linux.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=system.default_config_path(),
        help="Config file (default: %(default)s)",
    )
    parser.add_argument("--output", help="Monitor name, see --list-monitors")
    parser.add_argument("--anchor", choices=ANCHORS, help="Screen anchor, default top-right")
    parser.add_argument("--scale", type=float, help="Overlay scale from 0.6 to 2.0, default 1.0")
    parser.add_argument("--margin", type=int, help="Distance from the screen edge in pixels")
    parser.add_argument("--panel-alpha", type=float, help="Panel opacity from 0.0 to 1.0")
    parser.add_argument("--accent", help="Pressed-key accent color, for example #c2414b")
    parser.add_argument("--no-numbers", action="store_true", help="Hide the 1-5 row")
    parser.add_argument("--no-mouse", action="store_true", help="Hide the mouse cluster")
    parser.add_argument("--no-settings", action="store_true", help="Start the overlay without the settings window")
    parser.add_argument("--no-tray", action="store_true", help="Do not show a system tray icon")
    parser.add_argument(
        "--input-backend",
        choices=INPUT_BACKENDS,
        help="Input backend: evdev (Linux), pynput (Windows, macOS, Linux X11) or auto",
    )
    parser.add_argument("--keyboard", default="", help="evdev only: use keyboards whose name contains this")
    parser.add_argument("--mouse", default="", help="evdev only: use pointers whose name contains this")
    parser.add_argument(
        "--native-wayland",
        action="store_true",
        help="Linux: use Qt's native Wayland backend instead of XWayland (no fixed position, may not stay on top)",
    )
    parser.add_argument("--demo", action="store_true", help="Show scripted input instead of real input")
    parser.add_argument("--quit-after", type=float, help="Quit after N seconds, useful for screenshots")
    parser.add_argument("--list-devices", action="store_true", help="List input devices (evdev) and exit")
    parser.add_argument("--list-monitors", action="store_true", help="List monitor names and exit")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def apply_overrides(config: Config, args: argparse.Namespace) -> Config:
    if args.output is not None:
        config.output = args.output
    if args.anchor is not None:
        config.anchor = args.anchor
    if args.scale is not None:
        config.scale = max(0.6, min(2.0, args.scale))
    if args.margin is not None:
        config.margin = max(0, args.margin)
    if args.panel_alpha is not None:
        config.panel_alpha = max(0.0, min(1.0, args.panel_alpha))
    if args.accent is not None:
        config.accent = args.accent
    if args.no_numbers:
        config.show_numbers = False
    if args.no_mouse:
        config.show_mouse = False
    if args.keyboard:
        config.keyboard_device = args.keyboard
    if args.mouse:
        config.mouse_device = args.mouse
    if args.input_backend is not None:
        config.input_backend = args.input_backend
    return config


def list_devices() -> int:
    if not sys.platform.startswith("linux"):
        print("Device listing is only available with the evdev backend on Linux.")
        print("On Windows and macOS the pynput backend reads all keyboards and mice.")
        return 0
    try:
        from .inputs.evdev_devices import discover_devices
    except ImportError:
        print("The 'evdev' package is not installed.")
        return 1

    selection, inventory = discover_devices()
    chosen = {device.path for device in selection.keyboards}
    if selection.pointer is not None:
        chosen.add(selection.pointer.path)

    if not inventory:
        print("No readable input devices found.")
        print("Check: id -nG (needs the input group), or the device ACL on /dev/input/event*.")
        return 1

    for path, name, kind in inventory:
        marker = "*" if path in chosen else " "
        print(f"{marker} {kind:8} {path}  {name}")
    print("\n* = used by the overlay")
    selection.close()
    return 0


def _instance_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001 - getuser can raise several error types
        user = "user"
    return f"{APP_NAME}-" + re.sub(r"[^A-Za-z0-9_.-]", "_", user)


# ---------------------------------------------------------------------------
# Qt application
# ---------------------------------------------------------------------------


def apply_dark_theme(app) -> None:
    """Fusion style with a dark palette, so the settings look the same on every OS."""
    from PySide6.QtGui import QColor, QPalette

    app.setStyle("Fusion")
    palette = QPalette()
    text = QColor(235, 235, 240)
    for role, color in (
        (QPalette.ColorRole.Window, QColor(18, 20, 26)),
        (QPalette.ColorRole.WindowText, text),
        (QPalette.ColorRole.Base, QColor(28, 31, 38)),
        (QPalette.ColorRole.AlternateBase, QColor(34, 37, 45)),
        (QPalette.ColorRole.Text, text),
        (QPalette.ColorRole.Button, QColor(34, 37, 45)),
        (QPalette.ColorRole.ButtonText, text),
        (QPalette.ColorRole.ToolTipBase, QColor(34, 37, 45)),
        (QPalette.ColorRole.ToolTipText, text),
        (QPalette.ColorRole.Highlight, QColor(194, 65, 75)),
        (QPalette.ColorRole.HighlightedText, QColor(255, 255, 255)),
    ):
        palette.setColor(role, color)
    app.setPalette(palette)


def run_gui(config: Config, args: argparse.Namespace) -> int:
    override = system.choose_qt_platform(native_wayland=args.native_wayland)
    if override:
        os.environ["QT_QPA_PLATFORM"] = override
        _debug(f"using Qt platform {override}")

    try:
        from PySide6.QtCore import QObject, Qt, QTimer
        from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPainter, QPixmap
        from PySide6.QtNetwork import QLocalServer, QLocalSocket
        from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
    except ImportError as exc:
        _error(f"PySide6 is missing ({exc}). Install it with: python -m pip install PySide6-Essentials")
        return 1

    from .demo import DemoSource
    from .inputs import InputBackendError, create_reader
    from .overlay import OverlayWindow
    from .settings import SettingsWindow
    from .state import OverlayState

    app = QApplication([APP_NAME])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    apply_dark_theme(app)

    if args.list_monitors:
        for screen in QGuiApplication.screens():
            geometry = screen.geometry()
            primary = " (primary)" if screen is QGuiApplication.primaryScreen() else ""
            print(
                f"{screen.name()}  {geometry.width()}x{geometry.height()}+{geometry.x()}+{geometry.y()}  "
                f"{screen.manufacturer()} {screen.model()}{primary}".rstrip()
            )
        return 0

    # Single instance: a second launch only opens the settings of the running one.
    server_name = _instance_name()
    probe = QLocalSocket()
    probe.connectToServer(server_name)
    if probe.waitForConnected(300):
        probe.write(b"settings\n")
        probe.flush()
        probe.waitForBytesWritten(300)
        probe.disconnectFromServer()
        print(f"{APP_NAME} is already running, opening its settings.")
        return 0
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    if not server.listen(server_name):
        _debug(f"single-instance server unavailable: {server.errorString()}")

    state = OverlayState()
    events: queue.Queue = queue.Queue()
    reader = None
    demo_source = DemoSource() if args.demo else None
    if not args.demo:
        try:
            backend, reader = create_reader(
                events,
                config.input_backend,
                keyboard_hint=config.keyboard_device,
                mouse_hint=config.mouse_device,
            )
        except InputBackendError as exc:
            _error(str(exc))
            return 1
        _debug(f"input backend: {backend}")
        reader.start()

    class Controller(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.overlay = OverlayWindow(state, config)
            self.overlay.close_requested.connect(self.quit)
            self.settings: SettingsWindow | None = None
            self.tray: QSystemTrayIcon | None = None
            self._last_tick = time.monotonic()
            self._quitting = False

            self._save_timer = QTimer(self)
            self._save_timer.setSingleShot(True)
            self._save_timer.setInterval(250)
            self._save_timer.timeout.connect(self.save)

            self._tick_timer = QTimer(self)
            self._tick_timer.setInterval(16)
            self._tick_timer.timeout.connect(self.tick)

            app.screenAdded.connect(lambda _screen: self.place_overlay())
            app.screenRemoved.connect(lambda _screen: self.place_overlay())
            server.newConnection.connect(self._on_instance_message)

        # screens ----------------------------------------------------------
        def resolve_screen(self):
            screens = QGuiApplication.screens()

            def find(name: str):
                for screen in screens:
                    labels = {screen.name(), screen.model(), f"{screen.manufacturer()} {screen.model()}".strip()}
                    if name in labels:
                        return screen
                return None

            if config.output:
                screen = find(config.output)
                if screen is not None:
                    return screen
                _error(f"monitor {config.output!r} not found, using the active one")
            active = system.kwin_active_output()
            if active:
                screen = find(active)
                if screen is not None:
                    return screen
            return QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()

        def monitor_names(self) -> list[str]:
            names: list[str] = []
            for index, screen in enumerate(QGuiApplication.screens()):
                name = screen.name() or screen.model() or f"Monitor {index + 1}"
                if name not in names:
                    names.append(name)
            return names

        def place_overlay(self) -> None:
            self.overlay.apply_config(self.resolve_screen())

        # lifecycle --------------------------------------------------------
        def start(self) -> None:
            self.place_overlay()
            self.overlay.show()
            self._tick_timer.start()
            if not args.no_tray and QSystemTrayIcon.isSystemTrayAvailable():
                self._create_tray()
            if not args.no_settings:
                self.show_settings()

        def _create_tray(self) -> None:
            pixmap = QPixmap(64, 64)
            pixmap.fill(QColor(0, 0, 0, 0))
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(QColor(config.accent if config.accent.startswith("#") else "#c2414b"))
            painter.setPen(QColor(255, 255, 255, 200))
            painter.drawRoundedRect(6, 6, 52, 52, 12, 12)
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(34)
            painter.setFont(font)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "W")
            painter.end()

            menu = QMenu()
            menu.addAction("Settings", self.show_settings)
            menu.addSeparator()
            menu.addAction("Quit", self.quit)
            self.tray = QSystemTrayIcon(QIcon(pixmap))
            self.tray.setToolTip("DBD Input Overlay")
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: self.show_settings()
                if reason == QSystemTrayIcon.ActivationReason.Trigger
                else None
            )
            self.tray.show()
            self._tray_menu = menu

        def _on_instance_message(self) -> None:
            while server.hasPendingConnections():
                socket = server.nextPendingConnection()
                socket.readyRead.connect(lambda s=socket: self._read_instance(s))
                socket.disconnected.connect(socket.deleteLater)

        def _read_instance(self, socket) -> None:
            if b"settings" in bytes(socket.readAll()):
                self.show_settings()

        def show_settings(self) -> None:
            if self.settings is None:
                self.settings = SettingsWindow(config, self.monitor_names(), self.on_settings_change, self.quit)
            self.settings.show_on(self.resolve_screen())

        def on_settings_change(self, field: str) -> None:
            _debug(f"settings changed: {field}")
            if field in ("accent", "panel_alpha"):
                self.overlay.refresh_colors()
            else:
                self.place_overlay()
            self._save_timer.start()

        def save(self) -> None:
            try:
                save_config(args.config, config)
                _debug(f"saved config to {args.config}")
            except OSError as exc:
                _error(f"config could not be saved: {exc}")

        def tick(self) -> None:
            now = time.monotonic()
            dt = min(0.1, now - self._last_tick)
            self._last_tick = now
            self.drain_events()
            if demo_source is not None:
                demo_source.tick(dt, state)
            state.update(dt)
            self.overlay.tick(dt)

        def drain_events(self) -> None:
            while True:
                try:
                    source, action = events.get_nowait()
                except queue.Empty:
                    return
                kind = action[0]
                if kind == "key":
                    if action[2]:
                        state.press_key(action[1], source)
                    else:
                        state.release_key(action[1], source)
                elif kind == "button":
                    if action[2]:
                        state.press_button(action[1], source)
                    else:
                        state.release_button(action[1], source)
                elif kind == "motion":
                    state.add_motion(action[1], action[2])
                elif kind == "scroll":
                    state.add_scroll(action[1])

        def quit(self) -> None:
            if self._quitting:
                return
            self._quitting = True
            if self._save_timer.isActive():
                self._save_timer.stop()
                self.save()
            if reader is not None:
                reader.stop()
            if self.tray is not None:
                self.tray.hide()
            server.close()
            app.quit()

    controller = Controller()
    controller.start()

    # Let Python handle Ctrl+C / SIGTERM while the Qt event loop runs.
    for name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: controller.quit())
    heartbeat = QTimer()
    heartbeat.start(200)
    heartbeat.timeout.connect(lambda: None)

    if args.quit_after:
        QTimer.singleShot(int(args.quit_after * 1000), controller.quit)

    code = app.exec()
    if reader is not None:
        reader.stop()
        reader.join(timeout=1.0)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_devices:
        return list_devices()

    try:
        config = load_config(args.config)
    except ValueError as exc:
        _error(str(exc))
        return 2

    apply_overrides(config, args)
    _debug("starting Qt application")
    return run_gui(config, args)
