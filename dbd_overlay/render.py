from __future__ import annotations

import math
import sys

import cairo

Pango = None
PangoCairo = None
try:
    import gi

    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango as _Pango
    from gi.repository import PangoCairo as _PangoCairo

    Pango = _Pango
    PangoCairo = _PangoCairo
except (ImportError, ValueError):
    pass

from .chase import ChaseSnapshot, format_duration
from .colors import RGBA, mix_rgba, parse_hex_color
from .config import Config
from .history import HistoryCell, HistorySnapshot
from .layout import (
    ChaseLayout,
    HistoryLayout,
    Layout,
    MapCalloutLayout,
    RecordLayout,
    Rect,
    SHADOW,
)
from .map_callout import (
    CalloutDef,
    MapCalloutSnapshot,
    MapFloorDef,
    StructureDef,
    format_callout_pin_text,
)
from .recorder import RecordSnapshot, format_clock
from .state import OverlayState

FORCE_CAIRO_TEXT_FALLBACK = False

KEY_TEXT_SIZE = 9.6
WORD_TEXT_SIZE = 7.2
NUMBER_TEXT_SIZE = 7.6
BUTTON_TEXT_SIZE = 6.4

HISTORY_PALETTES: dict[str, dict[str, tuple[RGBA, RGBA, RGBA | None]]] = {
    "website": {
        "win": ((0.310, 0.816, 0.541, 0.96), (0.043, 0.043, 0.051, 0.95), None),
        "draw": ((0.616, 0.616, 0.663, 0.94), (0.043, 0.043, 0.051, 0.95), None),
        "loss": ((1.000, 0.420, 0.463, 0.96), (0.043, 0.043, 0.051, 0.95), None),
    },
    "cvd": {
        "win": ((0.373, 0.690, 1.000, 0.96), (0.043, 0.043, 0.051, 0.95), None),
        "draw": ((0.616, 0.616, 0.663, 0.94), (0.043, 0.043, 0.051, 0.95), None),
        "loss": ((1.000, 0.651, 0.302, 0.96), (0.043, 0.043, 0.051, 0.95), None),
    },
    "mono": {
        "win": ((0.880, 0.890, 0.920, 0.92), (0.045, 0.050, 0.065, 0.96), (1.0, 1.0, 1.0, 0.34)),
        "draw": ((0.480, 0.500, 0.550, 0.84), (0.045, 0.050, 0.065, 0.96), (1.0, 1.0, 1.0, 0.22)),
        "loss": ((0.130, 0.145, 0.180, 0.88), (0.870, 0.880, 0.910, 0.88), (1.0, 1.0, 1.0, 0.26)),
    },
}


def _rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, radius: float) -> None:
    if radius <= 0.01:
        cr.new_sub_path()
        cr.rectangle(x, y, w, h)
        return
    radius = min(radius, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - radius, y + radius, radius, -math.pi / 2, 0)
    cr.arc(x + w - radius, y + h - radius, radius, 0, math.pi / 2)
    cr.arc(x + radius, y + h - radius, radius, math.pi / 2, math.pi)
    cr.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _srgb_rel_luminance(rgb: tuple[float, float, float]) -> float:
    def _lin(c: float) -> float:
        c = max(0.0, min(1.0, c))
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def _on_accent_fg(rgb: tuple[float, float, float], alpha: float = 0.98) -> RGBA:
    """Return --on-signal (#0b0b0d) whenever contrast beats --text-bright (#f7f7f9).

    Entity Tracker DESIGN.md §2 forbids white text on --blood (#ff334b, 3.37:1);
    --on-signal on --blood reaches 5.46:1.
    """
    lum = _srgb_rel_luminance(rgb)
    contrast_dark = (lum + 0.05) / 0.0535
    contrast_light = 0.985 / (lum + 0.05)
    if contrast_dark >= contrast_light:
        return (0.043, 0.043, 0.051, alpha)
    return (0.969, 0.969, 0.976, alpha)


def _cell_path(cr: cairo.Context, x: float, y: float, w: float, h: float, radius: float, cut_corner: bool) -> None:
    if not cut_corner:
        _rounded_rect(cr, x, y, w, h, radius)
        return
    if radius <= 0.01:
        cut = min(w, h) * 0.30
        cr.new_sub_path()
        cr.move_to(x, y)
        cr.line_to(x + w, y)
        cr.line_to(x + w, y + h - cut)
        cr.line_to(x + w - cut, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        return
    r = min(radius, w / 2, h / 2)
    cut = min(w, h) * 0.30
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.line_to(x + w, y + h - cut)
    cr.line_to(x + w - cut, y + h)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _draw_glass_panel(cr: cairo.Context, w: float, h: float, alpha: float) -> None:
    if alpha <= 0.001:
        return

    # Entity Tracker DESIGN.md v1.21 (§5 & §6 Seamless Tiling Architecture):
    # Surface 1 --panel (#111114), 0 px sharp edges, 1 px --border (#26262c / rgba hairline),
    # elevation strictly via luminance steps with zero soft drop-shadow blur.
    cr.rectangle(0.0, 0.0, w, h)
    cr.set_source_rgba(0.067, 0.067, 0.078, alpha)
    cr.fill()

    cr.rectangle(0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0))
    cr.set_source_rgba(0.969, 0.969, 0.976, 0.12 if alpha < 0.7 else 0.15)
    cr.set_line_width(1.0)
    cr.stroke()


def _measure_layout_text(
    cr: cairo.Context,
    text: str,
    size: float,
    *,
    font_family: str = "Sans",
    bold: bool = True,
    tabular: bool = False,
) -> tuple[float, float]:
    if PangoCairo is not None and Pango is not None and not FORCE_CAIRO_TEXT_FALLBACK:
        layout = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription()
        desc.set_family(font_family or "Sans")
        desc.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        desc.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(desc)
        if tabular:
            attrs = Pango.AttrList()
            attrs.insert(Pango.attr_font_features_new("tnum=1"))
            layout.set_attributes(attrs)
        layout.set_text(text, -1)
        w, h = layout.get_pixel_size()
        return float(w), float(h)

    weight = cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL
    family = "Consolas" if (tabular and sys.platform == "win32") else (font_family or "Sans")
    cr.select_font_face(family, cairo.FONT_SLANT_NORMAL, weight)
    cr.set_font_size(size * 1.18)
    _xb, _yb, tw, th, xadv, _yadv = cr.text_extents(text)
    return float(max(tw, xadv)), float(max(th, size))


def _draw_layout_text(
    cr: cairo.Context,
    text: str,
    x: float,
    center_y: float,
    size: float,
    color: RGBA,
    *,
    font_family: str = "Sans",
    bold: bool = True,
    tabular: bool = False,
    align: str = "center",
    drop_shadow: bool = False,
    max_width: float | None = None,
) -> int:
    if not text:
        return 0

    shown = text
    if max_width is not None and max_width > 12.0:
        w0, _ = _measure_layout_text(
            cr, shown, size, font_family=font_family, bold=bold, tabular=tabular
        )
        if w0 > max_width and len(shown) > 3:
            while len(shown) > 2:
                shown = shown[:-1].rstrip()
                cand = f"{shown}…"
                wc, _ = _measure_layout_text(
                    cr, cand, size, font_family=font_family, bold=bold, tabular=tabular
                )
                if wc <= max_width:
                    shown = cand
                    break

    if PangoCairo is not None and Pango is not None and not FORCE_CAIRO_TEXT_FALLBACK:
        layout = PangoCairo.create_layout(cr)
        description = Pango.FontDescription()
        description.set_family(font_family or "Sans")
        description.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        description.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(description)
        if tabular:
            attrs = Pango.AttrList()
            attrs.insert(Pango.attr_font_features_new("tnum=1"))
            layout.set_attributes(attrs)
        layout.set_text(shown, -1)
        width, height = layout.get_pixel_size()
        if align == "left":
            draw_x = x
        elif align == "right":
            draw_x = x - width
        else:
            draw_x = x - width / 2.0
        draw_y = center_y - height / 2.0
        if drop_shadow:
            cr.move_to(draw_x, draw_y + 0.9)
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.7)
            PangoCairo.show_layout(cr, layout)
        cr.move_to(draw_x, draw_y)
        cr.set_source_rgba(*color)
        PangoCairo.show_layout(cr, layout)
        return int(width)

    weight = cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL
    family = "Consolas" if (tabular and sys.platform == "win32") else (font_family or "Sans")
    cr.select_font_face(family, cairo.FONT_SLANT_NORMAL, weight)
    cr.set_font_size(size * 1.18)
    xb, yb, tw, th, xadv, _yadv = cr.text_extents(shown)
    if align == "left":
        tx = x - xb
    elif align == "right":
        tx = x - (xb + tw)
    else:
        tx = x - (xb + tw / 2.0)
    ty = center_y - (yb + th / 2.0)
    if drop_shadow:
        cr.move_to(tx, ty + 0.9)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.7)
        cr.show_text(shown)
    cr.move_to(tx, ty)
    cr.set_source_rgba(*color)
    cr.show_text(shown)
    return int(round(max(tw, xadv)))


