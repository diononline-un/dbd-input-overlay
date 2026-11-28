import unittest

from dbd_overlay.inputs import InputBackendError, pick_backend


class PickBackendTests(unittest.TestCase):
    def test_explicit_choice_wins(self):
        self.assertEqual(pick_backend("pynput", "linux", True, True, True), "pynput")
        self.assertEqual(pick_backend("evdev", "linux", True, False, True), "evdev")

    def test_linux_prefers_evdev_with_devices(self):
        self.assertEqual(pick_backend("auto", "linux", True, True, True), "evdev")

    def test_linux_falls_back_to_pynput_on_x11(self):
        self.assertEqual(pick_backend("auto", "linux", True, False, True), "pynput")
        self.assertEqual(pick_backend("auto", "linux", False, False, True), "pynput")

    def test_linux_keeps_evdev_when_nothing_else_works(self):
        # evdev rescans devices, so it can still pick them up later.
        self.assertEqual(pick_backend("auto", "linux", True, False, False), "evdev")

    def test_linux_without_any_backend(self):
        with self.assertRaises(InputBackendError):
            pick_backend("auto", "linux", False, False, False)

    def test_windows_and_macos_use_pynput(self):
        self.assertEqual(pick_backend("auto", "win32", False, False, True), "pynput")
        self.assertEqual(pick_backend("auto", "darwin", False, False, True), "pynput")

    def test_unknown_backend(self):
        with self.assertRaises(InputBackendError):
            pick_backend("raw", "linux", True, True, True)


if __name__ == "__main__":
    unittest.main()
