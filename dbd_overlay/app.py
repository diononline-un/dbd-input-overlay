from __future__ import annotations

import argparse
import ctypes
import math
import os
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

_LAYER_SHELL_ERROR: str | None = None
try:
    ctypes.CDLL("libgtk4-layer-shell.so")
except OSError as exc:
    _LAYER_SHELL_ERROR = str(exc)

import cairo  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")

from gi.repository import Gdk, GLib, Gtk  # noqa: E402

Gtk4LayerShell = None
try:
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gtk4LayerShell  # type: ignore[no-redef]  # noqa: E402
except (ValueError, ImportError) as exc:
    _LAYER_SHELL_ERROR = _LAYER_SHELL_ERROR or str(exc)

from . import __version__  # noqa: E402
from .chase import ChaseState  # noqa: E402
from .colors import parse_hex_color  # noqa: E402
from .config import Config, load_config, resolve_default_config_path, save_config  # noqa: E402
from .demo import DemoSource  # noqa: E402
from .devices import InputReader, discover_devices  # noqa: E402
from .history import (  # noqa: E402
    HistoryPoller,
    HistorySnapshot,
    PALETTES,
    clear_api_token,
    has_keyring,
    load_api_token,
    store_api_token,
)
from .layout import (  # noqa: E402
    SHADOW,
    build_chase_layout,
    build_history_layout,
    build_layout,
    build_map_layout,
    build_record_layout,
)
from .map_callout import (  # noqa: E402
    MapCalloutSnapshot,
    MapCalloutState,
    OcrMatch,
    load_map_catalog,
    match_ocr_banner,
)
from .platform_linux import active_output_name, capture_and_ocr_banner  # noqa: E402
from .position import ANCHORS, resolve_origin  # noqa: E402
from .recorder import (  # noqa: E402
    AudioAutoMonitor,
    GsrRecorder,
    RecordSnapshot,
    RecordState,
    count_queued_uploads,
    format_min_threshold_badge,
)
from .render import (  # noqa: E402
    ChaseRenderer,
    HistoryRenderer,
    MapCalloutRenderer,
    OverlayRenderer,
    RecordRenderer,
)
from .settings import SettingsWindow  # noqa: E402
from .state import OverlayState  # noqa: E402

DEFAULT_CONFIG = resolve_default_config_path()
CLOSE_PADDING = 4.0


def _debug(message: str) -> None:
    if os.environ.get("DBD_OVERLAY_DEBUG"):
        print(f"entity-tracker-hud: {message}", file=sys.stderr, flush=True)


def _active_output_name() -> str:
    return active_output_name()


def _use_layer_shell() -> bool:
    return Gtk4LayerShell is not None and bool(Gtk4LayerShell.is_supported())


