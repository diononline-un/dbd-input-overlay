from __future__ import annotations

import json
import os
import shutil
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .chase import F_KEYS
from .history import DEFAULT_API_URL, PALETTES
from .position import ANCHORS
from .recorder import (
    AUTO_START_MODES,
    DEFAULT_IDLE_REMIND_SECONDS,
    DEFAULT_MIC_SOURCE,
    DEFAULT_MIN_RECORD_SECONDS,
    DEFAULT_WARN_MINUTES,
)


def resolve_default_config_path(
    *,
    win32: bool = False,
    home: Path | None = None,
    appdata: str | None = None,
) -> Path:
    """Return canonical Entity Tracker HUD config.toml, migrating legacy dbd-input-overlay non-destructively."""
    base_home = home if home is not None else Path.home()
    win_appdata = appdata if appdata is not None else os.environ.get("APPDATA", "")
    if win32 and win_appdata:
        root = Path(win_appdata)
    else:
        root = base_home / ".config"

    new_dir = root / "entity-tracker-hud"
    old_dir = root / "dbd-input-overlay"
    new_cfg = new_dir / "config.toml"
    old_cfg = old_dir / "config.toml"

    if not new_cfg.exists() and old_cfg.is_file():
        try:
            new_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old_cfg, new_cfg)
            old_env = old_dir / "upload.env"
            new_env = new_dir / "upload.env"
            if not new_env.exists() and old_env.is_file():
                shutil.copy2(old_env, new_env)
        except OSError:
            return old_cfg
    return new_cfg


