# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SplitButtonTest(TestCase):
    """The two parts of a split button are drawn as one."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gio  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import sdlayout  # pylint: disable=import-outside-toplevel

        if not Gtk.init_check():
            self.skipTest("No display")

        menu = Gio.Menu()
        menu.append("One", None)
        self.overflow = Gtk.Overflow
        self.button = Gtk.Button(label="Clear")
        self.menu_button = Gtk.MenuButton(menu_model=menu)
        self.box = sdlayout.split_button(self.button, self.menu_button)
        self.window = Gtk.Window(child=self.box)
        self.window.present()

    def tearDown(self):
        self.window.destroy()

    def test_single_line(self):
        """The left side of the arrow's frame is cut off: with it there were two lines between the parts."""

        self.assertEqual(self.menu_button.get_overflow(), self.overflow.HIDDEN)
        self.assertEqual([self.box.get_first_child(), self.box.get_last_child()], [self.button, self.menu_button])

    def test_pressed_while_open(self):

        self.assertFalse(self.box.has_css_class("sd-open"))
        self.menu_button.set_active(True)
        self.assertTrue(self.box.has_css_class("sd-open"))
        self.menu_button.set_active(False)
        self.assertFalse(self.box.has_css_class("sd-open"))
