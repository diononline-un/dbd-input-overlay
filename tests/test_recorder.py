import array
import tempfile
import unittest
from pathlib import Path

from dbd_overlay.recorder import (
    AutoRecordEngine,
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

        snap = state.snapshot(now=119.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertFalse(snap.running)
        self.assertFalse(snap.idle_pulsing)

        snap = state.snapshot(now=121.1, warn_minutes=10, idle_remind_seconds=120)
        self.assertTrue(snap.idle_pulsing)
        self.assertGreater(snap.pulse, 0.9)

        # In auto_mode, idle lobby waiting does not trigger the manual NO REC alarm pulse.
        auto_idle = state.snapshot(
            now=300.0, warn_minutes=10, idle_remind_seconds=120, auto_mode=True
        )
        self.assertFalse(auto_idle.idle_pulsing)
        self.assertTrue(auto_idle.auto_mode)

        self.assertEqual(state.handle_hotkey("F4", True), "start")
        state.handle_hotkey("F4", False)
        state.mark_started(now=200.0)

        under = state.snapshot(now=799.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertTrue(under.running)
        self.assertFalse(under.over_warn)

        over = state.snapshot(now=800.0, warn_minutes=10, idle_remind_seconds=120)
        self.assertTrue(over.running)
        self.assertTrue(over.over_warn)

        self.assertEqual(state.handle_hotkey("F4", True), "stop")
        state.handle_hotkey("F4", False)
        state.mark_stopped(now=900.0)

        after_stop = state.snapshot(now=960.0, warn_minutes=10, idle_remind_seconds=120)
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

    def test_auto_record_engine_full_match_and_manual_early_start(self):
        eng = AutoRecordEngine()
        recording = False

        # 1. Boot silence before menu audio is ignored.
        for _ in range(20):
            self.assertIsNone(eng.step(-96.0, 0.5, recording=recording))

        # 2. Campfire + matchmaking lobby audio (-38 dBFS), plus 2.0s pre-lobby join gap.
        for _ in range(10):
            self.assertIsNone(eng.step(-38.0, 0.5, recording=recording, start_mode="loadscreen"))
        for _ in range(4):  # 2.0s pre-lobby silence: ignored in loadscreen mode
            self.assertIsNone(eng.step(-96.0, 0.5, recording=recording, start_mode="loadscreen"))
        for _ in range(20):
            self.assertIsNone(eng.step(-36.0, 0.5, recording=recording, start_mode="loadscreen"))

        # 3. Match loading screen (20s of -96 dBFS): triggers "start" at 6.0s in loadscreen mode.
        actions = []
        for _ in range(40):
            act = eng.step(-96.0, 0.5, recording=recording, start_mode="loadscreen")
            if act == "start":
                recording = True
                actions.append(act)
            elif act is not None:
                actions.append(act)
        self.assertEqual(actions, ["start"])
        self.assertTrue(recording)

        # 4. Trial + Spectate + Endgame Scoreboard (60s at -28 dBFS): arms stop, never stops.
        for _ in range(120):
            self.assertIsNone(eng.step(-28.0, 0.5, recording=recording))
        self.assertTrue(eng.stop_armed)

        # 5. Alt-Tab with Mute-on-Focus-Loss ignored when ignore_silence=True.
        for _ in range(10):
            self.assertIsNone(
                eng.step(-96.0, 0.5, recording=recording, ignore_silence=True)
            )

        # 6. Leave Endgame Lobby -> 3.25s unload silence triggers "stop" at 2.5s.
        stop_at = None
        for idx in range(7):
            act = eng.step(-96.0, 0.5, recording=recording)
            if act == "stop":
                recording = False
                stop_at = (idx + 1) * 0.5
        self.assertEqual(stop_at, 2.5)
        self.assertFalse(recording)

        # 7. Manual F4 early start in next lobby survives 20s loadscreen without stopping,
        #    then still auto-stops when leaving after the match!
        for _ in range(10):
            eng.step(-39.0, 0.5, recording=False)
        recording = True
        eng.on_manual_toggle(True)
        for _ in range(30):  # Offerings / lobby while already recording
            self.assertIsNone(eng.step(-37.0, 0.5, recording=recording))
        for _ in range(40):  # 20s match loadscreen: must NOT stop manual recording!
            self.assertIsNone(eng.step(-96.0, 0.5, recording=recording))
        self.assertTrue(eng.passed_loadscreen)
        for _ in range(50):  # 25s trial audio arms stop
            self.assertIsNone(eng.step(-27.0, 0.5, recording=recording))
        for _ in range(5):  # 2.5s unload silence auto-stops
            act = eng.step(-96.0, 0.5, recording=recording)
            if act == "stop":
                recording = False
        self.assertFalse(recording)

        # 8. In prelobby mode, the 2.0s pre-lobby join silence starts recording immediately,
        #    survives the 20s match loadscreen, and stops only after post-match unload!
        for _ in range(12):  # 3.0s menu audio at 0.25s step
            self.assertIsNone(eng.step(-38.0, 0.25, recording=recording, start_mode="prelobby"))
        pre_starts = []
        for _ in range(8):  # 2.0s pre-lobby join silence at 0.25s step
            act = eng.step(-96.0, 0.25, recording=recording, start_mode="prelobby")
            if act == "start":
                recording = True
                pre_starts.append(act)
        self.assertEqual(pre_starts, ["start"])
        self.assertFalse(eng.passed_loadscreen)
        for _ in range(40):  # 10s pre-lobby chat & offerings
            self.assertIsNone(eng.step(-37.0, 0.25, recording=recording, start_mode="prelobby"))
        for _ in range(80):  # 20s match loadscreen sets passed_loadscreen, does NOT stop!
            self.assertIsNone(eng.step(-96.0, 0.25, recording=recording, start_mode="prelobby"))
        self.assertTrue(eng.passed_loadscreen)
        for _ in range(100):  # 25s trial audio arms stop
            self.assertIsNone(eng.step(-26.0, 0.25, recording=recording, start_mode="prelobby"))
        self.assertTrue(eng.stop_armed)
        for _ in range(11):  # 2.75s unload silence auto-stops
            act = eng.step(-96.0, 0.25, recording=recording, start_mode="prelobby")
            if act == "stop":
                recording = False
        self.assertFalse(recording)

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

    def test_trial_spawn_and_lobby_return_phases_fire_even_without_recording(self):
        eng = AutoRecordEngine()

        # 3.0s menu audio
        for _ in range(12):
            eng.step(-38.0, 0.25, recording=False)
            self.assertIsNone(eng.pop_phase())

        # 25.0s silent loading screen: passed_loadscreen becomes True at 6.0s,
        # but "trial_spawn" MUST NOT fire while screen is still black!
        for _ in range(100):
            eng.step(-96.0, 0.25, recording=False)
            self.assertIsNone(eng.pop_phase())
        self.assertTrue(eng.passed_loadscreen)

        # First active audio tick after loadscreen = camera pan with map banner!
        eng.step(-30.0, 0.25, recording=False)
        self.assertEqual(eng.pop_phase(), "trial_spawn")

        # Subsequent active trial audio ticks do not re-emit trial_spawn
        for _ in range(60):  # 15s trial audio (>= 10s arms lobby_return)
            eng.step(-28.0, 0.25, recording=False)
            self.assertIsNone(eng.pop_phase())

        # 2.5s post-trial unload silence emits "lobby_return" even with recording=False!
        phases = []
        for _ in range(11):
            eng.step(-96.0, 0.25, recording=False)
            ph = eng.pop_phase()
            if ph is not None:
                phases.append(ph)
        self.assertEqual(phases, ["lobby_return"])


if __name__ == "__main__":
    unittest.main()