class OverlayRenderer:
    def __init__(self, state: OverlayState, config: Config, layout: Layout, scale: float) -> None:
        self.state = state
        self.config = config
        self.layout = layout
        self.scale = scale
        self.accent = parse_hex_color(config.accent)
        self.hover_close = False
        self._anim = {name: 0.0 for name in layout.keycaps}
        self._anim.update({name: 0.0 for name in ("M1", "M2", "M3", "M4", "M5")})

    def tick(self, dt: float) -> None:
        for name in self._anim:
            active = self.state.is_active(name)
            target = 1.0 if active else 0.0
            self._anim[name] += (target - self._anim[name]) * min(1.0, dt * 30.0)

    def draw(self, area, cr: cairo.Context, width: int, height: int) -> None:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        if not self.state.snapshot().visible:
            return

        cr.save()
        cr.scale(self.scale, self.scale)
        cr.translate(SHADOW, SHADOW)
        self._draw_panel(cr)
        for label, rect in self.layout.keycaps.items():
            self._draw_key(cr, label, rect)
        if self.layout.mouse_body is not None:
            self._draw_mouse(cr)
        self._draw_close(cr)
        cr.restore()

    def _draw_close(self, cr: cairo.Context) -> None:
        rect = self.layout.close_button
        if self.hover_close:
            cr.rectangle(rect.x - 3, rect.y - 3, rect.w + 6, rect.h + 6)
            cr.set_source_rgba(0.137, 0.137, 0.157, 0.92)
            cr.fill_preserve()
            cr.set_source_rgba(0.400, 0.400, 0.439, 0.85)
            cr.set_line_width(0.8)
            cr.stroke()

        color = (*self.accent, 0.98) if self.hover_close else (0.616, 0.616, 0.663, 0.72)
        cr.set_source_rgba(*color)
        cr.set_line_width(1.25)
        cr.set_line_cap(cairo.LINE_CAP_SQUARE)
        pad = 3.2
        cr.move_to(rect.x + pad, rect.y + pad)
        cr.line_to(rect.x + rect.w - pad, rect.y + rect.h - pad)
        cr.move_to(rect.x + rect.w - pad, rect.y + pad)
        cr.line_to(rect.x + pad, rect.y + rect.h - pad)
        cr.stroke()

    def _draw_panel(self, cr: cairo.Context) -> None:
        _draw_glass_panel(cr, self.layout.card_width, self.layout.card_height, self.config.panel_alpha)

    def _draw_key(self, cr: cairo.Context, label: str, rect: Rect) -> None:
        anim = self._anim.get(label, 0.0)
        is_number = label.isdigit()
        base_text_alpha = 0.68 if is_number else 0.92

        fill = mix_rgba((0.094, 0.094, 0.110, 0.86), (*self.accent, 0.96), anim)
        border = mix_rgba((0.400, 0.400, 0.439, 0.62), (*self.accent, 1.0), anim)
        text = mix_rgba((0.871, 0.871, 0.890, base_text_alpha), _on_accent_fg(self.accent), anim)

        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(0.9)
        cr.stroke()

        if label in ("SHIFT", "SPACE"):
            size = WORD_TEXT_SIZE
        elif is_number:
            size = NUMBER_TEXT_SIZE
        else:
            size = KEY_TEXT_SIZE + anim * 0.2

        self._draw_text(cr, label, rect.x + rect.w / 2, rect.y + rect.h / 2 + 0.4, size, text)

    def _draw_mouse(self, cr: cairo.Context) -> None:
        body = self.layout.mouse_body
        if body is None:
            return

        cx, cy = self.layout.compass_center
        radius = self.layout.compass_radius
        cr.new_path()
        cr.set_source_rgba(0.094, 0.094, 0.110, 0.86)
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(0.400, 0.400, 0.439, 0.72)
        cr.set_line_width(0.9)
        cr.stroke()

        # 12-o'clock north tick in --blood (#ff334b), E/S/W ticks in --border-strong (#666670)
        for angle in (0, 90, 180, 270):
            radians = math.radians(angle)
            inner = radius - 3.4
            outer = radius - 1.4
            cr.move_to(cx + math.cos(radians) * inner, cy + math.sin(radians) * inner)
            cr.line_to(cx + math.cos(radians) * outer, cy + math.sin(radians) * outer)
            if angle == 270:
                cr.set_source_rgba(1.000, 0.200, 0.294, 0.95)
                cr.set_line_width(1.3)
            else:
                cr.set_source_rgba(0.400, 0.400, 0.439, 0.72)
                cr.set_line_width(0.9)
            cr.stroke()

        vx, vy = self.state.snapshot().motion
        magnitude = math.hypot(vx, vy)
        strength = min(1.0, magnitude / 1800.0)
        if strength > 0.02:
            angle = math.atan2(vy, vx)
            length = radius * 0.72 * strength
            end_x = cx + math.cos(angle) * length
            end_y = cy + math.sin(angle) * length
            cr.new_path()
            cr.set_source_rgba(*self.accent, 0.96)
            cr.set_line_width(1.7)
            cr.set_line_cap(cairo.LINE_CAP_SQUARE)
            cr.move_to(cx, cy)
            cr.line_to(end_x, end_y)
            cr.stroke()
            cr.new_path()
            cr.arc(end_x, end_y, 1.7, 0, 2 * math.pi)
            cr.fill()
        else:
            cr.new_path()
            cr.set_source_rgba(0.969, 0.969, 0.976, 0.75)
            cr.arc(cx, cy, 1.5, 0, 2 * math.pi)
            cr.fill()

        cr.new_path()
        cr.rectangle(body.x, body.y, body.w, body.h)
        cr.set_source_rgba(0.094, 0.094, 0.110, 0.86)
        cr.fill_preserve()
        cr.set_source_rgba(0.400, 0.400, 0.439, 0.65)
        cr.set_line_width(0.85)
        cr.stroke()

        for name, x, w in (
            ("M1", body.x, body.w / 2),
            ("M2", body.x + body.w / 2, body.w / 2),
        ):
            anim = self._anim.get(name, 0.0)
            if anim <= 0.01:
                continue
            cr.save()
            cr.rectangle(body.x, body.y, body.w, body.h)
            cr.clip()
            cr.rectangle(x, body.y, w, 12)
            cr.set_source_rgba(*self.accent, 0.82 * anim)
            cr.fill()
            cr.restore()

        cr.set_source_rgba(0.149, 0.149, 0.173, 0.95)
        cr.set_line_width(0.8)
        cr.move_to(body.x + body.w / 2, body.y + 1.0)
        cr.line_to(body.x + body.w / 2, body.y + 12.5)
        cr.move_to(body.x + 1.0, body.y + 12.5)
        cr.line_to(body.x + body.w - 1.0, body.y + 12.5)
        cr.stroke()

        wheel_anim = self._anim.get("M3", 0.0)
        wheel_fill = mix_rgba((0.400, 0.400, 0.439, 0.72), (*self.accent, 0.96), wheel_anim)
        cr.rectangle(body.x + body.w / 2 - 2, body.y + 3, 4, 8.0)
        cr.set_source_rgba(*wheel_fill)
        cr.fill()

        for name, rect in self.layout.mouse_sides.items():
            anim = self._anim.get(name, 0.0)
            fill = mix_rgba((0.094, 0.094, 0.110, 0.86), (*self.accent, 0.96), anim)
            border = mix_rgba((0.400, 0.400, 0.439, 0.62), (*self.accent, 1.0), anim)
            cr.rectangle(rect.x, rect.y, rect.w, rect.h)
            cr.set_source_rgba(*fill)
            cr.fill_preserve()
            cr.set_source_rgba(*border)
            cr.set_line_width(0.8)
            cr.stroke()
            label = name[-1]
            text = mix_rgba((0.871, 0.871, 0.890, 0.88), _on_accent_fg(self.accent), anim)
            self._draw_text(
                cr,
                label,
                rect.x + rect.w / 2,
                rect.y + rect.h / 2 + 0.3,
                BUTTON_TEXT_SIZE,
                text,
            )

        scroll = self.state.snapshot().scroll
        if scroll:
            x = body.x + body.w + 6
            y = body.y + 10
            tip = y - 2 if scroll > 0 else y + 2
            tail = y + 2 if scroll > 0 else y - 2
            cr.set_source_rgba(*self.accent, 0.92)
            cr.set_line_width(1.4)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(x - 2.5, tail)
            cr.line_to(x, tip)
            cr.line_to(x + 2.5, tail)
            cr.stroke()

    def _draw_text(
        self,
        cr: cairo.Context,
        text: str,
        center_x: float,
        center_y: float,
        size: float,
        color: tuple[float, float, float, float],
    ) -> None:
        _draw_layout_text(
            cr,
            text,
            center_x,
            center_y,
            size,
            color,
            font_family=self.config.font,
            bold=True,
        )


