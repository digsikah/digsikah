# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class CountdownTest(TestCase):
    """The line that empties while Undo is possible goes at an even pace, without whole pixels or leaps."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import sdcountdown  # pylint: disable=import-outside-toplevel

        if not Gtk.init_check():
            self.skipTest("No display")

        settings = Gtk.Settings.get_default()
        self.addCleanup(settings.set_property, "gtk-enable-animations", settings.props.gtk_enable_animations)
        settings.props.gtk_enable_animations = True
        self.settings = settings
        self.line = sdcountdown.CountdownLine()

        with patch.object(sdcountdown, "monotonic", return_value=100):
            self.line.start(6)

    def tick(self, seconds):
        """The frame for that many seconds after the start."""

        return self.line._on_tick(  # pylint: disable=protected-access
            self.line, Mock(get_frame_time=lambda: (100 + seconds) * 1000000))

    def test_even_steps(self):

        places = []

        for frame in range(1, 360):
            self.assertTrue(self.tick(frame / 60))
            places.append(self.line.remaining)

        steps = [before - after for before, after in zip(places, places[1:])]
        self.assertAlmostEqual(min(steps), 1 / 360)
        self.assertAlmostEqual(max(steps), 1 / 360)

    def test_ends(self):

        self.assertTrue(self.line.is_running())
        self.assertFalse(self.tick(6.01))
        self.assertEqual(self.line.remaining, 0)
        self.assertFalse(self.line.is_running())

    def test_stops_where_it_is(self):

        self.tick(3)
        self.line.stop()
        self.assertFalse(self.line.is_running())
        self.assertEqual(self.line.remaining, 0.5)

    def test_frame_from_before_the_start(self):

        self.tick(-0.01)
        self.assertEqual(self.line.remaining, 1)

    def test_animations_off(self):
        """One step a second: it still says how much time is left."""

        self.settings.props.gtk_enable_animations = False
        places = set()

        for frame in range(1, 360):
            self.tick(frame / 60)
            places.add(round(self.line.remaining * 6, 3))

        self.assertEqual(places, {6, 5, 4, 3, 2, 1})
