# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class TourKeysTest(TestCase):
    """The keys belong to the guided tour, also when the page of a stop takes the focus, as Search does."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdtour import GuidedTour  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdtourbubble import TourBubble  # pylint: disable=import-outside-toplevel

        if not Gtk.init_check():
            self.skipTest("No display")

        self.keys = Gdk
        self.entry = Gtk.Entry()
        self.window = Gtk.Window(child=self.entry)
        tour = GuidedTour.__new__(GuidedTour)
        tour.window = Mock(widget=self.window)
        tour.next_button = Gtk.Button()
        tour.bubble = TourBubble(tour.next_button)
        tour.finish, tour.on_next, tour.on_back = Mock(), Mock(), Mock()
        self.tour = tour

    def tearDown(self):
        self.window.destroy()

    def press(self, key, state=0):
        return self.tour.on_key_pressed(None, key, 0, self.keys.ModifierType(state))

    def test_keys_with_the_focus_in_a_field(self):

        self.entry.grab_focus()

        self.assertTrue(self.press(self.keys.KEY_Return))
        self.tour.on_next.assert_called_once_with()
        self.assertTrue(self.press(self.keys.KEY_Left))
        self.tour.on_back.assert_called_once_with()
        self.assertTrue(self.press(self.keys.KEY_Escape))
        self.tour.finish.assert_called_once_with()

    def test_shortcuts_stay_in_the_tour(self):

        self.assertTrue(self.press(self.keys.KEY_2, self.keys.ModifierType.CONTROL_MASK))
        self.tour.on_next.assert_not_called()
        self.assertFalse(self.press(self.keys.KEY_F4, self.keys.ModifierType.ALT_MASK))

    def test_the_tail_never_leaves_the_edge_of_the_bubble(self):
        """On its way to a stop on another side it was drawn inside the bubble, over the text"""

        top, left = ("top", 90, 0, 1), ("left", 0, 200, 1)

        for step in range(11):
            side, x, y, amount = self.tour._mix_tails(top, left, step / 10)  # pylint: disable=protected-access
            self.assertEqual(0, y if side == "top" else x)
            self.assertAlmostEqual(abs(1 - step / 5), amount)

    def test_the_light_travels(self):

        mix = self.tour._mix_holes  # pylint: disable=protected-access
        self.assertEqual((50, 20, 30, 10), mix((0, 20, 20, 10), (100, 20, 40, 10), 0.5))
        self.assertEqual((105, 25, 10, 10), mix((0, 0, 0, 0), (100, 20, 20, 20), 0.5))
