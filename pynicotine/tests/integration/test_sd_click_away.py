# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ClickAwayTest(TestCase):
    """A click on an empty spot takes the focus out of a text field and leaves its text alone."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import sdclickaway  # pylint: disable=import-outside-toplevel

        if not Gtk.init_check():
            self.skipTest("No display")

        self.context = GLib.MainContext.default()
        self.entry = Gtk.Entry(text="miles davis")
        self.composer = Gtk.Entry(css_classes=["sd-composer-entry"])
        self.empty = Gtk.Box(vexpand=True)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        for widget in (self.entry, self.composer, self.empty):
            self.box.append(widget)

        self.window = Gtk.Window(child=self.box, default_width=400, default_height=300)
        sdclickaway.install_window(self.window)
        self.gesture = next(
            controller for controller in self.window.observe_controllers()
            if isinstance(controller, Gtk.GestureClick)
            and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE)
        self.window.present()
        self.run_pending()

    def tearDown(self):
        self.window.destroy()

    def run_pending(self):

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        done = []
        GLib.timeout_add(100, done.append, True)

        while not done:
            self.context.iteration(True)

    def click(self, widget):

        _success, bounds = widget.compute_bounds(self.window)
        pos_x = bounds.get_x() + bounds.get_width() / 2
        pos_y = bounds.get_y() + bounds.get_height() / 2

        self.gesture.emit("pressed", 1, pos_x, pos_y)
        self.gesture.emit("released", 1, pos_x, pos_y)
        self.run_pending()

    def is_in(self, entry):
        focus = self.window.get_focus()
        return focus is not None and focus.is_ancestor(entry)

    def test_empty_spot_leaves_the_field(self):

        self.entry.grab_focus()
        self.click(self.empty)

        self.assertFalse(self.is_in(self.entry))
        self.assertEqual(self.entry.get_text(), "miles davis")
        self.assertEqual(self.window.get_focus(), self.box)

        # The box around the field isn't a stop of Tab once the focus is somewhere else
        self.entry.grab_focus()
        self.assertFalse(self.box.get_focusable())

    def test_click_in_the_field_keeps_it(self):

        self.entry.grab_focus()
        self.click(self.entry)
        self.assertTrue(self.is_in(self.entry))

    def test_message_field_keeps_the_focus(self):

        self.composer.grab_focus()
        self.click(self.empty)
        self.assertTrue(self.is_in(self.composer))
