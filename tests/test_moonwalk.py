import time
import unittest

from evdev import ecodes

from dbd_overlay.moonwalk import Moonwalk
from dbd_overlay.state import OverlayState


class Recorder:
    def __init__(self):
        self.events = []

    def key(self, code, value):
        self.events.append((code, value))

    def move(self, dx):
        self.events.append(("rel", dx))


class Scheduler:
    def __init__(self):
        self.pending = []

    def __call__(self, delay, callback):
        self.pending.append((delay, callback))
        return None

    def fire(self):
        due, self.pending = self.pending, []
        for _, callback in due:
            callback()


class MoonwalkTests(unittest.TestCase):
    def setUp(self):
        self.state = OverlayState()
        self.out = Recorder()
        self.scheduler = Scheduler()
        self.macro = Moonwalk(
            self.state,
            mode="hold",
            suppress_w=True,
            overlap_ms=40,
            sink=self.out,
            schedule=self.scheduler,
        )
        self.out.events.clear()  # Aufraeum-Events aus __init__

    def tearDown(self):
        self.macro.close()

    def combo(self):
        self.state.press_key("W")
        self.state.press_button("M4")
        self.state.press_button("M5")

    def test_needs_w_to_engage(self):
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        self.assertEqual(self.out.events, [])
        self.assertFalse(self.macro.started)

    def test_single_side_button_does_nothing(self):
        self.combo()
        self.state.release_button("M5")
        self.macro.tick()
        self.assertEqual(self.out.events, [])

    def test_turn_in_then_hold(self):
        self.combo()
        self.macro.tick()
        self.assertEqual(
            self.out.events,
            [(ecodes.KEY_W, 1), (ecodes.KEY_W, 0), (ecodes.KEY_D, 1), (ecodes.KEY_A, 1)],
        )
        self.assertEqual(len(self.scheduler.pending), 1)
        delay, _ = self.scheduler.pending[0]
        self.assertTrue(0.032 <= delay <= 0.048, delay)

        self.scheduler.fire()
        self.assertEqual(self.out.events[-1], (ecodes.KEY_A, 0))
        self.assertTrue(self.macro.started)
        self.assertFalse(self.macro.tap_active)

    def test_release_restores_straight_run(self):
        self.combo()
        self.macro.tick()
        self.scheduler.fire()
        self.state.release_button("M4")
        self.macro.tick()
        self.assertEqual(
            self.out.events[-3:],
            [(ecodes.KEY_A, 0), (ecodes.KEY_D, 0), (ecodes.KEY_W, 1)],
        )
        self.assertFalse(self.macro.started)

    def test_release_during_tap_closes_both(self):
        self.combo()
        self.macro.tick()
        self.state.release_button("M4")
        self.macro.tick()
        self.assertEqual(self.out.events[-3:], [(ecodes.KEY_A, 0), (ecodes.KEY_D, 0), (ecodes.KEY_W, 1)])
        self.assertFalse(self.macro.tap_active)
        self.assertFalse(self.macro.started)

    def test_no_w_repress_when_w_released_meanwhile(self):
        self.combo()
        self.macro.tick()
        self.scheduler.fire()
        self.state.release_key("W")
        self.state.release_button("M5")
        self.macro.tick()
        self.assertEqual(self.out.events[-1], (ecodes.KEY_D, 0))

    def test_retrigger_after_release(self):
        self.combo()
        self.macro.tick()
        self.scheduler.fire()
        self.state.release_button("M4")
        self.state.release_button("M5")
        self.macro.tick()
        self.out.events.clear()
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        self.assertEqual(
            self.out.events,
            [(ecodes.KEY_W, 1), (ecodes.KEY_W, 0), (ecodes.KEY_D, 1), (ecodes.KEY_A, 1)],
        )

    def test_rejects_equal_keys(self):
        with self.assertRaises(ValueError):
            Moonwalk(self.state, hold="d", tap="d", sink=self.out)

    def test_jitter_stays_in_range_and_varies(self):
        self.macro.jitter = 0.2
        durations = [self.macro.tap_duration() for _ in range(30)]
        self.assertTrue(all(0.032 <= d <= 0.048 for d in durations), durations)
        self.assertGreater(len(set(durations)), 1)

    def test_without_jitter_duration_is_fixed(self):
        self.macro.jitter = 0.0
        self.assertEqual(self.macro.tap_duration(), 0.04)

    def test_mirrors_state_for_overlay(self):
        self.combo()
        self.macro.tick()
        self.assertTrue(self.state.is_active("D"))
        self.assertTrue(self.state.is_active("A"))
        self.scheduler.fire()
        self.assertTrue(self.state.is_active("D"))
        self.assertFalse(self.state.is_active("A"))


