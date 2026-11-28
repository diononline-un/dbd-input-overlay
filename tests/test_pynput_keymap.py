import unittest
from types import SimpleNamespace

from dbd_overlay.inputs.pynput_keymap import MotionTracker, button_name, key_name


def keycode(vk=None, char=None, scan=None):
    return SimpleNamespace(vk=vk, char=char, _scan=scan)


def special(name, vk=None):
    return SimpleNamespace(name=name, value=keycode(vk=vk))


class KeyNameTests(unittest.TestCase):
    def test_special_keys(self):
        self.assertEqual(key_name(special("space"), "linux"), "SPACE")
        self.assertEqual(key_name(special("shift"), "win32"), "SHIFT_L")
        self.assertEqual(key_name(special("shift_r"), "darwin"), "SHIFT_R")

    def test_windows_scan_code_is_layout_independent(self):
        # AZERTY: the physical W key types "z" and has VK_Z, but scan code 0x11.
        self.assertEqual(key_name(keycode(vk=0x5A, char="z", scan=0x11), "win32"), "W")

    def test_windows_vk_fallback(self):
        self.assertEqual(key_name(keycode(vk=0x41), "win32"), "A")
        self.assertEqual(key_name(keycode(vk=0x35), "win32"), "5")

    def test_macos_virtual_keys(self):
        self.assertEqual(key_name(keycode(vk=13, char="w"), "darwin"), "W")
        self.assertEqual(key_name(keycode(vk=23, char="5"), "darwin"), "5")

    def test_char_fallback_ignores_case(self):
        self.assertEqual(key_name(keycode(char="D"), "linux"), "D")
        self.assertEqual(key_name(keycode(char="e"), "linux"), "E")

    def test_unmapped(self):
        self.assertIsNone(key_name(keycode(char="q"), "linux"))
        self.assertIsNone(key_name(special("ctrl"), "linux"))


class ButtonNameTests(unittest.TestCase):
    def test_buttons(self):
        for name, expected in (
            ("left", "M1"),
            ("right", "M2"),
            ("middle", "M3"),
            ("x1", "M4"),
            ("x2", "M5"),
            ("button8", "M4"),
            ("button9", "M5"),
        ):
            with self.subTest(name=name):
                self.assertEqual(button_name(SimpleNamespace(name=name)), expected)
        self.assertIsNone(button_name(SimpleNamespace(name="unknown")))


class MotionTrackerTests(unittest.TestCase):
    def test_first_position_has_no_delta(self):
        self.assertIsNone(MotionTracker().update(10, 10))

    def test_relative_motion(self):
        tracker = MotionTracker()
        tracker.update(100, 100)
        self.assertEqual(tracker.update(104, 97), (4, -3))

    def test_large_jump_is_a_warp(self):
        tracker = MotionTracker(max_jump=50)
        tracker.update(0, 0)
        self.assertIsNone(tracker.update(500, 0))
        self.assertEqual(tracker.update(510, 0), (10, 0))

    def test_no_motion(self):
        tracker = MotionTracker()
        tracker.update(5, 5)
        self.assertIsNone(tracker.update(5, 5))


if __name__ == "__main__":
    unittest.main()
