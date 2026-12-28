# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SpaceTest(TestCase):
    """Space is the player's, except where it has a use of its own."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import sdspace  # pylint: disable=import-outside-toplevel

        Gtk.init()
        self.gdk, self.gtk, self.space = Gdk, Gtk, sdspace
        self.toggles = 0
        self.has_song = True
        self.box = Gtk.Box()
        self.window = Gtk.Window(child=self.box)
        sdspace.install(self.window)
        sdspace.set_player(self._toggle)
        self.keys, self.clicks = (
            next(controller for controller in self.window.observe_controllers()
                 if isinstance(controller, kind)
                 and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE
                 and (kind is Gtk.EventControllerKey or controller.get_button() == 0))
            for kind in (Gtk.EventControllerKey, Gtk.GestureClick))
        self.window.present()
        self._click()

    def tearDown(self):

        self.space.set_player(None)
        self._release()
        self.window.destroy()

    def _toggle(self):
        self.toggles += self.has_song
        return self.has_song

    def _release(self):
        self.keys.emit("key-released", self.gdk.KEY_space, 0, self.gdk.ModifierType(0))

    def _press(self, keyval, state=0):
        return self.keys.emit("key-pressed", keyval, 0, self.gdk.ModifierType(state))

    def _click(self):
        self.clicks.emit("pressed", 1, 0, 0)

    def _is_paused_by_space(self, state=0):

        toggles = self.toggles
        is_handled = self._press(self.gdk.KEY_space, state)
        self._release()
        self.assertEqual(is_handled, self.toggles != toggles)
        return is_handled

    def _focus(self, widget):

        self.box.append(widget)
        widget.grab_focus()
        self.assertTrue(self.window.get_focus() is widget or self.window.get_focus().is_ancestor(widget))

    def test_buttons(self):
        """A button that was clicked keeps the focus, and Space doesn't press it again. With the keyboard it does."""

        gtk = self.gtk

        for widget in (gtk.Button(label="a"), gtk.ToggleButton(label="a"), gtk.CheckButton(label="a"), gtk.Switch(),
                       gtk.DropDown.new_from_strings(["a", "b"])):
            with self.subTest(widget=type(widget).__name__):
                self._focus(widget)
                self._click()
                self.assertTrue(self._is_paused_by_space())
                self._press(self.gdk.KEY_Tab)
                self.assertFalse(self._is_paused_by_space())
                self._click()
                self.assertTrue(self._is_paused_by_space())

    def test_text(self):
        """Where you write, Space writes. A field with nothing written yet, as the one of Search when it opens, is
        still the player's."""

        entry = self.gtk.Entry()
        self._focus(entry)
        self.assertTrue(self._is_paused_by_space())
        entry.set_text("a")
        self.assertFalse(self._is_paused_by_space())
        entry.set_text("")
        self.assertTrue(self._is_paused_by_space())
        self._press(self.gdk.KEY_k)
        self.assertFalse(self._is_paused_by_space(), "An input method may be in the middle of a word")

        view = self.gtk.TextView()
        self._focus(view)
        self.assertFalse(self._is_paused_by_space())
        view.set_editable(False)
        self.assertTrue(self._is_paused_by_space())

    def test_rows(self):
        """In a list to choose from, the arrows have already chosen the row. A card that is pressed keeps Space."""

        for mode, is_paused in ((self.gtk.SelectionMode.SINGLE, True), (self.gtk.SelectionMode.NONE, False)):
            with self.subTest(mode=mode):
                rows = self.gtk.ListBox(selection_mode=mode)
                row = self.gtk.ListBoxRow()
                rows.append(row)
                self.box.append(rows)
                row.grab_focus()
                self._press(self.gdk.KEY_Down)
                self.assertEqual(self._is_paused_by_space(), is_paused)

    def test_own_use(self):

        button = self.gtk.Button(label="a")
        self._focus(button)
        is_kept = True
        self.space.keep_for(self.box, lambda: is_kept)
        self.assertFalse(self._is_paused_by_space())
        is_kept = False
        self.assertTrue(self._is_paused_by_space())

        # A list with boxes: Space ticks the row you reached with the arrows, not the one you clicked
        is_kept = True
        self.space.keep_for(self.box, lambda: is_kept, only_keyboard=True)
        self.assertTrue(self._is_paused_by_space())
        self._press(self.gdk.KEY_Down)
        self.assertFalse(self._is_paused_by_space())
        self._click()
        self.assertTrue(self._is_paused_by_space())

    def test_held_down_and_with_other_keys(self):

        for _repeat in range(5):
            self.assertTrue(self._press(self.gdk.KEY_space))

        self.assertEqual(self.toggles, 1)
        self._release()

        for state in (self.gdk.ModifierType.CONTROL_MASK, self.gdk.ModifierType.SHIFT_MASK,
                      self.gdk.ModifierType.ALT_MASK):
            self.assertFalse(self._is_paused_by_space(state))

    def test_without_a_song(self):

        self.has_song = False
        self.assertFalse(self._is_paused_by_space())
