# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pages you close for good give their memory back.

A handler inside a page often knows the page it's in (a key pressed in a text scrolls the page around it). The page has
its children and the child's handler has the page, and neither Python nor GTK sees the whole circle, so none of it is
ever freed: each search you closed kept 4 MB until you closed the program. Taking the children out breaks the circle."""

from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk


# What GTK makes inside these is its own business. A text keeps the menu of its right click (Copy, Select All) and frees
# it at the end: taken out before, it was freed twice, and the program closed without a word
SEALED_WIDGETS = (
    Gtk.ColumnView, Gtk.DropDown, Gtk.EditableLabel, Gtk.Entry, Gtk.Label, Gtk.LinkButton, Gtk.ListView,
    Gtk.PasswordEntry, Gtk.PopoverMenu, Gtk.SearchEntry, Gtk.SpinButton, Gtk.Text, Gtk.TextView, Gtk.WindowHandle
)


def _take_children_out(widget):

    if isinstance(widget, Gtk.ListBox):
        widget.set_filter_func(None)
        widget.set_header_func(None)
        widget.set_sort_func(None)

    if isinstance(widget, (Gtk.Box, Gtk.ListBox, Gtk.FlowBox, Gtk.Stack, Gtk.Grid, Gtk.Fixed)):
        while (child := widget.get_first_child()) is not None:
            widget.remove(child)

            if child.get_parent() is widget:
                # The text a list shows when it's empty isn't one of its rows
                break

    elif isinstance(widget, Gtk.Overlay):
        main_child = widget.get_child()

        for child in _get_children(widget):
            if child is not main_child:
                widget.remove_overlay(child)

        widget.set_child(None)

    elif isinstance(widget, Gtk.Paned):
        widget.set_start_child(None)
        widget.set_end_child(None)

    elif isinstance(widget, Gtk.ColumnView):
        widget.set_model(None)

        for column in list(widget.get_columns()):
            # The functions that make its cells are of the page
            column.set_factory(None)

    elif isinstance(widget, Gtk.MenuButton):
        widget.set_popover(None)
        widget.set_child(None)

    elif hasattr(widget, "set_child"):
        widget.set_child(None)

    for child in _get_children(widget):
        if isinstance(child, Gtk.Popover) and not isinstance(widget, SEALED_WIDGETS):
            child.unparent()


def _forget_handlers(widget):
    """The keys, clicks and pointer moves it listened to."""

    shortcut_controller = widget.__dict__.pop("shortcut_controller", None)  # See Accelerator

    if shortcut_controller is not None:
        widget.remove_controller(shortcut_controller)

    for controller in tuple(widget.observe_controllers()):
        if controller.get_name() is None:
            # GTK gives a name to its own
            GObject.signal_handlers_destroy(controller)


def _get_children(widget):

    children = []
    child = widget.get_first_child()

    while child is not None:
        children.append(child)
        child = child.get_next_sibling()

    return children


def _release(widget):

    if widget.get_parent() is not None or widget.get_root() is not None:
        # Shown somewhere again
        return False

    widgets = [widget]

    for parent in widgets:
        if not isinstance(parent, SEALED_WIDGETS):
            widgets += _get_children(parent)

    for parent in reversed(widgets):
        _take_children_out(parent)
        _forget_handlers(parent)

    return False


def release_children(box):
    """Empty a box that is about to be filled again with new widgets. One that is put back in the same turn stays."""

    for child in _get_children(box):
        box.remove(child)
        release_page(child)


def release_page(widget):
    """Take apart a page that's closed and won't be shown again, once everyone has finished with it."""

    GLib.idle_add(_release, widget, priority=GLib.PRIORITY_LOW)
