import array
import tempfile
import unittest
from pathlib import Path

from dbd_overlay.recorder import (
    RecordState,
    count_queued_uploads,
    format_clock,
    rms_dbfs_s16le,
)


class RecorderTests(unittest.TestCase):
    def test_format_clock_renders_mm_ss(self):
        self.assertEqual(format_clock(0), "00:00")
        self.assertEqual(format_clock(59.9), "00:59")
        self.assertEqual(format_clock(600), "10:00")
        self.assertEqual(format_clock(3905), "65:05")

    def test_over_warn_after_ten_minutes_and_idle_pulse_after_two_minutes(self):
        state = RecordState(now=0.0)

        # Before 2 minutes without recording: idle, no pulse.
        snap = state.snapshot(now=119.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertFalse(snap.running)
        self.assertFalse(snap.idle_pulsing)
        self.assertEqual(snap.pulse, 0.0)

        # At/after 2 minutes without recording: pulsing activates.
        snap = state.snapshot(now=121.1, warn_minutes=10, idle_remind_seconds=120)
        self.assertTrue(snap.idle_pulsing)
        self.assertGreater(snap.pulse, 0.9)

        # Start recording on F4: stops pulsing, <10 min is not over_warn.
        self.assertEqual(state.handle_hotkey("F4", True, now=200.0) if False else state.handle_hotkey("F4", True), "start")
        state.handle_hotkey("F4", False)
        state.mark_started(now=200.0)

        under = state.snapshot(now=799.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertTrue(under.running)
        self.assertFalse(under.over_warn)
        self.assertAlmostEqual(under.elapsed, 599.0)

        over = state.snapshot(now=800.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertTrue(over.running)
        self.assertTrue(over.over_warn)

        # Stop recording: resets 2-minute idle timer from stop timestamp.
        self.assertEqual(state.handle_hotkey("F4", True), "stop")
        state.handle_hotkey("F4", False)
        state.mark_stopped(now=900.0)

        after_stop = state.snapshot(now=960.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertFalse(after_stop.running)
        self.assertFalse(after_stop.idle_pulsing)

        overdue = state.snapshot(now=1025.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertTrue(overdue.idle_pulsing)

    def test_hotkey_deduplicates_keyboards_and_ignores_modifiers(self):
        state = RecordState(now=0.0)

        self.assertEqual(state.handle_hotkey("F4", True, source="kbd0"), "start")
        self.assertIsNone(state.handle_hotkey("F4", True, source="kbd1"))
        state.handle_hotkey("F4", False, source="kbd0")
        state.handle_hotkey("F4", False, source="kbd1")
        state.mark_started(now=1.0)

        state.handle_modifier("ALT_L", True, source="kbd0")
        self.assertIsNone(state.handle_hotkey("F4", True, source="kbd0"))
        state.handle_hotkey("F4", False, source="kbd0")
        state.handle_modifier("ALT_L", False, source="kbd0")

        self.assertEqual(state.handle_hotkey("F4", True, source="kbd0"), "stop")

    def test_count_queued_uploads_and_rms_dbfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            qdir = Path(tmp)
            (qdir / "DBD_2026-12-18_20-00-00.mp4").write_bytes(b"video")
            (qdir / ".partial.mp4").write_bytes(b"hidden")
            (qdir / "notes.txt").write_text("ignore", encoding="utf-8")
            self.assertEqual(count_queued_uploads(qdir), 1)

        silence = array.array("h", [0] * 400).tobytes()
        loud = array.array("h", [16384, -16384] * 200).tobytes()
        self.assertLessEqual(rms_dbfs_s16le(silence), -90.0)
        self.assertAlmostEqual(rms_dbfs_s16le(loud), -6.02, places=1)


if __name__ == "__main__":
    unittest.main()
