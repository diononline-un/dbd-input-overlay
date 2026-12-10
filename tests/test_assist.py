import queue
import unittest

from evdev import ecodes

from dbd_overlay.assist import KeyboardAssist, Shaper
from dbd_overlay.devices import InputReader


class Recorder:
    def __init__(self):
        self.events = []

    def key(self, code, value):
        self.events.append((code, value))


class BrokenSink:
    def key(self, code, value):
        raise OSError(5, "ydotoold weg")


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


class Event:
    def __init__(self, code, value, etype=ecodes.EV_KEY):
        self.type = etype
        self.code = code
        self.value = value


class FakeDevice:
    def __init__(self, path):
        self.path = path
        self.grabbed = False
        self.grab_error = False

    def grab(self):
        if self.grab_error:
            raise OSError(16, "Device or resource busy")
        self.grabbed = True

    def ungrab(self):
        self.grabbed = False


class ShaperTests(unittest.TestCase):
    def setUp(self):
        self.sink = Recorder()
        self.scheduler = Scheduler()
        self.shaper = Shaper(sink=self.sink, pulse_ms=10, jitter=0.0, schedule=self.scheduler)

    def test_key_becomes_fixed_pulse(self):
        self.assertTrue(self.shaper.feed(Event(ecodes.KEY_A, 1)))
        self.assertEqual(self.sink.events, [(ecodes.KEY_A, 1)])
        self.assertEqual(len(self.scheduler.pending), 1)
        self.scheduler.fire()
        self.assertEqual(self.sink.events, [(ecodes.KEY_A, 1), (ecodes.KEY_A, 0)])

    def test_opposite_key_kills_running_pulse(self):
        self.shaper.feed(Event(ecodes.KEY_A, 1))
        self.shaper.feed(Event(ecodes.KEY_D, 1))
        self.assertEqual(
            self.sink.events,
            [(ecodes.KEY_A, 1), (ecodes.KEY_A, 0), (ecodes.KEY_D, 1)],
        )

    def test_same_key_while_held_is_ignored(self):
        self.shaper.feed(Event(ecodes.KEY_A, 1))
        self.shaper.feed(Event(ecodes.KEY_A, 1))
        self.assertEqual(self.sink.events, [(ecodes.KEY_A, 1)])

    def test_release_and_repeat_are_swallowed(self):
        self.shaper.feed(Event(ecodes.KEY_A, 1))
        self.assertTrue(self.shaper.feed(Event(ecodes.KEY_A, 0)))
        self.assertTrue(self.shaper.feed(Event(ecodes.KEY_A, 2)))
        self.assertEqual(self.sink.events, [(ecodes.KEY_A, 1)])

    def test_other_keys_pass_through_raw(self):
        self.assertFalse(self.shaper.feed(Event(ecodes.KEY_W, 1)))
        self.assertFalse(self.shaper.feed(Event(ecodes.KEY_LEFTSHIFT, 1)))
        self.assertEqual(self.sink.events, [])

    def test_reset_releases_held_key(self):
        self.shaper.feed(Event(ecodes.KEY_D, 1))
        self.shaper.reset()
        self.assertEqual(self.sink.events, [(ecodes.KEY_D, 1), (ecodes.KEY_D, 0)])

    def test_pulse_length_has_jitter_but_stays_in_range(self):
        shaper = Shaper(sink=self.sink, pulse_ms=100, jitter=0.2, schedule=self.scheduler)
        durations = []
        for _ in range(30):
            shaper.feed(Event(ecodes.KEY_A, 1))
            durations.append(self.scheduler.pending[-1][0])
            shaper.reset()
        self.assertTrue(all(0.08 <= d <= 0.12 for d in durations), durations)
        self.assertGreater(len(set(durations)), 1)


