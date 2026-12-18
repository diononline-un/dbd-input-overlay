from __future__ import annotations

import math

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Pango, PangoCairo  # noqa: E402

from .chase import ChaseSnapshot, format_duration  # noqa: E402
from .colors import RGBA, mix_rgba, parse_hex_color  # noqa: E402
from .config import Config  # noqa: E402
from .history import HistoryCell, HistorySnapshot  # noqa: E402
from .layout import ChaseLayout, HistoryLayout, Layout, RecordLayout, Rect, SHADOW  # noqa: E402
from .recorder import RecordSnapshot, format_clock  # noqa: E402
from .state import OverlayState  # noqa: E402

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
    radius = min(radius, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - radius, y + radius, radius, -math.pi / 2, 0)
    cr.arc(x + w - radius, y + h - radius, radius, 0, math.pi / 2)
    cr.arc(x + radius, y + h - radius, radius, math.pi / 2, math.pi)
    cr.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _cell_path(cr: cairo.Context, x: float, y: float, w: float, h: float, radius: float, cut_corner: bool) -> None:
    if not cut_corner:
        _rounded_rect(cr, x, y, w, h, radius)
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

    # Entity Tracker DESIGN.md v1.4: Surface 1 --panel (#111114), radius 10 (--radius),
    # hairline border rgb(247 247 249 / 0.12), elevation via luminance rather than heavy blur.
    cr.set_source_rgba(0, 0, 0, 0.22)
    _rounded_rect(cr, 0, 1.5, w, h, 10)
    cr.fill()

    _rounded_rect(cr, 0, 0, w, h, 10)
    cr.set_source_rgba(0.067, 0.067, 0.078, alpha)
    cr.fill_preserve()

    cr.set_source_rgba(0.969, 0.969, 0.976, 0.12)
    cr.set_line_width(1.0)
    cr.stroke()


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
            _rounded_rect(cr, rect.x - 3, rect.y - 3, rect.w + 6, rect.h + 6, 4)
            cr.set_source_rgba(1, 1, 1, 0.10)
            cr.fill()

        color = (*self.accent, 0.95) if self.hover_close else (1, 1, 1, 0.42)
        cr.set_source_rgba(*color)
        cr.set_line_width(1.25)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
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
        base_text_alpha = 0.62 if is_number else 0.88

        fill = mix_rgba((0.094, 0.094, 0.110, 0.78), (*self.accent, 0.94), anim)
        border = mix_rgba((0.400, 0.400, 0.439, 0.55), (0.969, 0.969, 0.976, 0.85), anim)
        text = mix_rgba((0.871, 0.871, 0.890, base_text_alpha), (0.043, 0.043, 0.051, 0.98) if (0.2126 * self.accent[0] + 0.7152 * self.accent[1] + 0.0722 * self.accent[2]) > 0.42 else (0.969, 0.969, 0.976, 0.99), anim)

        _rounded_rect(cr, rect.x, rect.y, rect.w, rect.h, 6.0)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(0.8)
        cr.stroke()

        if label in ("SHIFT", "SPACE"):
            size = WORD_TEXT_SIZE
        elif is_number:
            size = NUMBER_TEXT_SIZE
        else:
            size = KEY_TEXT_SIZE + anim * 0.25

        self._draw_text(cr, label, rect.x + rect.w / 2, rect.y + rect.h / 2 + 0.4, size, text)

    def _draw_mouse(self, cr: cairo.Context) -> None:
        body = self.layout.mouse_body
        if body is None:
            return

        cx, cy = self.layout.compass_center
        radius = self.layout.compass_radius
        cr.new_path()
        cr.set_source_rgba(0, 0, 0, 0.16)
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.10)
        cr.set_line_width(0.8)
        cr.stroke()

        for angle in (0, 90, 180, 270):
            radians = math.radians(angle)
            inner = radius - 3.2
            outer = radius - 1.8
            cr.move_to(cx + math.cos(radians) * inner, cy + math.sin(radians) * inner)
            cr.line_to(cx + math.cos(radians) * outer, cy + math.sin(radians) * outer)
        cr.set_source_rgba(1, 1, 1, 0.20)
        cr.set_line_width(0.8)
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
            cr.set_source_rgba(*self.accent, 0.92)
            cr.set_line_width(1.7)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(cx, cy)
            cr.line_to(end_x, end_y)
            cr.stroke()
            cr.new_path()
            cr.arc(end_x, end_y, 1.7, 0, 2 * math.pi)
            cr.fill()
        else:
            cr.new_path()
            cr.set_source_rgba(1, 1, 1, 0.26)
            cr.arc(cx, cy, 1.5, 0, 2 * math.pi)
            cr.fill()

        cr.new_path()
        _rounded_rect(cr, body.x, body.y, body.w, body.h, 7)
        cr.set_source_rgba(0.02, 0.026, 0.038, 0.52)
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.20)
        cr.set_line_width(0.8)
        cr.stroke()

        for name, x, w in (
            ("M1", body.x, body.w / 2),
            ("M2", body.x + body.w / 2, body.w / 2),
        ):
            anim = self._anim.get(name, 0.0)
            if anim <= 0.01:
                continue
            cr.save()
            _rounded_rect(cr, body.x, body.y, body.w, body.h, 7)
            cr.clip()
            cr.rectangle(x, body.y, w, 12)
            cr.set_source_rgba(*self.accent, 0.64 * anim)
            cr.fill()
            cr.restore()

        cr.set_source_rgba(1, 1, 1, 0.13)
        cr.set_line_width(0.7)
        cr.move_to(body.x + body.w / 2, body.y + 1.5)
        cr.line_to(body.x + body.w / 2, body.y + 12)
        cr.stroke()

        wheel_anim = self._anim.get("M3", 0.0)
        wheel_fill = mix_rgba((1, 1, 1, 0.13), (*self.accent, 0.90), wheel_anim)
        _rounded_rect(cr, body.x + body.w / 2 - 2, body.y + 3, 4, 8.5, 2)
        cr.set_source_rgba(*wheel_fill)
        cr.fill()

        for name, rect in self.layout.mouse_sides.items():
            anim = self._anim.get(name, 0.0)
            fill = mix_rgba((0.02, 0.026, 0.038, 0.58), (*self.accent, 0.90), anim)
            border = mix_rgba((1, 1, 1, 0.20), (1, 1, 1, 0.55), anim)
            _rounded_rect(cr, rect.x, rect.y, rect.w, rect.h, 3.5)
            cr.set_source_rgba(*fill)
            cr.fill_preserve()
            cr.set_source_rgba(*border)
            cr.set_line_width(0.7)
            cr.stroke()
            label = name[-1]
            text = mix_rgba((1, 1, 1, 0.78), (1, 1, 1, 0.99), anim)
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
        layout = PangoCairo.create_layout(cr)
        description = Pango.FontDescription()
        description.set_family(self.config.font)
        description.set_weight(Pango.Weight.BOLD)
        description.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(description)
        layout.set_text(text, -1)
        width, height = layout.get_pixel_size()
        cr.move_to(center_x - width / 2, center_y - height / 2)
        cr.set_source_rgba(*color)
        PangoCairo.show_layout(cr, layout)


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
            hint = self.snapshot.status or "API-Token in Einstellungen speichern"
            self._draw_label(
                cr,
                f"Entity Tracker · {hint}",
                8.0,
                self.layout.cell_y + self.layout.cell_size / 2,
                8.2,
                (1.0, 1.0, 1.0, 0.72),
                bold=False,
            )
            cr.restore()
            return

        palette = HISTORY_PALETTES.get(self.config.history_palette, HISTORY_PALETTES["website"])
        for div_x in self.layout.dividers:
            div_h = self.layout.cell_size * 0.78
            div_y = self.layout.cell_y + (self.layout.cell_size - div_h) / 2
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
            cr.set_line_width(1.2)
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
            _cell_path(cr, rect.x, rect.y + 1.2, rect.w, rect.h, 4.8, cut)
            cr.set_source_rgba(0, 0, 0, 0.36)
            cr.fill()

        _cell_path(cr, rect.x, rect.y, rect.w, rect.h, 4.8, cut)
        cr.set_source_rgba(*fill)
        if border is not None:
            cr.fill_preserve()
            cr.set_source_rgba(*border)
            cr.set_line_width(0.8)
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
        layout = PangoCairo.create_layout(cr)
        description = Pango.FontDescription()
        description.set_family(self.config.font)
        description.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        description.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(description)
        layout.set_text(text, -1)
        width, height = layout.get_pixel_size()
        if self.config.panel_alpha <= 0.05:
            cr.move_to(left_x, center_y - height / 2 + 0.9)
            cr.set_source_rgba(0, 0, 0, 0.7)
            PangoCairo.show_layout(cr, layout)
        cr.move_to(left_x, center_y - height / 2)
        cr.set_source_rgba(*color)
        PangoCairo.show_layout(cr, layout)
        return width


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
        r, g, b = self.accent
        luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
        return (0.04, 0.05, 0.07, 0.96) if luminance > 0.56 else (1.0, 1.0, 1.0, 0.99)

    def _draw_timer(self, cr: cairo.Context) -> None:
        rect = self.layout.timer_rect
        snap = self.snapshot
        if snap.running:
            fill: RGBA = (*self.accent, 0.92)
            border: RGBA = (1.0, 1.0, 1.0, 0.62)
            fg = self._accent_fg()
            shown = snap.elapsed
        else:
            fill = (0.02, 0.026, 0.038, 0.66)
            border = (1.0, 1.0, 1.0, 0.24)
            fg = (1.0, 1.0, 1.0, 0.90 if snap.last_duration > 0 else 0.68)
            shown = snap.last_duration

        _rounded_rect(cr, rect.x, rect.y, rect.w, rect.h, 5.5)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(0.85)
        cr.stroke()

        dot_x = rect.x + 8.5
        dot_y = rect.y + rect.h / 2
        cr.new_path()
        cr.arc(dot_x, dot_y, 2.3, 0, 2 * math.pi)
        if snap.running:
            cr.set_source_rgba(*fg)
            cr.fill()
        else:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
            cr.set_line_width(0.9)
            cr.stroke()

        self._draw_text(
            cr,
            format_duration(shown),
            rect.x + 7.0 + (rect.w - 7.0) / 2,
            rect.y + rect.h / 2 + 0.3,
            10.6,
            fg,
            bold=True,
            tabular=True,
        )

    def _draw_info(self, cr: cairo.Context, rect: Rect) -> None:
        snap = self.snapshot
        _rounded_rect(cr, rect.x, rect.y, rect.w, rect.h, 5.0)
        cr.set_source_rgba(0.02, 0.026, 0.038, 0.56)
        cr.fill_preserve()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.set_line_width(0.75)
        cr.stroke()

        if snap.count > 0 and self.config.chase_stats:
            text = (
                f"#{snap.count} · Ø {format_duration(snap.average)}"
                f" · Best {format_duration(snap.best)}"
            )
            fg: RGBA = (1.0, 1.0, 1.0, 0.86)
        else:
            text = (
                f"{self.config.chase_toggle_key} Start/Stop · "
                f"{self.config.chase_cancel_key} Abbr · "
                f"{self.config.chase_reset_key} Reset"
            )
            fg = (1.0, 1.0, 1.0, 0.66)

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
            _rounded_rect(cr, rect.x, rect.y, rect.w, rect.h, 4.5)
            cr.set_source_rgba(0.02, 0.026, 0.038, 0.62)
            cr.fill_preserve()
            if is_best:
                cr.set_source_rgba(*self.accent, 0.82)
                cr.set_line_width(1.0)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.20)
                cr.set_line_width(0.75)
            cr.stroke()

            alpha = 0.95 if index == 0 or is_best else 0.76
            self._draw_text(
                cr,
                format_duration(duration),
                rect.x + rect.w / 2,
                rect.y + rect.h / 2 + 0.2,
                7.6,
                (1.0, 1.0, 1.0, alpha),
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
        layout = PangoCairo.create_layout(cr)
        description = Pango.FontDescription()
        description.set_family(self.config.font)
        description.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        description.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(description)
        if tabular:
            attrs = Pango.AttrList()
            attrs.insert(Pango.attr_font_features_new("tnum=1"))
            layout.set_attributes(attrs)
        layout.set_text(text, -1)
        width, height = layout.get_pixel_size()
        cr.move_to(center_x - width / 2, center_y - height / 2)
        cr.set_source_rgba(*color)
        PangoCairo.show_layout(cr, layout)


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

        # Entity Tracker DESIGN.md v1.4 tokens:
        # --blood (#ff334b), --corrected (#f0b243), --good (#4fd08a),
        # --on-signal (#0b0b0d), --panel-2 (#18181c), --border-strong (#666670)
        if snap.running and snap.over_warn:
            fill: RGBA = (0.941, 0.698, 0.263, 0.96)
            border: RGBA = (0.969, 0.969, 0.976, 0.45)
            fg: RGBA = (0.043, 0.043, 0.051, 0.98)
            dot_color: RGBA = fg
            label = f"REC {format_clock(snap.elapsed)}"
            solid_dot = True
        elif snap.running:
            fill = (1.000, 0.200, 0.294, 0.95)
            border = (1.000, 0.420, 0.463, 0.85)
            fg = (0.043, 0.043, 0.051, 0.98)
            dot_color = fg
            label = f"REC {format_clock(snap.elapsed)}"
            solid_dot = True
        elif snap.idle_pulsing:
            t = max(0.0, min(1.0, snap.pulse))
            if t > 0.10:
                _rounded_rect(cr, rect.x - 1.5, rect.y - 1.5, rect.w + 3.0, rect.h + 3.0, 9.0)
                cr.set_source_rgba(1.000, 0.200, 0.294, 0.30 * t)
                cr.set_line_width(1.6)
                cr.stroke()
            fill = mix_rgba((0.094, 0.094, 0.110, 0.86), (0.34, 0.06, 0.10, 0.95), t)
            border = mix_rgba((0.400, 0.400, 0.439, 0.65), (1.000, 0.200, 0.294, 0.96), t)
            fg = (0.969, 0.969, 0.976, 0.86 + 0.13 * t)
            dot_color = (1.000, 0.200, 0.294, 0.70 + 0.30 * t)
            label = f"NO REC · {key}"
            solid_dot = False
        elif snap.auto_mode and snap.auto_armed:
            # Matches Entity Tracker .live-pill (--panel-2 + --good #4fd08a dot)
            fill = (0.094, 0.094, 0.110, 0.88)
            border = (0.400, 0.400, 0.439, 0.68)
            fg = (0.969, 0.969, 0.976, 0.95)
            dot_color = (0.310, 0.816, 0.541, 0.98)
            label = f"AUTO · {key}"
            solid_dot = True
        elif snap.auto_mode:
            fill = (0.094, 0.094, 0.110, 0.82)
            border = (0.149, 0.149, 0.173, 0.90)
            fg = (0.616, 0.616, 0.663, 0.88)
            dot_color = fg
            label = f"AUTO · {key}"
            solid_dot = False
        else:
            fill = (0.094, 0.094, 0.110, 0.82)
            border = (0.149, 0.149, 0.173, 0.90)
            fg = (0.616, 0.616, 0.663, 0.88)
            dot_color = fg
            label = f"IDLE · {key}"
            solid_dot = False

        _rounded_rect(cr, rect.x, rect.y, rect.w, rect.h, 8.0)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(1.0)
        cr.stroke()

        dot_x = rect.x + 9.0
        dot_y = rect.y + rect.h / 2
        cr.new_path()
        cr.arc(dot_x, dot_y, 2.6, 0, 2 * math.pi)
        cr.set_source_rgba(*dot_color)
        if solid_dot:
            cr.fill()
        else:
            cr.set_line_width(1.1)
            cr.stroke()

        self._draw_text(
            cr,
            label,
            rect.x + 8.0 + (rect.w - 8.0) / 2,
            rect.y + rect.h / 2 + 0.2,
            9.2 if snap.running else 8.3,
            fg,
            bold=True,
            tabular=True,
        )

    def _draw_badge(self, cr: cairo.Context, rect: Rect) -> None:
        snap = self.snapshot
        # Entity Tracker §6 Fact-Chip (.fact): --panel-2 (#18181c), --border-strong (#666670), radius 8
        if snap.status:
            fill: RGBA = (0.22, 0.06, 0.08, 0.90)
            border: RGBA = (1.000, 0.420, 0.463, 0.72)
            fg: RGBA = (1.000, 0.420, 0.463, 0.98)
            text = "GSR ERR"
            draw_arrow = False
        elif snap.audio_hint:
            fill = (0.094, 0.094, 0.110, 0.88)
            border = (0.310, 0.816, 0.541, 0.62)
            fg = (0.969, 0.969, 0.976, 0.95)
            text = snap.audio_hint
            draw_arrow = False
        else:
            fill = (0.094, 0.094, 0.110, 0.88)
            border = (0.400, 0.400, 0.439, 0.68)
            fg = (0.969, 0.969, 0.976, 0.95)
            text = f"{snap.queued_uploads} UP"
            draw_arrow = True

        _rounded_rect(cr, rect.x, rect.y, rect.w, rect.h, 8.0)
        cr.set_source_rgba(*fill)
        cr.fill_preserve()
        cr.set_source_rgba(*border)
        cr.set_line_width(0.9)
        cr.stroke()

        if draw_arrow:
            # Drawn vector upload arrow (--survivor #7fb2ff) per DESIGN.md §8 (no emoji icons)
            ax = rect.x + 9.5
            ay = rect.y + rect.h / 2
            cr.set_source_rgba(0.498, 0.698, 1.000, 0.96)
            cr.set_line_width(1.4)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.move_to(ax, ay + 3.4)
            cr.line_to(ax, ay - 3.2)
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
            7.4,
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
        layout = PangoCairo.create_layout(cr)
        description = Pango.FontDescription()
        description.set_family(self.config.font)
        description.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        description.set_absolute_size(size * Pango.SCALE)
        layout.set_font_description(description)
        if tabular:
            attrs = Pango.AttrList()
            attrs.insert(Pango.attr_font_features_new("tnum=1"))
            layout.set_attributes(attrs)
        layout.set_text(text, -1)
        width, height = layout.get_pixel_size()
        cr.move_to(center_x - width / 2, center_y - height / 2)
        cr.set_source_rgba(*color)
        PangoCairo.show_layout(cr, layout)
