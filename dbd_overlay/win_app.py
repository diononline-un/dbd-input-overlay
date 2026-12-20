from __future__ import annotations

import argparse
import ctypes
import os
import queue
import sys
import threading
import time
from pathlib import Path

import cairo

from . import __version__
from .chase import ChaseState, F_KEYS
from .colors import parse_hex_color
from .config import Config, load_config, resolve_default_config_path, save_config
from .demo import DemoSource
from .history import (
    HistoryPoller,
    PALETTES,
    clear_api_token,
    has_keyring,
    load_api_token,
    store_api_token,
)
from .layout import (
    build_chase_layout,
    build_history_layout,
    build_layout,
    build_map_layout,
    build_record_layout,
)
from .map_callout import (
    MapCalloutSnapshot,
    MapCalloutState,
    OcrMatch,
    load_map_catalog,
    match_ocr_banner,
)
from .obs_recorder import ObsRecorder
from .platform_windows import (
    WinAudioAutoMonitor,
    WinMonitor,
    capture_and_ocr_banner,
    decode_win_raw_key,
    decode_win_raw_mouse,
    list_monitors,
)
from .position import ANCHORS, resolve_origin
from .recorder import (
    RecordSnapshot,
    RecordState,
    count_queued_uploads,
    format_min_threshold_badge,
)
from .render import (
    ChaseRenderer,
    HistoryRenderer,
    MapCalloutRenderer,
    OverlayRenderer,
    RecordRenderer,
)
from .state import OverlayState


def default_win_config_path() -> Path:
    return resolve_default_config_path(win32=True)


def build_win_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="entity-tracker-hud",
        description="Entity Tracker HUD — click-through desktop overlays for Dead by Daylight on Windows 10/11.",
    )
    parser.add_argument("--config", type=Path, default=default_win_config_path())
    parser.add_argument("--output", help="Display name, for example DISPLAY1 or DISPLAY2")
    parser.add_argument("--anchor", choices=ANCHORS, help="Screen anchor, default top-right")
    parser.add_argument("--scale", type=float, help="Overlay scale, default 1.0")
    parser.add_argument("--margin", type=int, help="Distance from the screen edge in pixels")
    parser.add_argument("--panel-alpha", type=float, help="Panel opacity from 0.0 to 1.0")
    parser.add_argument("--accent", help="Pressed-key accent color, for example #ff334b")
    parser.add_argument("--no-numbers", action="store_true", help="Hide the 1-5 row")
    parser.add_argument("--no-mouse", action="store_true", help="Hide the mouse cluster")
    parser.add_argument("--no-m4", action="store_true", help="Hide the M4 button")
    parser.add_argument("--no-m5", action="store_true", help="Hide the M5 button")
    parser.add_argument("--history", action="store_true", help="Show Entity Tracker recent form overlay")
    parser.add_argument("--history-palette", choices=PALETTES, help="Match history color mode")
    parser.add_argument("--chase", action="store_true", help="Show Chase Timer overlay")
    parser.add_argument("--recording", action="store_true", help="Show Match Recording overlay (OBS WebSocket v5)")
    parser.add_argument("--map", action="store_true", help="Show Comp Clock Callout Map overlay")
    parser.add_argument("--no-settings", action="store_true", help="Start without opening the settings window")
    parser.add_argument("--demo", action="store_true", help="Show scripted demo inputs and sample data")
    parser.add_argument("--quit-after", type=float, help="Quit after N seconds")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