class EnterModeTests(unittest.TestCase):
    """Default: WASD-Eindreher, dann A/D-Wechsel. W wird nur fuer den Eindreher ausgeblendet."""

    def setUp(self):
        self.state = OverlayState()
        self.out = Recorder()
        self.macro = Moonwalk(
            self.state,
            pulse_ms=20,
            gap_ms=2,
            turn_ms=15,
            jitter=0.0,
            sink=self.out,
        )
        self.out.events.clear()

    def tearDown(self):
        self.macro.close()

    def engage(self, run=0.15):
        self.state.press_key("W")
        self.state.press_key("SHIFT_L")
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        time.sleep(run)
        self.running = list(self.out.events)
        self.state.release_button("M5")
        self.macro.tick()

    def test_hides_w_then_rotates_through_wasd(self):
        self.engage(0.12)
        head = self.running[:8]
        self.assertEqual(
            head,
            [
                (ecodes.KEY_W, 1),
                (ecodes.KEY_W, 0),
                (ecodes.KEY_A, 1),
                (ecodes.KEY_S, 1),
                (ecodes.KEY_A, 0),
                (ecodes.KEY_D, 1),
                (ecodes.KEY_S, 0),
                (ecodes.KEY_D, 0),
            ],
            head,
        )

    def test_alternates_after_the_turn(self):
        self.engage(0.2)
        later = [code for code, _ in self.running[8:]]
        self.assertIn(ecodes.KEY_A, later)
        self.assertIn(ecodes.KEY_D, later)

    def test_never_touches_shift(self):
        self.engage()
        self.assertNotIn(ecodes.KEY_LEFTSHIFT, {code for code, _ in self.out.events})

    def test_release_restores_w_and_leaves_nothing_down(self):
        self.engage()
        pressed = set()
        for code, value in self.out.events:
            pressed.add(code) if value else pressed.discard(code)
        self.assertIn(ecodes.KEY_W, pressed)  # W gehoert wieder dem Spieler
        self.assertEqual(pressed - {ecodes.KEY_W}, set())
        self.assertFalse(self.macro.started)

    def test_turn_can_be_disabled(self):
        macro = Moonwalk(self.state, turn="", pulse_ms=20, gap_ms=2, jitter=0.0, sink=self.out)
        self.out.events.clear()
        try:
            self.state.press_key("W")
            self.state.press_button("M4")
            self.state.press_button("M5")
            macro.tick()
            time.sleep(0.05)
            macro.tick()
        finally:
            macro.close()
        self.assertNotIn(ecodes.KEY_W, {code for code, _ in self.out.events})
        self.assertNotIn(ecodes.KEY_S, {code for code, _ in self.out.events})

    def test_camera_turn_is_injected_in_chunks(self):
        macro = Moonwalk(
            self.state,
            spin=400,
            spin_ms=0,
            turn="",
            jitter=0.0,
            pulse_ms=20,
            gap_ms=2,
            sink=self.out,
        )
        self.out.events.clear()
        try:
            self.state.press_key("W")
            self.state.press_button("M4")
            self.state.press_button("M5")
            macro.tick()
            time.sleep(0.05)
            macro.tick()
        finally:
            macro.close()
        rels = [value for kind, value in self.out.events if kind == "rel"]
        self.assertEqual(len(rels), 8)
        self.assertEqual(sum(rels), 400)
        self.assertTrue(all(isinstance(value, int) for value in rels))

    def test_no_camera_turn_when_spin_is_zero(self):
        self.engage(0.05)
        self.assertNotIn("rel", [kind for kind, _ in self.out.events])

    def test_nothing_without_w(self):
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        time.sleep(0.03)
        self.assertEqual(self.out.events, [])


