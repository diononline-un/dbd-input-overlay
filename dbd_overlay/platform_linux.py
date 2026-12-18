from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def _matches_dbd(text: str) -> bool:
    low = text.lower()
    return "381210" in low or "deadbydaylight" in low or "dead by daylight" in low


def active_output_name() -> str:
    """Detect the focused display connector across niri, KDE KWin, Hyprland, and Sway."""
    if os.environ.get("NIRI_SOCKET") and shutil.which("niri"):
        try:
            res = subprocess.run(
                ["niri", "msg", "-j", "focused-output"],
                capture_output=True,
                text=True,
                timeout=0.5,
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout)
                if isinstance(data, dict) and data.get("name"):
                    return str(data["name"]).strip()
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass

    for command in ("qdbus6", "qdbus"):
        if not shutil.which(command):
            continue
        try:
            res = subprocess.run(
                [command, "org.kde.KWin", "/KWin", "org.kde.KWin.activeOutputName"],
                capture_output=True,
                text=True,
                timeout=0.6,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            continue

    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        try:
            res = subprocess.run(
                ["hyprctl", "monitors", "-j"],
                capture_output=True,
                text=True,
                timeout=0.5,
            )
            if res.returncode == 0 and res.stdout.strip():
                monitors = json.loads(res.stdout)
                if isinstance(monitors, list):
                    for mon in monitors:
                        if isinstance(mon, dict) and mon.get("focused") and mon.get("name"):
                            return str(mon["name"]).strip()
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass

    if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
        try:
            res = subprocess.run(
                ["swaymsg", "-t", "get_outputs", "-r"],
                capture_output=True,
                text=True,
                timeout=0.5,
            )
            if res.returncode == 0 and res.stdout.strip():
                outputs = json.loads(res.stdout)
                if isinstance(outputs, list):
                    for out in outputs:
                        if isinstance(out, dict) and out.get("focused") and out.get("name"):
                            return str(out["name"]).strip()
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass

    return ""


def _find_focused_sway_node(node: dict) -> dict | None:
    if node.get("focused") and node.get("type") in ("con", "floating_con"):
        return node
    for child in (node.get("nodes") or ()) + (node.get("floating_nodes") or ()):
        if isinstance(child, dict):
            found = _find_focused_sway_node(child)
            if found is not None:
                return found
    return None


def is_dbd_focused() -> bool:
    """Check if Dead by Daylight is focused on niri, Hyprland, Sway, or X11 (fallback True)."""
    if os.environ.get("NIRI_SOCKET") and shutil.which("niri"):
        try:
            res = subprocess.run(
                ["niri", "msg", "-j", "focused-window"],
                capture_output=True,
                text=True,
                timeout=0.4,
            )
            if res.returncode == 0 and res.stdout.strip():
                win = json.loads(res.stdout)
                if not win:
                    return False
                app_id = str(win.get("app_id") or "")
                title = str(win.get("title") or "")
                return _matches_dbd(app_id) or _matches_dbd(title)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return True

    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        try:
            res = subprocess.run(
                ["hyprctl", "activewindow", "-j"],
                capture_output=True,
                text=True,
                timeout=0.4,
            )
            if res.returncode == 0 and res.stdout.strip():
                win = json.loads(res.stdout)
                if not isinstance(win, dict) or not win:
                    return False
                combined = " ".join(
                    str(win.get(k) or "") for k in ("class", "initialClass", "title", "initialTitle")
                )
                return _matches_dbd(combined) if combined.strip() else False
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return True

    if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
        try:
            res = subprocess.run(
                ["swaymsg", "-t", "get_tree", "-r"],
                capture_output=True,
                text=True,
                timeout=0.5,
            )
            if res.returncode == 0 and res.stdout.strip():
                tree = json.loads(res.stdout)
                if isinstance(tree, dict):
                    focused = _find_focused_sway_node(tree)
                    if focused is None:
                        return False
                    props = focused.get("window_properties") or {}
                    combined = " ".join(
                        (
                            str(focused.get("app_id") or ""),
                            str(focused.get("name") or ""),
                            str(props.get("class") or ""),
                            str(props.get("title") or ""),
                        )
                    )
                    return _matches_dbd(combined)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return True

    if os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY") and shutil.which("xdotool"):
        try:
            res = subprocess.run(
                ["xdotool", "getactivewindow", "getwindowname"],
                capture_output=True,
                text=True,
                timeout=0.4,
            )
            if res.returncode == 0:
                return _matches_dbd(res.stdout)
        except (OSError, subprocess.TimeoutExpired):
            return True

    return True


def _crop_png_with_cairo(png_bytes: bytes, x: int, y: int, w: int, h: int) -> bytes:
    try:
        import cairo

        src = cairo.ImageSurface.create_from_png(io.BytesIO(png_bytes))
        dst = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, w), max(1, h))
        cr = cairo.Context(dst)
        cr.set_source_surface(src, -float(x), -float(y))
        cr.paint()
        out = io.BytesIO()
        dst.write_to_png(out)
        return out.getvalue()
    except Exception:
        return b""


