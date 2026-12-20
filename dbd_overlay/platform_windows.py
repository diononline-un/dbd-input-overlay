from __future__ import annotations

import asyncio
import ctypes
import math
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .recorder import (
    AUTO_START_MODES,
    AutoRecordEngine,
    SteamOverlayTracker,
    default_state_dir,
)

# Win32 Raw Input constants (platform-neutral integers so decoding is unit-testable anywhere)
RI_KEY_MAKE = 0x00
RI_KEY_BREAK = 0x01
RI_KEY_E0 = 0x02

RI_MOUSE_LEFT_BUTTON_DOWN = 0x0001
RI_MOUSE_LEFT_BUTTON_UP = 0x0002
RI_MOUSE_RIGHT_BUTTON_DOWN = 0x0004
RI_MOUSE_RIGHT_BUTTON_UP = 0x0008
RI_MOUSE_MIDDLE_BUTTON_DOWN = 0x0010
RI_MOUSE_MIDDLE_BUTTON_UP = 0x0020
RI_MOUSE_BUTTON_4_DOWN = 0x0040
RI_MOUSE_BUTTON_4_UP = 0x0080
RI_MOUSE_BUTTON_5_DOWN = 0x0100
RI_MOUSE_BUTTON_5_UP = 0x0200
RI_MOUSE_WHEEL = 0x0400
MOUSE_MOVE_ABSOLUTE = 0x01

# Physical PS/2 Set 1 scan codes for the Numpad block (immune to NumLock state!)
_SCANCODE_NUMPAD: dict[int, str] = {
    0x52: "KP0",
    0x4F: "KP1",
    0x50: "KP2",
    0x51: "KP3",
    0x4B: "KP4",
    0x4C: "KP5",
    0x4D: "KP6",
    0x47: "KP7",
    0x48: "KP8",
    0x49: "KP9",
    0x53: "KPDOT",
    0x4E: "KPPLUS",
    0x4A: "KPMINUS",
}

_VK_NUMPAD: dict[int, str] = {
    0x60: "KP0",
    0x61: "KP1",
    0x62: "KP2",
    0x63: "KP3",
    0x64: "KP4",
    0x65: "KP5",
    0x66: "KP6",
    0x67: "KP7",
    0x68: "KP8",
    0x69: "KP9",
    0x6E: "KPDOT",
    0x6B: "KPPLUS",
    0x6D: "KPMINUS",
}

_VK_KEY_ACTIONS: dict[int, str] = {
    ord("W"): "W",
    ord("A"): "A",
    ord("S"): "S",
    ord("D"): "D",
    ord("E"): "E",
    ord("F"): "F",
    0x20: "SPACE",    # VK_SPACE
    0xA0: "SHIFT_L",  # VK_LSHIFT
    0xA1: "SHIFT_R",  # VK_RSHIFT
    ord("1"): "1",
    ord("2"): "2",
    ord("3"): "3",
    ord("4"): "4",
    ord("5"): "5",
}

_VK_HOTKEYS: dict[int, str] = {0x70 + idx: f"F{idx + 1}" for idx in range(12)}

_VK_MODIFIERS: dict[int, str] = {
    0xA2: "CTRL_L",
    0xA3: "CTRL_R",
    0x11: "CTRL_L",
    0xA4: "ALT_L",
    0xA5: "ALT_R",
    0x12: "ALT_L",
    0x5B: "META_L",
    0x5C: "META_R",
}

_VK_PICKER_KEYS: dict[int, str] = {
    **{ord(ch): ch for ch in "BCGHIJKLMNOPQRTUVXYZ"},
    0x08: "BACKSPACE",  # VK_BACK
    0x0D: "ENTER",      # VK_RETURN (non-E0)
    0x1B: "ESC",        # VK_ESCAPE
}


@dataclass(frozen=True)
class WinMonitor:
    name: str
    x: int
    y: int
    width: int
    height: int
    primary: bool = False


def peak_to_dbfs(peak: float) -> float:
    if peak <= 1e-5:
        return -96.0
    return max(-96.0, 20.0 * math.log10(min(1.0, float(peak))))