def _draw_role_mark(cr: cairo.Context, role: str, cx: float, cy: float, size: float, color: RGBA) -> None:
    cr.save()
    cr.translate(cx - size / 2, cy - size / 2)
    cr.scale(size / 24.0, size / 24.0)
    cr.set_source_rgba(*color)

    if role == "killer":
        cr.new_path()
        cr.move_to(2.9, 3.3)
        cr.line_to(21.1, 3.3)
        cr.line_to(21.1, 10.6)
        cr.line_to(12.0, 20.8)
        cr.line_to(2.9, 10.6)
        cr.close_path()
        cr.set_line_width(1.7)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()

        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.new_path()
        cr.move_to(12.0, 4.9)
        cr.curve_to(14.6, 4.9, 16.5, 6.8, 16.5, 9.2)
        cr.curve_to(16.5, 10.6, 15.9, 11.7, 14.9, 12.4)
        cr.line_to(14.9, 14.2)
        cr.line_to(9.1, 14.2)
        cr.line_to(9.1, 12.4)
        cr.curve_to(8.1, 11.7, 7.5, 10.6, 7.5, 9.2)
        cr.curve_to(7.5, 6.8, 9.4, 4.9, 12.0, 4.9)
        cr.close_path()
        cr.new_sub_path()
        cr.arc(10.1, 9.4, 1.2, 0, 2 * math.pi)
        cr.new_sub_path()
        cr.arc(13.9, 9.4, 1.2, 0, 2 * math.pi)
        cr.new_sub_path()
        cr.move_to(12.0, 10.9)
        cr.line_to(11.3, 12.1)
        cr.line_to(12.7, 12.1)
        cr.close_path()
        cr.fill()
        cr.set_fill_rule(cairo.FILL_RULE_WINDING)

        for tooth_x in (9.6, 11.45, 13.3):
            cr.rectangle(tooth_x, 14.6, 1.1, 1.4)
        cr.fill()
    else:
        cr.new_path()
        cr.arc(12.0, 12.0, 9.6, 0, 2 * math.pi)
        cr.set_line_width(1.7)
        cr.stroke()

        a0 = math.radians(190.0)
        a1 = math.radians(280.0)
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.new_path()
        cr.arc(12.0, 12.0, 5.8, 0, 2 * math.pi)
        cr.close_path()
        cr.new_sub_path()
        cr.arc(12.0, 12.0, 4.4, a0, a1)
        cr.arc_negative(12.0, 12.0, 3.2, a1, a0)
        cr.close_path()
        cr.fill()
        cr.set_fill_rule(cairo.FILL_RULE_WINDING)

    cr.restore()


class HistoryRenderer:
    def __init__(self, snapshot: HistorySnapshot, config: Config, layout: HistoryLayout, scale: float) -> None:
        self.snapshot = snapshot
        self.config = config
        self.layout = layout
        self.scale = scale

    def draw(self, area, cr: cairo.Context, width: int, height: int) -> None:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        cr.save()
        cr.scale(self.scale, self.scale)
        cr.translate(SHADOW, SHADOW)
        _draw_glass_panel(cr, self.layout.card_width, self.layout.card_height, self.config.panel_alpha)

        if self.layout.header_y is not None:
            self._draw_header(cr, self.layout.header_y)

        if not self.snapshot.cells:
            hint = self.snapshot.status or "Save API token in Settings"
            self._draw_label(
                cr,
                f"Entity Tracker · {hint}",
                8.0,
                self.layout.cell_y + self.layout.cell_size / 2,
                8.2,
                (0.871, 0.871, 0.890, 0.86),
                bold=False,
            )
            cr.restore()
            return

        palette = HISTORY_PALETTES.get(self.config.history_palette, HISTORY_PALETTES["website"])
        for div_x in self.layout.dividers:
            div_h = self.layout.cell_size * 0.86
            div_y = self.layout.cell_y + (self.layout.cell_size - div_h) / 2
            cr.set_source_rgba(0.400, 0.400, 0.439, 0.85)
            cr.set_line_width(1.0)
            cr.move_to(div_x, div_y)
            cr.line_to(div_x, div_y + div_h)
            cr.stroke()

        for cell, rect in zip(self.snapshot.cells, self.layout.cells):
            self._draw_cell(cr, cell, rect, palette)

        cr.restore()

    def _draw_cell(
        self,
        cr: cairo.Context,
        cell: HistoryCell,
        rect: Rect,
        palette: dict[str, tuple[RGBA, RGBA, RGBA | None]],
    ) -> None:
        fill, fg, border = palette.get(cell.result, palette["loss"])
        cut = cell.result == "loss"

        if self.config.panel_alpha <= 0.05:
            _cell_path(cr, rect.x, rect.y + 1.0, rect.w, rect.h, 0.0, cut)
            cr.set_source_rgba(0, 0, 0, 0.42)
            cr.fill()

        _cell_path(cr, rect.x, rect.y, rect.w, rect.h, 0.0, cut)
        cr.set_source_rgba(*fill)
        if border is not None:
            cr.fill_preserve()
            cr.set_source_rgba(*border)
            cr.set_line_width(0.9)
            cr.stroke()
        else:
            cr.fill()

        icon_size = rect.w * 0.715
        _draw_role_mark(cr, cell.role, rect.x + rect.w / 2, rect.y + rect.h / 2, icon_size, fg)

    def _draw_header(self, cr: cairo.Context, center_y: float) -> None:
        snap = self.snapshot
        draws_part = f"{snap.draws}–" if snap.draws > 0 else ""
        head = f"Recent form · {snap.wins}–{draws_part}{snap.losses} · last {len(snap.cells)}, newest left"
        w_used = self._draw_label(cr, head, 8.0, center_y, 8.4, (0.96, 0.96, 0.98, 0.92), bold=True)
        sub = "line = new day · cut corner = lost" + (" · grey = draw" if snap.draws > 0 else "")
        if 8.0 + w_used + 10.0 < self.layout.card_width - 140.0:
            self._draw_label(cr, sub, 8.0 + w_used + 8.0, center_y, 7.8, (0.85, 0.85, 0.90, 0.62), bold=False)

    def _draw_label(
        self,
        cr: cairo.Context,
        text: str,
        left_x: float,
        center_y: float,
        size: float,
        color: RGBA,
        *,
        bold: bool,
    ) -> int:
        return _draw_layout_text(
            cr,
            text,
            left_x,
            center_y,
            size,
            color,
            font_family=self.config.font,
            bold=bold,
            align="left",
            drop_shadow=self.config.panel_alpha <= 0.05,
        )


class ChaseRenderer:
    def __init__(self, snapshot: ChaseSnapshot, config: Config, layout: ChaseLayout, scale: float) -> None:
        self.snapshot = snapshot
        self.config = config
        self.layout = layout
        self.scale = scale
        self.accent = parse_hex_color(config.accent)

    def draw(self, area, cr: cairo.Context, width: int, height: int) -> None:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        cr.save()
        cr.scale(self.scale, self.scale)
        cr.translate(SHADOW, SHADOW)
        _draw_glass_panel(cr, self.layout.card_width, self.layout.card_height, self.config.panel_alpha)

        self._draw_timer(cr)
        if self.layout.info_rect is not None:
            self._draw_info(cr, self.layout.info_rect)
        self._draw_chips(cr)

        cr.restore()

    def _accent_fg(self) -> RGBA:
        return _on_accent_fg(self.accent)

    def _draw_timer(self, cr: cairo.Context) -> None:
        rect = self.layout.timer_rect
        snap = self.snapshot
        if snap.running:
            fill: RGBA = (*self.accent, 0.96)
            border: RGBA = (*self.accent, 1.0)
            fg = self._accent_fg()
            shown = snap.elapsed
        else:
            fill = (0.094, 0.094, 0.110, 0.88)
            border = (0.400, 0.400, 0.439, 0.68)
            fg = (0.969, 0.969, 0.976, 0.94 if snap.last_duration > 0 else 0.72)
            shown = snap.last_duration

        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(0.9)
        cr.stroke()

        # Sharp 0px status square instead of rounded dot
        dot_x = rect.x + 6.5
        dot_y = rect.y + rect.h / 2 - 2.2
        cr.rectangle(dot_x, dot_y, 4.4, 4.4)
        if snap.running:
            cr.set_source_rgba(*fg)
            cr.fill()
        else:
            cr.set_source_rgba(0.616, 0.616, 0.663, 0.72)
            cr.set_line_width(0.9)
            cr.stroke()

        self._draw_text(
            cr,
            format_duration(shown),
            rect.x + 7.5 + (rect.w - 7.5) / 2,
            rect.y + rect.h / 2 + 0.3,
            10.6,
            fg,
            bold=True,
            tabular=True,
        )

    def _draw_info(self, cr: cairo.Context, rect: Rect) -> None:
        snap = self.snapshot
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.set_source_rgba(0.094, 0.094, 0.110, 0.84)
        cr.fill_preserve()
        cr.set_source_rgba(0.149, 0.149, 0.173, 0.95)
        cr.set_line_width(0.85)
        cr.stroke()

        if snap.count > 0 and self.config.chase_stats:
            text = (
                f"#{snap.count} · avg {format_duration(snap.average)}"
                f" · best {format_duration(snap.best)}"
            )
            fg: RGBA = (0.871, 0.871, 0.890, 0.92)
        else:
            text = (
                f"{self.config.chase_toggle_key} Start/Stop · "
                f"{self.config.chase_cancel_key} Cancel · "
                f"{self.config.chase_reset_key} Reset"
            )
            fg = (0.616, 0.616, 0.663, 0.86)

        self._draw_text(
            cr,
            text,
            rect.x + rect.w / 2,
            rect.y + rect.h / 2 + 0.2,
            7.2,
            fg,
            bold=False,
            tabular=True,
        )

    def _draw_chips(self, cr: cairo.Context) -> None:
        snap = self.snapshot
        best = snap.best
        visible = snap.chases[: len(self.layout.chips)]
        for index, (duration, rect) in enumerate(zip(visible, self.layout.chips)):
            is_best = snap.count > 1 and abs(duration - best) < 1e-6
            cr.rectangle(rect.x, rect.y, rect.w, rect.h)
            cr.set_source_rgba(0.094, 0.094, 0.110, 0.88 if (index == 0 or is_best) else 0.76)
            cr.fill_preserve()
            if is_best:
                cr.set_source_rgba(*self.accent, 0.90)
                cr.set_line_width(1.0)
                cr.stroke()
                cr.rectangle(rect.x, rect.y + rect.h - 2.0, rect.w, 2.0)
                cr.set_source_rgba(*self.accent, 0.95)
                cr.fill()
            else:
                cr.set_source_rgba(0.400, 0.400, 0.439, 0.55 if index == 0 else 0.35)
                cr.set_line_width(0.8)
                cr.stroke()

            alpha = 0.98 if index == 0 or is_best else 0.78
            self._draw_text(
                cr,
                format_duration(duration),
                rect.x + rect.w / 2,
                rect.y + rect.h / 2 + 0.2,
                7.6,
                (0.969, 0.969, 0.976, alpha),
                bold=index == 0 or is_best,
                tabular=True,
            )

    def _draw_text(
        self,
        cr: cairo.Context,
        text: str,
        center_x: float,
        center_y: float,
        size: float,
        color: RGBA,
        *,
        bold: bool,
        tabular: bool = False,
    ) -> None:
        _draw_layout_text(
            cr,
            text,
            center_x,
            center_y,
            size,
            color,
            font_family=self.config.font,
            bold=bold,
            tabular=tabular,
        )