def capture_banner_png(
    x: int,
    y: int,
    w: int,
    h: int,
    output_name: str = "",
) -> bytes:
    """Capture screen region (x, y, w, h) as PNG bytes across Wayland & X11 compositors."""
    w = max(16, int(w))
    h = max(16, int(h))
    x = int(x)
    y = int(y)

    # 1. Wayland wlroots / niri / Hyprland / Sway via grim
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("grim"):
        try:
            res = subprocess.run(
                ["grim", "-g", f"{x},{y} {w}x{h}", "-"],
                capture_output=True,
                timeout=1.5,
            )
            if res.returncode == 0 and res.stdout.startswith(b"\x89PNG"):
                return res.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass

    # 2. Cross-platform mss (works on X11 / XWayland when root readable)
    if os.environ.get("DISPLAY"):
        try:
            import mss  # type: ignore[import-not-found]
            import mss.tools  # type: ignore[import-not-found]

            with mss.mss() as sct:
                shot = sct.grab({"left": x, "top": y, "width": w, "height": h})
                png = mss.tools.to_png(shot.rgb, shot.size)
                if png:
                    return png
        except Exception:
            pass

    # 3. ImageMagick `import` (X11)
    if os.environ.get("DISPLAY") and shutil.which("import"):
        try:
            sign_x = f"+{x}" if x >= 0 else str(x)
            sign_y = f"+{y}" if y >= 0 else str(y)
            res = subprocess.run(
                ["import", "-window", "root", "-crop", f"{w}x{h}{sign_x}{sign_y}", "+repage", "png:-"],
                capture_output=True,
                timeout=1.8,
            )
            if res.returncode == 0 and res.stdout.startswith(b"\x89PNG"):
                return res.stdout
        except (OSError, subprocess.TimeoutExpired):
            pass

    # 4. KDE Plasma Wayland fallback via spectacle fullscreen + Cairo in-memory crop
    if shutil.which("spectacle"):
        with tempfile.TemporaryDirectory(prefix="dbd-ocr-") as tmp:
            out_file = Path(tmp) / "shot.png"
            try:
                res = subprocess.run(
                    ["spectacle", "-b", "-n", "-f", "-o", str(out_file)],
                    capture_output=True,
                    timeout=2.5,
                )
                if res.returncode == 0 and out_file.is_file():
                    raw = out_file.read_bytes()
                    cropped = _crop_png_with_cairo(raw, x, y, w, h)
                    if cropped:
                        return cropped
            except (OSError, subprocess.TimeoutExpired):
                pass

    return b""


def ocr_png_bytes(png_bytes: bytes) -> str:
    """Pipe PNG bytes into tesseract stdin->stdout (English uppercase DBD banner)."""
    if not png_bytes or shutil.which("tesseract") is None:
        return ""
    try:
        res = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "6", "-l", "eng"],
            input=png_bytes,
            capture_output=True,
            timeout=3.5,
        )
        if res.returncode == 0:
            return res.stdout.decode("utf-8", errors="replace").strip()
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
    png = capture_banner_png(x, y, w, h, output_name=output_name)
    if not png:
        return ""
    return ocr_png_bytes(png)