def decode_win_raw_key(vkey: int, makecode: int, flags: int) -> tuple | None:
    """Decode Win32 RAWKEYBOARD fields into the same event tuples as Linux evdev."""
    pressed = not bool(flags & RI_KEY_BREAK)
    is_e0 = bool(flags & RI_KEY_E0)

    # Numpad Enter is scancode 0x1C with RI_KEY_E0 flag
    if makecode == 0x1C and is_e0:
        return ("numpad", "KPENTER") if pressed else None

    # Physical Numpad keys (non-extended scancodes 0x47..0x53 work regardless of NumLock)
    if not is_e0 and makecode in _SCANCODE_NUMPAD:
        return ("numpad", _SCANCODE_NUMPAD[makecode]) if pressed else None

    if vkey in _VK_NUMPAD:
        return ("numpad", _VK_NUMPAD[vkey]) if pressed else None

    # Distinguish Left vs Right Shift when generic VK_SHIFT (0x10) arrives
    if vkey == 0x10:
        shift_name = "SHIFT_R" if makecode == 0x36 else "SHIFT_L"
        return ("key", shift_name, pressed)

    if vkey in _VK_KEY_ACTIONS:
        return ("key", _VK_KEY_ACTIONS[vkey], pressed)

    if vkey in _VK_HOTKEYS:
        return ("hotkey", _VK_HOTKEYS[vkey], pressed)

    if vkey in _VK_MODIFIERS:
        if vkey == 0x11 and is_e0:
            return ("mod", "CTRL_R", pressed)
        if vkey == 0x12 and is_e0:
            return ("mod", "ALT_R", pressed)
        return ("mod", _VK_MODIFIERS[vkey], pressed)

    if vkey in _VK_PICKER_KEYS:
        return ("picker_key", _VK_PICKER_KEYS[vkey]) if pressed else None

    return None


def decode_win_raw_mouse(
    button_flags: int,
    button_data: int,
    last_x: int,
    last_y: int,
    mouse_flags: int = 0,
) -> list[tuple]:
    """Decode Win32 RAWMOUSE fields into button/motion/scroll event tuples."""
    out: list[tuple] = []
    pairs = (
        (RI_MOUSE_LEFT_BUTTON_DOWN, ("button", "M1", True)),
        (RI_MOUSE_LEFT_BUTTON_UP, ("button", "M1", False)),
        (RI_MOUSE_RIGHT_BUTTON_DOWN, ("button", "M2", True)),
        (RI_MOUSE_RIGHT_BUTTON_UP, ("button", "M2", False)),
        (RI_MOUSE_MIDDLE_BUTTON_DOWN, ("button", "M3", True)),
        (RI_MOUSE_MIDDLE_BUTTON_UP, ("button", "M3", False)),
        (RI_MOUSE_BUTTON_4_DOWN, ("button", "M4", True)),
        (RI_MOUSE_BUTTON_4_UP, ("button", "M4", False)),
        (RI_MOUSE_BUTTON_5_DOWN, ("button", "M5", True)),
        (RI_MOUSE_BUTTON_5_UP, ("button", "M5", False)),
    )
    for mask, action in pairs:
        if button_flags & mask:
            out.append(action)

    if button_flags & RI_MOUSE_WHEEL:
        delta = ctypes.c_short(button_data & 0xFFFF).value
        if delta > 0:
            out.append(("scroll", 1))
        elif delta < 0:
            out.append(("scroll", -1))

    if not (mouse_flags & MOUSE_MOVE_ABSOLUTE):
        if last_x or last_y:
            out.append(("motion", int(last_x), int(last_y)))

    return out


def list_monitors() -> list[WinMonitor]:
    if sys.platform != "win32":
        return [WinMonitor("DISPLAY1", 0, 0, 1920, 1080, True)]

    from ctypes import wintypes

    user32 = ctypes.windll.user32

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    monitors: list[WinMonitor] = []
    MONITORENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    def _cb(hmon, _hdc, _lprc, _lparam):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcMonitor
            raw_name = info.szDevice.replace("\\\\.\\", "").strip() or f"DISPLAY{len(monitors) + 1}"
            monitors.append(
                WinMonitor(
                    name=raw_name,
                    x=int(r.left),
                    y=int(r.top),
                    width=max(1, int(r.right - r.left)),
                    height=max(1, int(r.bottom - r.top)),
                    primary=bool(info.dwFlags & 1),
                )
            )
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(_cb), 0)
    if not monitors:
        sw = int(user32.GetSystemMetrics(0)) or 1920
        sh = int(user32.GetSystemMetrics(1)) or 1080
        monitors.append(WinMonitor("DISPLAY1", 0, 0, sw, sh, True))
    return monitors