class LatchModeTests(unittest.TestCase):
    """Latch auf hold: einmal triggern, Strafe bleibt liegen, Spieler beendet es."""

    def setUp(self):
        self.state = OverlayState()
        self.out = Recorder()
        self.scheduler = Scheduler()
        self.macro = Moonwalk(
            self.state,
            mode="hold",
            latch=True,
            suppress_w=False,
            overlap_ms=20,
            turn="",
            jitter=0.0,
            sink=self.out,
            schedule=self.scheduler,
        )
        self.out.events.clear()

    def tearDown(self):
        self.macro.close()

    def trigger(self):
        self.state.press_key("W")
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        self.scheduler.fire()

    def test_strafe_stays_after_combo_release(self):
        self.trigger()
        self.state.release_button("M4")
        self.state.release_button("M5")
        self.macro.tick()
        self.assertTrue(self.macro.started)
        self.assertTrue(self.state.is_active("D"))
        self.assertEqual(self.out.events[-1], (ecodes.KEY_A, 0))
        self.assertFalse(self.state.is_active("A"))

    def test_never_alternates(self):
        self.trigger()
        self.state.release_button("M4")
        self.state.release_button("M5")
        self.macro.tick()
        time.sleep(0.1)
        self.macro.tick()
        # keine A/D-Wechsel nach dem Eindreher, nur einmal D unten und A wieder hoch
        self.assertEqual(
            [code for code, value in self.out.events if value],
            [ecodes.KEY_D, ecodes.KEY_A],
        )
        self.assertEqual(self.out.events[-1], (ecodes.KEY_A, 0))

    def test_player_a_stops_it(self):
        self.trigger()
        self.state.press_key("A")
        self.macro.tick()
        self.assertFalse(self.macro.started)
        self.assertFalse(self.state.is_active("D"))

    def test_player_d_stops_it(self):
        self.trigger()
        self.state.press_key("D")
        self.macro.tick()
        self.assertFalse(self.macro.started)

    def test_releasing_w_stops_it(self):
        self.trigger()
        self.state.release_key("W")
        self.macro.tick()
        self.assertFalse(self.macro.started)

    def test_combo_again_stops_it(self):
        self.trigger()
        self.state.release_button("M4")
        self.state.release_button("M5")
        self.macro.tick()
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        self.assertFalse(self.macro.started)

    def test_own_injection_does_not_stop_it(self):
        self.trigger()
        self.macro.tick()
        self.assertTrue(self.macro.started)

    def test_without_latch_release_stops(self):
        macro = Moonwalk(
            self.state,
            mode="hold",
            latch=False,
            overlap_ms=20,
            jitter=0.0,
            sink=self.out,
            schedule=self.scheduler,
        )
        try:
            self.trigger()
            self.state.release_button("M4")
            macro.tick()
            self.assertFalse(macro.started)
        finally:
            macro.close()

    def test_stop_leaves_nothing_down(self):
        self.trigger()
        self.state.press_key("A")
        self.macro.tick()
        pressed = set()
        for code, value in self.out.events:
            pressed.add(code) if value else pressed.discard(code)
        self.assertEqual(pressed, set())


class SpamModeTests(unittest.TestCase):
    def setUp(self):
        self.state = OverlayState()
        self.out = Recorder()
        self.macro = Moonwalk(
            self.state,
            mode="spam",
            suppress_w=True,
            pulse_ms=20,
            gap_ms=2,
            jitter=0.0,
            sink=self.out,
        )
        self.out.events.clear()

    def tearDown(self):
        self.macro.close()

    def engage(self):
        self.state.press_key("W")
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        time.sleep(0.12)
        self.running = list(self.out.events)
        self.state.release_button("M5")
        self.macro.tick()

    def test_alternates_a_and_d(self):
        self.engage()
        codes = [code for code, _ in self.running]
        self.assertEqual(codes[:2], [ecodes.KEY_W, ecodes.KEY_W])
        pulses = self.running[2:]
        pairs = len(pulses) // 2
        self.assertGreaterEqual(pairs, 2)
        for index in range(pairs):
            down, up = pulses[index * 2], pulses[index * 2 + 1]
            expected = ecodes.KEY_A if index % 2 == 0 else ecodes.KEY_D
            self.assertEqual((down[0], down[1]), (expected, 1), pulses)
            self.assertEqual((up[0], up[1]), (expected, 0), pulses)

    def test_release_leaves_no_key_down(self):
        self.engage()
        pressed = set()
        for code, value in self.out.events:
            pressed.add(code) if value else pressed.discard(code)
        self.assertEqual(pressed, {ecodes.KEY_W})
        self.assertEqual(self.out.events[-1], (ecodes.KEY_W, 1))
        self.assertFalse(self.macro.started)
        self.assertIsNone(self.macro._thread)

    def test_spam_needs_w(self):
        self.state.press_button("M4")
        self.state.press_button("M5")
        self.macro.tick()
        time.sleep(0.03)
        self.assertEqual(self.out.events, [])

    def test_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            Moonwalk(self.state, mode="dance", sink=self.out)


if __name__ == "__main__":
    unittest.main()
