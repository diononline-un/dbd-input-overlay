from __future__ import annotations

import math
import os
import sys

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QRegion, QScreen
from PySide6.QtWidgets import QWidget

from .colors import parse_hex_color
from .config import Config
from .layout import SHADOW, build_layout
from .position import anchor_origin
from .render import OverlayRenderer
from .state import OverlayState
from .system import APP_NAME, X11InputShape

CLOSE_PADDING = 4.0


def _debug(message: str) -> None:
    if os.environ.get("DBD_OVERLAY_DEBUG"):
        print(f"{APP_NAME}: {message}", file=sys.stderr, flush=True)


def qt_platform_name() -> str:
    return QGuiApplication.platformName().lower()


class OverlayWindow(QWidget):
    """Frameless, translucent, always-on-top window that shows the input card.

    The window never takes focus. Where the platform supports a partial input
    region (X11 via XShape, native Wayland), only the small close button is
    clickable and everything else passes clicks through. Elsewhere the whole
    window is click-through and the close button is hidden.
    """

    close_requested = Signal()

    def __init__(self, state: OverlayState, config: Config) -> None:
        platform = qt_platform_name()
        self._x11_shape: X11InputShape | None = None
        if platform == "xcb":
            try:
                self._x11_shape = X11InputShape()
            except OSError as exc:
                _debug(f"XShape unavailable, overlay is fully click-through: {exc}")
        self.partial_input = self._x11_shape is not None or platform == "wayland"

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        if platform == "xcb":
            # Unmanaged window: free positioning and stacked above fullscreen
            # windows, also under XWayland.
            flags |= Qt.WindowType.X11BypassWindowManagerHint
        if not self.partial_input:
            flags |= Qt.WindowType.WindowTransparentForInput
        super().__init__(None, flags)

        self.setWindowTitle(APP_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)

        self.state = state
        self.config = config
        self.renderer: OverlayRenderer | None = None
        self._layout = None
        self._hover_close = False
        self.apply_config(None)

    # -- configuration -------------------------------------------------

    def apply_config(self, screen: QScreen | None) -> None:
        """Rebuild the layout from the config and place the window on ``screen``."""
        cfg = self.config
        base_layout = build_layout(1.0, cfg.show_numbers, cfg.show_mouse)
        scaled = build_layout(cfg.scale, cfg.show_numbers, cfg.show_mouse)
        width = int(round(scaled.window_width))
        height = int(round(scaled.window_height))

        self._layout = base_layout
        self.renderer = OverlayRenderer(self.state, cfg, base_layout, cfg.scale)
        self.renderer.show_close = self.partial_input
        self.setFixedSize(width, height)

        if screen is not None:
            geometry = screen.geometry()
            x, y = anchor_origin(cfg.anchor, geometry.width(), geometry.height(), width, height, cfg.margin)
            if self.screen() is not screen:
                self.setScreen(screen)
            self.move(QPoint(geometry.x() + x, geometry.y() + y))
            _debug(f"overlay {width}x{height} on {screen.name()} at {geometry.x() + x},{geometry.y() + y}")

        if self.isVisible():
            QTimer.singleShot(0, self._apply_input_region)
        self.update()

    def refresh_colors(self) -> None:
        if self.renderer is not None:
            self.renderer.config = self.config
            self.renderer.accent = parse_hex_color(self.config.accent)
        self.update()

    # -- input region --------------------------------------------------

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        QTimer.singleShot(0, self._apply_input_region)

    def _close_hit_rect(self) -> tuple[float, float, float, float] | None:
        if self._layout is None or not self.partial_input:
            return None
        rect = self._layout.close_button
        scale = self.config.scale
        return (
            (SHADOW + rect.x - CLOSE_PADDING) * scale,
            (SHADOW + rect.y - CLOSE_PADDING) * scale,
            (rect.w + CLOSE_PADDING * 2) * scale,
            (rect.h + CLOSE_PADDING * 2) * scale,
        )

    def _close_hit_qrect(self) -> QRect | None:
        hit = self._close_hit_rect()
        if hit is None:
            return None
        x, y, w, h = hit
        return QRect(math.floor(x), math.floor(y), math.ceil(w), math.ceil(h))

    def _apply_input_region(self) -> None:
        rect = self._close_hit_qrect()
        if rect is None:
            return
        if self._x11_shape is not None:
            ratio = self.devicePixelRatioF()
            scaled = (
                int(math.floor(rect.x() * ratio)),
                int(math.floor(rect.y() * ratio)),
                int(math.ceil(rect.width() * ratio)),
                int(math.ceil(rect.height() * ratio)),
            )
            try:
                self._x11_shape.apply(int(self.winId()), [scaled])
                _debug("input region restricted to close button (XShape)")
            except OSError as exc:
                _debug(f"XShape failed: {exc}")
        elif self.windowHandle() is not None:
            # On Wayland QWindow.setMask only sets the input region.
            self.windowHandle().setMask(QRegion(rect))
            _debug("input region restricted to close button (Wayland)")

    # -- painting and pointer ------------------------------------------

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.renderer is None:
            return
        painter = QPainter(self)
        try:
            self.renderer.paint(painter)
        finally:
            painter.end()

    def tick(self, dt: float) -> None:
        if self.renderer is not None:
            self.renderer.tick(dt)
        self.update()

    def _set_hover(self, hover: bool) -> None:
        if hover != self._hover_close:
            self._hover_close = hover
            if self.renderer is not None:
                self.renderer.hover_close = hover
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        rect = self._close_hit_qrect()
        self._set_hover(rect is not None and rect.contains(event.position().toPoint()))

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(False)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        rect = self._close_hit_qrect()
        if rect is not None and rect.contains(event.position().toPoint()):
            self.close_requested.emit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._x11_shape is not None:
            self._x11_shape.close()
            self._x11_shape = None
        super().closeEvent(event)
