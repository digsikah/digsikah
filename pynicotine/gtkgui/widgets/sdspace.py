# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Space pauses the song, or goes on with it, from anywhere in the program, as in music players.

GTK gives Space to whatever has the focus, and a button keeps the focus after a click: Space would press it
again. So what counts is how you got there. A button reached with the keyboard is pressed by Space, and a row
with a box is ticked, as in Windows. After a click, Space is the player's. Where you write, in menus and in a
page of text it always does what it did, and without a song too. The pages of Search and Users open with the
cursor in their field: until you write something there, Space is still the player's."""

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdkeyboard import MOVE_KEYS
from pynicotine.gtkgui.widgets.sdkeyboard import ReadingArea

SPACE_KEYS = {Gdk.KEY_space, Gdk.KEY_KP_Space}
FOCUS_KEYS = MOVE_KEYS | {Gdk.KEY_Page_Up, Gdk.KEY_Page_Down, Gdk.KEY_KP_Page_Up, Gdk.KEY_KP_Page_Down, Gdk.KEY_F6}
PRESSED_WIDGETS = (Gtk.Button, Gtk.CheckButton, Gtk.Switch, Gtk.DropDown, Gtk.Expander)


def _without_player():
    return False


_state = {"toggle": _without_player, "is_keyboard": False, "is_held": False, "typed_in": None}


def set_player(toggle):
    """toggle(): pauses or goes on, and returns whether there was a song."""
    _state["toggle"] = toggle or _without_player


def is_keyboard():
    """Whether you were last moving with the keyboard, and not with the mouse. GTK only says it once the key that moves
    the focus has done it."""
    return _state["is_keyboard"]


def keep_for(widget, is_kept, only_keyboard=False):
    """Something with its own use for Space: while is_kept() is true, it goes there. only_keyboard: not after a
    click."""
    widget._sd_keeps_space = (is_kept, only_keyboard)  # pylint: disable=protected-access


def _is_writing(focus):

    if isinstance(focus, Gtk.TextView):
        return focus.get_editable()

    if not isinstance(focus, Gtk.Editable) or not focus.get_editable():
        return False

    # What an input method has not finished (Japanese, Chinese…) isn't in the text yet: the keys count too
    return bool(focus.get_text()) or _state["typed_in"] == hash(focus)


def _has_own_use(window, is_keyboard):

    focus = window.get_focus()

    if _is_writing(focus) or isinstance(focus, ReadingArea):
        return True

    widget = focus or window

    while widget is not None:
        is_kept, only_keyboard = getattr(widget, "_sd_keeps_space", (None, False))

        if is_kept is not None and (is_keyboard or not only_keyboard) and is_kept():
            return True

        if isinstance(widget, Gtk.PopoverMenu) or (
                isinstance(widget, Gtk.Popover) and isinstance(widget.get_parent(), Gtk.DropDown)):
            return True

        widget = widget.get_parent()

    if not is_keyboard:
        return False

    if isinstance(focus, (Gtk.ListBoxRow, Gtk.FlowBoxChild)):
        # A card that is pressed. In a list to choose from, the arrows have already chosen it
        parent = focus.get_parent()
        return (isinstance(parent, (Gtk.ListBox, Gtk.FlowBox))
                and parent.get_selection_mode() == Gtk.SelectionMode.NONE)

    return isinstance(focus, PRESSED_WIDGETS)


def _on_key_pressed(controller, keyval, _keycode, state):

    if keyval in FOCUS_KEYS:
        _state["is_keyboard"] = True
        return False

    window = controller.get_widget().get_root()

    if not isinstance(window, Gtk.Window):
        return False

    if state & Gtk.accelerator_get_default_mod_mask() & ~Gdk.ModifierType.SHIFT_MASK:
        return False

    if keyval not in SPACE_KEYS or state & Gdk.ModifierType.SHIFT_MASK:
        focus = window.get_focus()
        _state["typed_in"] = None if focus is None else hash(focus)
        return False

    if _state["is_held"]:
        # The key repeats by itself while it's held down
        return True

    if _has_own_use(window, _state["is_keyboard"]):
        focus = window.get_focus()

        if isinstance(focus, Gtk.Switch) and focus.get_ancestor(Gtk.Popover) is not None:
            # GTK only does it with Enter there
            _state["is_held"] = True
            return focus.activate()

        return False

    if not _state["toggle"]():  # pylint: disable=not-callable
        return False

    _state["is_held"] = True
    return True


def _on_key_released(_controller, keyval, *_args):
    if keyval in SPACE_KEYS:
        _state["is_held"] = False


def _on_pointer_pressed(*_args):
    _state["is_keyboard"] = False


def _on_active_changed(*_args):
    # It may be released in another window
    _state["is_held"] = False


def install(widget):
    """For a window, or for a popover, that gets its own keys and clicks."""

    keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", _on_key_pressed)
    keys.connect("key-released", _on_key_released)
    widget.add_controller(keys)

    clicks = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
    clicks.connect("pressed", _on_pointer_pressed)
    widget.add_controller(clicks)

    if isinstance(widget, Gtk.Window):
        widget.connect("notify::is-active", _on_active_changed)