def is_dbd_focused() -> bool:
    if sys.platform != "win32":
        return True
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        title = buf.value.lower()
        if "dead by daylight" in title or "deadbydaylight" in title:
            return True

        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if hproc:
                try:
                    exe_buf = ctypes.create_unicode_buffer(512)
                    sz = wintypes.DWORD(512)
                    if kernel32.QueryFullProcessImageNameW(hproc, 0, exe_buf, ctypes.byref(sz)):
                        exe_low = exe_buf.value.lower()
                        return "deadbydaylight" in exe_low
                finally:
                    kernel32.CloseHandle(hproc)
        return False
    except Exception:
        return True


def _capture_banner_png_win(x: int, y: int, w: int, h: int) -> bytes:
    try:
        import mss  # type: ignore[import-not-found]
        import mss.tools  # type: ignore[import-not-found]

        with mss.mss() as sct:
            shot = sct.grab({"left": int(x), "top": int(y), "width": max(16, int(w)), "height": max(16, int(h))})
            png = mss.tools.to_png(shot.rgb, shot.size)
            if png:
                return png
    except Exception:
        pass
    return b""


def _ocr_png_win(png_bytes: bytes) -> str:
    if not png_bytes:
        return ""

    # 1. Fast native WinRT OCR via winocr if installed
    try:
        import winocr  # type: ignore[import-not-found]
        from PIL import Image  # type: ignore[import-not-found]
        import io

        img = Image.open(io.BytesIO(png_bytes))
        res = asyncio.run(winocr.recognize_pil(img, "en"))
        text = getattr(res, "text", "") or ""
        if text.strip():
            return str(text).strip()
    except Exception:
        pass

    # 2. Zero-dependency built-in Windows 10/11 WinRT Windows.Media.Ocr via PowerShell
    if sys.platform == "win32" and shutil.which("powershell"):
        with tempfile.TemporaryDirectory(prefix="dbd-ocr-") as tmp:
            img_path = Path(tmp) / "banner.png"
            img_path.write_bytes(png_bytes)
            ps_script = (
                "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
                "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | "
                "Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
                "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
                "Function Await($WinRtTask, $ResultType) { "
                "$asTask = $asTaskGeneric.MakeGenericMethod($ResultType); "
                "$netTask = $asTask.Invoke($null, @($WinRtTask)); "
                "$netTask.Wait(-1) | Out-Null; $netTask.Result }; "
                "[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null; "
                "[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime] | Out-Null; "
                "[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] | Out-Null; "
                f"$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{str(img_path)}')) ([Windows.Storage.StorageFile]); "
                "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
                "$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
                "$bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
                "$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); "
                "$ocr = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult]); "
                "Write-Output $ocr.Text"
            )
            try:
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                    capture_output=True,
                    text=True,
                    timeout=4.0,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                pass

    # 3. Fallback to tesseract CLI if installed
    if shutil.which("tesseract"):
        try:
            proc = subprocess.run(
                ["tesseract", "stdin", "stdout", "--psm", "6", "-l", "eng"],
                input=png_bytes,
                capture_output=True,
                timeout=3.5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0:
                return proc.stdout.decode("utf-8", errors="replace").strip()
        except (OSError, subprocess.TimeoutExpired):
            pass

    return ""


def capture_and_ocr_banner(
    x: int,
    y: int,
    w: int,
    h: int,
    output_name: str = "",
) -> str:
    png = _capture_banner_png_win(x, y, w, h)
    if not png:
        return ""
    return _ocr_png_win(png)


class WinAudioAutoMonitor:
    """Monitors Dead by Daylight WASAPI per-process audio peak via pycaw on Windows 10/11."""

    def __init__(
        self,
        is_recording: Callable[[], bool] | None = None,
        on_trigger: Callable[[str], None] | None = None,
        on_phase: Callable[[str], None] | None = None,
        record_enabled: Callable[[], bool] | None = None,
        state_dir: Path | None = None,
        start_mode: str = "prelobby",
    ) -> None:
        self.state_dir = state_dir or default_state_dir()
        self._is_recording = is_recording or (lambda: False)
        self._on_trigger = on_trigger
        self._on_phase = on_phase
        self._record_enabled = record_enabled
        self._start_mode = start_mode if start_mode in AUTO_START_MODES else "prelobby"
        self.engine = AutoRecordEngine()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hint = ""
        self._hint_until = 0.0
        self._connected = False
        self._unfocused_has_audio = False
        self._steam_overlay = SteamOverlayTracker()
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="dbd-wasapi-auto", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def notify_manual_toggle(self, started: bool) -> None:
        with self._lock:
            self.engine.on_manual_toggle(started)

    def set_start_mode(self, mode: str) -> None:
        with self._lock:
            if mode in AUTO_START_MODES:
                self._start_mode = mode

    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    def current_hint(self, now: float | None = None) -> str:
        ts = time.monotonic() if now is None else now
        with self._lock:
            if self._hint and ts < self._hint_until:
                return self._hint
            self._hint = ""
            return ""

    def set_hint(self, text: str, duration: float = 8.0) -> None:
        self._set_hint(text, duration)

    def _set_hint(self, text: str, duration: float = 8.0) -> None:
        with self._lock:
            self._hint = text
            self._hint_until = time.monotonic() + duration

    def _run(self) -> None:
        if sys.platform != "win32":
            return
        try:
            import comtypes  # type: ignore[import-not-found]
            from pycaw.pycaw import AudioUtilities, IAudioMeterInformation  # type: ignore[import-not-found]
        except ImportError:
            return

        comtypes.CoInitialize()
        try:
            while not self._stop.is_set():
                dbd_found = False
                max_peak = 0.0
                try:
                    for session in AudioUtilities.GetAllSessions():
                        proc = session.Process
                        if proc is None:
                            continue
                        pname = (proc.name() or "").lower()
                        if "deadbydaylight" in pname:
                            dbd_found = True
                            meter = session._ctl.QueryInterface(IAudioMeterInformation)
                            max_peak = max(max_peak, float(meter.GetPeakValue()))
                except Exception:
                    pass

                with self._lock:
                    self._connected = dbd_found

                rec_now = self._is_recording()
                if not dbd_found:
                    with self._lock:
                        action = self.engine.step(
                            -96.0,
                            0.25,
                            recording=rec_now,
                            dbd_running=False,
                            start_mode=self._start_mode,
                        )
                        phase = self.engine.pop_phase()
                    if phase is not None and self._on_phase is not None:
                        self._on_phase(phase)
                    rec_active = self._record_enabled() if self._record_enabled is not None else True
                    if action == "stop" and self._on_trigger is not None and rec_active:
                        self._set_hint("AUTO STOP", 8.0)
                        self._on_trigger("stop")
                    self._stop.wait(0.25)
                    continue

                dbfs = peak_to_dbfs(max_peak)
                t_now = time.monotonic()
                if dbfs > -55.0:
                    self._steam_overlay.notify_active_audio(t_now)
                    if not self._unfocused_has_audio and not is_dbd_focused():
                        self._unfocused_has_audio = True

                ignore_silence = self._steam_overlay.is_active(t_now) or (
                    dbfs < -62.0 and not self._unfocused_has_audio and not is_dbd_focused()
                )
                with self._lock:
                    mode_now = self._start_mode
                    action = self.engine.step(
                        dbfs,
                        0.25,
                        recording=rec_now,
                        dbd_running=True,
                        ignore_silence=ignore_silence,
                        start_mode=mode_now,
                    )
                    phase = self.engine.pop_phase()

                if phase is not None and self._on_phase is not None:
                    self._on_phase(phase)

                rec_active = self._record_enabled() if self._record_enabled is not None else True
                if action == "start" and self._on_trigger is not None and rec_active:
                    self._set_hint("AUTO REC", 8.0)
                    self._on_trigger("start")
                elif action == "stop" and self._on_trigger is not None and rec_active:
                    self._set_hint("AUTO SAVE", 8.0)
                    self._on_trigger("stop")

                self._stop.wait(0.25)
        finally:
            with self._lock:
                self._connected = False
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass
