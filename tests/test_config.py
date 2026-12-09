import tempfile
import unittest
from pathlib import Path

from dbd_overlay.config import Config, load_config, save_config


class ConfigTests(unittest.TestCase):
    def test_defaults_are_small_and_transparent(self):
        cfg = Config()

        self.assertTrue(cfg.show_numbers)
        self.assertTrue(cfg.show_mouse)
        self.assertGreaterEqual(cfg.scale, 0.8)
        self.assertLessEqual(cfg.panel_alpha, 0.4)
        self.assertEqual(cfg.anchor, "top-right")

    def test_load_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                'output = "DP-2"\nscale = 1.2\npanel_alpha = 0.25\n'
                'accent = "#ff0000"\nshow_numbers = false\n',
                encoding="utf-8",
            )

            cfg = load_config(path)

            self.assertEqual(cfg.output, "DP-2")
            self.assertEqual(cfg.scale, 1.2)
            self.assertEqual(cfg.panel_alpha, 0.25)
            self.assertEqual(cfg.accent, "#ff0000")
            self.assertFalse(cfg.show_numbers)

    def test_missing_file_uses_defaults(self):
        cfg = load_config(Path("/nonexistent/dbd-overlay/config.toml"))

        self.assertEqual(cfg, Config())

    def test_values_are_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text("scale = 99\npanel_alpha = -1\nmargin = -5\n", encoding="utf-8")

            cfg = load_config(path)

            self.assertEqual(cfg.scale, 2.0)
            self.assertEqual(cfg.panel_alpha, 0.0)
            self.assertEqual(cfg.margin, 0)

    def test_moonwalk_roundtrip_and_clamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            cfg = Config(
                moonwalk=True,
                moonwalk_hold="a",
                moonwalk_tap="d",
                moonwalk_overlap_ms=45,
                moonwalk_jitter=0.3,
                moonwalk_mode="spam",
                moonwalk_suppress_w=True,
            )
            save_config(path, cfg)
            loaded = load_config(path)
            self.assertEqual(
                (
                    loaded.moonwalk,
                    loaded.moonwalk_hold,
                    loaded.moonwalk_tap,
                    loaded.moonwalk_overlap_ms,
                    loaded.moonwalk_jitter,
                    loaded.moonwalk_mode,
                    loaded.moonwalk_suppress_w,
                ),
                (True, "a", "d", 45, 0.3, "spam", True),
            )

            path.write_text(
                'moonwalk_hold = "x"\nmoonwalk_overlap_ms = 5000\nmoonwalk_jitter = 5.0\n'
                'moonwalk_mode = "dance"\n',
                encoding="utf-8",
            )
            clamped = load_config(path)
            self.assertEqual(clamped.moonwalk_hold, "d")
            self.assertEqual(clamped.moonwalk_overlap_ms, 400)
            self.assertEqual(clamped.moonwalk_jitter, 0.9)
            self.assertEqual(clamped.moonwalk_mode, "hold")
            self.assertTrue(clamped.moonwalk_latch)

    def test_invalid_anchor_falls_back_to_top_right(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text('anchor = "diagonal"\n', encoding="utf-8")

            cfg = load_config(path)

            self.assertEqual(cfg.anchor, "top-right")

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "config.toml"
            cfg = Config(
                output="DP-2",
                anchor="bottom-center",
                scale=1.15,
                margin=24,
                panel_alpha=0.42,
                accent="#33aa88",
                font="Noto Sans",
                show_numbers=False,
                show_mouse=True,
                mouse_device="YJX",
            )

            save_config(path, cfg)
            loaded = load_config(path)

            self.assertEqual(loaded, cfg)


if __name__ == "__main__":
    unittest.main()
