"""Render the README screenshots (docs/preview.png, docs/settings-preview.png).

Runs offscreen, so it works the same on Windows, macOS and Linux:

    python scripts/render_previews.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dbd_overlay.config import Config  # noqa: E402
from dbd_overlay.layout import build_layout  # noqa: E402
from dbd_overlay.render import OverlayRenderer  # noqa: E402
from dbd_overlay.settings import SettingsWindow  # noqa: E402
from dbd_overlay.state import OverlayState  # noqa: E402

DOCS = ROOT / "docs"


def backdrop(width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    gradient = QRadialGradient(QPointF(width * 0.35, height * 0.3), max(width, height))
    gradient.setColorAt(0.0, QColor(46, 40, 34))
    gradient.setColorAt(1.0, QColor(12, 11, 10))
    painter.fillRect(image.rect(), gradient)
    painter.end()
    return image


def render_overlay(path: Path, zoom: float = 4.0) -> None:
    config = Config()
    state = OverlayState()
    state.press_key("W", "preview")
    state.press_key("D", "preview")
    state.add_motion(-30, -36)
    state.update(0.016)

    layout = build_layout(1.0, config.show_numbers, config.show_mouse)
    renderer = OverlayRenderer(state, config, layout, zoom)
    for _ in range(40):
        renderer.tick(0.016)

    width = int(layout.window_width * zoom)
    height = int(layout.window_height * zoom)
    pad_x, pad_y = int(56 * zoom / 4) * 4, int(16 * zoom)

    card = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    card.fill(Qt.GlobalColor.transparent)
    painter = QPainter(card)
    renderer.paint(painter)
    painter.end()

    image = backdrop(width + pad_x * 2, height + pad_y * 2)
    painter = QPainter(image)
    painter.drawImage(pad_x, pad_y, card)
    painter.end()
    image.save(str(path))


def render_settings(path: Path) -> None:
    window = SettingsWindow(Config(), ["DP-1", "DP-2", "HDMI-A-1"], lambda _field: None, lambda: None)
    window.resize(460, 640)
    window.show()
    QApplication.processEvents()
    pixmap = window.grab()
    margin = 40
    image = backdrop(pixmap.width() + margin * 2, pixmap.height() + margin * 2)
    painter = QPainter(image)
    painter.drawPixmap(margin, margin, pixmap)
    painter.end()
    image.save(str(path))
    window.close()


def main() -> int:
    app = QApplication.instance() or QApplication([])
    from dbd_overlay.app import apply_dark_theme

    apply_dark_theme(app)
    DOCS.mkdir(exist_ok=True)
    render_overlay(DOCS / "preview.png")
    render_settings(DOCS / "settings-preview.png")
    print(f"wrote {DOCS / 'preview.png'} and {DOCS / 'settings-preview.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