class RecordRenderer:
    def __init__(self, snapshot: RecordSnapshot, config: Config, layout: RecordLayout, scale: float) -> None:
        self.snapshot = snapshot
        self.config = config
        self.layout = layout
        self.scale = scale

    def draw(self, area, cr: cairo.Context, width: int, height: int) -> None:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        cr.save()
        cr.scale(self.scale, self.scale)
        cr.translate(SHADOW, SHADOW)
        _draw_glass_panel(cr, self.layout.card_width, self.layout.card_height, self.config.panel_alpha)

        self._draw_pill(cr)
        if self.layout.badge_rect is not None:
            self._draw_badge(cr, self.layout.badge_rect)

        cr.restore()

    def _draw_pill(self, cr: cairo.Context) -> None:
        rect = self.layout.pill_rect
        snap = self.snapshot
        key = self.config.record_toggle_key

        # Entity Tracker DESIGN.md v1.21 tokens (0 px Seamless Tiling):
        # --blood (#ff334b), --corrected (#f0b243), --good (#4fd08a),
        # --on-signal (#0b0b0d), --panel-2 (#18181c), --border-strong (#666670)
        bottom_bar: RGBA | None = None
        if snap.running and snap.over_warn:
            fill: RGBA = (0.941, 0.698, 0.263, 0.97)
            border: RGBA = (0.941, 0.698, 0.263, 1.0)
            fg: RGBA = (0.043, 0.043, 0.051, 0.98)
            dot_color: RGBA = fg
            label = f"REC {format_clock(snap.elapsed)}"
            solid_dot = True
        elif snap.running:
            fill = (1.000, 0.200, 0.294, 0.96)
            border = (1.000, 0.200, 0.294, 1.0)
            fg = (0.043, 0.043, 0.051, 0.98)
            dot_color = fg
            label = f"REC {format_clock(snap.elapsed)}"
            solid_dot = True
        elif snap.idle_pulsing:
            t = max(0.0, min(1.0, snap.pulse))
            if t > 0.10:
                cr.rectangle(rect.x - 1.5, rect.y - 1.5, rect.w + 3.0, rect.h + 3.0)
                cr.set_source_rgba(1.000, 0.200, 0.294, 0.34 * t)
                cr.set_line_width(1.5)
                cr.stroke()
            fill = mix_rgba((0.094, 0.094, 0.110, 0.88), (0.34, 0.06, 0.10, 0.96), t)
            border = mix_rgba((0.400, 0.400, 0.439, 0.68), (1.000, 0.200, 0.294, 0.98), t)
            fg = (0.969, 0.969, 0.976, 0.88 + 0.11 * t)
            dot_color = (1.000, 0.200, 0.294, 0.72 + 0.28 * t)
            label = f"NO REC · {key}"
            solid_dot = False
        elif snap.auto_mode and snap.auto_armed:
            fill = (0.094, 0.094, 0.110, 0.90)
            border = (0.400, 0.400, 0.439, 0.72)
            fg = (0.969, 0.969, 0.976, 0.96)
            dot_color = (0.310, 0.816, 0.541, 0.98)
            bottom_bar = (0.310, 0.816, 0.541, 0.92)
            label = f"AUTO · {key}"
            solid_dot = True
        elif snap.auto_mode:
            fill = (0.094, 0.094, 0.110, 0.84)
            border = (0.149, 0.149, 0.173, 0.92)
            fg = (0.616, 0.616, 0.663, 0.88)
            dot_color = fg
            label = f"AUTO · {key}"
            solid_dot = False
        else:
            fill = (0.094, 0.094, 0.110, 0.84)
            border = (0.149, 0.149, 0.173, 0.92)
            fg = (0.616, 0.616, 0.663, 0.88)
            dot_color = fg
            label = f"IDLE · {key}"
            solid_dot = False

        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(1.0)
        cr.stroke()

        if bottom_bar is not None:
            cr.rectangle(rect.x, rect.y + rect.h - 2.0, rect.w, 2.0)
            cr.set_source_rgba(*bottom_bar)
            cr.fill()

        sq_x = rect.x + 6.8
        sq_y = rect.y + rect.h / 2 - 2.4
        cr.rectangle(sq_x, sq_y, 4.8, 4.8)
        cr.set_source_rgba(*dot_color)
        if solid_dot:
            cr.fill()
        else:
            cr.set_line_width(1.1)
            cr.stroke()

        self._draw_text(
            cr,
            label,
            rect.x + 8.5 + (rect.w - 8.5) / 2,
            rect.y + rect.h / 2 + 0.2,
            9.2 if snap.running else 8.3,
            fg,
            bold=True,
            tabular=True,
        )

    def _draw_badge(self, cr: cairo.Context, rect: Rect) -> None:
        snap = self.snapshot
        # Entity Tracker v1.21 §6 Fact-Chip (.fact): --panel-2 (#18181c), 0 px sharp edges
        if snap.status:
            fill: RGBA = (0.22, 0.06, 0.08, 0.92)
            border: RGBA = (1.000, 0.420, 0.463, 0.80)
            fg: RGBA = (1.000, 0.420, 0.463, 0.98)
            text = "REC ERR"
            draw_arrow = False
        elif snap.audio_hint:
            is_discard = snap.audio_hint.startswith("DEL")
            fill = (0.094, 0.094, 0.110, 0.90)
            border = (0.941, 0.698, 0.263, 0.82) if is_discard else (0.310, 0.816, 0.541, 0.72)
            fg = (0.941, 0.698, 0.263, 0.98) if is_discard else (0.969, 0.969, 0.976, 0.96)
            text = snap.audio_hint
            draw_arrow = False
        else:
            fill = (0.094, 0.094, 0.110, 0.90)
            border = (0.400, 0.400, 0.439, 0.72)
            fg = (0.969, 0.969, 0.976, 0.96)
            text = f"{snap.queued_uploads} UP"
            draw_arrow = True

        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(0.95)
        cr.stroke()

        if draw_arrow:
            ax = rect.x + 9.5
            ay = rect.y + rect.h / 2
            cr.set_source_rgba(0.498, 0.698, 1.000, 0.96)
            cr.set_line_width(1.4)
            cr.set_line_cap(cairo.LINE_CAP_SQUARE)
            cr.set_line_join(cairo.LINE_JOIN_MITER)
            cr.move_to(ax, ay + 3.4)
            cr.line_to(ax, ay - 3.0)
            cr.move_to(ax - 2.6, ay - 0.6)
            cr.line_to(ax, ay - 3.4)
            cr.line_to(ax + 2.6, ay - 0.6)
            cr.stroke()
            text_cx = rect.x + 6.5 + (rect.w - 6.5) / 2
        else:
            text_cx = rect.x + rect.w / 2

        self._draw_text(
            cr,
            text,
            text_cx,
            rect.y + rect.h / 2 + 0.2,
            7.2,
            fg,
            bold=True,
            tabular=True,
        )

    def _draw_text(
        self,
        cr: cairo.Context,
        text: str,
        center_x: float,
        center_y: float,
        size: float,
        color: RGBA,
        *,
        bold: bool,
        tabular: bool = False,
    ) -> None:
        _draw_layout_text(
            cr,
            text,
            center_x,
            center_y,
            size,
            color,
            font_family=self.config.font,
            bold=bold,
            tabular=tabular,
        )


