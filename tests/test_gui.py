"""Offscreen smoke tests for the Qt overlay and settings window."""

import importlib.util
import os
import unittest

if importlib.util.find_spec("PySide6") is None:
    raise unittest.SkipTest("PySide6 is not installed")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from dbd_overlay.config import Config  # noqa: E402
from dbd_overlay.layout import build_layout  # noqa: E402
from dbd_overlay.render import OverlayRenderer  # noqa: E402
from dbd_overlay.state import OverlayState  # noqa: E402

APP = QApplication.instance() or QApplication([])


def render(state, config):
    layout = build_layout(1.0, config.show_numbers, config.show_mouse)
    scaled = build_layout(config.scale, config.show_numbers, config.show_mouse)
    image = QImage(int(round(scaled.window_width)), int(round(scaled.window_height)), QImage.Format.Format_ARGB32_Premultiplied)
    renderer = OverlayRenderer(state, config, layout, config.scale)
    for _ in range(30):
        renderer.tick(0.016)
    painter = QPainter(image)
    renderer.paint(painter)
    painter.end()
    return image, renderer


class RenderTests(unittest.TestCase):
    def test_card_is_drawn_and_corners_stay_transparent(self):
        image, _ = render(OverlayState(), Config())
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        center = image.pixelColor(image.width() // 2, image.height() // 2)
        self.assertGreater(center.alpha(), 0)

    def test_pressed_key_uses_accent(self):
        state = OverlayState()
        state.press_key("W", "test")
        config = Config(accent="#00ff00", panel_alpha=0.0)
        image, renderer = render(state, config)
        rect = renderer.layout.keycaps["W"]
        # Sample inside the key, away from the label.
        from dbd_overlay.layout import SHADOW

        color = image.pixelColor(QPoint(int(SHADOW + rect.x + 3), int(SHADOW + rect.y + 3)))
        self.assertGreater(color.green(), color.red())

    def test_scaled_image_size(self):
        image, _ = render(OverlayState(), Config(scale=1.5))
        normal, _ = render(OverlayState(), Config())
        self.assertAlmostEqual(image.width(), normal.width() * 1.5, delta=1)


class WindowTests(unittest.TestCase):
    def test_overlay_window_places_on_screen(self):
        from dbd_overlay.overlay import OverlayWindow

        config = Config(anchor="bottom-left", margin=20)
        window = OverlayWindow(OverlayState(), config)
        screen = APP.primaryScreen()
        window.apply_config(screen)
        geometry = screen.geometry()
        self.assertEqual(window.x(), geometry.x() + 20)
        self.assertEqual(window.y(), geometry.y() + geometry.height() - window.height() - 20)
        window.close()

    def test_settings_change_and_reset(self):
        from dbd_overlay.settings import SettingsWindow

        config = Config()
        changes = []
        window = SettingsWindow(config, ["DP-1", "DP-2"], changes.append, lambda: None)

        window.monitor_combo.setCurrentIndex(2)
        window.scale_row.slider.setValue(150)
        window._anchor_buttons["bottom-left"].setChecked(True)
        window.hex_entry.setText("#112233")
        window.numbers_check.setChecked(False)

        self.assertEqual(config.output, "DP-2")
        self.assertEqual(config.scale, 1.5)
        self.assertEqual(config.anchor, "bottom-left")
        self.assertEqual(config.accent, "#112233")
        self.assertFalse(config.show_numbers)
        self.assertEqual(changes, ["output", "scale", "anchor", "accent", "show_numbers"])

        window.reset()
        self.assertEqual(config, Config())
        self.assertEqual(changes[-1], "reset")
        window.close()


if __name__ == "__main__":
    unittest.main()
