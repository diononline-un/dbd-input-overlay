import tempfile
import unittest
from pathlib import Path

from dbd_overlay.config import Config, load_config, resolve_default_config_path, save_config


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

    def test_resolve_default_config_migrates_legacy_dir_non_destructively(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            old_dir = home / ".config" / "dbd-input-overlay"
            old_dir.mkdir(parents=True)
            (old_dir / "config.toml").write_text('output = "DP-1"\nmaster_scale = 1.15\n', encoding="utf-8")
            (old_dir / "upload.env").write_text('DBD_RCLONE_REMOTE="gdrive:DBD"\n', encoding="utf-8")

            resolved = resolve_default_config_path(home=home)
            self.assertEqual(resolved, home / ".config" / "entity-tracker-hud" / "config.toml")
            self.assertTrue(resolved.is_file())
            self.assertTrue((old_dir / "config.toml").is_file())
            self.assertTrue((home / ".config" / "entity-tracker-hud" / "upload.env").is_file())
            self.assertEqual(load_config(resolved).output, "DP-1")
            self.assertEqual(load_config(resolved).master_scale, 1.15)

    def test_values_are_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text("scale = 99\npanel_alpha = -1\nmargin = -5\n", encoding="utf-8")

            cfg = load_config(path)

            self.assertEqual(cfg.scale, 2.0)
            self.assertEqual(cfg.panel_alpha, 0.0)
            self.assertEqual(cfg.margin, 0)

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
                master_scale=1.15,
                anchor="bottom-center",
                scale=1.15,
                margin=24,
                pos_x=0.25,
                pos_y=0.75,
                panel_alpha=0.42,
                accent="#33aa88",
                font="Noto Sans",
                show_numbers=False,
                show_mouse=True,
                mouse_device="YJX",
                show_history=True,
                history_anchor="bottom-left",
                history_scale=1.35,
                history_margin=20,
                history_limit=30,
                history_palette="mono",
                history_header=True,
                show_chase=True,
                chase_anchor="bottom-right",
                chase_scale=1.2,
                chase_margin=12,
                chase_limit=8,
                chase_stats=False,
                chase_toggle_key="F5",
                chase_cancel_key="F6",
                chase_reset_key="F7",
                show_recording=True,
                record_anchor="top-center",
                record_scale=1.3,
                record_margin=18,
                record_toggle_key="F8",
                record_warn_minutes=12,
                record_idle_remind_sec=180,
                record_min_seconds=240,
                record_mic="default_input",
                record_auto_audio=True,
                record_auto_start="loadscreen",
                show_map=True,
                map_anchor="bottom-left",
                map_scale=1.25,
                map_margin=22,
                map_pos_x=0.82,
                map_pos_y=0.74,
                map_picker_key="F6",
                map_auto_detect=False,
                map_custom_variants=False,
            )

            save_config(path, cfg)
            loaded = load_config(path)

            self.assertEqual(loaded, cfg)

    def test_history_fields_are_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                'history_anchor = "nowhere"\nhistory_palette = "neon"\n'
                "history_limit = 999\nhistory_scale = 0.1\n"
                'chase_anchor = "diagonal"\nchase_toggle_key = "F99"\nchase_limit = 99\n'
                'record_anchor = "diagonal"\nrecord_toggle_key = "F0"\n'
                "record_warn_minutes = 999\nrecord_idle_remind_sec = 2\n"
                "record_min_minutes = 2.5\n"
                'map_anchor = "diagonal"\nmap_picker_key = "F99"\nmap_scale = 5.0\n',
                encoding="utf-8",
            )

            cfg = load_config(path)

            self.assertEqual(cfg.history_anchor, "top-left")
            self.assertEqual(cfg.history_palette, "website")
            self.assertEqual(cfg.history_limit, 45)
            self.assertEqual(cfg.history_scale, 0.6)
            self.assertEqual(cfg.chase_anchor, "top-right")
            self.assertEqual(cfg.chase_toggle_key, "F1")
            self.assertEqual(cfg.chase_limit, 15)
            self.assertEqual(cfg.record_anchor, "top-right")
            self.assertEqual(cfg.record_toggle_key, "F4")
            self.assertEqual(cfg.record_warn_minutes, 60)
            self.assertEqual(cfg.record_idle_remind_sec, 15)
            self.assertEqual(cfg.record_min_seconds, 150)
            self.assertEqual(cfg.map_anchor, "bottom-right")
            self.assertEqual(cfg.map_picker_key, "F5")
            self.assertEqual(cfg.map_scale, 2.0)


if __name__ == "__main__":
    unittest.main()
