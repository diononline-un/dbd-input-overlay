import unittest
from pathlib import Path

from dbd_overlay.system import choose_qt_platform, default_config_path, is_wayland_session


class ConfigPathTests(unittest.TestCase):
    def test_windows_uses_appdata(self):
        path = default_config_path("win32", {"APPDATA": r"C:\Users\me\AppData\Roaming"}, Path("/home/me"))
        self.assertEqual(path, Path(r"C:\Users\me\AppData\Roaming") / "dbd-input-overlay" / "config.toml")

    def test_windows_without_appdata(self):
        path = default_config_path("win32", {}, Path("/home/me"))
        self.assertEqual(path, Path("/home/me/AppData/Roaming/dbd-input-overlay/config.toml"))

    def test_macos_uses_application_support(self):
        path = default_config_path("darwin", {}, Path("/Users/me"))
        self.assertEqual(path, Path("/Users/me/Library/Application Support/dbd-input-overlay/config.toml"))

    def test_linux_respects_xdg(self):
        path = default_config_path("linux", {"XDG_CONFIG_HOME": "/tmp/cfg"}, Path("/home/me"))
        self.assertEqual(path, Path("/tmp/cfg/dbd-input-overlay/config.toml"))

    def test_linux_default(self):
        path = default_config_path("linux", {}, Path("/home/me"))
        self.assertEqual(path, Path("/home/me/.config/dbd-input-overlay/config.toml"))


class QtPlatformTests(unittest.TestCase):
    def test_wayland_with_xwayland_uses_xcb(self):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
        self.assertEqual(choose_qt_platform("linux", env), "xcb")

    def test_native_wayland_flag(self):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
        self.assertIsNone(choose_qt_platform("linux", env, native_wayland=True))

    def test_user_choice_wins(self):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "QT_QPA_PLATFORM": "wayland"}
        self.assertIsNone(choose_qt_platform("linux", env))

    def test_wayland_without_xwayland(self):
        self.assertIsNone(choose_qt_platform("linux", {"WAYLAND_DISPLAY": "wayland-0"}))

    def test_x11_session_untouched(self):
        self.assertIsNone(choose_qt_platform("linux", {"DISPLAY": ":0"}))

    def test_other_platforms_untouched(self):
        env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
        self.assertIsNone(choose_qt_platform("win32", env))
        self.assertIsNone(choose_qt_platform("darwin", env))

    def test_session_type_detection(self):
        self.assertTrue(is_wayland_session({"XDG_SESSION_TYPE": "wayland"}))
        self.assertFalse(is_wayland_session({"XDG_SESSION_TYPE": "x11"}))


if __name__ == "__main__":
    unittest.main()
