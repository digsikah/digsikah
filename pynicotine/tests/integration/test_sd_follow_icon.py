# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "Needs a display (e.g. xvfb-run)")
class FollowIconTest(TestCase):

    def test_plus_turns_into_check(self):
        """Every step is painted, and the person and the disc stay where they are."""

        from gi.repository import Gdk
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdfollowicon import paint_icon

        color = Gdk.RGBA()
        color.parse("white")
        steps = set()
        sizes = set()

        for number in range(11):
            snapshot = Gtk.Snapshot()
            paint_icon(snapshot, color, number / 10)
            node = snapshot.to_node()
            bounds = node.get_bounds()
            steps.add(node.serialize().get_data())
            sizes.add((bounds.get_x(), bounds.get_y(), bounds.get_width(), bounds.get_height()))

        self.assertEqual(len(steps), 11)
        self.assertEqual(len(sizes), 1)

    def test_following_is_the_person_with_a_check(self):

        from pynicotine.gtkgui.widgets.sdfollowicon import FOLLOWING_ICON
        from pynicotine.gtkgui.widgets.sdfollowicon import FollowIcon

        icon = FollowIcon(True)
        self.assertEqual(icon.get_first_child().get_icon_name(), FOLLOWING_ICON)
        self.assertTrue(icon.has_css_class("sd-following"))
        self.assertFalse(FollowIcon(False).has_css_class("sd-following"))
