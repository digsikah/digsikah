# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What moves a window without being its title bar: the cover of the large player, the empty parts of a dialog.

GTK takes any Gtk.WindowHandle for a title bar, and with the right button Windows shows its own menu over it (Restore,
Move, Size…), in the language of Windows. Windows only has that menu in title bars, and so do we."""

from gi.repository import Gdk
from gi.repository import Gtk


def new_window_handle(child, **properties):
    """Moves the window when dragged, and nothing else: no menu, and no maximizing with a double click."""

    handle = Gtk.WindowHandle(child=child, **properties)

    # GTK has one gesture for dragging and one for the clicks of a title bar
    for controller in tuple(handle.observe_controllers()):
        if isinstance(controller, Gtk.GestureClick):
            controller.set_propagation_phase(Gtk.PropagationPhase.NONE)

    return handle


def keep_window_menu_off(header_bar, button):
    """A button in a title bar isn't title bar, not even while it's greyed out, when it doesn't get the clicks itself."""

    def on_pressed(gesture, _num_press, pos_x, pos_y):

        is_ok, bounds = button.compute_bounds(header_bar)

        if is_ok and (bounds.get_x() <= pos_x < bounds.get_x() + bounds.get_width()
                      and bounds.get_y() <= pos_y < bounds.get_y() + bounds.get_height()):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
    click.connect("pressed", on_pressed)
    header_bar.add_controller(click)
