from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen

from .colors import RGBA, mix_rgba, parse_hex_color
from .config import Config
from .layout import SHADOW, Layout, Rect
from .state import OverlayState

KEY_TEXT_SIZE = 9.6
WORD_TEXT_SIZE = 7.2
NUMBER_TEXT_SIZE = 7.6
BUTTON_TEXT_SIZE = 6.4


def _color(rgba: RGBA) -> QColor:
    r, g, b, a = (max(0.0, min(1.0, value)) for value in rgba)
    return QColor.fromRgbF(r, g, b, a)


def _rounded_rect(x: float, y: float, w: float, h: float, radius: float) -> QPainterPath:
    radius = min(radius, w / 2, h / 2)
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), radius, radius)
    return path


def _circle(cx: float, cy: float, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), radius, radius)
    return path


def _pen(rgba: RGBA, width: float, cap: Qt.PenCapStyle = Qt.PenCapStyle.FlatCap) -> QPen:
    pen = QPen(_color(rgba))
    pen.setWidthF(width)
    pen.setCapStyle(cap)
    return pen


class OverlayRenderer:
    """Draws the overlay card with QPainter in unscaled layout coordinates."""

    def __init__(self, state: OverlayState, config: Config, layout: Layout, scale: float) -> None:
        self.state = state
        self.config = config
        self.layout = layout
        self.scale = scale
        self.accent = parse_hex_color(config.accent)
        self.hover_close = False
        self.show_close = True
        self._anim = {name: 0.0 for name in layout.keycaps}
        self._anim.update({name: 0.0 for name in ("M1", "M2", "M3", "M4", "M5")})

    def tick(self, dt: float) -> None:
        for name in self._anim:
            target = 1.0 if self.state.is_active(name) else 0.0
            self._anim[name] += (target - self._anim[name]) * min(1.0, dt * 30.0)

    def paint(self, painter: QPainter) -> None:
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(painter.viewport(), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        if not self.state.snapshot().visible:
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.scale(self.scale, self.scale)
        painter.translate(SHADOW, SHADOW)
        self._draw_panel(painter)
        for label, rect in self.layout.keycaps.items():
            self._draw_key(painter, label, rect)
        if self.layout.mouse_body is not None:
            self._draw_mouse(painter)
        if self.show_close:
            self._draw_close(painter)
        painter.restore()

    def _draw_close(self, painter: QPainter) -> None:
        rect = self.layout.close_button
        if self.hover_close:
            painter.fillPath(
                _rounded_rect(rect.x - 3, rect.y - 3, rect.w + 6, rect.h + 6, 4),
                _color((1, 1, 1, 0.10)),
            )

        color = (*self.accent, 0.95) if self.hover_close else (1, 1, 1, 0.42)
        painter.setPen(_pen(color, 1.25, Qt.PenCapStyle.RoundCap))
        pad = 3.2
        painter.drawLine(
            QPointF(rect.x + pad, rect.y + pad),
            QPointF(rect.x + rect.w - pad, rect.y + rect.h - pad),
        )
        painter.drawLine(
            QPointF(rect.x + rect.w - pad, rect.y + pad),
            QPointF(rect.x + pad, rect.y + rect.h - pad),
        )

    def _draw_panel(self, painter: QPainter) -> None:
        if self.config.panel_alpha <= 0.001:
            return

        w = self.layout.card_width
        h = self.layout.card_height

        painter.fillPath(_rounded_rect(0, 2.0, w, h, 12), _color((0, 0, 0, 0.16)))
        painter.fillPath(_rounded_rect(0, 4.5, w, h, 12), _color((0, 0, 0, 0.09)))

        card = _rounded_rect(0, 0, w, h, 12)
        painter.fillPath(card, _color((0.025, 0.032, 0.045, self.config.panel_alpha)))

        gradient = QLinearGradient(0, 0, 0, h)
        gradient.setColorAt(0, _color((1, 1, 1, 0.045)))
        gradient.setColorAt(0.45, _color((1, 1, 1, 0.012)))
        gradient.setColorAt(1, _color((0, 0, 0, 0)))
        painter.fillPath(card, gradient)

        painter.strokePath(card, _pen((1, 1, 1, 0.11), 0.8))

    def _draw_key(self, painter: QPainter, label: str, rect: Rect) -> None:
        anim = self._anim.get(label, 0.0)
        is_number = label.isdigit()
        base_text_alpha = 0.62 if is_number else 0.88

        fill = mix_rgba((0.02, 0.026, 0.038, 0.62), (*self.accent, 0.92), anim)
        border = mix_rgba((1, 1, 1, 0.22), (1, 1, 1, 0.60), anim)
        text = mix_rgba((1, 1, 1, base_text_alpha), (1, 1, 1, 0.99), anim)

        path = _rounded_rect(rect.x, rect.y, rect.w, rect.h, 5.2)
        painter.fillPath(path, _color(fill))
        painter.strokePath(path, _pen(border, 0.8))

        if label in ("SHIFT", "SPACE"):
            size = WORD_TEXT_SIZE
        elif is_number:
            size = NUMBER_TEXT_SIZE
        else:
            size = KEY_TEXT_SIZE + anim * 0.25

        self._draw_text(painter, label, rect.x + rect.w / 2, rect.y + rect.h / 2 + 0.4, size, text)

    def _draw_mouse(self, painter: QPainter) -> None:
        body = self.layout.mouse_body
        if body is None:
            return

        cx, cy = self.layout.compass_center
        radius = self.layout.compass_radius
        compass = _circle(cx, cy, radius)
        painter.fillPath(compass, _color((0, 0, 0, 0.16)))
        painter.strokePath(compass, _pen((1, 1, 1, 0.10), 0.8))

        painter.setPen(_pen((1, 1, 1, 0.20), 0.8))
        for angle in (0, 90, 180, 270):
            radians = math.radians(angle)
            inner = radius - 3.2
            outer = radius - 1.8
            painter.drawLine(
                QPointF(cx + math.cos(radians) * inner, cy + math.sin(radians) * inner),
                QPointF(cx + math.cos(radians) * outer, cy + math.sin(radians) * outer),
            )

        vx, vy = self.state.snapshot().motion
        strength = min(1.0, math.hypot(vx, vy) / 1800.0)
        if strength > 0.02:
            angle = math.atan2(vy, vx)
            length = radius * 0.72 * strength
            end_x = cx + math.cos(angle) * length
            end_y = cy + math.sin(angle) * length
            painter.setPen(_pen((*self.accent, 0.92), 1.7, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(cx, cy), QPointF(end_x, end_y))
            painter.fillPath(_circle(end_x, end_y, 1.7), _color((*self.accent, 0.92)))
        else:
            painter.fillPath(_circle(cx, cy, 1.5), _color((1, 1, 1, 0.26)))

        body_path = _rounded_rect(body.x, body.y, body.w, body.h, 7)
        painter.fillPath(body_path, _color((0.02, 0.026, 0.038, 0.52)))
        painter.strokePath(body_path, _pen((1, 1, 1, 0.20), 0.8))

        for name, x, w in (
            ("M1", body.x, body.w / 2),
            ("M2", body.x + body.w / 2, body.w / 2),
        ):
            anim = self._anim.get(name, 0.0)
            if anim <= 0.01:
                continue
            painter.save()
            painter.setClipPath(body_path)
            painter.fillRect(QRectF(x, body.y, w, 12), _color((*self.accent, 0.64 * anim)))
            painter.restore()

        painter.setPen(_pen((1, 1, 1, 0.13), 0.7))
        painter.drawLine(
            QPointF(body.x + body.w / 2, body.y + 1.5),
            QPointF(body.x + body.w / 2, body.y + 12),
        )

        wheel_anim = self._anim.get("M3", 0.0)
        wheel_fill = mix_rgba((1, 1, 1, 0.13), (*self.accent, 0.90), wheel_anim)
        painter.fillPath(_rounded_rect(body.x + body.w / 2 - 2, body.y + 3, 4, 8.5, 2), _color(wheel_fill))

        for name, rect in self.layout.mouse_sides.items():
            anim = self._anim.get(name, 0.0)
            fill = mix_rgba((0.02, 0.026, 0.038, 0.58), (*self.accent, 0.90), anim)
            border = mix_rgba((1, 1, 1, 0.20), (1, 1, 1, 0.55), anim)
            path = _rounded_rect(rect.x, rect.y, rect.w, rect.h, 3.5)
            painter.fillPath(path, _color(fill))
            painter.strokePath(path, _pen(border, 0.7))
            text = mix_rgba((1, 1, 1, 0.78), (1, 1, 1, 0.99), anim)
            self._draw_text(
                painter,
                name[-1],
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
            painter.setPen(_pen((*self.accent, 0.92), 1.4, Qt.PenCapStyle.RoundCap))
            painter.drawPolyline([QPointF(x - 2.5, tail), QPointF(x, tip), QPointF(x + 2.5, tail)])

    def _font(self, painter: QPainter, size: float) -> QFont:
        font = QFont(self.config.font) if self.config.font else QFont()
        font.setStyleHint(QFont.StyleHint.SansSerif)
        font.setBold(True)
        # Sizes are in layout pixels; convert to points for the paint device DPI
        # so text has the same size on every platform.
        dpi = painter.device().logicalDpiY() or 96
        font.setPointSizeF(size * 72.0 / dpi)
        return font

    def _draw_text(
        self,
        painter: QPainter,
        text: str,
        center_x: float,
        center_y: float,
        size: float,
        color: RGBA,
    ) -> None:
        painter.setFont(self._font(painter, size))
        painter.setPen(_color(color))
        box = QRectF(center_x - 40, center_y - 20, 80, 40)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
