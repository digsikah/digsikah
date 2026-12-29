# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "Needs a display (e.g. xvfb-run)")
class AddIconTest(TestCase):
    """The bubble of New message is drawn around the +, which grows without it."""

    @staticmethod
    def _get_width(bubble):

        from gi.repository import Gdk
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdaddicon import paint_icon

        color = Gdk.RGBA()
        color.parse("white")
        snapshot = Gtk.Snapshot()
        paint_icon(snapshot, color, bubble)
        node = snapshot.to_node()

        return round(node.get_bounds().get_width()), node.serialize().get_data()

    def test_every_step_is_painted(self):

        steps = [self._get_width(number / 10) for number in range(11)]
        self.assertEqual(len({data for _width, data in steps}), 11)

        for width, _data in steps:
            self.assertTrue(10 <= width <= 18, width)

    def test_the_rest_of_the_page_does_not_wait_for_it(self):

        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdaddicon import AddIcon
        from pynicotine.gtkgui.widgets.sdmotion import Motion
        from pynicotine.gtkgui.widgets.sdmotion import when_still

        done = []
        icon = AddIcon(has_bubble=True)
        icon._motion.start(is_ready=True)  # pylint: disable=protected-access
        self.assertTrue(icon.is_moving())
        when_still(lambda: done.append("with the icon"))
        self.assertEqual(done, ["with the icon"])

        # The piece of a selector, instead, is waited for
        motion = Motion(Gtk.Box(), 0.25, lambda _progress: None, lambda: None)
        motion.start()
        when_still(lambda: done.append("with a selector"))
        self.assertEqual(done, ["with the icon"])

        motion.stop()
        icon._motion.stop()  # pylint: disable=protected-access
