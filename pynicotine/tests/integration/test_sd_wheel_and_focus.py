# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class WheelAndFocusTest(TestCase):

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        self.window = Gtk.Window(default_width=600, default_height=300)

    def tearDown(self):
        self.window.destroy()

    @staticmethod
    def _wait(milliseconds=250):

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel

        done = []
        GLib.timeout_add(milliseconds, lambda: done.append(True))

        while not done:
            GLib.MainContext.default().iteration(True)

    @staticmethod
    def _get_controller(widget, controller_type):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        return next(controller for controller in widget.observe_controllers()
                    if isinstance(controller, controller_type)
                    and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE)

    def test_wheel_over_a_column_that_fits_scrolls_the_page(self):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdboard import scroll_beside  # pylint: disable=import-outside-toplevel

        for column_height, is_page_scrolled in ((100, True), (2000, False)):
            with self.subTest(column_height=column_height):
                page = Gtk.ScrolledWindow(child=Gtk.Box(height_request=2000), hexpand=True)
                side = Gtk.ScrolledWindow(child=Gtk.Box(height_request=column_height), hexpand=True)
                scroll_beside(side, page)
                box = Gtk.Box()
                box.append(page)
                box.append(side)
                self.window.set_child(box)
                self.window.present()
                self._wait()
                scroll = [controller for controller in side.observe_controllers()
                          if isinstance(controller, Gtk.EventControllerScroll)
                          and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE]
                is_stopped = True in [controller.emit("scroll", 0.0, 1.0) for controller in scroll]

                self.assertEqual(is_stopped, is_page_scrolled)
                self.assertEqual(page.get_vadjustment().get_value() > 0, is_page_scrolled)

    def test_wheel_does_not_change_the_value_under_it(self):
        """A bar or a number field that ignores the wheel has no scroll controller left that could take it: the song
        doesn't move, and Settings scrolls."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdboard import ignore_wheel  # pylint: disable=import-outside-toplevel

        for widget in (Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5),
                       Gtk.SpinButton.new_with_range(0, 100, 1)):
            with self.subTest(widget=type(widget).__name__):
                controllers = [controller for controller in widget.observe_controllers()
                               if isinstance(controller, Gtk.EventControllerScroll)]
                self.assertTrue(controllers)
                ignore_wheel(widget)

                for controller in controllers:
                    self.assertEqual(controller.get_propagation_phase(), Gtk.PropagationPhase.NONE)

    def test_keys_show_the_focus_in_a_menu(self):
        """GTK hides the focus a few seconds after the last key. Opening a menu with the keyboard, and moving inside
        it, show it again."""

        from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import sdkeyboard  # pylint: disable=import-outside-toplevel

        sdkeyboard.install()
        sdkeyboard.install_window(self.window)
        items = Gtk.Box()
        items.append(Gtk.Button(label="First"))
        popover = Gtk.Popover(child=items, autohide=False)
        button = Gtk.MenuButton(popover=popover)
        self.window.set_child(button)
        self.window.present()
        self._wait()
        button.get_first_child().grab_focus()

        for widget, keyval, is_visible in (
                (self.window, Gdk.KEY_a, False), (self.window, Gdk.KEY_Return, True),
                (popover, Gdk.KEY_a, False), (popover, Gdk.KEY_Down, True)):
            with self.subTest(widget=type(widget).__name__, keyval=keyval):
                popover.popup()
                self._wait(100)
                button.get_first_child().grab_focus()
                self.window.set_focus_visible(False)
                self._get_controller(widget, Gtk.EventControllerKey).emit(
                    "key-pressed", keyval, 0, Gdk.ModifierType(0))
                self.assertEqual(self.window.get_focus_visible(), is_visible)

    def test_a_click_hides_the_focus(self):
        """After an arrow, each button that was clicked with the mouse was left with the outline of the keyboard."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.window import Window  # pylint: disable=import-outside-toplevel

        widget = Gtk.Window(child=Gtk.Button(label="Yes"))
        self.addCleanup(Window(widget).destroy)
        widget.present()
        self._wait()
        widget.sd_last_key_moves_focus = True
        widget.set_focus_visible(True)
        clicks = [controller for controller in widget.observe_controllers()
                  if isinstance(controller, Gtk.GestureClick)
                  and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE]

        for click in clicks:
            click.emit("pressed", 1, 5, 5)

        self.assertFalse(widget.get_focus_visible())
        # And the button that it was on doesn't bring it back
        widget.set_focus_visible(True)
        self.assertFalse(widget.get_focus_visible())

    def test_a_window_closed_after_moving_with_the_keyboard(self):
        """GTK hides the focus of a window three seconds after its last key, even when it was closed meanwhile: Tab and
        Enter in a dialog closed the whole program."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.window import Window  # pylint: disable=import-outside-toplevel

        widget = Gtk.Window(child=Gtk.Button(label="Yes"))
        window = Window(widget)
        widget.present()
        self._wait()
        widget.sd_last_key_moves_focus = True
        widget.set_focus_visible(True)
        self.assertTrue(widget.get_focus_visible())
        window.destroy()

        with patch("sys.excepthook") as on_error, patch("sys.unraisablehook") as on_unraisable:
            widget.set_focus_visible(False)

        on_error.assert_not_called()
        on_unraisable.assert_not_called()