class DbdOverlayApp:
    def __init__(
        self,
        config: Config,
        config_path: Path,
        demo: bool = False,
        quit_after: float | None = None,
        no_settings: bool = False,
    ) -> None:
        self.config = config
        self.config_path = config_path
        self.demo = demo
        self.quit_after = quit_after
        self.no_settings = no_settings
        self.state = OverlayState()
        self.chase_state = ChaseState()
        self.record_state = RecordState()
        self.map_catalog = load_map_catalog()
        self.map_state = MapCalloutState(
            self.map_catalog,
            include_custom_variants=config.map_custom_variants,
        )
        self.gsr_recorder = GsrRecorder()
        self.audio_monitor = AudioAutoMonitor(
            is_recording=lambda: self.record_state.running,
            on_trigger=lambda action: GLib.idle_add(self._on_auto_record_trigger, action),
            on_phase=lambda phase: GLib.idle_add(self._on_audio_phase, phase),
            record_enabled=lambda: self.config.show_recording and self.config.record_auto_audio,
            start_mode=config.record_auto_start,
        )
        self.reader: InputReader | None = None
        self.demo_source = DemoSource() if demo else None
        self.events: queue.Queue = queue.Queue()
        self.window: Gtk.Window | None = None
        self.area: Gtk.DrawingArea | None = None
        self.renderer: OverlayRenderer | None = None
        self.history_window: Gtk.Window | None = None
        self.history_area: Gtk.DrawingArea | None = None
        self.history_renderer: HistoryRenderer | None = None
        self.history_poller: HistoryPoller | None = None
        self.chase_window: Gtk.Window | None = None
        self.chase_area: Gtk.DrawingArea | None = None
        self.chase_renderer: ChaseRenderer | None = None
        self.record_window: Gtk.Window | None = None
        self.record_area: Gtk.DrawingArea | None = None
        self.record_renderer: RecordRenderer | None = None
        self.map_window: Gtk.Window | None = None
        self.map_area: Gtk.DrawingArea | None = None
        self.map_renderer: MapCalloutRenderer | None = None
        self.settings: SettingsWindow | None = None
        self._layout = None
        self._history_size: tuple[int, int] = (0, 0)
        self._chase_size: tuple[int, int] = (0, 0)
        self._record_size: tuple[int, int] = (0, 0)
        self._map_size: tuple[int, int] = (0, 0)
        self._last_tick = time.monotonic()
        self._last_rec_poll = 0.0
        self._last_rec_second = -1
        self._runtime_started = False
        self._rebuild_source = 0
        self._history_rebuild_source = 0
        self._chase_rebuild_source = 0
        self._record_rebuild_source = 0
        self._map_rebuild_source = 0
        self._ocr_gen = 0
        self._ocr_matched_gen = -1
        self._save_source = 0
        self._hover_close = False
        self._css_installed = False
        self._app = Gtk.Application(application_id="io.github.entitytracker.EntityTrackerHud")
        self._app.connect("activate", self._on_activate)
        self._app.connect("shutdown", self._on_shutdown)

    def run(self) -> int:
        if self.quit_after:
            GLib.timeout_add(int(self.quit_after * 1000), self._quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._quit)
        return self._app.run([])

    def _on_activate(self, app: Gtk.Application) -> None:
        _debug("activate")
        display = Gdk.Display.get_default()
        if display is None:
            print("entity-tracker-hud: no display available", file=sys.stderr)
            app.quit()
            return

        if self.window is None:
            self._ensure_runtime()
            if not self._create_overlay(app):
                app.quit()
                return
            if self.config.show_history:
                self._create_history_overlay(app)
            if self.config.show_chase:
                self._create_chase_overlay(app)
            if self.config.show_recording:
                self._create_record_overlay(app)
            if self.config.show_map:
                self._create_map_overlay(app)
            if not self.no_settings:
                self._show_settings(app)
        else:
            self._show_settings(app)

    def _wants_audio_monitor(self) -> bool:
        return (self.config.show_recording and self.config.record_auto_audio) or (
            self.config.show_map and self.config.map_auto_detect
        )

    def _sync_audio_monitor_state(self) -> None:
        if self.demo:
            return
        if self._wants_audio_monitor():
            self.audio_monitor.start()
        else:
            self.audio_monitor.stop()
        if not (self.config.show_recording and self.config.record_auto_audio):
            self.record_state.auto_armed = False
            self.record_state.audio_hint = ""

    def _ensure_runtime(self) -> None:
        if self._runtime_started:
            return
        self._runtime_started = True
        if self.demo:
            self.chase_state.seed_demo()
            self.record_state.seed_demo()
            self.map_state.seed_demo()
        else:
            self.reader = InputReader(
                self.events,
                keyboard_hint=self.config.keyboard_device,
                mouse_hint=self.config.mouse_device,
            )
            self.reader.start()
            if self._wants_audio_monitor():
                self.audio_monitor.start()
        self.history_poller = HistoryPoller(
            token=load_api_token(),
            limit=self.config.history_limit,
            api_url=self.config.history_api_url,
            on_update=lambda: GLib.idle_add(self._on_history_update),
            demo=self.demo,
        )
        if self.config.show_history:
            self.history_poller.start()
        self._last_tick = time.monotonic()
        GLib.timeout_add(16, self._tick)

    def _create_overlay(self, app: Gtk.Application) -> bool:
        display = Gdk.Display.get_default()
        if display is None:
            return False

        self._install_overlay_css(display)
        eff_scale = self.config.effective_scale(self.config.scale)
        base_layout = build_layout(
            1.0, self.config.show_numbers, self.config.show_mouse, self.config.show_m4, self.config.show_m5
        )
        scaled_layout = build_layout(
            eff_scale,
            self.config.show_numbers,
            self.config.show_mouse,
            self.config.show_m4,
            self.config.show_m5,
        )
        window_width = int(round(scaled_layout.window_width))
        window_height = int(round(scaled_layout.window_height))

        window = Gtk.Window(application=app)
        window.add_css_class("dbd-overlay")
        window.set_title("entity-tracker-hud")
        window.set_decorated(False)
        window.set_resizable(False)
        window.set_can_focus(False)
        window.set_default_size(window_width, window_height)

        area = Gtk.DrawingArea()
        area.set_content_width(window_width)
        area.set_content_height(window_height)
        area.set_draw_func(self._draw)
        window.set_child(area)

        monitor = self._resolve_monitor(display, self.config.output)
        x, y = self._place_overlay_window(
            window,
            "entity-tracker-hud",
            monitor,
            self.config.anchor,
            window_width,
            window_height,
            self.config.margin,
            self.config.pos_x,
            self.config.pos_y,
            warn_missing=True,
        )

        self.window = window
        self.area = area
        self.renderer = OverlayRenderer(self.state, self.config, base_layout, eff_scale)
        self._layout = base_layout

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_pointer_motion)
        motion.connect("leave", self._on_pointer_leave)
        area.add_controller(motion)
        click = Gtk.GestureClick()
        click.connect("pressed", self._on_pointer_click)
        area.add_controller(click)

        _debug(
            f"present window {window_width}x{window_height} "
            f"on {monitor.get_connector() if monitor else 'default'} at {x},{y}"
        )
        window.present()
        GLib.idle_add(self._apply_input_region)
        return True

    def _place_overlay_window(
        self,
        window: Gtk.Window,
        namespace: str,
        monitor: Gdk.Monitor | None,
        anchor: str,
        window_width: int,
        window_height: int,
        margin: int,
        pos_x: float | None,
        pos_y: float | None,
        *,
        warn_missing: bool = False,
    ) -> tuple[int, int]:
        geom_x = geom_y = 0
        if monitor is not None:
            geometry = monitor.get_geometry()
            geom_x, geom_y = geometry.x, geometry.y
            x, y = resolve_origin(
                anchor,
                geometry.width,
                geometry.height,
                window_width,
                window_height,
                margin,
                pos_x,
                pos_y,
            )
        else:
            if warn_missing and self.config.output:
                print(
                    f"entity-tracker-hud: monitor {self.config.output!r} not found, using default",
                    file=sys.stderr,
                )
            x = y = margin

        if _use_layer_shell():
            Gtk4LayerShell.init_for_window(window)
            Gtk4LayerShell.set_namespace(window, namespace)
            Gtk4LayerShell.set_layer(window, Gtk4LayerShell.Layer.OVERLAY)
            Gtk4LayerShell.set_anchor(window, Gtk4LayerShell.Edge.TOP, True)
            Gtk4LayerShell.set_anchor(window, Gtk4LayerShell.Edge.LEFT, True)
            Gtk4LayerShell.set_exclusive_zone(window, -1)
            Gtk4LayerShell.set_keyboard_mode(window, Gtk4LayerShell.KeyboardMode.NONE)
            if monitor is not None:
                Gtk4LayerShell.set_monitor(window, monitor)
            Gtk4LayerShell.set_margin(window, Gtk4LayerShell.Edge.LEFT, x)
            Gtk4LayerShell.set_margin(window, Gtk4LayerShell.Edge.TOP, y)
        else:
            GLib.idle_add(self._apply_x11_fallback_hints, window, geom_x + x, geom_y + y)
        return x, y

    @staticmethod
    def _apply_x11_fallback_hints(window: Gtk.Window, abs_x: int, abs_y: int) -> bool:
        surface = window.get_surface()
        if surface is None:
            return GLib.SOURCE_CONTINUE
        get_xid = getattr(surface, "get_xid", None)
        if callable(get_xid):
            xid = str(get_xid())
            if shutil.which("xdotool"):
                subprocess.Popen(
                    ["xdotool", "windowmove", xid, str(abs_x), str(abs_y)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            if shutil.which("xprop"):
                subprocess.Popen(
                    [
                        "xprop",
                        "-id",
                        xid,
                        "-f",
                        "_NET_WM_STATE",
                        "32a",
                        "-set",
                        "_NET_WM_STATE",
                        "_NET_WM_STATE_ABOVE,_NET_WM_STATE_SKIP_TASKBAR",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        return GLib.SOURCE_REMOVE

    def _install_overlay_css(self, display: Gdk.Display) -> None:
        if self._css_installed:
            return
        self._css_installed = True
        provider = Gtk.CssProvider()
        provider.load_from_data(
            b"window.dbd-overlay { background: transparent; }"
            b"drawingarea { background: transparent; }"
        )
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def _destroy_overlay(self) -> None:
        if self.window is not None:
            self.window.destroy()
        self.window = None
        self.area = None
        self.renderer = None
        self._layout = None
        self._hover_close = False

    def _rebuild_overlay(self) -> bool:
        self._rebuild_source = 0
        self._app.hold()
        try:
            self._destroy_overlay()
            self._create_overlay(self._app)
        finally:
            self._app.release()
        return GLib.SOURCE_REMOVE

    def _schedule_rebuild(self) -> None:
        if self._rebuild_source:
            GLib.source_remove(self._rebuild_source)
        self._rebuild_source = GLib.timeout_add(150, self._rebuild_overlay)

    def _create_history_overlay(self, app: Gtk.Application) -> bool:
        if not self.config.show_history:
            self._destroy_history_overlay()
            return True
        display = Gdk.Display.get_default()
        if display is None:
            return False

        self._install_overlay_css(display)
        if self.history_poller is not None:
            self.history_poller.start()
            snapshot = self.history_poller.snapshot()
        else:
            snapshot = HistorySnapshot()

        eff_scale = self.config.effective_scale(self.config.history_scale)
        base_layout = build_history_layout(snapshot.cells, 1.0, self.config.history_header)
        scaled_layout = build_history_layout(
            snapshot.cells, eff_scale, self.config.history_header
        )
        window_width = int(round(scaled_layout.window_width))
        window_height = int(round(scaled_layout.window_height))

        window = Gtk.Window(application=app)
        window.add_css_class("dbd-overlay")
        window.set_title("entity-tracker-hud-history")
        window.set_decorated(False)
        window.set_resizable(False)
        window.set_can_focus(False)
        window.set_default_size(window_width, window_height)

        area = Gtk.DrawingArea()
        area.set_content_width(window_width)
        area.set_content_height(window_height)
        area.set_draw_func(self._draw_history)
        window.set_child(area)

        monitor = self._resolve_monitor(display, self.config.output)
        self._place_overlay_window(
            window,
            "entity-tracker-hud-history",
            monitor,
            self.config.history_anchor,
            window_width,
            window_height,
            self.config.history_margin,
            self.config.history_pos_x,
            self.config.history_pos_y,
        )

        self.history_window = window
        self.history_area = area
        self.history_renderer = HistoryRenderer(
            snapshot, self.config, base_layout, eff_scale
        )
        self._history_size = (window_width, window_height)

        window.present()
        GLib.idle_add(self._apply_history_input_region)
        return True

    def _destroy_history_overlay(self) -> None:
        if self.history_window is not None:
            self.history_window.destroy()
        self.history_window = None
        self.history_area = None
        self.history_renderer = None
        self._history_size = (0, 0)

    def _rebuild_history_overlay(self) -> bool:
        self._history_rebuild_source = 0
        self._app.hold()
        try:
            self._destroy_history_overlay()
            if self.config.show_history:
                self._create_history_overlay(self._app)
        finally:
            self._app.release()
        return GLib.SOURCE_REMOVE

    def _schedule_history_rebuild(self) -> None:
        if self._history_rebuild_source:
            GLib.source_remove(self._history_rebuild_source)
        self._history_rebuild_source = GLib.timeout_add(150, self._rebuild_history_overlay)

    def _apply_history_input_region(self) -> bool:
        if self.history_window is None:
            return GLib.SOURCE_REMOVE
        surface = self.history_window.get_surface()
        if surface is None:
            return GLib.SOURCE_CONTINUE
        surface.set_input_region(cairo.Region())
        surface.set_opaque_region(cairo.Region())
        return GLib.SOURCE_REMOVE

    def _on_history_update(self) -> bool:
        if self.history_poller is None:
            return GLib.SOURCE_REMOVE
        snapshot = self.history_poller.snapshot()
        if self.settings is not None:
            self.settings.set_history_status(snapshot.status, snapshot.has_token)
        if not self.config.show_history:
            return GLib.SOURCE_REMOVE

        scaled = build_history_layout(
            snapshot.cells,
            self.config.effective_scale(self.config.history_scale),
            self.config.history_header,
        )
        size = (int(round(scaled.window_width)), int(round(scaled.window_height)))
        if self.history_window is None or size != self._history_size or self.history_renderer is None:
            self._schedule_history_rebuild()
        else:
            self.history_renderer.snapshot = snapshot
            self.history_renderer.layout = build_history_layout(
                snapshot.cells, 1.0, self.config.history_header
            )
            if self.history_area is not None:
                self.history_area.queue_draw()
        return GLib.SOURCE_REMOVE

    def _create_chase_overlay(self, app: Gtk.Application) -> bool:
        if not self.config.show_chase:
            self._destroy_chase_overlay()
            return True
        display = Gdk.Display.get_default()
        if display is None:
            return False

        self._install_overlay_css(display)
        eff_scale = self.config.effective_scale(self.config.chase_scale)
        snapshot = self.chase_state.snapshot()
        chip_count = min(snapshot.count, self.config.chase_limit)
        show_info = self.config.chase_stats or snapshot.count == 0
        base_layout = build_chase_layout(chip_count, 1.0, show_info)
        scaled_layout = build_chase_layout(chip_count, eff_scale, show_info)
        window_width = int(round(scaled_layout.window_width))
        window_height = int(round(scaled_layout.window_height))

        window = Gtk.Window(application=app)
        window.add_css_class("dbd-overlay")
        window.set_title("entity-tracker-hud-chase")
        window.set_decorated(False)
        window.set_resizable(False)
        window.set_can_focus(False)
        window.set_default_size(window_width, window_height)

        area = Gtk.DrawingArea()
        area.set_content_width(window_width)
        area.set_content_height(window_height)
        area.set_draw_func(self._draw_chase)
        window.set_child(area)

        monitor = self._resolve_monitor(display, self.config.output)
        self._place_overlay_window(
            window,
            "entity-tracker-hud-chase",
            monitor,
            self.config.chase_anchor,
            window_width,
            window_height,
            self.config.chase_margin,
            self.config.chase_pos_x,
            self.config.chase_pos_y,
        )

        self.chase_window = window
        self.chase_area = area
        self.chase_renderer = ChaseRenderer(
            snapshot, self.config, base_layout, eff_scale
        )
        self._chase_size = (window_width, window_height)

        window.present()
        GLib.idle_add(self._apply_chase_input_region)
        return True

    def _destroy_chase_overlay(self) -> None:
        if self.chase_window is not None:
            self.chase_window.destroy()
        self.chase_window = None
        self.chase_area = None
        self.chase_renderer = None
        self._chase_size = (0, 0)

    def _rebuild_chase_overlay(self) -> bool:
        self._chase_rebuild_source = 0
        self._app.hold()
        try:
            self._destroy_chase_overlay()
            if self.config.show_chase:
                self._create_chase_overlay(self._app)
        finally:
            self._app.release()
        return GLib.SOURCE_REMOVE

    def _schedule_chase_rebuild(self) -> None:
        if self._chase_rebuild_source:
            GLib.source_remove(self._chase_rebuild_source)
        self._chase_rebuild_source = GLib.timeout_add(120, self._rebuild_chase_overlay)

    def _apply_chase_input_region(self) -> bool:
        if self.chase_window is None:
            return GLib.SOURCE_REMOVE
        surface = self.chase_window.get_surface()
        if surface is None:
            return GLib.SOURCE_CONTINUE
        surface.set_input_region(cairo.Region())
        surface.set_opaque_region(cairo.Region())
        return GLib.SOURCE_REMOVE

    def _sync_chase_overlay(self) -> None:
        if not self.config.show_chase:
            return
        snapshot = self.chase_state.snapshot()
        chip_count = min(snapshot.count, self.config.chase_limit)
        show_info = self.config.chase_stats or snapshot.count == 0
        scaled = build_chase_layout(
            chip_count, self.config.effective_scale(self.config.chase_scale), show_info
        )
        size = (int(round(scaled.window_width)), int(round(scaled.window_height)))
        if self.chase_window is None or size != self._chase_size or self.chase_renderer is None:
            self._rebuild_chase_overlay()
        else:
            self.chase_renderer.snapshot = snapshot
            self.chase_renderer.layout = build_chase_layout(chip_count, 1.0, show_info)
            if self.chase_area is not None:
                self.chase_area.queue_draw()

    def _record_snapshot(self, now: float | None = None) -> RecordSnapshot:
        return self.record_state.snapshot(
            now,
            warn_minutes=self.config.record_warn_minutes,
            idle_remind_seconds=self.config.record_idle_remind_sec,
            auto_mode=self.config.record_auto_audio,
        )

    @staticmethod
    def _record_has_badge(snap: RecordSnapshot) -> bool:
        return bool(snap.status or snap.audio_hint or snap.queued_uploads > 0)

    def _create_record_overlay(self, app: Gtk.Application) -> bool:
        if not self.config.show_recording:
            self._destroy_record_overlay()
            return True
        display = Gdk.Display.get_default()
        if display is None:
            return False

        self._install_overlay_css(display)
        if not self.demo:
            self.record_state.queued_uploads = count_queued_uploads(self.gsr_recorder.queue_dir)
        eff_scale = self.config.effective_scale(self.config.record_scale)
        snapshot = self._record_snapshot()
        show_badge = self._record_has_badge(snapshot)
        base_layout = build_record_layout(1.0, show_badge)
        scaled_layout = build_record_layout(eff_scale, show_badge)
        window_width = int(round(scaled_layout.window_width))
        window_height = int(round(scaled_layout.window_height))

        window = Gtk.Window(application=app)
        window.add_css_class("dbd-overlay")
        window.set_title("entity-tracker-hud-record")
        window.set_decorated(False)
        window.set_resizable(False)
        window.set_can_focus(False)
        window.set_default_size(window_width, window_height)

        area = Gtk.DrawingArea()
        area.set_content_width(window_width)
        area.set_content_height(window_height)
        area.set_draw_func(self._draw_record)
        window.set_child(area)

        monitor = self._resolve_monitor(display, self.config.output)
        self._place_overlay_window(
            window,
            "entity-tracker-hud-record",
            monitor,
            self.config.record_anchor,
            window_width,
            window_height,
            self.config.record_margin,
            self.config.record_pos_x,
            self.config.record_pos_y,
        )

        self.record_window = window
        self.record_area = area
        self.record_renderer = RecordRenderer(
            snapshot, self.config, base_layout, eff_scale
        )
        self._record_size = (window_width, window_height)

        window.present()
        GLib.idle_add(self._apply_record_input_region)
        return True

    def _destroy_record_overlay(self) -> None:
        if self.record_window is not None:
            self.record_window.destroy()
        self.record_window = None
        self.record_area = None
        self.record_renderer = None
        self._record_size = (0, 0)

    def _rebuild_record_overlay(self) -> bool:
        self._record_rebuild_source = 0
        self._app.hold()
        try:
            self._destroy_record_overlay()
            if self.config.show_recording:
                self._create_record_overlay(self._app)
        finally:
            self._app.release()
        return GLib.SOURCE_REMOVE

    def _schedule_record_rebuild(self) -> None:
        if self._record_rebuild_source:
            GLib.source_remove(self._record_rebuild_source)
        self._record_rebuild_source = GLib.timeout_add(120, self._rebuild_record_overlay)

    def _apply_record_input_region(self) -> bool:
        if self.record_window is None:
            return GLib.SOURCE_REMOVE
        surface = self.record_window.get_surface()
        if surface is None:
            return GLib.SOURCE_CONTINUE
        surface.set_input_region(cairo.Region())
        surface.set_opaque_region(cairo.Region())
        return GLib.SOURCE_REMOVE

    def _sync_record_overlay(self, now: float | None = None) -> None:
        if not self.config.show_recording:
            return
        snapshot = self._record_snapshot(now)
        show_badge = self._record_has_badge(snapshot)
        scaled = build_record_layout(
            self.config.effective_scale(self.config.record_scale), show_badge
        )
        size = (int(round(scaled.window_width)), int(round(scaled.window_height)))
        if self.record_window is None or size != self._record_size or self.record_renderer is None:
            self._rebuild_record_overlay()
        else:
            self.record_renderer.snapshot = snapshot
            self.record_renderer.layout = build_record_layout(1.0, show_badge)
            if self.record_area is not None:
                self.record_area.queue_draw()

    @staticmethod
    def _map_layout_for_snapshot(snap: MapCalloutSnapshot, scale: float):
        floor_count = len(snap.floors) if snap.mode == "active" else 1
        picker_rows = max(1, len(snap.picker_items)) if snap.picker_open else 4
        return build_map_layout(
            mode=snap.mode,
            floor_count=max(1, floor_count),
            picker_open=snap.picker_open,
            scale=scale,
            picker_rows=picker_rows,
        )

    def _create_map_overlay(self, app: Gtk.Application) -> bool:
        if not self.config.show_map:
            self._destroy_map_overlay()
            return True
        display = Gdk.Display.get_default()
        if display is None:
            return False

        self._install_overlay_css(display)
        eff_scale = self.config.effective_scale(self.config.map_scale)
        snapshot = self.map_state.snapshot()
        base_layout = self._map_layout_for_snapshot(snapshot, 1.0)
        scaled_layout = self._map_layout_for_snapshot(snapshot, eff_scale)
        window_width = int(round(scaled_layout.window_width))
        window_height = int(round(scaled_layout.window_height))

        window = Gtk.Window(application=app)
        window.add_css_class("dbd-overlay")
        window.set_title("entity-tracker-hud-map")
        window.set_decorated(False)
        window.set_resizable(False)
        window.set_can_focus(False)
        window.set_default_size(window_width, window_height)

        area = Gtk.DrawingArea()
        area.set_content_width(window_width)
        area.set_content_height(window_height)
        area.set_draw_func(self._draw_map)
        window.set_child(area)

        monitor = self._resolve_monitor(display, self.config.output)
        self._place_overlay_window(
            window,
            "entity-tracker-hud-map",
            monitor,
            self.config.map_anchor,
            window_width,
            window_height,
            self.config.map_margin,
            self.config.map_pos_x,
            self.config.map_pos_y,
        )

        self.map_window = window
        self.map_area = area
        self.map_renderer = MapCalloutRenderer(snapshot, self.config, base_layout, eff_scale)
        self._map_size = (window_width, window_height)

        window.present()
        GLib.idle_add(self._apply_map_input_region)
        return True

    def _destroy_map_overlay(self) -> None:
        if self.map_window is not None:
            self.map_window.destroy()
        self.map_window = None
        self.map_area = None
        self.map_renderer = None
        self._map_size = (0, 0)

    def _rebuild_map_overlay(self) -> bool:
        self._map_rebuild_source = 0
        self._app.hold()
        try:
            self._destroy_map_overlay()
            if self.config.show_map:
                self._create_map_overlay(self._app)
        finally:
            self._app.release()
        return GLib.SOURCE_REMOVE

    def _schedule_map_rebuild(self) -> None:
        if self._map_rebuild_source:
            GLib.source_remove(self._map_rebuild_source)
        self._map_rebuild_source = GLib.timeout_add(90, self._rebuild_map_overlay)

    def _apply_map_input_region(self) -> bool:
        if self.map_window is None:
            return GLib.SOURCE_REMOVE
        surface = self.map_window.get_surface()
        if surface is None:
            return GLib.SOURCE_CONTINUE
        surface.set_input_region(cairo.Region())
        surface.set_opaque_region(cairo.Region())
        return GLib.SOURCE_REMOVE

    def _sync_map_overlay(self, now: float | None = None) -> None:
        if not self.config.show_map:
            return
        snapshot = self.map_state.snapshot(now)
        eff_scale = self.config.effective_scale(self.config.map_scale)
        scaled = self._map_layout_for_snapshot(snapshot, eff_scale)
        size = (int(round(scaled.window_width)), int(round(scaled.window_height)))
        if self.map_window is None or size != self._map_size or self.map_renderer is None:
            self._rebuild_map_overlay()
        else:
            self.map_renderer.snapshot = snapshot
            self.map_renderer.layout = self._map_layout_for_snapshot(snapshot, 1.0)
            if self.map_area is not None:
                self.map_area.queue_draw()

    def _on_audio_phase(self, phase: str) -> bool:
        _debug(f"audio phase: {phase}")
        if not self.config.show_map or not self.config.map_auto_detect:
            return GLib.SOURCE_REMOVE
        if phase == "trial_spawn":
            self._start_spawn_ocr_burst()
        elif phase == "lobby_return":
            self._ocr_gen += 1
            if self.map_state.on_lobby_return():
                self._sync_map_overlay()
                if self.settings is not None:
                    self.settings.refresh_map_preview()
        return GLib.SOURCE_REMOVE

    def _banner_crop_geometry(self) -> tuple[int, int, int, int, str] | None:
        display = Gdk.Display.get_default()
        if display is None:
            return None
        monitor = self._resolve_monitor(display, self.config.output)
        if monitor is None:
            return None
        geom = monitor.get_geometry()
        x = geom.x
        y = geom.y + int(geom.height * 0.68)
        w = int(geom.width * 0.50)
        h = int(geom.height * 0.28)
        out_name = monitor.get_connector() or self.config.output or ""
        return x, y, w, h, out_name

    def _start_spawn_ocr_burst(self) -> None:
        self._ocr_gen += 1
        gen = self._ocr_gen
        for delay_ms in (700, 1800, 3000):
            GLib.timeout_add(delay_ms, self._fire_ocr_shot, gen, False)

    def _trigger_single_ocr_scan(self) -> None:
        self._ocr_gen += 1
        self._fire_ocr_shot(self._ocr_gen, True)

    def _fire_ocr_shot(self, gen: int, manual: bool) -> bool:
        if gen != self._ocr_gen:
            return GLib.SOURCE_REMOVE
        if not manual and self._ocr_matched_gen == gen:
            return GLib.SOURCE_REMOVE
        crop = self._banner_crop_geometry()
        if crop is None:
            return GLib.SOURCE_REMOVE
        x, y, w, h, out_name = crop

        def _worker() -> None:
            raw_text = capture_and_ocr_banner(x, y, w, h, output_name=out_name)
            match = match_ocr_banner(raw_text, self.map_catalog) if raw_text else None
            GLib.idle_add(self._on_ocr_result, gen, raw_text, match, manual)

        threading.Thread(target=_worker, name="dbd-map-ocr", daemon=True).start()
        return GLib.SOURCE_REMOVE

    def _on_ocr_result(
        self,
        gen: int,
        raw_text: str,
        match: OcrMatch | None,
        manual: bool,
    ) -> bool:
        if gen != self._ocr_gen:
            return GLib.SOURCE_REMOVE
        if match is not None:
            if not match.realm_only:
                self._ocr_matched_gen = gen
                self.map_state.apply_ocr_match(match)
                self._sync_map_overlay()
                if self.settings is not None:
                    self.settings.refresh_map_preview()
            elif self._ocr_matched_gen != gen:
                self.map_state.apply_ocr_match(match)
                self._sync_map_overlay()
                if self.settings is not None:
                    self.settings.refresh_map_preview()
        elif manual and self.settings is not None:
            note = "No trial banner detected in bottom-left region"
            if not shutil.which("tesseract"):
                note = "tesseract-ocr not installed (needed for spawn banner OCR)"
            self.settings.refresh_map_preview(note)
        return GLib.SOURCE_REMOVE

    def _on_map_settings_action(self, action: str) -> None:
        if action == "rescan":
            self._trigger_single_ocr_scan()
            return
        self._sync_map_overlay()

    def _on_auto_record_trigger(self, action: str) -> bool:
        if not self.config.show_recording or not self.config.record_auto_audio:
            return GLib.SOURCE_REMOVE
        if action == "start" and not self.record_state.running:
            self._toggle_recording("start", manual=False)
        elif action == "stop" and self.record_state.running:
            self._toggle_recording("stop", manual=False)
        return GLib.SOURCE_REMOVE

    def _toggle_recording(self, action: str, *, manual: bool = True) -> None:
        if self.demo:
            if action == "start":
                self.record_state.mark_started()
            else:
                self.record_state.mark_stopped()
            self._sync_record_overlay()
            return

        if action == "start":
            target = self.config.output or _active_output_name() or "DP-1"
            ok, err = self.gsr_recorder.start(
                target,
                self.config.record_mic,
                min_seconds=self.config.record_min_seconds,
            )
            if ok:
                self.record_state.mark_started()
                if manual:
                    self.audio_monitor.notify_manual_toggle(True)
            else:
                self.record_state.mark_stopped(status=err)
        else:
            min_sec = self.config.record_min_seconds
            short_clip = min_sec > 0 and self.record_state.current_elapsed() < min_sec
            discarded = self.gsr_recorder.stop(
                wait=False,
                discard=short_clip,
                min_seconds=min_sec,
            )
            self.record_state.mark_stopped()
            if discarded or short_clip:
                badge = format_min_threshold_badge(min_sec)
                self.audio_monitor.set_hint(badge, 8.0)
                self.record_state.audio_hint = badge
            if manual:
                self.audio_monitor.notify_manual_toggle(False)
        self._last_rec_second = -1
        self._sync_record_overlay()

    def _close_hit_rect(self) -> tuple[float, float, float, float] | None:
        if self._layout is None:
            return None
        rect = self._layout.close_button
        scale = self.config.effective_scale(self.config.scale)
        return (
            (SHADOW + rect.x - CLOSE_PADDING) * scale,
            (SHADOW + rect.y - CLOSE_PADDING) * scale,
            (rect.w + CLOSE_PADDING * 2) * scale,
            (rect.h + CLOSE_PADDING * 2) * scale,
        )

    def overlay_dimensions(self) -> dict[str, tuple[int, int]]:
        in_layout = build_layout(
            self.config.effective_scale(self.config.scale),
            self.config.show_numbers,
            self.config.show_mouse,
            self.config.show_m4,
            self.config.show_m5,
        )
        hist_cells = self.history_poller.snapshot().cells if self.history_poller else ()
        hist_layout = build_history_layout(
            hist_cells,
            self.config.effective_scale(self.config.history_scale),
            self.config.history_header,
        )
        chase_snap = self.chase_state.snapshot()
        chase_layout = build_chase_layout(
            min(chase_snap.count, self.config.chase_limit),
            self.config.effective_scale(self.config.chase_scale),
            self.config.chase_stats or chase_snap.count == 0,
        )
        rec_layout = build_record_layout(
            self.config.effective_scale(self.config.record_scale),
            self._record_has_badge(self._record_snapshot()),
        )
        map_snap = self.map_state.snapshot()
        if map_snap.mode == "hidden":
            map_layout = build_map_layout(
                "active",
                1,
                False,
                self.config.effective_scale(self.config.map_scale),
            )
        else:
            map_layout = self._map_layout_for_snapshot(
                map_snap,
                self.config.effective_scale(self.config.map_scale),
            )
        return {
            "input": (int(round(in_layout.window_width)), int(round(in_layout.window_height))),
            "history": (
                int(round(hist_layout.window_width)),
                int(round(hist_layout.window_height)),
            ),
            "chase": (
                int(round(chase_layout.window_width)),
                int(round(chase_layout.window_height)),
            ),
            "record": (int(round(rec_layout.window_width)), int(round(rec_layout.window_height))),
            "map": (int(round(map_layout.window_width)), int(round(map_layout.window_height))),
        }

    def _reposition_overlay(self, kind: str) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            return
        monitor = self._resolve_monitor(display, self.config.output)
        if monitor is None:
            return
        geom = monitor.get_geometry()
        dims = self.overlay_dimensions()
        mapping = {
            "input": (
                self.window,
                self.config.anchor,
                self.config.margin,
                self.config.pos_x,
                self.config.pos_y,
            ),
            "history": (
                self.history_window,
                self.config.history_anchor,
                self.config.history_margin,
                self.config.history_pos_x,
                self.config.history_pos_y,
            ),
            "chase": (
                self.chase_window,
                self.config.chase_anchor,
                self.config.chase_margin,
                self.config.chase_pos_x,
                self.config.chase_pos_y,
            ),
            "record": (
                self.record_window,
                self.config.record_anchor,
                self.config.record_margin,
                self.config.record_pos_x,
                self.config.record_pos_y,
            ),
            "map": (
                self.map_window,
                self.config.map_anchor,
                self.config.map_margin,
                self.config.map_pos_x,
                self.config.map_pos_y,
            ),
        }
        entry = mapping.get(kind)
        if entry is None or entry[0] is None:
            return
        win, anchor, margin, px, py = entry
        w, h = dims[kind]
        x, y = resolve_origin(anchor, geom.width, geom.height, w, h, margin, px, py)
        if _use_layer_shell():
            Gtk4LayerShell.set_margin(win, Gtk4LayerShell.Edge.LEFT, x)
            Gtk4LayerShell.set_margin(win, Gtk4LayerShell.Edge.TOP, y)
        else:
            self._apply_x11_fallback_hints(win, geom.x + x, geom.y + y)

    def _apply_input_region(self) -> bool:
        if self.window is None:
            return GLib.SOURCE_REMOVE
        surface = self.window.get_surface()
        if surface is None:
            return GLib.SOURCE_CONTINUE
        hit = self._close_hit_rect()
        if hit is None:
            surface.set_input_region(cairo.Region())
        else:
            x, y, width, height = hit
            region = cairo.Region(
                cairo.RectangleInt(
                    math.floor(x),
                    math.floor(y),
                    math.ceil(width),
                    math.ceil(height),
                )
            )
            surface.set_input_region(region)
        surface.set_opaque_region(cairo.Region())
        _debug("input region restricted to close button")
        return GLib.SOURCE_REMOVE

    def _on_pointer_motion(self, controller: Gtk.EventControllerMotion, x: float, y: float) -> None:
        hit = self._close_hit_rect()
        hover = False
        if hit is not None:
            hx, hy, hw, hh = hit
            hover = hx <= x <= hx + hw and hy <= y <= hy + hh
        if hover != self._hover_close:
            self._hover_close = hover
            if self.renderer is not None:
                self.renderer.hover_close = hover
            if self.area is not None:
                self.area.queue_draw()

    def _on_pointer_leave(self, controller: Gtk.EventControllerMotion) -> None:
        if self._hover_close:
            self._hover_close = False
            if self.renderer is not None:
                self.renderer.hover_close = False
            if self.area is not None:
                self.area.queue_draw()

    def _on_pointer_click(
        self,
        gesture: Gtk.GestureClick,
        n_press: int,
        x: float,
        y: float,
    ) -> None:
        if gesture.get_current_button() != 1:
            return
        hit = self._close_hit_rect()
        if hit is None:
            return
        hx, hy, hw, hh = hit
        if hx <= x <= hx + hw and hy <= y <= hy + hh:
            self._quit()

    def _show_settings(self, app: Gtk.Application) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            return
        if self.settings is None:
            monitor = self._resolve_monitor(display, self.config.output)
            snapshot = self.history_poller.snapshot() if self.history_poller else HistorySnapshot()
            self.settings = SettingsWindow(
                app,
                self.config,
                monitor,
                self._on_settings_change,
                lambda: self._quit(),
                self._monitor_names(display),
                on_save_token=self._on_save_token,
                on_clear_token=self._on_clear_token,
                on_reset_chases=self._on_reset_chases,
                get_overlay_dimensions=self.overlay_dimensions,
                keyring_available=has_keyring(),
                initial_history_status=snapshot.status,
                has_saved_token=snapshot.has_token,
                map_catalog=self.map_catalog,
                map_state=self.map_state,
                on_map_action=self._on_map_settings_action,
            )
        self.settings.present()

    def _on_save_token(self, raw_token: str) -> tuple[bool, str]:
        if not store_api_token(raw_token):
            return False, "System-Keyring nicht erreichbar (Fallback: ENTITY_TRACKER_TOKEN)."
        clean = load_api_token()
        if clean and not self.config.show_history:
            self.config.show_history = True
            self._schedule_save()
        if self.history_poller is not None:
            if self.config.show_history:
                self.history_poller.start()
            self.history_poller.configure(token=clean)
        self._schedule_history_rebuild()
        if clean:
            return True, "Im Keyring gespeichert · Lade Matches…"
        return True, "Token aus Keyring gelöscht."

    def _on_clear_token(self) -> tuple[bool, str]:
        clear_api_token()
        clean = load_api_token()
        if self.history_poller is not None:
            self.history_poller.configure(token=clean)
        self._schedule_history_rebuild()
        return True, "Token aus Keyring entfernt."

    def _on_reset_chases(self) -> None:
        self.chase_state.reset()
        self._sync_chase_overlay()

    def _on_settings_change(self, field: str) -> None:
        _debug(f"settings changed: {field}")
        if field == "accent":
            accent = parse_hex_color(self.config.accent)
            if self.renderer is not None:
                self.renderer.config = self.config
                self.renderer.accent = accent
            if self.area is not None:
                self.area.queue_draw()
            if self.chase_renderer is not None:
                self.chase_renderer.config = self.config
                self.chase_renderer.accent = accent
            if self.chase_area is not None:
                self.chase_area.queue_draw()
        elif field == "panel_alpha":
            for renderer, area in (
                (self.renderer, self.area),
                (self.history_renderer, self.history_area),
                (self.chase_renderer, self.chase_area),
                (self.record_renderer, self.record_area),
                (self.map_renderer, self.map_area),
            ):
                if renderer is not None:
                    renderer.config = self.config
                if area is not None:
                    area.queue_draw()
        elif field == "history_palette":
            if self.history_renderer is not None:
                self.history_renderer.config = self.config
            if self.history_area is not None:
                self.history_area.queue_draw()
        elif field in ("chase_toggle_key", "chase_cancel_key", "chase_reset_key"):
            if self.chase_renderer is not None:
                self.chase_renderer.config = self.config
            if self.chase_area is not None:
                self.chase_area.queue_draw()
        elif field in (
            "show_chase",
            "chase_anchor",
            "chase_scale",
            "chase_margin",
            "chase_limit",
            "chase_stats",
        ):
            self._schedule_chase_rebuild()
        elif field in (
            "record_toggle_key",
            "record_warn_minutes",
            "record_idle_remind_sec",
            "record_min_seconds",
        ):
            if self.record_renderer is not None:
                self.record_renderer.config = self.config
            self._sync_record_overlay()
        elif field in ("pos_input", "pos_history", "pos_chase", "pos_record", "pos_map"):
            self._reposition_overlay(field.removeprefix("pos_"))
        elif field == "record_auto_start":
            self.audio_monitor.set_start_mode(self.config.record_auto_start)
        elif field == "record_auto_audio":
            self._sync_audio_monitor_state()
            self._sync_record_overlay()
        elif field in (
            "show_recording",
            "record_anchor",
            "record_scale",
            "record_margin",
        ):
            if field == "show_recording":
                self._sync_audio_monitor_state()
            self._schedule_record_rebuild()
        elif field == "map_picker_key":
            if self.map_renderer is not None:
                self.map_renderer.config = self.config
            self._sync_map_overlay()
        elif field == "map_auto_detect":
            self._sync_audio_monitor_state()
        elif field == "map_custom_variants":
            self.map_state.set_include_custom_variants(self.config.map_custom_variants)
            self._sync_map_overlay()
        elif field in (
            "show_map",
            "map_anchor",
            "map_scale",
            "map_margin",
        ):
            if field == "show_map":
                self._sync_audio_monitor_state()
            self._schedule_map_rebuild()
        elif field in (
            "show_history",
            "history_anchor",
            "history_scale",
            "history_margin",
            "history_limit",
            "history_header",
        ):
            if self.history_poller is not None:
                if self.config.show_history:
                    self.history_poller.start()
                if field == "history_limit":
                    self.history_poller.configure(limit=self.config.history_limit)
            self._schedule_history_rebuild()
        elif field in ("output", "reset", "master_scale", "all_scales"):
            if field == "reset":
                self.map_state.set_include_custom_variants(self.config.map_custom_variants)
                self._sync_audio_monitor_state()
            if field == "output" and self.settings is not None:
                display = Gdk.Display.get_default()
                if display is not None:
                    self.settings.set_monitor(self._resolve_monitor(display, self.config.output))
            if self.history_poller is not None:
                if self.config.show_history:
                    self.history_poller.start()
                self.history_poller.configure(limit=self.config.history_limit)
            self._schedule_rebuild()
            self._schedule_history_rebuild()
            self._schedule_chase_rebuild()
            self._schedule_record_rebuild()
            self._schedule_map_rebuild()
        else:
            self._schedule_rebuild()
        self._schedule_save()

    def _schedule_save(self) -> None:
        if self._save_source:
            GLib.source_remove(self._save_source)
        self._save_source = GLib.timeout_add(250, self._save_config)

    def _save_config(self) -> bool:
        self._save_source = 0
        try:
            save_config(self.config_path, self.config)
            _debug(f"saved config to {self.config_path}")
        except OSError as exc:
            print(f"entity-tracker-hud: config could not be saved: {exc}", file=sys.stderr)
        return GLib.SOURCE_REMOVE

    def _resolve_monitor(self, display: Gdk.Display, name: str) -> Gdk.Monitor | None:
        if name:
            monitor = self._find_monitor(display, name)
            if monitor is not None:
                return monitor
        else:
            active = _active_output_name()
            if active:
                monitor = self._find_monitor(display, active)
                if monitor is not None:
                    return monitor
        monitors = display.get_monitors()
        if monitors.get_n_items() > 0:
            return monitors.get_item(0)
        return None

    def _find_monitor(self, display: Gdk.Display, name: str) -> Gdk.Monitor | None:
        if not name:
            return None
        monitors = display.get_monitors()
        for index in range(monitors.get_n_items()):
            monitor = monitors.get_item(index)
            if name in (monitor.get_connector(), monitor.get_model()):
                return monitor
        return None

    def _monitor_names(self, display: Gdk.Display) -> list[str]:
        names: list[str] = []
        monitors = display.get_monitors()
        for index in range(monitors.get_n_items()):
            monitor = monitors.get_item(index)
            name = monitor.get_connector() or monitor.get_model() or f"Monitor {index + 1}"
            if name not in names:
                names.append(name)
        return names

    def _draw(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if self.renderer is not None:
            self.renderer.draw(area, cr, width, height)

    def _draw_history(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if self.history_renderer is not None:
            self.history_renderer.draw(area, cr, width, height)

    def _draw_chase(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if self.chase_renderer is not None:
            self.chase_renderer.draw(area, cr, width, height)

    def _draw_record(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if self.record_renderer is not None:
            self.record_renderer.draw(area, cr, width, height)

    def _draw_map(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
        if self.map_renderer is not None:
            self.map_renderer.draw(area, cr, width, height)

    def _tick(self) -> bool:
        now = time.monotonic()
        dt = min(0.1, now - self._last_tick)
        self._last_tick = now

        self._drain_events()
        if self.demo_source is not None:
            self.demo_source.tick(dt, self.state)
        self.state.update(dt)
        if self.renderer is not None:
            self.renderer.tick(dt)
        if self.area is not None:
            self.area.queue_draw()
        if self.config.show_chase and self.chase_renderer is not None:
            snap = self.chase_state.snapshot(now)
            if snap.running:
                self.chase_renderer.snapshot = snap
                if self.chase_area is not None:
                    self.chase_area.queue_draw()
        if self.config.show_recording:
            self._tick_recording(now)
        if self.config.show_map:
            self._tick_map(now)
        return GLib.SOURCE_CONTINUE

    def _tick_map(self, now: float) -> None:
        if not self.map_state.picker_open:
            return
        if self.map_state.tick(now):
            self._sync_map_overlay(now)
            return
        if self.map_renderer is not None:
            self.map_renderer.snapshot = self.map_state.snapshot(now)
            if self.map_area is not None:
                self.map_area.queue_draw()

    def _tick_recording(self, now: float) -> None:
        badge_changed = False
        if not self.demo and now - self._last_rec_poll >= 1.5:
            self._last_rec_poll = now
            exit_code = self.gsr_recorder.poll_unexpected_exit()
            if exit_code is not None and self.record_state.running:
                self.record_state.mark_stopped(now=now, status=f"GSR Exit {exit_code}")
                badge_changed = True
            queued = count_queued_uploads(self.gsr_recorder.queue_dir)
            if queued != self.record_state.queued_uploads:
                self.record_state.queued_uploads = queued
                badge_changed = True
            hint = self.audio_monitor.current_hint(now) if self.config.record_auto_audio else ""
            if hint != self.record_state.audio_hint:
                self.record_state.audio_hint = hint
                badge_changed = True
            armed = self.audio_monitor.is_connected() if self.config.record_auto_audio else False
            if armed != self.record_state.auto_armed:
                self.record_state.auto_armed = armed
                badge_changed = True

        if badge_changed:
            self._sync_record_overlay(now)
            return

        if self.record_renderer is None:
            return
        snap = self._record_snapshot(now)
        sec = int(snap.elapsed) if snap.running else -1
        if snap.idle_pulsing or (snap.running and sec != self._last_rec_second):
            self._last_rec_second = sec
            self.record_renderer.snapshot = snap
            if self.record_area is not None:
                self.record_area.queue_draw()

    def _drain_events(self) -> None:
        settings_open = self.settings is not None and self.settings.window.get_visible()
        while True:
            try:
                source, action = self.events.get_nowait()
            except queue.Empty:
                return
            kind = action[0]
            if kind == "key":
                key_name, pressed = action[1], action[2]
                if pressed:
                    was_active = self.state.is_active(key_name)
                    self.state.press_key(key_name, source)
                    if (
                        not was_active
                        and self.config.show_map
                        and not settings_open
                        and self.map_state.picker_open
                        and key_name
                        in ("W", "A", "S", "D", "E", "F", "SPACE", "1", "2", "3", "4", "5")
                    ):
                        if self.map_state.handle_picker_input(key_name):
                            self._sync_map_overlay()
                            if self.settings is not None:
                                self.settings.refresh_map_preview()
                else:
                    self.state.release_key(key_name, source)
            elif kind == "button":
                if action[2]:
                    self.state.press_button(action[1], source)
                else:
                    self.state.release_button(action[1], source)
            elif kind == "motion":
                self.state.add_motion(action[1], action[2])
            elif kind == "scroll":
                self.state.add_scroll(action[1])
            elif kind == "mod":
                self.chase_state.handle_modifier(action[1], action[2], source)
                self.record_state.handle_modifier(action[1], action[2], source)
                self.map_state.handle_modifier(action[1], action[2], source)
            elif kind == "hotkey":
                if not action[2] or (self.config.show_chase and not settings_open):
                    outcome = self.chase_state.handle_hotkey(
                        action[1],
                        action[2],
                        source,
                        toggle_key=self.config.chase_toggle_key,
                        cancel_key=self.config.chase_cancel_key,
                        reset_key=self.config.chase_reset_key,
                    )
                    if outcome is not None:
                        self._sync_chase_overlay()
                if not action[2] or (self.config.show_recording and not settings_open):
                    rec_action = self.record_state.handle_hotkey(
                        action[1],
                        action[2],
                        source,
                        toggle_key=self.config.record_toggle_key,
                    )
                    if rec_action is not None:
                        self._toggle_recording(rec_action)
                if not action[2] or (self.config.show_map and not settings_open):
                    map_hk = self.map_state.handle_hotkey(
                        action[1],
                        action[2],
                        source,
                        picker_key=self.config.map_picker_key,
                    )
                    if map_hk is not None:
                        self._sync_map_overlay()
            elif kind == "numpad":
                if self.config.show_map and not settings_open:
                    np_out = self.map_state.handle_numpad(action[1])
                    if np_out == "rescan":
                        self._trigger_single_ocr_scan()
                    elif np_out is not None:
                        self._sync_map_overlay()
                        if self.settings is not None:
                            self.settings.refresh_map_preview()
            elif kind == "picker_key":
                if self.config.show_map and not settings_open and self.map_state.picker_open:
                    if self.map_state.handle_picker_input(action[1]):
                        self._sync_map_overlay()
                        if self.settings is not None:
                            self.settings.refresh_map_preview()

    def _quit(self) -> bool:
        if self._save_source:
            GLib.source_remove(self._save_source)
            self._save_source = 0
            self._save_config()
        if self.reader is not None:
            self.reader.stop()
        if self.history_poller is not None:
            self.history_poller.stop()
        self.audio_monitor.stop()
        self.gsr_recorder.stop(wait=True)
        self._app.quit()
        return GLib.SOURCE_REMOVE

    def _on_shutdown(self, app: Gtk.Application) -> None:
        if self.reader is not None:
            self.reader.stop()
            self.reader.join(timeout=1.0)
        if self.history_poller is not None:
            self.history_poller.stop()
        self.audio_monitor.stop()
        self.gsr_recorder.stop(wait=True)


def list_devices() -> int:
    selection, inventory = discover_devices()
    chosen = {device.path for device in selection.keyboards}
    if selection.pointer is not None:
        chosen.add(selection.pointer.path)

    if not inventory:
        print("No readable input devices found.")
        print("Check: id -nG (needs input), or the device ACL in /dev/input/event*.")
        return 1

    for path, name, kind in inventory:
        marker = "*" if path in chosen else " "
        print(f"{marker} {kind:8} {path}  {name}")
    print("\n* = used by the overlay")
    selection.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="entity-tracker-hud",
        description="Entity Tracker HUD — click-through desktop overlays for Dead by Daylight.",
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", help="Monitor connector, for example DP-1 or DP-2")
    parser.add_argument("--anchor", choices=ANCHORS, help="Screen anchor, default top-right")
    parser.add_argument("--scale", type=float, help="Overlay scale, default 1.0")
    parser.add_argument("--margin", type=int, help="Distance from the screen edge in pixels")
    parser.add_argument("--panel-alpha", type=float, help="Panel opacity from 0.0 to 1.0")
    parser.add_argument("--accent", help="Pressed-key accent color, for example #c2414b")
    parser.add_argument("--no-numbers", action="store_true", help="Hide the 1-5 row")
    parser.add_argument("--no-mouse", action="store_true", help="Hide the mouse cluster")
    parser.add_argument("--no-m4", action="store_true", help="Hide the M4 button in the mouse cluster")
    parser.add_argument("--no-m5", action="store_true", help="Hide the M5 button in the mouse cluster")
    parser.add_argument("--history", action="store_true", help="Show the Entity Tracker match history overlay")
    parser.add_argument("--history-palette", choices=PALETTES, help="Match history color mode")
    parser.add_argument("--chase", action="store_true", help="Show the manual Chase Timer overlay")
    parser.add_argument("--recording", action="store_true", help="Show the Match Recording overlay")
    parser.add_argument("--map", action="store_true", help="Show the Comp Clock Callout Map overlay")
    parser.add_argument("--no-settings", action="store_true", help="Start the overlay without the settings window")
    parser.add_argument("--keyboard", default="", help="Only use keyboards whose name contains this")
    parser.add_argument("--mouse", default="", help="Only use pointers whose name contains this")
    parser.add_argument("--demo", action="store_true", help="Show scripted input instead of evdev input")
    parser.add_argument("--quit-after", type=float, help="Quit after N seconds, useful for screenshots")
    parser.add_argument("--list-devices", action="store_true", help="List input devices and exit")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_devices:
        return list_devices()

    try:
        Gtk.init()
    except Exception:
        pass

    if not _use_layer_shell():
        if (
            os.environ.get("WAYLAND_DISPLAY")
            and os.environ.get("DISPLAY")
            and not os.environ.get("_DBD_X11_FALLBACK")
        ):
            print(
                "entity-tracker-hud: Wayland layer-shell unavailable on this compositor; "
                "falling back to XWayland (GDK_BACKEND=x11).",
                file=sys.stderr,
            )
            env = dict(os.environ)
            env["GDK_BACKEND"] = "x11"
            env["_DBD_X11_FALLBACK"] = "1"
            argv_exec = [sys.executable, "-m", "dbd_overlay", *(argv if argv is not None else sys.argv[1:])]
            os.execvpe(sys.executable, argv_exec, env)
        print(
            "entity-tracker-hud: running in standard undecorated GTK4 fallback mode "
            "(gtk4-layer-shell inactive).",
            file=sys.stderr,
        )

    try:
        config = load_config(args.config)
    except ValueError as exc:
        print(f"entity-tracker-hud: {exc}", file=sys.stderr)
        return 2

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
    if args.no_m4:
        config.show_m4 = False
    if args.no_m5:
        config.show_m5 = False
    if args.history:
        config.show_history = True
    if args.history_palette is not None:
        config.history_palette = args.history_palette
    if args.chase:
        config.show_chase = True
    if args.recording:
        config.show_recording = True
    if args.map:
        config.show_map = True
    if args.keyboard:
        config.keyboard_device = args.keyboard
    if args.mouse:
        config.mouse_device = args.mouse

    _debug("starting GTK application")
    app = DbdOverlayApp(
        config,
        args.config,
        demo=args.demo,
        quit_after=args.quit_after,
        no_settings=args.no_settings,
    )
    return app.run()
