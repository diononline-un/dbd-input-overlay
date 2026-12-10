from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .position import ANCHORS


@dataclass
class Config:
    output: str = ""
    anchor: str = "top-right"
    scale: float = 1.0
    margin: int = 16
    panel_alpha: float = 0.28
    accent: str = "#c2414b"
    font: str = "Sans"
    show_numbers: bool = True
    show_mouse: bool = True
    show_m4: bool = True
    show_m5: bool = True
    mouse_device: str = ""
    keyboard_device: str = ""
    assist: bool = False
    assist_pulse_ms: int = 100
    moonwalk: bool = False
    moonwalk_hold: str = "d"
    moonwalk_tap: str = "a"
    moonwalk_overlap_ms: int = 35
    moonwalk_jitter: float = 0.2
    moonwalk_mode: str = "hold"
    moonwalk_pulse_ms: int = 100
    moonwalk_gap_ms: int = 10
    moonwalk_suppress_w: bool = False
    moonwalk_spin: int = 0
    moonwalk_spin_ms: int = 60
    moonwalk_latch: bool = True
    moonwalk_turn: str = "asd"
    moonwalk_turn_ms: int = 45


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
    if "anchor" in data:
        anchor = str(data["anchor"])
        cfg.anchor = anchor if anchor in ANCHORS else "top-right"
    if "scale" in data:
        cfg.scale = _clamp(float(data["scale"]), 0.6, 2.0)
    if "margin" in data:
        cfg.margin = max(0, int(data["margin"]))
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
    if "assist" in data:
        cfg.assist = bool(data["assist"])
    if "assist_pulse_ms" in data:
        cfg.assist_pulse_ms = max(10, min(400, int(data["assist_pulse_ms"])))
    if "moonwalk" in data:
        cfg.moonwalk = bool(data["moonwalk"])
    if "moonwalk_hold" in data and str(data["moonwalk_hold"]).lower() in ("a", "d"):
        cfg.moonwalk_hold = str(data["moonwalk_hold"]).lower()
    if "moonwalk_tap" in data and str(data["moonwalk_tap"]).lower() in ("a", "d"):
        cfg.moonwalk_tap = str(data["moonwalk_tap"]).lower()
    if "moonwalk_overlap_ms" in data:
        cfg.moonwalk_overlap_ms = max(5, min(400, int(data["moonwalk_overlap_ms"])))
    if "moonwalk_jitter" in data:
        cfg.moonwalk_jitter = _clamp(float(data["moonwalk_jitter"]), 0.0, 0.9)
    if "moonwalk_mode" in data:
        mode = str(data["moonwalk_mode"]).lower()
        if mode == "latch":  # alte Config: latch war ein eigener Modus
            cfg.moonwalk_mode = "hold"
            cfg.moonwalk_latch = True
        elif mode in ("hold", "spam", "enter"):
            cfg.moonwalk_mode = mode
    if "moonwalk_latch" in data:
        cfg.moonwalk_latch = bool(data["moonwalk_latch"])
    if "moonwalk_pulse_ms" in data:
        cfg.moonwalk_pulse_ms = max(10, min(1000, int(data["moonwalk_pulse_ms"])))
    if "moonwalk_gap_ms" in data:
        cfg.moonwalk_gap_ms = max(0, min(500, int(data["moonwalk_gap_ms"])))
    if "moonwalk_suppress_w" in data:
        cfg.moonwalk_suppress_w = bool(data["moonwalk_suppress_w"])
    if "moonwalk_spin" in data:
        cfg.moonwalk_spin = max(-2000, min(2000, int(data["moonwalk_spin"])))
    if "moonwalk_spin_ms" in data:
        cfg.moonwalk_spin_ms = max(0, min(1000, int(data["moonwalk_spin_ms"])))
    if "moonwalk_turn" in data:
        letters = "".join(ch for ch in str(data["moonwalk_turn"]).lower() if ch in "wasd")
        cfg.moonwalk_turn = letters[:8]
    if "moonwalk_turn_ms" in data:
        cfg.moonwalk_turn_ms = max(5, min(400, int(data["moonwalk_turn_ms"])))
    return cfg


def save_config(path: Path, cfg: Config) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"output = {json.dumps(cfg.output)}",
        f"anchor = {json.dumps(cfg.anchor)}",
        f"scale = {cfg.scale:g}",
        f"margin = {cfg.margin}",
        f"panel_alpha = {cfg.panel_alpha:g}",
        f"accent = {json.dumps(cfg.accent)}",
        f"font = {json.dumps(cfg.font)}",
        f"show_numbers = {str(cfg.show_numbers).lower()}",
        f"show_mouse = {str(cfg.show_mouse).lower()}",
        f"show_m4 = {str(cfg.show_m4).lower()}",
        f"show_m5 = {str(cfg.show_m5).lower()}",
        f"mouse_device = {json.dumps(cfg.mouse_device)}",
        f"keyboard_device = {json.dumps(cfg.keyboard_device)}",
        f"assist = {str(cfg.assist).lower()}",
        f"assist_pulse_ms = {cfg.assist_pulse_ms}",
        f"moonwalk = {str(cfg.moonwalk).lower()}",
        f"moonwalk_hold = {json.dumps(cfg.moonwalk_hold)}",
        f"moonwalk_tap = {json.dumps(cfg.moonwalk_tap)}",
        f"moonwalk_overlap_ms = {cfg.moonwalk_overlap_ms}",
        f"moonwalk_jitter = {cfg.moonwalk_jitter:g}",
        f"moonwalk_mode = {json.dumps(cfg.moonwalk_mode)}",
        f"moonwalk_pulse_ms = {cfg.moonwalk_pulse_ms}",
        f"moonwalk_gap_ms = {cfg.moonwalk_gap_ms}",
        f"moonwalk_suppress_w = {str(cfg.moonwalk_suppress_w).lower()}",
        f"moonwalk_spin = {cfg.moonwalk_spin}",
        f"moonwalk_spin_ms = {cfg.moonwalk_spin_ms}",
        f"moonwalk_latch = {str(cfg.moonwalk_latch).lower()}",
        f"moonwalk_turn = {json.dumps(cfg.moonwalk_turn)}",
        f"moonwalk_turn_ms = {cfg.moonwalk_turn_ms}",
    ]
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)