# Entity Tracker DESIGN.md v1.4 semantic tokens (RGB 0..1)
_ET_BG = (0.035, 0.035, 0.043)          # --bg #09090b
_ET_PANEL = (0.067, 0.067, 0.078)       # --panel #111114
_ET_PANEL_2 = (0.094, 0.094, 0.110)     # --panel-2 #18181c
_ET_PANEL_HI = (0.137, 0.137, 0.157)    # --panel-hi #232328
_ET_BORDER = (0.149, 0.149, 0.173)      # --border #26262c
_ET_BORDER_STR = (0.400, 0.400, 0.439)  # --border-strong #666670
_ET_BLOOD = (1.000, 0.200, 0.294)       # --blood #ff334b
_ET_SURVIVOR = (0.498, 0.698, 1.000)    # --survivor #7fb2ff
_ET_LEARN = (0.173, 0.812, 0.722)       # --hub-learn #2ccfb8
_ET_GOOD = (0.310, 0.816, 0.541)        # --good #4fd08a
_ET_AMBER = (0.941, 0.698, 0.263)       # --corrected #f0b243
_ET_BRIGHT = (0.969, 0.969, 0.976)      # --text-bright #f7f7f9
_ET_TEXT = (0.871, 0.871, 0.890)        # --text #dedee3
_ET_DIM = (0.616, 0.616, 0.663)         # --text-dim #9d9da9
_ET_ON_SIGNAL = (0.043, 0.043, 0.051)   # --on-signal #0b0b0d


def _draw_diamond(cr: cairo.Context, cx: float, cy: float, r: float, color: RGBA) -> None:
    cr.new_path()
    cr.move_to(cx, cy - r)
    cr.line_to(cx + r, cy)
    cr.line_to(cx, cy + r)
    cr.line_to(cx - r, cy)
    cr.close_path()
    cr.set_source_rgba(*color)
    cr.fill()


def draw_hud_sigil(
    cr: cairo.Context,
    cx: float,
    cy: float,
    size: float,
    *,
    with_chassis: bool = False,
) -> None:
    """Draw the Entity Tracker HUD sigil (ET Hexagon x tactical Clairvoyance eye + --blood iris)."""
    cr.save()
    s = size / 64.0
    cr.translate(cx - size / 2.0, cy - size / 2.0)
    cr.scale(s, s)
    cr.set_line_join(cairo.LINE_JOIN_MITER)
    cr.set_line_cap(cairo.LINE_CAP_BUTT)

    if with_chassis:
        cr.rectangle(0.5, 0.5, 63.0, 63.0)
        cr.set_source_rgba(*_ET_BG, 1.0)
        cr.fill_preserve()
        cr.set_source_rgba(*_ET_BORDER, 1.0)
        cr.set_line_width(1.2)
        cr.stroke()
        cr.rectangle(3.0, 3.0, 58.0, 58.0)
        cr.set_source_rgba(*_ET_PANEL, 1.0)
        cr.fill()

    hex_pts = (
        (32.0, 7.0),
        (53.65, 19.5),
        (53.65, 44.5),
        (32.0, 57.0),
        (10.35, 44.5),
        (10.35, 19.5),
    )
    cr.new_path()
    for idx, (px, py) in enumerate(hex_pts):
        if idx == 0:
            cr.move_to(px, py)
        else:
            cr.line_to(px, py)
    cr.close_path()
    cr.set_source_rgba(*_ET_BG, 0.96)
    cr.fill_preserve()
    cr.set_source_rgba(*_ET_BORDER_STR, 0.95)
    cr.set_line_width(2.4 if size < 20.0 else 2.1)
    cr.stroke()

    cr.set_source_rgba(*_ET_BLOOD, 1.0)
    cr.set_line_width(2.8 if size < 20.0 else 2.5)
    cr.move_to(32.0, 4.0)
    cr.line_to(32.0, 12.2)
    cr.stroke()

    cr.set_source_rgba(*_ET_DIM, 0.92)
    cr.set_line_width(2.0)
    for x0, y0, x1, y1 in (
        (50.8, 32.0, 56.8, 32.0),
        (32.0, 52.0, 32.0, 59.8),
        (7.2, 32.0, 13.2, 32.0),
    ):
        cr.move_to(x0, y0)
        cr.line_to(x1, y1)
        cr.stroke()

    eye_pts = (
        (13.5, 32.0),
        (24.0, 22.5),
        (32.0, 20.5),
        (40.0, 22.5),
        (50.5, 32.0),
        (40.0, 41.5),
        (32.0, 43.5),
        (24.0, 41.5),
    )
    cr.new_path()
    for idx, (px, py) in enumerate(eye_pts):
        if idx == 0:
            cr.move_to(px, py)
        else:
            cr.line_to(px, py)
    cr.close_path()
    cr.set_source_rgba(*_ET_PANEL_2, 1.0)
    cr.fill_preserve()
    cr.set_source_rgba(*_ET_BRIGHT, 0.98)
    cr.set_line_width(3.0 if size < 20.0 else 2.3)
    cr.stroke()

    for poly, col in (
        (((32.0, 22.6), (40.4, 32.0), (32.0, 41.4), (23.6, 32.0)), (*_ET_BLOOD, 1.0)),
        (((32.0, 25.0), (34.4, 32.0), (32.0, 39.0), (29.6, 32.0)), (*_ET_BG, 1.0)),
    ):
        cr.new_path()
        for idx, (px, py) in enumerate(poly):
            if idx == 0:
                cr.move_to(px, py)
            else:
                cr.line_to(px, py)
        cr.close_path()
        cr.set_source_rgba(*col)
        cr.fill()

    if size >= 18.0:
        cr.rectangle(31.1, 29.5, 1.8, 1.8)
        cr.set_source_rgba(*_ET_BRIGHT, 0.98)
        cr.fill()

    cr.restore()


def _role_rgb(role: str) -> tuple[float, float, float]:
    if role == "main":
        return _ET_BLOOD
    if role == "shack":
        return _ET_SURVIVOR
    if role == "gate":
        return _ET_GOOD
    if role == "stairs":
        return _ET_AMBER
    return _ET_BRIGHT


