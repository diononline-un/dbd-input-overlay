import unittest

from dbd_overlay.chase import ChaseState, format_duration


class ChaseTests(unittest.TestCase):
    def test_format_duration_handles_rounding_rollover(self):
        self.assertEqual(format_duration(0.0), "0:00.0")
        self.assertEqual(format_duration(8.44), "0:08.4")
        self.assertEqual(format_duration(59.96), "1:00.0")
        self.assertEqual(format_duration(74.5), "1:14.5")

    def test_toggle_cancel_and_reset_flow(self):
        state = ChaseState()

        self.assertEqual(state.handle_hotkey("F1", True, now=10.0), "start")
        self.assertTrue(state.snapshot(now=15.0).running)
        self.assertAlmostEqual(state.snapshot(now=15.0).elapsed, 5.0)
        state.handle_hotkey("F1", False)

        self.assertEqual(state.handle_hotkey("F1", True, now=32.4), "stop")
        state.handle_hotkey("F1", False)
        snap = state.snapshot(now=33.0)
        self.assertFalse(snap.running)
        self.assertEqual(snap.count, 1)
        self.assertAlmostEqual(snap.chases[0], 22.4)

        state.handle_hotkey("F1", True, now=40.0)
        state.handle_hotkey("F1", False)
        self.assertEqual(state.handle_hotkey("F2", True, now=44.0), "cancel")
        state.handle_hotkey("F2", False)
        self.assertFalse(state.snapshot(now=45.0).running)
        self.assertEqual(state.snapshot(now=45.0).count, 1)

        self.assertEqual(state.handle_hotkey("F3", True, now=50.0), "reset")
        state.handle_hotkey("F3", False)
        self.assertEqual(state.snapshot(now=50.0).count, 0)
        self.assertEqual(state.snapshot(now=50.0).last_duration, 0.0)

    def test_deduplicates_multi_node_keyboards_and_ignores_ctrl_alt(self):
        state = ChaseState()

        self.assertEqual(state.handle_hotkey("F1", True, source="kbd0", now=1.0), "start")
        self.assertIsNone(state.handle_hotkey("F1", True, source="kbd1", now=1.01))
        state.handle_hotkey("F1", False, source="kbd0")
        self.assertIsNone(state.handle_hotkey("F1", True, source="kbd0", now=2.0))
        state.handle_hotkey("F1", False, source="kbd0")
        state.handle_hotkey("F1", False, source="kbd1")

        state.handle_modifier("CTRL_L", True, source="kbd0")
        self.assertIsNone(state.handle_hotkey("F1", True, source="kbd0", now=5.0))
        state.handle_hotkey("F1", False, source="kbd0")
        state.handle_modifier("CTRL_L", False, source="kbd0")

        self.assertEqual(state.handle_hotkey("F1", True, source="kbd0", now=6.0), "stop")


if __name__ == "__main__":
    unittest.main()
