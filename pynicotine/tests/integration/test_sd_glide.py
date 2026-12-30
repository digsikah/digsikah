# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class GlideTest(TestCase):

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.widgets import sdglide  # pylint: disable=import-outside-toplevel

        self.sdglide = sdglide
        self.now = 100
        patcher = patch.object(sdglide, "monotonic", side_effect=lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clock = sdglide.SongClock()

    def _get_position(self):
        return self.clock.get_fraction() * self.clock.duration

    def test_the_clock_goes_on_between_two_answers(self):

        self.clock.set(10, 200, is_running=True)
        self.now += 0.25
        self.assertAlmostEqual(self._get_position(), 10.25)

        # The next answer comes a little late: it doesn't go back, and half a second later it's right
        self.now += 0.25
        self.clock.set(10.4, 200, is_running=True)
        self.assertAlmostEqual(self._get_position(), 10.5)
        last_position = self._get_position()

        for _index in range(5):
            self.now += 0.1
            self.assertGreater(self._get_position(), last_position)
            last_position = self._get_position()

        self.assertAlmostEqual(last_position, 10.9)

    def test_the_clock_jumps_with_the_song(self):

        self.clock.set(10, 200, is_running=True)
        self.now += 0.5
        self.clock.set(90, 200, is_running=True)
        self.assertAlmostEqual(self._get_position(), 90)

        # Paused, it's exactly where the player says
        self.now += 0.5
        self.clock.set(90.4, 200, is_running=False)
        self.now += 60
        self.assertAlmostEqual(self._get_position(), 90.4)

    def test_the_clock_waits_for_a_song_that_does_not_advance(self):

        self.clock.set(10, 200, is_running=True)

        for _index in range(3):
            self.now += 0.5
            self.clock.set(10, 200, is_running=True)
            self.now += 0.2
            self.assertAlmostEqual(self._get_position(), 10)

    def test_the_clock_does_not_go_past_the_end(self):

        self.assertEqual(self.clock.get_fraction(), 0)
        self.clock.set(199.9, 200, is_running=True)
        self.now += 3
        self.assertEqual(self.clock.get_fraction(), 1)

    def test_the_thumb_goes_between_two_pixels(self):

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        def wait(milliseconds=150):
            done = []
            GLib.timeout_add(milliseconds, done.append, True)

            while not done:
                GLib.MainContext.default().iteration(True)

        def get_left():
            thumb = next(child for child in scale.get_first_child() if child.get_css_name() == "slider")
            return thumb.compute_bounds(scale)[1].get_x()

        settings = Gtk.Settings.get_default()
        had_animations = settings.props.gtk_enable_animations
        self.addCleanup(setattr, settings.props, "gtk_enable_animations", had_animations)
        settings.props.gtk_enable_animations = True

        scale = Gtk.Scale(draw_value=False, adjustment=Gtk.Adjustment(lower=0, upper=200))
        lines = []
        glide = self.sdglide.GlidingThumb(scale, self.clock, lambda left, _width: lines.append(left))
        window = Gtk.Window(default_width=300, default_height=60, child=scale)
        window.present()
        wait(300)

        ends = []

        for value in (0, 200):
            scale.get_adjustment().set_value(value)
            self.clock.set(value, 200, is_running=False)
            wait()
            ends.append(get_left())

        start, room = ends[0], ends[1] - ends[0]
        self.assertGreater(room, 100)

        for seconds in (50, 50.2, 50.4):
            scale.get_adjustment().set_value(seconds)
            self.clock.set(seconds, 200, is_running=False)
            wait()
            self.assertAlmostEqual(get_left(), start + room * seconds / 200, places=2)
            self.assertAlmostEqual(lines[-1], room * seconds / 200, places=2)

        # It only moves by itself while the song plays, somebody sees it and Windows wants animations
        self.assertFalse(glide.is_moving())
        self.clock.set(51, 200, is_running=True)
        self.assertTrue(glide.is_moving())
        left = get_left()
        self.now += 0.3
        wait(300)
        self.assertAlmostEqual(get_left(), left + room * 0.3 / 200, places=2)

        settings.props.gtk_enable_animations = False
        self.assertFalse(glide.is_moving())
        settings.props.gtk_enable_animations = True
        self.assertTrue(glide.is_moving())

        window.set_visible(False)
        self.assertFalse(glide.is_moving())
        window.present()
        wait()
        self.assertTrue(glide.is_moving())

        self.clock.set(52, 200, is_running=False)
        self.assertFalse(glide.is_moving())

        self.clock.set(53, 200, is_running=True)
        glide.destroy()
        self.assertFalse(glide.is_moving())
        self.assertEqual(self.clock.callbacks, [])
        window.destroy()