@dataclass
class Config:
    output: str = ""
    master_scale: float = 1.0
    anchor: str = "top-right"
    scale: float = 1.0
    margin: int = 16
    pos_x: float | None = None
    pos_y: float | None = None
    panel_alpha: float = 0.28
    accent: str = "#ff334b"
    font: str = "Sans"
    show_numbers: bool = True
    show_mouse: bool = True
    show_m4: bool = True
    show_m5: bool = True
    mouse_device: str = ""
    keyboard_device: str = ""
    show_history: bool = False
    history_anchor: str = "top-left"
    history_scale: float = 1.0
    history_margin: int = 16
    history_pos_x: float | None = None
    history_pos_y: float | None = None
    history_limit: int = 20
    history_palette: str = "website"
    history_header: bool = False
    history_api_url: str = DEFAULT_API_URL
    show_chase: bool = False
    chase_anchor: str = "top-right"
    chase_scale: float = 1.0
    chase_margin: int = 16
    chase_pos_x: float | None = None
    chase_pos_y: float | None = None
    chase_limit: int = 5
    chase_stats: bool = True
    chase_toggle_key: str = "F1"
    chase_cancel_key: str = "F2"
    chase_reset_key: str = "F3"
    show_recording: bool = False
    record_anchor: str = "top-right"
    record_scale: float = 1.0
    record_margin: int = 16
    record_pos_x: float | None = None
    record_pos_y: float | None = None
    record_toggle_key: str = "F4"
    record_warn_minutes: int = DEFAULT_WARN_MINUTES
    record_idle_remind_sec: int = DEFAULT_IDLE_REMIND_SECONDS
    record_min_seconds: int = DEFAULT_MIN_RECORD_SECONDS
    record_mic: str = DEFAULT_MIC_SOURCE
    record_auto_audio: bool = False
    record_auto_start: str = "prelobby"
    show_map: bool = False
    map_anchor: str = "bottom-right"
    map_scale: float = 1.0
    map_margin: int = 16
    map_pos_x: float | None = None
    map_pos_y: float | None = None
    map_picker_key: str = "F5"
    map_auto_detect: bool = True
    map_custom_variants: bool = True

    def effective_scale(self, item_scale: float) -> float:
        return max(0.5, min(2.5, round(item_scale * self.master_scale, 3)))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def load_config(path: Path) -> Config:
    data: dict = {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"Config could not be read: {exc}") from exc

    cfg = Config()
    if "output" in data:
        cfg.output = str(data["output"])
    if "master_scale" in data:
        cfg.master_scale = _clamp(float(data["master_scale"]), 0.6, 2.0)
    if "anchor" in data:
        anchor = str(data["anchor"])
        cfg.anchor = anchor if anchor in ANCHORS else "top-right"
    if "scale" in data:
        cfg.scale = _clamp(float(data["scale"]), 0.6, 2.0)
    if "margin" in data:
        cfg.margin = max(0, int(data["margin"]))
    if "pos_x" in data and "pos_y" in data:
        cfg.pos_x = _clamp(float(data["pos_x"]), 0.0, 1.0)
        cfg.pos_y = _clamp(float(data["pos_y"]), 0.0, 1.0)
    if "panel_alpha" in data:
        cfg.panel_alpha = _clamp(float(data["panel_alpha"]), 0.0, 1.0)
    if "accent" in data:
        cfg.accent = str(data["accent"])
    if "font" in data:
        cfg.font = str(data["font"])
    if "show_numbers" in data:
        cfg.show_numbers = bool(data["show_numbers"])
    if "show_mouse" in data:
        cfg.show_mouse = bool(data["show_mouse"])
    if "show_m4" in data:
        cfg.show_m4 = bool(data["show_m4"])
    if "show_m5" in data:
        cfg.show_m5 = bool(data["show_m5"])
    if "mouse_device" in data:
        cfg.mouse_device = str(data["mouse_device"])
    if "keyboard_device" in data:
        cfg.keyboard_device = str(data["keyboard_device"])
    if "show_history" in data:
        cfg.show_history = bool(data["show_history"])
    if "history_anchor" in data:
        history_anchor = str(data["history_anchor"])
        cfg.history_anchor = history_anchor if history_anchor in ANCHORS else "top-left"
    if "history_scale" in data:
        cfg.history_scale = _clamp(float(data["history_scale"]), 0.6, 2.0)
    if "history_margin" in data:
        cfg.history_margin = max(0, int(data["history_margin"]))
    if "history_pos_x" in data and "history_pos_y" in data:
        cfg.history_pos_x = _clamp(float(data["history_pos_x"]), 0.0, 1.0)
        cfg.history_pos_y = _clamp(float(data["history_pos_y"]), 0.0, 1.0)
    if "history_limit" in data:
        cfg.history_limit = int(_clamp(int(data["history_limit"]), 5, 45))
    if "history_palette" in data:
        palette = str(data["history_palette"])
        cfg.history_palette = palette if palette in PALETTES else "website"
    if "history_header" in data:
        cfg.history_header = bool(data["history_header"])
    if "history_api_url" in data:
        api_url = str(data["history_api_url"]).strip()
        if api_url:
            cfg.history_api_url = api_url
    if "show_chase" in data:
        cfg.show_chase = bool(data["show_chase"])
    if "chase_anchor" in data:
        chase_anchor = str(data["chase_anchor"])
        cfg.chase_anchor = chase_anchor if chase_anchor in ANCHORS else "top-right"
    if "chase_scale" in data:
        cfg.chase_scale = _clamp(float(data["chase_scale"]), 0.6, 2.0)
    if "chase_margin" in data:
        cfg.chase_margin = max(0, int(data["chase_margin"]))
    if "chase_pos_x" in data and "chase_pos_y" in data:
        cfg.chase_pos_x = _clamp(float(data["chase_pos_x"]), 0.0, 1.0)
        cfg.chase_pos_y = _clamp(float(data["chase_pos_y"]), 0.0, 1.0)
    if "chase_limit" in data:
        cfg.chase_limit = int(_clamp(int(data["chase_limit"]), 1, 15))
    if "chase_stats" in data:
        cfg.chase_stats = bool(data["chase_stats"])
    if "chase_toggle_key" in data:
        key = str(data["chase_toggle_key"]).upper()
        cfg.chase_toggle_key = key if key in F_KEYS else "F1"
    if "chase_cancel_key" in data:
        key = str(data["chase_cancel_key"]).upper()
        cfg.chase_cancel_key = key if key in F_KEYS else "F2"
    if "chase_reset_key" in data:
        key = str(data["chase_reset_key"]).upper()
        cfg.chase_reset_key = key if key in F_KEYS else "F3"
    if "show_recording" in data:
        cfg.show_recording = bool(data["show_recording"])
    if "record_anchor" in data:
        record_anchor = str(data["record_anchor"])
        cfg.record_anchor = record_anchor if record_anchor in ANCHORS else "top-right"
    if "record_scale" in data:
        cfg.record_scale = _clamp(float(data["record_scale"]), 0.6, 2.0)
    if "record_margin" in data:
        cfg.record_margin = max(0, int(data["record_margin"]))
    if "record_pos_x" in data and "record_pos_y" in data:
        cfg.record_pos_x = _clamp(float(data["record_pos_x"]), 0.0, 1.0)
        cfg.record_pos_y = _clamp(float(data["record_pos_y"]), 0.0, 1.0)
    if "record_toggle_key" in data:
        key = str(data["record_toggle_key"]).upper()
        cfg.record_toggle_key = key if key in F_KEYS else "F4"
    if "record_warn_minutes" in data:
        cfg.record_warn_minutes = int(_clamp(int(data["record_warn_minutes"]), 1, 60))
    if "record_idle_remind_sec" in data:
        cfg.record_idle_remind_sec = int(_clamp(int(data["record_idle_remind_sec"]), 15, 900))
    if "record_min_seconds" in data:
        cfg.record_min_seconds = int(_clamp(int(data["record_min_seconds"]), 0, 1800))
    elif "record_min_minutes" in data:
        cfg.record_min_seconds = int(_clamp(round(float(data["record_min_minutes"]) * 60.0), 0, 1800))
    if "record_mic" in data:
        mic = str(data["record_mic"]).strip()
        if mic:
            cfg.record_mic = mic
    if "record_auto_audio" in data:
        cfg.record_auto_audio = bool(data["record_auto_audio"])
    elif "record_audio_experiment" in data:
        cfg.record_auto_audio = bool(data["record_audio_experiment"])
    if "record_auto_start" in data:
        mode = str(data["record_auto_start"]).lower()
        cfg.record_auto_start = mode if mode in AUTO_START_MODES else "prelobby"
    if "show_map" in data:
        cfg.show_map = bool(data["show_map"])
    if "map_anchor" in data:
        map_anchor = str(data["map_anchor"])
        cfg.map_anchor = map_anchor if map_anchor in ANCHORS else "bottom-right"
    if "map_scale" in data:
        cfg.map_scale = _clamp(float(data["map_scale"]), 0.6, 2.0)
    if "map_margin" in data:
        cfg.map_margin = max(0, int(data["map_margin"]))
    if "map_pos_x" in data and "map_pos_y" in data:
        cfg.map_pos_x = _clamp(float(data["map_pos_x"]), 0.0, 1.0)
        cfg.map_pos_y = _clamp(float(data["map_pos_y"]), 0.0, 1.0)
    if "map_picker_key" in data:
        key = str(data["map_picker_key"]).upper()
        cfg.map_picker_key = key if key in F_KEYS else "F5"
    if "map_auto_detect" in data:
        cfg.map_auto_detect = bool(data["map_auto_detect"])
    if "map_custom_variants" in data:
        cfg.map_custom_variants = bool(data["map_custom_variants"])
    return cfg