if sys.platform == "win32":
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32

    WS_POPUP = 0x80000000
    WS_VISIBLE = 0x10000000
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOPMOST = 0x00000008
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_NOACTIVATE = 0x08000000

    ULW_ALPHA = 0x00000002
    AC_SRC_OVER = 0x00
    AC_SRC_ALPHA = 0x01
    SW_HIDE = 0
    SW_SHOWNOACTIVATE = 4

    WM_INPUT = 0x00FF
    WM_DESTROY = 0x0002
    RIDEV_INPUTSINK = 0x00000100
    RID_INPUT = 0x10000003
    RIM_TYPEMOUSE = 0
    RIM_TYPEKEYBOARD = 1

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_ubyte),
            ("BlendFlags", ctypes.c_ubyte),
            ("SourceConstantAlpha", ctypes.c_ubyte),
            ("AlphaFormat", ctypes.c_ubyte),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    class RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [
            ("usUsagePage", wintypes.USHORT),
            ("usUsage", wintypes.USHORT),
            ("dwFlags", wintypes.DWORD),
            ("hwndTarget", wintypes.HWND),
        ]

    class RAWINPUTHEADER(ctypes.Structure):
        _fields_ = [
            ("dwType", wintypes.DWORD),
            ("dwSize", wintypes.DWORD),
            ("hDevice", wintypes.HANDLE),
            ("wParam", wintypes.WPARAM),
        ]

    class RAWMOUSE_BUTTONS(ctypes.Structure):
        _fields_ = [("usButtonFlags", wintypes.USHORT), ("usButtonData", wintypes.USHORT)]

    class RAWMOUSE_UNION(ctypes.Union):
        _fields_ = [("ulButtons", wintypes.ULONG), ("buttons", RAWMOUSE_BUTTONS)]

    class RAWMOUSE(ctypes.Structure):
        _fields_ = [
            ("usFlags", wintypes.USHORT),
            ("u", RAWMOUSE_UNION),
            ("ulRawButtons", wintypes.ULONG),
            ("lLastX", wintypes.LONG),
            ("lLastY", wintypes.LONG),
            ("ulExtraInformation", wintypes.ULONG),
        ]

    class RAWKEYBOARD(ctypes.Structure):
        _fields_ = [
            ("MakeCode", wintypes.USHORT),
            ("Flags", wintypes.USHORT),
            ("Reserved", wintypes.USHORT),
            ("VKey", wintypes.USHORT),
            ("Message", wintypes.UINT),
            ("ExtraInformation", wintypes.ULONG),
        ]

    class RAWINPUT_UNION(ctypes.Union):
        _fields_ = [("mouse", RAWMOUSE), ("keyboard", RAWKEYBOARD)]

    class RAWINPUT(ctypes.Structure):
        _fields_ = [("header", RAWINPUTHEADER), ("data", RAWINPUT_UNION)]

    WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]