class MapCalloutRenderer:
    """Renders Entity Tracker Comp Clock Callout Maps (idle pill, 1-floor, 2-floor, picker)."""

    def __init__(
        self,
        snapshot: MapCalloutSnapshot,
        config: Config,
        layout: MapCalloutLayout,
        scale: float,
    ) -> None:
        self.snapshot = snapshot
        self.config = config
        self.layout = layout
        self.scale = scale

    def draw(self, area, cr: cairo.Context, width: int, height: int) -> None:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        snap = self.snapshot
        if snap.mode == "hidden" and not snap.picker_open:
            return

        cr.save()
        cr.scale(self.scale, self.scale)
        cr.translate(SHADOW, SHADOW)

        card_alpha = max(0.72, self.config.panel_alpha) if snap.mode == "active" else self.config.panel_alpha
        _draw_glass_panel(cr, self.layout.card_width, self.layout.card_height, card_alpha)

        if snap.mode != "active":
            if self.layout.pill_rect is not None:
                self._draw_idle_pill(cr, self.layout.pill_rect)
        else:
            if self.layout.header_rect is not None:
                self._draw_header(cr, self.layout.header_rect)
            dual = len(self.layout.floor_rects) >= 2
            for idx, (floor, rect) in enumerate(zip(snap.floors, self.layout.floor_rects)):
                self._draw_floor_dial(cr, floor, rect, show_floor_tag=dual or idx > 0)

        if snap.picker_open and self.layout.picker_input_rect is not None:
            self._draw_picker(cr)

        cr.restore()

    def _draw_idle_pill(self, cr: cairo.Context, rect: Rect) -> None:
        cr.rectangle(rect.x, rect.y, rect.w, rect.h)
        cr.set_source_rgba(*_ET_PANEL_2, 0.90)
        cr.fill_preserve()
        cr.set_source_rgba(*_ET_BORDER_STR, 0.68)
        cr.set_line_width(1.0)
        cr.stroke()

        cr.rectangle(rect.x, rect.y, 2.0, rect.h)
        cr.set_source_rgba(*_ET_LEARN, 0.95)
        cr.fill()

        draw_hud_sigil(cr, rect.x + 11.5, rect.y + rect.h / 2.0, 14.5)
        label = f"CALLOUTS · Waiting · {self.config.map_picker_key}"
        _draw_layout_text(
            cr,
            label,
            rect.x + 22.0,
            rect.y + rect.h / 2.0 + 0.2,
            8.1,
            (*_ET_TEXT, 0.92),
            font_family=self.config.font,
            bold=True,
            tabular=True,
            align="left",
            max_width=rect.w - 26.0,
        )

    def _draw_badge_chip(
        self,
        cr: cairo.Context,
        right_x: float,
        center_y: float,
        text: str,
        fill: RGBA,
        border: RGBA,
        fg: RGBA,
    ) -> float:
        tw, _ = _measure_layout_text(
            cr, text, 6.8, font_family=self.config.font, bold=True, tabular=True
        )
        bw = tw + 10.0
        bh = 14.5
        bx = right_x - bw
        by = center_y - bh / 2.0
        cr.rectangle(bx, by, bw, bh)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(0.9)
        cr.stroke()
        _draw_layout_text(
            cr,
            text,
            bx + bw / 2.0,
            center_y + 0.1,
            6.8,
            fg,
            font_family=self.config.font,
            bold=True,
            tabular=True,
        )
        return bx - 4.0

    def _draw_header(self, cr: cairo.Context, rect: Rect) -> None:
        snap = self.snapshot
        variant = snap.variant
        map_def = snap.map_def
        realm = snap.realm
        if variant is None or map_def is None or realm is None:
            return

        # Flush --panel-2 header band docked to the top of the card (DESIGN.md v1.21 §5)
        cr.rectangle(0.5, 0.5, self.layout.card_width - 1.0, rect.y + rect.h - 0.5)
        cr.set_source_rgba(*_ET_PANEL_2, 0.88)
        cr.fill()

        top_cy = rect.y + 8.5
        sub_cy = rect.y + 23.5

        right_cursor = rect.x + rect.w
        if snap.flipped_180:
            right_cursor = self._draw_badge_chip(
                cr,
                right_cursor,
                top_cy,
                "180°",
                (*_ET_BLOOD, 0.24),
                (*_ET_BLOOD, 0.96),
                (*_ET_BRIGHT, 0.98),
            )
        if snap.realm_only:
            right_cursor = self._draw_badge_chip(
                cr,
                right_cursor,
                top_cy,
                "REALM · KP4/6",
                (*_ET_PANEL, 0.94),
                (*_ET_AMBER, 0.90),
                (*_ET_AMBER, 0.98),
            )
        elif snap.variant_total > 1:
            right_cursor = self._draw_badge_chip(
                cr,
                right_cursor,
                top_cy,
                f"VAR {variant.label} · KP3",
                (*_ET_PANEL, 0.94),
                (*_ET_BORDER_STR, 0.78),
                (*_ET_TEXT, 0.95),
            )

        draw_hud_sigil(cr, rect.x + 6.0, top_cy, 13.5)
        title_text = variant.title or map_def.name
        max_title_w = max(40.0, right_cursor - (rect.x + 16.0))
        _draw_layout_text(
            cr,
            title_text,
            rect.x + 15.5,
            top_cy + 0.1,
            9.6,
            (*_ET_BRIGHT, 0.98),
            font_family=self.config.font,
            bold=True,
            align="left",
            max_width=max_title_w,
        )

        # Compact POI colour key on right (Main = --blood, Shack = --survivor, Gate = --good)
        leg_x = rect.x + rect.w
        for sw_col, sw_lbl in (
            (_ET_GOOD, "G"),
            (_ET_SURVIVOR, "S"),
            (_ET_BLOOD, "M"),
        ):
            lw = _draw_layout_text(
                cr,
                sw_lbl,
                leg_x,
                sub_cy,
                6.3,
                (*_ET_DIM, 0.88),
                font_family=self.config.font,
                bold=True,
                align="right",
            )
            leg_x -= lw + 2.5
            cr.rectangle(leg_x - 5.0, sub_cy - 2.5, 5.0, 5.0)
            cr.set_source_rgba(*sw_col, 0.96)
            cr.fill()
            leg_x -= 9.5

        sub_parts = [realm.short_name]
        if snap.orientation:
            sub_parts.append(snap.orientation)
        sub_text = " · ".join(sub_parts)
        _draw_layout_text(
            cr,
            sub_text,
            rect.x + 12.5,
            sub_cy,
            7.1,
            (*_ET_DIM, 0.94),
            font_family=self.config.font,
            bold=False,
            tabular=True,
            align="left",
            max_width=max(40.0, leg_x - (rect.x + 14.0)),
        )

        # Shared 1 px --border seam under header
        cr.set_source_rgba(*_ET_BORDER, 0.95)
        cr.set_line_width(1.0)
        cr.move_to(0.5, rect.y + rect.h)
        cr.line_to(self.layout.card_width - 0.5, rect.y + rect.h)
        cr.stroke()

    @staticmethod
    def _take_nearest_callout(
        callouts: tuple[CalloutDef, ...],
        role: str,
        point: tuple[float, float],
        used: set[int],
        max_distance: float,
    ) -> CalloutDef | None:
        best_idx: int | None = None
        best_dist = max_distance
        for idx, co in enumerate(callouts):
            if co.role != role or idx in used:
                continue
            dist = math.hypot(co.x - point[0], co.y - point[1])
            if dist < best_dist:
                best_idx = idx
                best_dist = dist
        if best_idx is not None:
            used.add(best_idx)
            return callouts[best_idx]
        return None

    @staticmethod
    def _gate_wall_vectors(
        outline: tuple[tuple[float, float], ...],
        gx: float,
        gy: float,
    ) -> tuple[float, float, float, float]:
        """Return unit wall tangent (tx, ty) and outward normal (nx, ny) for a perimeter gate."""
        n = len(outline)
        if n < 3:
            return (0.0, 1.0, -1.0, 0.0)

        signed_area2 = 0.0
        for i in range(n):
            x1, y1 = outline[i]
            x2, y2 = outline[(i + 1) % n]
            signed_area2 += x1 * y2 - x2 * y1
        # In screen coords (x right, y down), signed_area2 > 0 => clockwise => outward normal is (ty, -tx)
        cw = signed_area2 >= 0.0

        best_d = 1e9
        tx, ty = 0.0, 1.0
        for i in range(n):
            ax, ay = outline[i]
            bx, by = outline[(i + 1) % n]
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            if l2 < 1e-10:
                continue
            t = max(0.0, min(1.0, ((gx - ax) * dx + (gy - ay) * dy) / l2))
            dist = math.hypot(gx - (ax + t * dx), gy - (ay + t * dy))
            if dist < best_d:
                best_d = dist
                seg_l = math.sqrt(l2)
                tx, ty = dx / seg_l, dy / seg_l

        nx, ny = (ty, -tx) if cw else (-ty, tx)
        return (tx, ty, nx, ny)

    def _draw_gate_tick(
        self,
        cr: cairo.Context,
        outline: tuple[tuple[float, float], ...],
        st: StructureDef,
        ax: float,
        ay: float,
        aw: float,
        ah: float,
    ) -> None:
        if st.pos is not None:
            gnx, gny = st.pos[0], st.pos[1]
        elif st.rect is not None:
            gnx = st.rect[0] + st.rect[2] / 2.0
            gny = st.rect[1] + st.rect[3] / 2.0
        else:
            return

        tx, ty, nx, ny = self._gate_wall_vectors(outline, gnx, gny)
        px = ax + gnx * aw + nx * 0.9
        py = ay + gny * ah + ny * 0.9
        half_len = 5.2 if aw >= 165.0 else 4.4

        cr.save()
        cr.set_line_cap(cairo.LINE_CAP_BUTT)

        # Sharp 0px obsidian wall-cut backing
        cr.set_source_rgba(*_ET_BG, 0.98)
        cr.set_line_width(5.0)
        cr.move_to(px - tx * (half_len + 1.1), py - ty * (half_len + 1.1))
        cr.line_to(px + tx * (half_len + 1.1), py + ty * (half_len + 1.1))
        cr.stroke()

        # Crisp --good (#4fd08a) perimeter Exit Gate spawn tick (Randstrich)
        cr.set_source_rgba(*_ET_GOOD, 0.98)
        cr.set_line_width(3.0)
        cr.move_to(px - tx * half_len, py - ty * half_len)
        cr.line_to(px + tx * half_len, py + ty * half_len)
        cr.stroke()
        cr.restore()

    def _draw_floor_dial(
        self,
        cr: cairo.Context,
        floor: MapFloorDef,
        box: Rect,
        *,
        show_floor_tag: bool,
    ) -> None:
        # Sharp 0 px --bg (#09090b) floor stage frame
        cr.rectangle(box.x, box.y, box.w, box.h)
        cr.set_source_rgba(*_ET_BG, 0.86)
        cr.fill_preserve()
        cr.set_source_rgba(*_ET_BORDER, 0.95)
        cr.set_line_width(1.0)
        cr.stroke()

        # Map [0..1, 0..1] onto a 1:1 square arena matching CalloutMapSvg.jsx boxS x boxS
        # (map aspect ratios are already baked into normalized outline coordinates in v1.0).
        ring_pad = 10.0
        arena_s = max(40.0, min(box.w, box.h) - ring_pad * 2.0)
        arena_w = arena_s
        arena_h = arena_s

        arena_x = box.x + (box.w - arena_w) / 2.0
        arena_y = box.y + (box.h - arena_h) / 2.0
        cx = arena_x + arena_w / 2.0
        cy = arena_y + arena_h / 2.0

        # 1. Clock dial ring around the map arena (12 fixed at top in --blood!)
        rx_ring = arena_w / 2.0 + 3.2
        ry_ring = arena_h / 2.0 + 3.2
        for hour in range(1, 13):
            theta = math.radians((hour % 12) * 30.0)
            dx = math.sin(theta)
            dy = -math.cos(theta)
            t = min(
                rx_ring / max(1e-5, abs(dx)),
                ry_ring / max(1e-5, abs(dy)),
            )
            hx = cx + dx * t
            hy = cy + dy * t
            if hour == 12:
                cr.rectangle(hx - 8.5, hy - 5.5, 17.0, 11.0)
                cr.set_source_rgba(*_ET_BLOOD, 0.24)
                cr.fill_preserve()
                cr.set_source_rgba(*_ET_BLOOD, 0.92)
                cr.set_line_width(0.9)
                cr.stroke()
                _draw_layout_text(
                    cr,
                    "12",
                    hx,
                    hy + 0.1,
                    7.5,
                    (*_ET_BLOOD, 1.0),
                    font_family=self.config.font,
                    bold=True,
                    tabular=True,
                )
            else:
                _draw_layout_text(
                    cr,
                    str(hour),
                    hx,
                    hy + 0.1,
                    6.8,
                    (*_ET_DIM, 0.90),
                    font_family=self.config.font,
                    bold=hour in (3, 6, 9),
                    tabular=True,
                )

        # 2. Playable floor perimeter (--panel #111114 fill + --border-strong sharp miter stroke)
        if len(floor.outline) >= 3:
            def _trace_outline() -> None:
                cr.new_path()
                for idx, (ox, oy) in enumerate(floor.outline):
                    px = arena_x + ox * arena_w
                    py = arena_y + oy * arena_h
                    if idx == 0:
                        cr.move_to(px, py)
                    else:
                        cr.line_to(px, py)
                cr.close_path()

            _trace_outline()
            cr.set_source_rgba(*_ET_PANEL, 0.94)
            cr.fill_preserve()

            # Dashed internal 12-6 & 9-3 quadrant crosshairs clipped to floor outline
            # (Note: Cairo save/restore does not preserve the current path across stroke())
            cr.save()
            cr.clip()
            cr.set_source_rgba(*_ET_BORDER, 0.85)
            cr.set_line_width(0.8)
            cr.set_dash([2.5, 3.5])
            cr.move_to(cx, arena_y)
            cr.line_to(cx, arena_y + arena_h)
            cr.move_to(arena_x, cy)
            cr.line_to(arena_x + arena_w, cy)
            cr.stroke()
            cr.restore()

            cr.save()
            cr.set_line_join(cairo.LINE_JOIN_MITER)
            _trace_outline()
            cr.set_source_rgba(*_ET_BORDER_STR, 0.95)
            cr.set_line_width(1.45)
            cr.stroke()
            cr.restore()

        if show_floor_tag and floor.label:
            tw, _ = _measure_layout_text(
                cr, floor.label.upper(), 6.4, font_family=self.config.font, bold=True
            )
            tag_w = tw + 8.0
            tag_x = box.x + 2.0
            tag_y = box.y + 2.0
            cr.rectangle(tag_x, tag_y, tag_w, 12.0)
            cr.set_source_rgba(*_ET_PANEL_2, 0.95)
            cr.fill_preserve()
            cr.set_source_rgba(*_ET_BORDER_STR, 0.80)
            cr.set_line_width(0.8)
            cr.stroke()
            cr.rectangle(tag_x, tag_y + 10.4, tag_w, 1.6)
            cr.set_source_rgba(*_ET_LEARN, 0.95)
            cr.fill()
            _draw_layout_text(
                cr,
                floor.label.upper(),
                tag_x + tag_w / 2.0,
                tag_y + 5.8,
                6.4,
                (*_ET_BRIGHT, 0.96),
                font_family=self.config.font,
                bold=True,
            )

        # 3. Color-coded POI structures (Main = --blood, Shack = --survivor + window/pallet, Gate = --good).
        #    Match each role callout 1-to-1 by nearest distance (matching CalloutMapSvg.jsx takeNearestCallout).
        used_callouts: set[int] = set()
        placed_pills: list[tuple[float, float, float, float]] = []
        zones = [st for st in floor.structures if st.kind != "gate"]
        gates = [st for st in floor.structures if st.kind == "gate"]

        for st in zones:
            self._draw_structure(
                cr,
                st,
                floor.callouts,
                used_callouts,
                placed_pills,
                arena_x,
                arena_y,
                arena_w,
                arena_h,
            )
        for st in gates:
            self._draw_gate_tick(
                cr,
                floor.outline,
                st,
                arena_x,
                arena_y,
                arena_w,
                arena_h,
            )

        # 4. Structureless Main/Shack callouts (e.g. indoor upper-floor Main rooms) render as compact
        #    colored clock badges, while written "{clock} · {short}" pills are exclusively landmarks & stairs.
        for idx, co in enumerate(floor.callouts):
            if co.role in ("main", "shack") and idx not in used_callouts:
                self._draw_compact_role_pin(cr, co, arena_x, arena_y, arena_w, arena_h, placed_pills)

        for co in floor.callouts:
            if co.role not in ("landmark", "stairs"):
                continue
            self._draw_callout_pin(
                cr, co, arena_x, arena_y, arena_w, arena_h, placed_pills
            )

    def _draw_structure(
        self,
        cr: cairo.Context,
        st: StructureDef,
        callouts: tuple[CalloutDef, ...],
        used_callouts: set[int],
        placed_pills: list[tuple[float, float, float, float]],
        ax: float,
        ay: float,
        aw: float,
        ah: float,
    ) -> None:
        if st.kind == "gate":
            return

        if st.rect is None:
            return

        rx = ax + st.rect[0] * aw
        ry = ay + st.rect[1] * ah
        rw = max(8.0, st.rect[2] * aw)
        rh = max(8.0, st.rect[3] * ah)
        scx = st.rect[0] + st.rect[2] / 2.0
        scy = st.rect[1] + st.rect[3] / 2.0

        matched_clock: int | None = None
        if st.kind in ("main", "shack"):
            matched = self._take_nearest_callout(
                callouts, st.kind, (scx, scy), used_callouts, 0.32
            )
            if matched is not None:
                matched_clock = matched.clock

        if st.kind == "main":
            cr.rectangle(rx, ry, rw, rh)
            cr.set_source_rgba(*_ET_PANEL_HI, 0.94)
            cr.fill_preserve()
            cr.set_source_rgba(*_ET_BLOOD, 0.95)
            cr.set_line_width(1.35)
            cr.stroke()
            badge_txt = str(matched_clock) if matched_clock is not None else ""
            if badge_txt:
                placed_pills.append((rx + rw / 2.0 - 7.5, ry + rh / 2.0 - 5.5, 15.0, 11.0))
                _draw_layout_text(
                    cr,
                    badge_txt,
                    rx + rw / 2.0,
                    ry + rh / 2.0 + 0.1,
                    7.2,
                    (*_ET_BLOOD, 0.98),
                    font_family=self.config.font,
                    bold=True,
                    tabular=True,
                )
        elif st.kind == "shack":
            cr.rectangle(rx, ry, rw, rh)
            cr.set_source_rgba(*_ET_SURVIVOR, 0.18)
            cr.fill_preserve()
            cr.set_source_rgba(*_ET_SURVIVOR, 0.94)
            cr.set_line_width(1.3)
            cr.stroke()

            if st.window:
                self._draw_wall_marker(
                    cr, rx, ry, rw, rh, st.window, is_window=True
                )
            if st.pallet:
                self._draw_wall_marker(
                    cr, rx, ry, rw, rh, st.pallet, is_window=False
                )
            if matched_clock is not None and rw >= 14.0 and rh >= 11.0:
                placed_pills.append((rx + rw / 2.0 - 7.0, ry + rh / 2.0 - 5.0, 14.0, 10.0))
                _draw_layout_text(
                    cr,
                    str(matched_clock),
                    rx + rw / 2.0,
                    ry + rh / 2.0 + 0.1,
                    6.5,
                    (*_ET_SURVIVOR, 0.98),
                    font_family=self.config.font,
                    bold=True,
                    tabular=True,
                )
        else:
            # courtyard / secondary landmark footprint (dashed for open courtyards)
            cr.rectangle(rx, ry, rw, rh)
            cr.set_source_rgba(*_ET_PANEL_2, 0.86)
            cr.fill_preserve()
            if st.kind == "courtyard":
                cr.set_dash([3.0, 2.5])
            cr.set_source_rgba(*_ET_BORDER_STR, 0.75)
            cr.set_line_width(1.0)
            cr.stroke()
            cr.set_dash([])
            has_center_callout = any(
                math.hypot(co.x - scx, co.y - scy) < 0.18
                for co in callouts
            )
            if not has_center_callout and st.label and rw >= 26.0:
                _draw_layout_text(
                    cr,
                    st.label,
                    rx + rw / 2.0,
                    ry + rh / 2.0,
                    6.2,
                    (*_ET_DIM, 0.88),
                    font_family=self.config.font,
                    bold=True,
                    max_width=rw - 3.0,
                )

    def _draw_compact_role_pin(
        self,
        cr: cairo.Context,
        co: CalloutDef,
        ax: float,
        ay: float,
        aw: float,
        ah: float,
        placed_pills: list[tuple[float, float, float, float]],
    ) -> None:
        px = ax + co.x * aw
        py = ay + co.y * ah
        rgb = _role_rgb(co.role)
        txt = str(co.clock)
        bw = 14.0 if len(txt) >= 2 else 11.5
        bh = 11.5
        bx = px - bw / 2.0
        by = py - bh / 2.0
        placed_pills.append((bx, by, bw, bh))
        cr.rectangle(bx, by, bw, bh)
        cr.set_source_rgba(*_ET_BG, 0.96)
        cr.fill_preserve()
        cr.set_source_rgba(*rgb, 0.22)
        cr.fill_preserve()
        cr.set_source_rgba(*rgb, 0.95)
        cr.set_line_width(1.15)
        cr.stroke()
        _draw_layout_text(
            cr,
            txt,
            px,
            py + 0.1,
            6.5,
            (*rgb, 1.0),
            font_family=self.config.font,
            bold=True,
            tabular=True,
        )

    @staticmethod
    def _draw_wall_marker(
        cr: cairo.Context,
        rx: float,
        ry: float,
        rw: float,
        rh: float,
        edge: str,
        *,
        is_window: bool,
    ) -> None:
        side = edge.strip().upper()[:1]
        span = 0.44 if is_window else 0.40
        nx, ny = 0.0, 0.0
        if side in ("N", "S"):
            seg = max(5.0, rw * span)
            x0 = rx + (rw - seg) / 2.0
            y0 = ry if side == "N" else ry + rh
            x1, y1 = x0 + seg, y0
            ny = -1.0 if side == "N" else 1.0
        elif side in ("W", "E"):
            seg = max(5.0, rh * span)
            x0 = rx if side == "W" else rx + rw
            y0 = ry + (rh - seg) / 2.0
            x1, y1 = x0, y0 + seg
            nx = -1.0 if side == "W" else 1.0
        else:
            return

        cr.save()
        # Cut dark opening in shack wall (matches CalloutMapSvg.jsx ShackMarkers)
        cr.set_source_rgba(*_ET_PANEL, 0.98)
        cr.set_line_width(3.6)
        cr.set_line_cap(cairo.LINE_CAP_BUTT)
        cr.move_to(x0, y0)
        cr.line_to(x1, y1)
        cr.stroke()

        if is_window:
            # Crisp bright white window vault sill
            cr.set_source_rgba(*_ET_BRIGHT, 0.98)
            cr.set_line_width(2.2)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(x0, y0)
            cr.line_to(x1, y1)
            cr.stroke()
        else:
            # Angled --survivor pallet plank + doorway posts so pallet vs window is unmistakable
            cr.set_source_rgba(*_ET_SURVIVOR, 0.98)
            cr.set_line_width(1.9)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(x0 - nx * 1.6, y0 - ny * 1.6)
            cr.line_to(x1 + nx * 2.2, y1 + ny * 2.2)
            cr.stroke()
            for px_post, py_post in ((x0, y0), (x1, y1)):
                cr.new_path()
                cr.arc(px_post, py_post, 1.3, 0, 2 * math.pi)
                cr.fill()
        cr.restore()

    def _draw_callout_pin(
        self,
        cr: cairo.Context,
        co: CalloutDef,
        ax: float,
        ay: float,
        aw: float,
        ah: float,
        placed_pills: list[tuple[float, float, float, float]],
    ) -> None:
        px = ax + co.x * aw
        py = ay + co.y * ah
        stroke_rgb = _ET_BORDER_STR if co.role == "landmark" else _role_rgb(co.role)

        clean_short = format_callout_pin_text(co.clock, co.short or co.label)
        # Split "{clock} {short}" into "{clock} · {short}" matching CalloutMapSvg.jsx
        parts = clean_short.split(" ", 1)
        hour_txt = parts[0]
        name_txt = parts[1] if len(parts) > 1 else ""
        full_label = f"{hour_txt} · {name_txt}" if name_txt else hour_txt

        font_sz = 6.5 if aw < 170.0 else 6.8
        tw, th = _measure_layout_text(
            cr, full_label, font_sz, font_family=self.config.font, bold=True, tabular=True
        )
        pw = min(aw - 4.0, tw + 8.0)
        ph = max(11.5, th + 2.6)

        bx = max(ax + 1.5, min(ax + aw - pw - 1.5, px - pw / 2.0))
        by = max(ay + 1.5, min(ay + ah - ph - 1.5, py - ph / 2.0))

        for ox, oy, ow, oh in placed_pills:
            if bx < ox + ow + 1.0 and bx + pw + 1.0 > ox and by < oy + oh + 1.0 and by + ph + 1.0 > oy:
                down_y = oy + oh + 1.5
                up_y = oy - ph - 1.5
                if down_y + ph <= ay + ah - 1.0:
                    by = down_y
                elif up_y >= ay + 1.0:
                    by = up_y

        placed_pills.append((bx, by, pw, ph))

        # Leader line + anchor dot if nudged away from true coordinate (CalloutMapSvg.jsx)
        pcx = bx + pw / 2.0
        pcy = by + ph / 2.0
        if math.hypot(pcx - px, pcy - py) > 5.5:
            cr.set_source_rgba(*stroke_rgb, 0.72)
            cr.set_line_width(0.85)
            cr.move_to(px, py)
            cr.line_to(pcx, pcy)
            cr.stroke()
            cr.rectangle(px - 1.4, py - 1.4, 2.8, 2.8)
            cr.fill()

        # Sharp 0 px high-contrast pin on #09090b ground
        cr.rectangle(bx, by, pw, ph)
        cr.set_source_rgba(*_ET_BG, 0.94)
        cr.fill_preserve()
        cr.set_source_rgba(*stroke_rgb, 0.88 if co.role != "landmark" else 0.72)
        cr.set_line_width(0.95)
        cr.stroke()

        if co.role != "landmark":
            cr.rectangle(bx, by, 1.8, ph)
            cr.set_source_rgba(*stroke_rgb, 0.96)
            cr.fill()

        _draw_layout_text(
            cr,
            full_label,
            bx + pw / 2.0,
            pcy + 0.1,
            font_sz,
            (*_ET_BRIGHT, 0.97),
            font_family=self.config.font,
            bold=True,
            tabular=True,
            align="center",
            max_width=max(16.0, pw - 5.0),
        )

    def _draw_picker(self, cr: cairo.Context) -> None:
        in_rect = self.layout.picker_input_rect
        if in_rect is None:
            return
        snap = self.snapshot

        # Sharp 0 px input bar (--panel-2 + --focus #f7f7f9 border)
        cr.rectangle(in_rect.x, in_rect.y, in_rect.w, in_rect.h)
        cr.set_source_rgba(*_ET_PANEL_2, 0.97)
        cr.fill_preserve()
        cr.set_source_rgba(*_ET_BRIGHT, 0.88)
        cr.set_line_width(1.0)
        cr.stroke()

        query_txt = f"▸ {snap.picker_query}_" if snap.picker_query else "▸ Type map or realm…"
        query_col = (*_ET_BRIGHT, 0.98) if snap.picker_query else (*_ET_DIM, 0.88)
        _draw_layout_text(
            cr,
            query_txt,
            in_rect.x + 7.0,
            in_rect.y + in_rect.h / 2.0 - 0.5,
            7.8,
            query_col,
            font_family=self.config.font,
            bold=bool(snap.picker_query),
            align="left",
            max_width=in_rect.w - 64.0,
        )
        _draw_layout_text(
            cr,
            "1–5 · ESC",
            in_rect.x + in_rect.w - 6.5,
            in_rect.y + in_rect.h / 2.0 - 0.5,
            6.7,
            (*_ET_DIM, 0.85),
            font_family=self.config.font,
            bold=True,
            tabular=True,
            align="right",
        )

        # Remaining timeout progress bar flush along bottom edge of input bar
        frac = max(0.0, min(1.0, snap.picker_remaining / max(0.1, snap.picker_timeout)))
        if frac > 0.01:
            bar_w = in_rect.w * frac
            cr.rectangle(in_rect.x, in_rect.y + in_rect.h - 2.0, bar_w, 2.0)
            cr.set_source_rgba(*_ET_LEARN, 0.95)
            cr.fill()

        # Contiguous 0 px tiled match rows [1]..[5] sharing 1 px --border seams
        items = snap.picker_items
        if not items and self.layout.picker_row_rects:
            r0 = self.layout.picker_row_rects[0]
            cr.rectangle(r0.x, r0.y, r0.w, r0.h)
            cr.set_source_rgba(*_ET_PANEL, 0.94)
            cr.fill_preserve()
            cr.set_source_rgba(*_ET_BORDER, 0.92)
            cr.set_line_width(0.85)
            cr.stroke()
            _draw_layout_text(
                cr,
                "No matching maps",
                r0.x + 6.0,
                r0.y + r0.h / 2.0,
                7.3,
                (*_ET_DIM, 0.88),
                font_family=self.config.font,
                bold=False,
                align="left",
            )
            return

        for idx, (item, r_rect) in enumerate(zip(items, self.layout.picker_row_rects)):
            is_top = idx == 0
            cr.rectangle(r_rect.x, r_rect.y, r_rect.w, r_rect.h)
            cr.set_source_rgba(*(_ET_PANEL_HI if is_top else _ET_PANEL), 0.95 if is_top else 0.90)
            cr.fill_preserve()
            cr.set_source_rgba(*_ET_BORDER, 0.92)
            cr.set_line_width(0.85)
            cr.stroke()
            if is_top:
                cr.rectangle(r_rect.x, r_rect.y, 2.2, r_rect.h)
                cr.set_source_rgba(*_ET_LEARN, 0.98)
                cr.fill()

            row_text = f"[{idx + 1}] {item.map_name} · {item.realm_short}"
            _draw_layout_text(
                cr,
                row_text,
                r_rect.x + 6.5,
                r_rect.y + r_rect.h / 2.0 + 0.1,
                7.3,
                (*(_ET_BRIGHT if is_top else _ET_TEXT), 0.98 if is_top else 0.90),
                font_family=self.config.font,
                bold=is_top,
                tabular=True,
                align="left",
                max_width=r_rect.w - 12.0,
            )
