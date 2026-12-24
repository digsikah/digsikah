# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ColorPickerTest(TestCase):

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdcolorpicker import ColorPicker  # pylint: disable=import-outside-toplevel

        Gtk.init_check()
        self.colors = []
        self.picker = ColorPicker("#2a9d8f", self.colors.append)
        self.addCleanup(self.picker.destroy)

    def test_starts_with_the_color_given(self):
        self.assertEqual(self.picker.entry.get_text(), "#2A9D8F")
        self.assertEqual(self.picker.color_hex, "#2a9d8f")

    def test_code(self):
        """Half written, nothing changes; when it's a color, it's the one."""

        self.picker.entry.set_text("#ff0")
        self.assertEqual(self.picker.color_hex, "#2a9d8f")
        self.picker.entry.set_text("ff8000")
        self.assertEqual(self.picker.color_hex, "#ff8000")
        self.assertEqual(self.picker.value_scale.get_value(), 100)
        self.picker.entry.set_text("nothing")
        self.picker.on_entry_leave()
        self.assertEqual(self.picker.entry.get_text(), "#FF8000")

    def test_brightness_keeps_the_hue(self):

        hue = self.picker.hue
        self.picker.value_scale.set_value(0)
        self.assertEqual(self.picker.color_hex, "#000000")
        self.assertEqual(self.picker.hue, hue)
        self.picker.value_scale.set_value(100)
        self.assertEqual(self.picker.entry.get_text(), "#44FFE8")

    def test_square(self):
        self.picker.value_scale.set_value(0)
        self.picker.spectrum._pick(0, 1)  # pylint: disable=protected-access
        self.assertEqual(self.picker.color_hex, "#ff0000")
        self.picker.spectrum._pick(-5, -5)  # pylint: disable=protected-access
        self.assertEqual(self.picker.color_hex, "#ffffff")
        self.assertEqual(self.colors[-1], "#ffffff")

    def test_screen(self):
        """The button of GTK's chooser is still there, and its color arrives only after pressing it."""

        from gi.repository import Gdk  # pylint: disable=import-outside-toplevel

        self.assertIsNotNone(self.picker.screen_picker.button)
        rgba = Gdk.RGBA()
        rgba.parse("#654321")
        self.picker.screen_picker.widget.set_rgba(rgba)
        self.assertEqual(self.picker.color_hex, "#2a9d8f")
        rgba.parse("#123456")
        self.picker.screen_picker.is_picking = True
        self.picker.screen_picker.widget.set_rgba(rgba)
        self.assertEqual(self.picker.color_hex, "#123456")
