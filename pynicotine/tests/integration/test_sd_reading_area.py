# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ReadingAreaTest(TestCase):
    """Tab stops at a page of Help before its links, and the page stays where it was."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdkeyboard import ReadingArea  # pylint: disable=import-outside-toplevel

        if not Gtk.init_check():
            self.skipTest("No display")

        self.gtk = Gtk
        self.link = Gtk.Button(label="Link")
        self.page = ReadingArea(orientation=Gtk.Orientation.VERTICAL)
        self.page.append(self.link)
        self.page.append(Gtk.Box(height_request=3000))
        self.scrolled = Gtk.ScrolledWindow(child=self.page)
        self.page.set_scrolled(self.scrolled)
        self.window = Gtk.Window(child=self.scrolled, default_width=400, default_height=300)
        self.window.present()
        self.run_pending()

    def tearDown(self):
        self.window.destroy()

    @staticmethod
    def run_pending():

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        done = []
        GLib.timeout_add(200, done.append, True)

        while not done:
            GLib.MainContext.default().iteration(True)

    def test_focus_does_not_scroll_to_the_end(self):

        self.link.grab_focus()
        self.scrolled.child_focus(self.gtk.DirectionType.TAB_BACKWARD)
        self.run_pending()

        self.assertTrue(self.page.is_focus())
        self.assertEqual(self.scrolled.get_vadjustment().get_value(), 0)
        self.assertTrue(self.scrolled.get_child().get_scroll_to_focus())

        self.scrolled.child_focus(self.gtk.DirectionType.TAB_FORWARD)
        self.assertTrue(self.link.is_focus())