class LayeredOverlaySurface:
    """Click-through topmost Win32 layered window backed by a Cairo ARGB32 ImageSurface."""

    _class_registered = False
    _wndproc_ref = None

    def __init__(self, title: str) -> None:
        self.title = title
        self.hwnd = 0
        self.visible = False
        self._width = 0
        self._height = 0
        self._surface: cairo.ImageSurface | None = None
        if sys.platform == "win32":
            self._ensure_class()
            ex_style = (
                WS_EX_LAYERED
                | WS_EX_TRANSPARENT
                | WS_EX_TOPMOST
                | WS_EX_TOOLWINDOW
                | WS_EX_NOACTIVATE
            )
            self.hwnd = user32.CreateWindowExW(
                ex_style,
                "DbdOverlayLayeredCls",
                title,
                WS_POPUP,
                0,
                0,
                16,
                16,
                None,
                None,
                kernel32.GetModuleHandleW(None),
                None,
            )

    @classmethod
    def _ensure_class(cls) -> None:
        if cls._class_registered or sys.platform != "win32":
            return

        def _def_proc(hwnd, msg, wparam, lparam):
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        cls._wndproc_ref = WNDPROC(_def_proc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = cls._wndproc_ref
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.lpszClassName = "DbdOverlayLayeredCls"
        user32.RegisterClassExW(ctypes.byref(wc))
        cls._class_registered = True

    def hide(self) -> None:
        if sys.platform == "win32" and self.hwnd and self.visible:
            user32.ShowWindow(self.hwnd, SW_HIDE)
            self.visible = False

    def destroy(self) -> None:
        if sys.platform == "win32" and self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = 0
            self.visible = False

    def render_and_blit(self, renderer, x: int, y: int, width: int, height: int) -> None:
        w = max(2, int(width))
        h = max(2, int(height))
        if self._surface is None or self._width != w or self._height != h:
            self._surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
            self._width = w
            self._height = h

        cr = cairo.Context(self._surface)
        renderer.draw(None, cr, w, h)
        self._surface.flush()

        if sys.platform != "win32" or not self.hwnd:
            return

        if not self.visible:
            user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
            self.visible = True

        hdc_screen = user32.GetDC(None)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # Top-down DIB matches Cairo's top-to-bottom stride
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB

        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(
            hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0
        )
        old_bmp = gdi32.SelectObject(hdc_mem, hbmp)
        try:
            buf = self._surface.get_data()
            stride = self._surface.get_stride()
            row_bytes = w * 4
            if stride == row_bytes:
                ctypes.memmove(bits.value, ctypes.addressof(ctypes.c_char.from_buffer(buf)), row_bytes * h)
            else:
                src_base = ctypes.addressof(ctypes.c_char.from_buffer(buf))
                for row in range(h):
                    ctypes.memmove(bits.value + row * row_bytes, src_base + row * stride, row_bytes)

            pt_dst = POINT(int(x), int(y))
            sz = SIZE(w, h)
            pt_src = POINT(0, 0)
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            user32.UpdateLayeredWindow(
                self.hwnd,
                hdc_screen,
                ctypes.byref(pt_dst),
                ctypes.byref(sz),
                hdc_mem,
                ctypes.byref(pt_src),
                0,
                ctypes.byref(blend),
                ULW_ALPHA,
            )
        finally:
            gdi32.SelectObject(hdc_mem, old_bmp)
            gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(hdc_mem)
            user32.ReleaseDC(None, hdc_screen)


class WinRawInputThread(threading.Thread):
    """Dedicated Win32 message-only window receiving global WM_INPUT keyboard & mouse."""

    def __init__(self, out_queue: queue.Queue) -> None:
        super().__init__(name="win-raw-input", daemon=True)
        self.events = out_queue
        self._hwnd = 0
        self._wndproc_ref = None

    def stop(self) -> None:
        if sys.platform == "win32" and self._hwnd:
            user32.PostMessageW(self._hwnd, 0x0010, 0, 0)  # WM_CLOSE

    def run(self) -> None:
        if sys.platform != "win32":
            return

        def _proc(hwnd, msg, wparam, lparam):
            if msg == WM_INPUT:
                self._handle_wm_input(lparam)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(_proc)
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = "DbdRawInputSinkCls"
        user32.RegisterClassExW(ctypes.byref(wc))

        HWND_MESSAGE = wintypes.HWND(-3)
        self._hwnd = user32.CreateWindowExW(
            0, "DbdRawInputSinkCls", "dbd-raw-sink", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None
        )
        if not self._hwnd:
            return

        devices = (RAWINPUTDEVICE * 2)(
            RAWINPUTDEVICE(0x01, 0x02, RIDEV_INPUTSINK, self._hwnd),  # Mouse
            RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, self._hwnd),  # Keyboard
        )
        user32.RegisterRawInputDevices(devices, 2, ctypes.sizeof(RAWINPUTDEVICE))

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _handle_wm_input(self, lparam) -> None:
        sz = wintypes.UINT(0)
        hdr_sz = ctypes.sizeof(RAWINPUTHEADER)
        user32.GetRawInputData(lparam, RID_INPUT, None, ctypes.byref(sz), hdr_sz)
        if sz.value == 0 or sz.value > 4096:
            return
        buf = ctypes.create_string_buffer(sz.value)
        if user32.GetRawInputData(lparam, RID_INPUT, buf, ctypes.byref(sz), hdr_sz) == 0xFFFFFFFF:
            return
        raw = RAWINPUT.from_buffer_copy(buf)
        src = f"win:{raw.header.hDevice or 0}"
        if raw.header.dwType == RIM_TYPEKEYBOARD:
            kb = raw.data.keyboard
            action = decode_win_raw_key(kb.VKey, kb.MakeCode, kb.Flags)
            if action is not None:
                self.events.put((src, action))
        elif raw.header.dwType == RIM_TYPEMOUSE:
            ms = raw.data.mouse
            for act in decode_win_raw_mouse(
                ms.u.buttons.usButtonFlags,
                ms.u.buttons.usButtonData,
                ms.lLastX,
                ms.lLastY,
                ms.usFlags,
            ):
                self.events.put((src, act))


