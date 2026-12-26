# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A click on an empty spot takes the cursor out of a text field. GTK leaves it blinking there until something else
takes the focus.

Installed once per window (widgets/window.py), so every field behaves the same. What was typed stays. The focus goes to
the box around the field and not to nothing: the shortcuts of the page keep working and Tab goes on from there."""

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdidle import idle_add

# The field to write messages keeps the cursor: you look around the conversation and go on typing
KEEPS_FOCUS = "sd-composer-entry"


def _get_field(focus):
    """The whole text field that has the focus, with its icons and its ⌄, or None if the focus isn't in one."""

    if isinstance(focus, Gtk.TextView):
        return focus if focus.get_editable() else None

    if not isinstance(focus, Gtk.Text):
        return None

    field = focus.get_parent()
    parent = field.get_parent()

    if parent is not None and parent.has_css_class("sd-editable-combo"):
        return parent

    return field


def get_focused_field(window):
    return _get_field(window.get_focus())


def _on_pressed(gesture, _num_presses, pos_x, pos_y, window):

    window.sd_click_away_field = None

    event = gesture.get_current_event()
    field = _get_field(window.get_focus())

    if field is None or field.has_css_class(KEEPS_FOCUS):
        return

    if event is not None and event.get_surface() != window.get_surface():
        # In a menu or a flyout, which look after their own focus
        return

    clicked = window.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)
    titlebar = window.get_titlebar()

    if clicked is None or clicked == field or clicked.is_ancestor(field):
        return

    if titlebar is not None and (clicked == titlebar or clicked.is_ancestor(titlebar)):
        # Moving the window isn't leaving the field
        return

    window.sd_click_away_field = field


def _on_released(_gesture, _num_presses, _pos_x, _pos_y, window):
    """Only for a click that nothing under the pointer used: a button, a row or a drag claims it first."""

    field = window.sd_click_away_field
    window.sd_click_away_field = None

    if field is not None:
        # Whatever was clicked takes the focus first, if it wants it
        idle_add(leave_field, window, field)


def leave_field(window, field):

    if _get_field(window.get_focus()) != field:
        return False

    box = field.get_parent()

    if box is None or box == window:
        window.set_focus(None)
        return False

    if not box.get_focusable():
        # Only while it has the focus, so it doesn't become one more stop of Tab
        box.set_focusable(True)
        window.sd_click_away_box = box

    if not box.grab_focus():
        window.set_focus(None)

    return False


def _on_focus_changed(window, *_args):

    box = window.sd_click_away_box

    if box is not None and window.get_focus() not in {box, None}:
        window.sd_click_away_box = None
        box.set_focusable(False)


def install_window(window):

    window.sd_click_away_field = None
    window.sd_click_away_box = None

    gesture = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
    gesture.connect("pressed", _on_pressed, window)
    gesture.connect("released", _on_released, window)
    window.add_controller(gesture)
    window.connect("notify::focus-widget", _on_focus_changed)
