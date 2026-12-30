# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.gtkgui.widgets import sdjumpmotion
from pynicotine.gtkgui.widgets import sdmotion
from pynicotine.gtkgui.widgets import sdpageturn
from pynicotine.gtkgui.widgets import sdselector


class FakeWidget:

    def __init__(self):
        self.on_tick = None
        self.on_unmap = None

    def connect_after(self, signal, callback):
        assert signal == "unmap"
        self.on_unmap = callback
        return 2

    def disconnect(self, handler_id):
        assert handler_id == 2
        self.on_unmap = None

    def add_tick_callback(self, callback):
        self.on_tick = callback
        return 1

    def remove_tick_callback(self, _tick_id):
        self.on_tick = None


class MotionTest(TestCase):

    def setUp(self):

        # What other tests left moving doesn't count
        running = patch.object(sdmotion, "_running", set())
        running.start()
        self.addCleanup(running.stop)

        self.now = 100
        self.steps = []
        self.ends = 0
        self.widget = FakeWidget()
        self.motion = sdmotion.Motion(self.widget, 0.3, self.steps.append, self._on_end)

        clock = patch.object(sdmotion, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.addCleanup(self.motion.stop)

    def _on_end(self):
        self.ends += 1

    def _frame(self, milliseconds):

        self.now += milliseconds / 1000

        if self.motion.is_running():
            self.widget.on_tick()

    def test_waits_for_the_page(self):
        """Nothing moves until the frames come on time."""

        self.motion.start()

        for milliseconds in (5, 200, 90):
            self._frame(milliseconds)

        self.assertEqual(set(self.steps), {0})

        for _number in range(5):
            self._frame(16)

        self.assertAlmostEqual(self.motion.progress, 4 * 0.016 / 0.3)

    def test_long_frame(self):
        """A long frame halfway doesn't skip a part of the way."""

        self.motion.start()

        for milliseconds in (5, 16, 16, 150):
            self._frame(milliseconds)

        self.assertAlmostEqual(self.motion.progress, (0.016 + sdmotion.LONGEST_FRAME) / 0.3)

    def test_answers_a_click(self):
        """It leaves in the first frame, by one step also if that frame was long, and each step is as long as its frame,
        however late its turn came."""

        frame_clock = Mock()
        self.motion.start(is_ready=True)

        for frame_time, late in ((100.2, 0.001), (100.216, 0.009), (100.232, 0)):
            self.now = frame_time + late
            frame_clock.get_frame_time.return_value = round(frame_time * 1000000)
            self.widget.on_tick(self.widget, frame_clock)

        for step, seconds in zip(self.steps, (1 / 60, 1 / 60 + 0.016, 1 / 60 + 0.032)):
            self.assertAlmostEqual(step, seconds / 0.3)

        self.assertEqual(len(self.steps), 3)

    def test_slow_computer(self):
        """If the frames never come on time, it jumps."""

        self.motion.start()

        for _number in range(10):
            self._frame(80)

        self.assertEqual(set(self.steps), {0})
        self.assertEqual(self.ends, 1)
        self.assertFalse(self.motion.is_running())

    def test_when_still(self):
        """What can wait runs once the movement ends."""

        calls = []
        self.motion.start()

        with patch.object(sdmotion, "idle_add", lambda callback: callback()), \
                patch.object(sdmotion.GLib, "timeout_add", lambda *_args: 1), \
                patch.object(sdmotion.GLib, "source_remove"):
            sdmotion.when_still(lambda: calls.append("later"))
            self._frame(5)
            self.assertEqual(calls, [])

            for _number in range(30):
                self._frame(16)

        self.assertEqual(calls, ["later"])
        self.assertEqual(self.ends, 1)
        sdmotion.when_still(lambda: calls.append("now"))
        self.assertEqual(calls, ["later", "now"])

    def test_nothing_runs_in_the_middle_of_the_next_one(self):
        """You go there and back at once: the time limit of the first movement doesn't run what waits for the second."""

        calls = []
        self.motion.start()

        with patch.object(sdmotion, "idle_add", lambda callback: callback()), \
                patch.object(sdmotion.GLib, "timeout_add", side_effect=[1, 2]) as timeout_add, \
                patch.object(sdmotion.GLib, "source_remove") as source_remove:
            sdmotion.when_still(lambda: calls.append("first"))

            for _number in range(30):
                self._frame(16)

            self.assertEqual(calls, ["first"])
            source_remove.assert_called_once_with(1)

            self.motion.start()
            self._frame(16)
            sdmotion.when_still(lambda: calls.append("second"))
            timeout_add.side_effect = [3]
            timeout_add.call_args.args[1]()
            self.assertEqual(calls, ["first"])

            for _number in range(30):
                self._frame(16)

        self.assertEqual(calls, ["first", "second"])

    def test_ends_off_the_screen(self):
        """Nothing keeps waiting for a movement that gets no more frames."""

        self.motion.start()
        self._frame(16)
        self._frame(16)
        self.widget.on_unmap()

        self.assertFalse(self.motion.is_running())
        self.assertEqual(self.ends, 1)

        called = []
        sdmotion.when_still(lambda: called.append(True))
        self.assertEqual(called, [True])

    def test_never_shown(self):
        """A widget thrown away before its first frame doesn't hold back what waits."""

        self.motion.start()
        self.now += 2

        called = []
        sdmotion.when_still(lambda: called.append(True))
        self.assertEqual(called, [True])


class SelectorPaceTest(TestCase):

    def test_even_pace(self):
        """The piece of a selector doesn't leap: at 60 frames per second, never a fifth of the way in one. And you don't
        wait for it: it's halfway in 80 ms."""

        places = [sdselector.EASE(min(1, frame / 60 / sdselector.DURATION)) for frame in range(20)]
        steps = [end - start for start, end in zip(places, places[1:])]

        self.assertLess(max(steps), 0.2)
        self.assertGreater(sdselector.EASE(0.08 / sdselector.DURATION), 0.5)

    def test_the_same_pace_for_what_moves_together(self):
        """A page, a jump in a list and the piece of the selector that starts it."""

        for module in (sdpageturn, sdjumpmotion):
            self.assertIs(module.EASE, sdselector.EASE)
            self.assertEqual(module.DURATION, sdselector.DURATION)