class WinDbdOverlayApp:
    """Windows 10/11 runtime driving all 5 Cairo renderers + tkinter settings window."""

    def __init__(
        self,
        config: Config,
        config_path: Path,
        *,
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
            self.map_catalog, include_custom_variants=config.map_custom_variants
        )
        self.obs_recorder = ObsRecorder()
        self.events: queue.Queue = queue.Queue()
        self.ui_calls: queue.Queue = queue.Queue()
        self.demo_source = DemoSource() if demo else None
        self.raw_reader: WinRawInputThread | None = None

        self.audio_monitor = WinAudioAutoMonitor(
            is_recording=lambda: self.record_state.running,
            on_trigger=lambda act: self.ui_calls.put(lambda: self._on_auto_record_trigger(act)),
            on_phase=lambda ph: self.ui_calls.put(lambda: self._on_audio_phase(ph)),
            record_enabled=lambda: self.config.show_recording and self.config.record_auto_audio,
            start_mode=config.record_auto_start,
        )
        self.history_poller = HistoryPoller(
            token=load_api_token(),
            limit=self.config.history_limit,
            api_url=self.config.history_api_url,
            on_update=lambda: self.ui_calls.put(self._mark_dirty),
            demo=demo,
        )

        self._surfaces: dict[str, LayeredOverlaySurface] = {}
        self._dirty = True
        self._last_tick = time.monotonic()
        self._last_rec_poll = 0.0
        self._ocr_gen = 0
        self._ocr_matched_gen = -1
        self._root = None
        self._settings_win = None

    def _mark_dirty(self) -> None:
        self._dirty = True

    def _resolve_monitor(self) -> WinMonitor:
        mons = list_monitors()
        if self.config.output:
            for m in mons:
                if m.name.lower() == self.config.output.lower():
                    return m
        for m in mons:
            if m.primary:
                return m
        return mons[0]

    def _wants_audio(self) -> bool:
        return (self.config.show_recording and self.config.record_auto_audio) or (
            self.config.show_map and self.config.map_auto_detect
        )

    def run(self) -> int:
        import tkinter as tk

        self._root = tk.Tk()
        self._root.withdraw()
        self._root.title("Entity Tracker HUD")
        ico_path = Path(__file__).resolve().parent / "data" / "icon.ico"
        if ico_path.is_file():
            try:
                self._root.iconbitmap(default=str(ico_path))
            except Exception:
                pass

        for key in ("input", "history", "chase", "record", "map"):
            self._surfaces[key] = LayeredOverlaySurface(f"dbd-overlay-{key}")

        if self.demo:
            self.chase_state.seed_demo()
            self.record_state.seed_demo()
            self.map_state.seed_demo()
        else:
            self.raw_reader = WinRawInputThread(self.events)
            self.raw_reader.start()
            if self._wants_audio():
                self.audio_monitor.start()

        if self.config.show_history:
            self.history_poller.start()

        if not self.no_settings:
            self._open_settings()

        if self.quit_after:
            self._root.after(int(self.quit_after * 1000), self.quit)

        self._last_tick = time.monotonic()
        self._schedule_tick()
        self._root.mainloop()
        return 0

    def _schedule_tick(self) -> None:
        if self._root is not None:
            self._root.after(16, self._tick)

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, now - self._last_tick)
        self._last_tick = now

        while True:
            try:
                fn = self.ui_calls.get_nowait()
            except queue.Empty:
                break
            fn()

        self._drain_events(now)
        if self.demo_source is not None:
            self.demo_source.tick(dt, self.state)
        self.state.update(dt)

        if self.config.show_map and self.map_state.picker_open:
            self.map_state.tick(now)
            self._dirty = True

        if not self.demo and self.config.show_recording and now - self._last_rec_poll >= 1.5:
            self._last_rec_poll = now
            self.record_state.queued_uploads = count_queued_uploads(self.obs_recorder.queue_dir)
            self.record_state.audio_hint = (
                self.audio_monitor.current_hint(now) if self.config.record_auto_audio else ""
            )
            self.record_state.auto_armed = (
                self.audio_monitor.is_connected() if self.config.record_auto_audio else False
            )

        self._render_all(dt, now)
        self._dirty = False
        self._schedule_tick()

    def _render_all(self, dt: float, now: float) -> None:
        mon = self._resolve_monitor()

        # 1. Input overlay
        eff_in = self.config.effective_scale(self.config.scale)
        base_in = build_layout(
            1.0, self.config.show_numbers, self.config.show_mouse, self.config.show_m4, self.config.show_m5
        )
        scaled_in = build_layout(
            eff_in, self.config.show_numbers, self.config.show_mouse, self.config.show_m4, self.config.show_m5
        )
        if not hasattr(self, "_in_renderer") or self._in_renderer.scale != eff_in or self._dirty:
            self._in_renderer = OverlayRenderer(self.state, self.config, base_in, eff_in)
        self._in_renderer.tick(dt)
        iw, ih = int(round(scaled_in.window_width)), int(round(scaled_in.window_height))
        ix, iy = resolve_origin(
            self.config.anchor, mon.width, mon.height, iw, ih, self.config.margin, self.config.pos_x, self.config.pos_y
        )
        self._surfaces["input"].render_and_blit(self._in_renderer, mon.x + ix, mon.y + iy, iw, ih)

        # 2. Recent form history
        if self.config.show_history:
            h_snap = self.history_poller.snapshot()
            eff_h = self.config.effective_scale(self.config.history_scale)
            base_h = build_history_layout(h_snap.cells, 1.0, self.config.history_header)
            scaled_h = build_history_layout(h_snap.cells, eff_h, self.config.history_header)
            hr = HistoryRenderer(h_snap, self.config, base_h, eff_h)
            hw, hh = int(round(scaled_h.window_width)), int(round(scaled_h.window_height))
            hx, hy = resolve_origin(
                self.config.history_anchor, mon.width, mon.height, hw, hh,
                self.config.history_margin, self.config.history_pos_x, self.config.history_pos_y,
            )
            self._surfaces["history"].render_and_blit(hr, mon.x + hx, mon.y + hy, hw, hh)
        else:
            self._surfaces["history"].hide()

        # 3. Chase stopwatch
        if self.config.show_chase:
            c_snap = self.chase_state.snapshot(now)
            chips = min(c_snap.count, self.config.chase_limit)
            show_info = self.config.chase_stats or c_snap.count == 0
            eff_c = self.config.effective_scale(self.config.chase_scale)
            base_c = build_chase_layout(chips, 1.0, show_info)
            scaled_c = build_chase_layout(chips, eff_c, show_info)
            cr_rend = ChaseRenderer(c_snap, self.config, base_c, eff_c)
            cw, ch = int(round(scaled_c.window_width)), int(round(scaled_c.window_height))
            cx, cy = resolve_origin(
                self.config.chase_anchor, mon.width, mon.height, cw, ch,
                self.config.chase_margin, self.config.chase_pos_x, self.config.chase_pos_y,
            )
            self._surfaces["chase"].render_and_blit(cr_rend, mon.x + cx, mon.y + cy, cw, ch)
        else:
            self._surfaces["chase"].hide()

        # 4. Match recording (OBS WebSocket v5)
        if self.config.show_recording:
            r_snap: RecordSnapshot = self.record_state.snapshot(
                now,
                warn_minutes=self.config.record_warn_minutes,
                idle_remind_seconds=self.config.record_idle_remind_sec,
                auto_mode=self.config.record_auto_audio,
            )
            badge = bool(r_snap.status or r_snap.audio_hint or r_snap.queued_uploads > 0)
            eff_r = self.config.effective_scale(self.config.record_scale)
            base_r = build_record_layout(1.0, badge)
            scaled_r = build_record_layout(eff_r, badge)
            rr = RecordRenderer(r_snap, self.config, base_r, eff_r)
            rw, rh = int(round(scaled_r.window_width)), int(round(scaled_r.window_height))
            rx, ry = resolve_origin(
                self.config.record_anchor, mon.width, mon.height, rw, rh,
                self.config.record_margin, self.config.record_pos_x, self.config.record_pos_y,
            )
            self._surfaces["record"].render_and_blit(rr, mon.x + rx, mon.y + ry, rw, rh)
        else:
            self._surfaces["record"].hide()

        # 5. Comp Clock Callout Map
        if self.config.show_map:
            m_snap: MapCalloutSnapshot = self.map_state.snapshot(now)
            if m_snap.mode == "hidden" and not m_snap.picker_open:
                self._surfaces["map"].hide()
            else:
                floors = max(1, len(m_snap.floors)) if m_snap.mode == "active" else 1
                p_rows = max(1, len(m_snap.picker_items)) if m_snap.picker_open else 4
                eff_m = self.config.effective_scale(self.config.map_scale)
                base_m = build_map_layout(m_snap.mode, floors, m_snap.picker_open, 1.0, p_rows)
                scaled_m = build_map_layout(m_snap.mode, floors, m_snap.picker_open, eff_m, p_rows)
                mr = MapCalloutRenderer(m_snap, self.config, base_m, eff_m)
                mw, mh = int(round(scaled_m.window_width)), int(round(scaled_m.window_height))
                mx, my = resolve_origin(
                    self.config.map_anchor, mon.width, mon.height, mw, mh,
                    self.config.map_margin, self.config.map_pos_x, self.config.map_pos_y,
                )
                self._surfaces["map"].render_and_blit(mr, mon.x + mx, mon.y + my, mw, mh)
        else:
            self._surfaces["map"].hide()

    def _drain_events(self, now: float) -> None:
        settings_open = bool(self._settings_win is not None and self._settings_win.winfo_exists())
        while True:
            try:
                source, action = self.events.get_nowait()
            except queue.Empty:
                return
            kind = action[0]
            if kind == "key":
                name, pressed = action[1], action[2]
                if pressed:
                    was_active = self.state.is_active(name)
                    self.state.press_key(name, source)
                    if (
                        not was_active
                        and self.config.show_map
                        and not settings_open
                        and self.map_state.picker_open
                        and name in ("W", "A", "S", "D", "E", "F", "SPACE", "1", "2", "3", "4", "5")
                    ):
                        self.map_state.handle_picker_input(name, now)
                else:
                    self.state.release_key(name, source)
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
                    self.chase_state.handle_hotkey(
                        action[1],
                        action[2],
                        source,
                        toggle_key=self.config.chase_toggle_key,
                        cancel_key=self.config.chase_cancel_key,
                        reset_key=self.config.chase_reset_key,
                        now=now,
                    )
                if not action[2] or (self.config.show_recording and not settings_open):
                    rec_act = self.record_state.handle_hotkey(
                        action[1], action[2], source, toggle_key=self.config.record_toggle_key
                    )
                    if rec_act is not None:
                        self._toggle_recording(rec_act)
                if not action[2] or (self.config.show_map and not settings_open):
                    self.map_state.handle_hotkey(
                        action[1], action[2], source, picker_key=self.config.map_picker_key, now=now
                    )
            elif kind == "numpad":
                if self.config.show_map and not settings_open:
                    out = self.map_state.handle_numpad(action[1], now)
                    if out == "rescan":
                        self._trigger_single_ocr()
            elif kind == "picker_key":
                if self.config.show_map and not settings_open and self.map_state.picker_open:
                    self.map_state.handle_picker_input(action[1], now)

    def _on_auto_record_trigger(self, action: str) -> None:
        if not self.config.show_recording or not self.config.record_auto_audio:
            return
        if action == "start" and not self.record_state.running:
            self._toggle_recording("start", manual=False)
        elif action == "stop" and self.record_state.running:
            self._toggle_recording("stop", manual=False)

    def _toggle_recording(self, action: str, *, manual: bool = True) -> None:
        if self.demo:
            if action == "start":
                self.record_state.mark_started()
            else:
                self.record_state.mark_stopped()
            return
        if action == "start":
            ok, err = self.obs_recorder.start(min_seconds=self.config.record_min_seconds)
            if ok:
                self.record_state.mark_started()
                if manual:
                    self.audio_monitor.notify_manual_toggle(True)
            else:
                self.record_state.mark_stopped(status=err)
        else:
            min_sec = self.config.record_min_seconds
            short_clip = min_sec > 0 and self.record_state.current_elapsed() < min_sec
            discarded = self.obs_recorder.stop(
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

    def _on_audio_phase(self, phase: str) -> None:
        if not self.config.show_map or not self.config.map_auto_detect:
            return
        if phase == "trial_spawn":
            self._ocr_gen += 1
            gen = self._ocr_gen
            if self._root is not None:
                for delay_ms in (700, 1800, 3000):
                    self._root.after(delay_ms, lambda g=gen: self._fire_ocr_shot(g, False))
        elif phase == "lobby_return":
            self._ocr_gen += 1
            self.map_state.on_lobby_return()

    def _trigger_single_ocr(self) -> None:
        self._ocr_gen += 1
        self._fire_ocr_shot(self._ocr_gen, True)

    def _fire_ocr_shot(self, gen: int, manual: bool) -> None:
        if gen != self._ocr_gen or (not manual and self._ocr_matched_gen == gen):
            return
        mon = self._resolve_monitor()
        x = mon.x
        y = mon.y + int(mon.height * 0.68)
        w = int(mon.width * 0.50)
        h = int(mon.height * 0.28)

        def _worker() -> None:
            raw = capture_and_ocr_banner(x, y, w, h, output_name=mon.name)
            match = match_ocr_banner(raw, self.map_catalog) if raw else None
            self.ui_calls.put(lambda: self._apply_ocr(gen, match))

        threading.Thread(target=_worker, name="win-map-ocr", daemon=True).start()

    def _apply_ocr(self, gen: int, match: OcrMatch | None) -> None:
        if gen != self._ocr_gen or match is None:
            return
        if not match.realm_only:
            self._ocr_matched_gen = gen
            self.map_state.apply_ocr_match(match)
        elif self._ocr_matched_gen != gen:
            self.map_state.apply_ocr_match(match)

    def _save_now(self) -> None:
        try:
            save_config(self.config_path, self.config)
        except OSError:
            pass
        if self._wants_audio() and not self.demo:
            self.audio_monitor.start()
        else:
            self.audio_monitor.stop()
        if self.config.show_history:
            self.history_poller.start()
        self.map_state.set_include_custom_variants(self.config.map_custom_variants)
        self._dirty = True

    def _open_settings(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._settings_win.lift()
            return

        win = tk.Toplevel(self._root)
        win.title("Entity Tracker HUD")
        win.configure(bg="#09090b")
        win.geometry("540x680")
        self._settings_win = win

        style = ttk.Style(win)
        style.theme_use("clam")
        style.configure("ET.TFrame", background="#111114")
        style.configure("ET.TLabel", background="#111114", foreground="#dedee3", font=("Segoe UI", 10))
        style.configure("ETHead.TLabel", background="#09090b", foreground="#f7f7f9", font=("Segoe UI", 13, "bold"))

        topbar = tk.Frame(win, bg="#0a0a0c", padx=16, pady=10, highlightbackground="#26262c", highlightthickness=1)
        topbar.pack(fill="x")
        tk.Label(topbar, text="◈", bg="#0a0a0c", fg="#ff334b", font=("Segoe UI", 12, "bold")).pack(side="left", padx=(0, 6))
        tk.Label(topbar, text="ENTITY", bg="#0a0a0c", fg="#f7f7f9", font=("Segoe UI", 11, "bold")).pack(side="left")
        tk.Label(topbar, text="TRACKER", bg="#0a0a0c", fg="#ff334b", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(4, 8))
        tk.Label(topbar, text=" HUD ", bg="#18181c", fg="#f7f7f9", font=("Segoe UI", 9, "bold"), highlightbackground="#666670", highlightthickness=1).pack(side="left")

        card = tk.Frame(win, bg="#111114", padx=16, pady=12, highlightbackground="#26262c", highlightthickness=1)
        card.pack(fill="both", expand=True, padx=0, pady=0)

        toggles = [
            ("Show Recent Form strip (Entity Tracker API)", "show_history"),
            ("Show Chase Timer stopwatch", "show_chase"),
            ("Show Match Recording badge (OBS WebSocket v5)", "show_recording"),
            ("Auto-record trials via DBD WASAPI audio", "record_auto_audio"),
            ("Show Comp Clock Callout Map overlay", "show_map"),
            ("Auto-detect map banner on trial spawn", "map_auto_detect"),
            ("Include Custom / Comp map variants", "map_custom_variants"),
        ]
        for label_txt, field in toggles:
            var = tk.BooleanVar(value=bool(getattr(self.config, field)))

            def _on_tog(f=field, v=var):
                setattr(self.config, f, bool(v.get()))
                self._save_now()

            cb = tk.Checkbutton(
                card,
                text=label_txt,
                variable=var,
                command=_on_tog,
                bg="#111114",
                fg="#dedee3",
                selectcolor="#18181c",
                activebackground="#111114",
                activeforeground="#f7f7f9",
                anchor="w",
            )
            cb.pack(fill="x", pady=2)

        # Master scale slider
        tk.Label(card, text="Master scale", bg="#111114", fg="#9d9da9", anchor="w").pack(fill="x", pady=(10, 0))
        sc_var = tk.DoubleVar(value=self.config.master_scale)

        def _on_sc(val):
            self.config.master_scale = round(float(val), 2)
            self._save_now()

        tk.Scale(
            card,
            from_=0.6,
            to=2.0,
            resolution=0.05,
            orient="horizontal",
            variable=sc_var,
            command=_on_sc,
            bg="#111114",
            fg="#f7f7f9",
            troughcolor="#232328",
            highlightthickness=0,
        ).pack(fill="x")

        # Short-recording auto-delete threshold (minutes)
        tk.Label(
            card,
            text="Auto-delete clips shorter than (minutes, 0 = off)",
            bg="#111114",
            fg="#9d9da9",
            anchor="w",
        ).pack(fill="x", pady=(8, 0))
        min_rec_var = tk.DoubleVar(value=round(self.config.record_min_seconds / 60.0, 1))

        def _on_min_rec(val):
            self.config.record_min_seconds = int(round(float(val) * 60.0))
            self._save_now()

        tk.Scale(
            card,
            from_=0.0,
            to=10.0,
            resolution=0.5,
            orient="horizontal",
            variable=min_rec_var,
            command=_on_min_rec,
            bg="#111114",
            fg="#f7f7f9",
            troughcolor="#232328",
            highlightthickness=0,
        ).pack(fill="x")

        # Quick Map Override + Scan
        tk.Label(card, text="Callout Map Override & Numpad Controls", bg="#111114", fg="#f7f7f9", font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", pady=(12, 4))
        map_choices = [
            f"{m.name} ({r.short_name})"
            for r in self.map_catalog.realms
            for m in r.maps
        ]
        map_coords = [
            (ri, mi)
            for ri, r in enumerate(self.map_catalog.realms)
            for mi, _m in enumerate(r.maps)
        ]
        map_combo = ttk.Combobox(card, values=map_choices, state="readonly")
        if map_choices:
            map_combo.current(0)
        map_combo.pack(fill="x", pady=2)

        def _on_pick_map(_evt=None):
            idx = map_combo.current()
            if 0 <= idx < len(map_coords):
                ri, mi = map_coords[idx]
                self.map_state.select_map(ri, mi, 0)
                self.config.show_map = True
                self._save_now()

        map_combo.bind("<<ComboboxSelected>>", _on_pick_map)

        btn_row = tk.Frame(card, bg="#111114")
        btn_row.pack(fill="x", pady=6)
        tk.Button(
            btn_row,
            text="180° Flip (KP5)",
            command=lambda: (self.map_state.handle_numpad("KP5"), self._mark_dirty()),
            bg="#18181c",
            fg="#f7f7f9",
            relief="flat",
            padx=10,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            btn_row,
            text="Scan Banner (KP8)",
            command=self._trigger_single_ocr,
            bg="#18181c",
            fg="#2ccfb8",
            relief="flat",
            padx=10,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            btn_row,
            text="Waiting (KP2)",
            command=lambda: (self.map_state.reset_idle(), self._mark_dirty()),
            bg="#18181c",
            fg="#dedee3",
            relief="flat",
            padx=10,
        ).pack(side="left")

        tk.Label(
            card,
            text="In-game: KP7/9 Realm · KP4/6 Map · KP1/3 Variant · KP5 Flip · KP0 Hide · F5 Type-to-Filter",
            bg="#111114",
            fg="#9d9da9",
            wraplength=480,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(6, 4))

        # Entity Tracker API Token
        if has_keyring():
            tk.Label(card, text="Entity Tracker API Token (et_…)", bg="#111114", fg="#9d9da9", anchor="w").pack(fill="x", pady=(8, 2))
            tok_row = tk.Frame(card, bg="#111114")
            tok_row.pack(fill="x")
            tok_ent = tk.Entry(tok_row, show="•", bg="#18181c", fg="#f7f7f9", insertbackground="#f7f7f9")
            tok_ent.pack(side="left", fill="x", expand=True, padx=(0, 6))

            def _save_tok():
                raw_t = tok_ent.get().strip()
                if raw_t and store_api_token(raw_t):
                    tok_ent.delete(0, "end")
                    self.config.show_history = True
                    self.history_poller.configure(token=load_api_token())
                    self._save_now()

            tk.Button(tok_row, text="Save", command=_save_tok, bg="#18181c", fg="#f7f7f9", relief="flat", padx=10).pack(side="left", padx=(0, 4))
            tk.Button(
                tok_row,
                text="Clear",
                command=lambda: (clear_api_token(), self.history_poller.configure(token="")),
                bg="#18181c",
                fg="#ff6b76",
                relief="flat",
                padx=8,
            ).pack(side="left")

        foot = tk.Frame(win, bg="#111114", padx=16, pady=10, highlightbackground="#26262c", highlightthickness=1)
        foot.pack(fill="x")
        tk.Button(foot, text="Quit Overlay", command=self.quit, bg="#3d1018", fg="#f7f7f9", relief="flat", padx=12, pady=4).pack(side="right", padx=(8, 0))
        tk.Button(foot, text="Hide Settings", command=win.destroy, bg="#18181c", fg="#dedee3", relief="flat", padx=12, pady=4).pack(side="right")

    def quit(self) -> None:
        self._save_now()
        if self.raw_reader is not None:
            self.raw_reader.stop()
        self.audio_monitor.stop()
        self.history_poller.stop()
        self.obs_recorder.stop(wait=True)
        for surf in self._surfaces.values():
            surf.destroy()
        if self._root is not None:
            self._root.quit()


def main(argv: list[str] | None = None) -> int:
    parser = build_win_parser()
    args = parser.parse_args(argv)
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
        config.accent = parse_hex_color(args.accent) and args.accent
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

    app = WinDbdOverlayApp(
        config,
        args.config,
        demo=args.demo,
        quit_after=args.quit_after,
        no_settings=args.no_settings,
    )
    return app.run()
