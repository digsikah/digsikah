# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ClampTest(TestCase):
    """D-410: a long page keeps its bottom margin. The clamp measures its height for the width it gets,
    so wrapped text never pushes the end of the page out of the scrolled area."""

    def test_height_follows_width(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdclamp import Clamp  # pylint: disable=import-outside-toplevel

        Gtk.init()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_bottom=24)
        box.append(Gtk.Label(label="word " * 200, wrap=True, xalign=0))
        clamp = Clamp(box, 1000)

        for width in (900, 300, 600):
            expected = box.measure(Gtk.Orientation.VERTICAL, width)[0]
            self.assertEqual(clamp.measure(Gtk.Orientation.VERTICAL, width)[0], expected)