def save_config(path: Path, cfg: Config) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"output = {json.dumps(cfg.output)}",
        f"master_scale = {cfg.master_scale:g}",
        f"anchor = {json.dumps(cfg.anchor)}",
        f"scale = {cfg.scale:g}",
        f"margin = {cfg.margin}",
    ]
    if cfg.pos_x is not None and cfg.pos_y is not None:
        lines.append(f"pos_x = {cfg.pos_x:.4f}")
        lines.append(f"pos_y = {cfg.pos_y:.4f}")
    lines.extend(
        [
            f"panel_alpha = {cfg.panel_alpha:g}",
            f"accent = {json.dumps(cfg.accent)}",
            f"font = {json.dumps(cfg.font)}",
            f"show_numbers = {str(cfg.show_numbers).lower()}",
            f"show_mouse = {str(cfg.show_mouse).lower()}",
            f"show_m4 = {str(cfg.show_m4).lower()}",
            f"show_m5 = {str(cfg.show_m5).lower()}",
            f"mouse_device = {json.dumps(cfg.mouse_device)}",
            f"keyboard_device = {json.dumps(cfg.keyboard_device)}",
            f"show_history = {str(cfg.show_history).lower()}",
            f"history_anchor = {json.dumps(cfg.history_anchor)}",
            f"history_scale = {cfg.history_scale:g}",
            f"history_margin = {cfg.history_margin}",
        ]
    )
    if cfg.history_pos_x is not None and cfg.history_pos_y is not None:
        lines.append(f"history_pos_x = {cfg.history_pos_x:.4f}")
        lines.append(f"history_pos_y = {cfg.history_pos_y:.4f}")
    lines.extend(
        [
            f"history_limit = {cfg.history_limit}",
            f"history_palette = {json.dumps(cfg.history_palette)}",
            f"history_header = {str(cfg.history_header).lower()}",
            f"history_api_url = {json.dumps(cfg.history_api_url)}",
            f"show_chase = {str(cfg.show_chase).lower()}",
            f"chase_anchor = {json.dumps(cfg.chase_anchor)}",
            f"chase_scale = {cfg.chase_scale:g}",
            f"chase_margin = {cfg.chase_margin}",
        ]
    )
    if cfg.chase_pos_x is not None and cfg.chase_pos_y is not None:
        lines.append(f"chase_pos_x = {cfg.chase_pos_x:.4f}")
        lines.append(f"chase_pos_y = {cfg.chase_pos_y:.4f}")
    lines.extend(
        [
            f"chase_limit = {cfg.chase_limit}",
            f"chase_stats = {str(cfg.chase_stats).lower()}",
            f"chase_toggle_key = {json.dumps(cfg.chase_toggle_key)}",
            f"chase_cancel_key = {json.dumps(cfg.chase_cancel_key)}",
            f"chase_reset_key = {json.dumps(cfg.chase_reset_key)}",
            f"show_recording = {str(cfg.show_recording).lower()}",
            f"record_anchor = {json.dumps(cfg.record_anchor)}",
            f"record_scale = {cfg.record_scale:g}",
            f"record_margin = {cfg.record_margin}",
        ]
    )
    if cfg.record_pos_x is not None and cfg.record_pos_y is not None:
        lines.append(f"record_pos_x = {cfg.record_pos_x:.4f}")
        lines.append(f"record_pos_y = {cfg.record_pos_y:.4f}")
    lines.extend(
        [
            f"record_toggle_key = {json.dumps(cfg.record_toggle_key)}",
            f"record_warn_minutes = {cfg.record_warn_minutes}",
            f"record_idle_remind_sec = {cfg.record_idle_remind_sec}",
            f"record_min_seconds = {cfg.record_min_seconds}",
            f"record_mic = {json.dumps(cfg.record_mic)}",
            f"record_auto_audio = {str(cfg.record_auto_audio).lower()}",
            f"record_auto_start = {json.dumps(cfg.record_auto_start)}",
            f"show_map = {str(cfg.show_map).lower()}",
            f"map_anchor = {json.dumps(cfg.map_anchor)}",
            f"map_scale = {cfg.map_scale:g}",
            f"map_margin = {cfg.map_margin}",
        ]
    )
    if cfg.map_pos_x is not None and cfg.map_pos_y is not None:
        lines.append(f"map_pos_x = {cfg.map_pos_x:.4f}")
        lines.append(f"map_pos_y = {cfg.map_pos_y:.4f}")
    lines.extend(
        [
            f"map_picker_key = {json.dumps(cfg.map_picker_key)}",
            f"map_auto_detect = {str(cfg.map_auto_detect).lower()}",
            f"map_custom_variants = {str(cfg.map_custom_variants).lower()}",
        ]
    )
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)