class KeyboardAssistTests(unittest.TestCase):
    def setUp(self):
        self.sink = Recorder()
        self.keys = [FakeDevice("/dev/input/event259")]
        self.assist = KeyboardAssist(sink=self.sink, pulse_ms=10)
        self.assist.shaper._schedule = Scheduler()

    def tearDown(self):
        self.assist.release()

    def test_engage_grabs_all_keyboards(self):
        self.assist.engage(self.keys)
        self.assertTrue(self.assist.active)
        self.assertTrue(self.keys[0].grabbed)

    def test_busy_devices_are_skipped(self):
        busy = FakeDevice("/dev/input/event15")
        busy.grab_error = True
        self.assist.engage([busy, self.keys[0]])
        self.assertTrue(self.assist.active)
        self.assertEqual([d.path for d in self.assist.devices], ["/dev/input/event259"])

    def test_all_busy_does_not_activate(self):
        self.keys[0].grab_error = True
        self.assist.engage(self.keys)
        self.assertFalse(self.assist.active)
        self.assertFalse(self.keys[0].grabbed)

    def test_release_ungrabs_and_releases_held_key(self):
        self.assist.engage(self.keys)
        self.assist.feed(Event(ecodes.KEY_A, 1))
        self.assist.release()
        self.assertFalse(self.assist.active)
        self.assertFalse(self.keys[0].grabbed)
        self.assertEqual(self.sink.events[-1], (ecodes.KEY_A, 0))

    def test_other_keys_are_forwarded(self):
        self.assist.engage(self.keys)
        self.assist.feed(Event(ecodes.KEY_W, 1))
        self.assist.feed(Event(ecodes.KEY_LEFTSHIFT, 1))
        self.assertEqual(
            self.sink.events,
            [(ecodes.KEY_W, 1), (ecodes.KEY_LEFTSHIFT, 1)],
        )

    def test_syn_is_not_forwarded(self):
        self.assist.engage(self.keys)
        self.assist.feed(Event(0, 0, ecodes.EV_SYN))
        self.assertEqual(self.sink.events, [])

    def test_sink_failure_releases_grab(self):
        assist = KeyboardAssist(sink=BrokenSink(), pulse_ms=10)
        try:
            assist.engage(self.keys)
            assist.feed(Event(ecodes.KEY_W, 1))
            self.assertFalse(assist.active)
            self.assertFalse(self.keys[0].grabbed)
        finally:
            assist.release()


class ReaderRoutingTests(unittest.TestCase):
    """M4 schaltet den Assist, gegriffene Tastatur laeuft durch ihn."""

    class Selection:
        def __init__(self, keyboard, pointer):
            self.keyboards = [keyboard]
            self.pointer = pointer

    def setUp(self):
        self.keyboard = FakeDevice("/dev/input/event259")
        self.pointer = FakeDevice("/dev/input/event2")
        self.assist = KeyboardAssist(sink=Recorder(), pulse_ms=10)
        self.reader = InputReader(queue.Queue(), assist=self.assist)
        self.reader._selection = self.Selection(self.keyboard, self.pointer)

    def btn(self, value):
        return Event(ecodes.BTN_SIDE, value)

    def test_m4_engages_and_releases(self):
        self.reader._handle_assist(self.pointer, self.btn(1))
        self.assertTrue(self.assist.active)
        self.assertTrue(self.keyboard.grabbed)
        self.reader._handle_assist(self.pointer, self.btn(0))
        self.assertFalse(self.assist.active)
        self.assertFalse(self.keyboard.grabbed)

    def test_grabbed_keyboard_is_fed_through_assist(self):
        self.reader._handle_assist(self.pointer, self.btn(1))
        self.reader._handle_assist(self.keyboard, Event(ecodes.KEY_W, 1))
        self.assertEqual(self.assist.sink.events, [(ecodes.KEY_W, 1)])

    def test_mouse_buttons_are_not_forwarded(self):
        self.reader._handle_assist(self.pointer, self.btn(1))
        self.reader._handle_assist(self.pointer, Event(ecodes.BTN_LEFT, 1))
        self.assertEqual(self.assist.sink.events, [])


if __name__ == "__main__":
    unittest.main()
