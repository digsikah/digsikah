# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The air around each section (D-373, D-375), in one place.

Every section's boxes keep EDGE px from the four sides of their area: the left and right of the window,
the line under the bar of tabs and the status bar. Between boxes and rows, GAP px.
The main notebook takes EDGE - PAGE_MARGIN at the four sides: the pages keep their own 12 px at the
sides and at the bottom, and the window already leaves 12 px under the bar of tabs.
The integration test test_sd_layout measures it in every section."""

EDGE = 20
GAP = 12
PAGE_MARGIN = 12
NOTEBOOK_MARGIN = EDGE - PAGE_MARGIN
_compact_callbacks = []
_compact_state = {"is_compact": False}


def connect_compact(callback):
    """D-401: callback(is_compact) runs when the window goes below or above 1008 px (sdchrome), so that a
    section can hide what doesn't fit, as Windows 11 apps do (labels of a CommandBar, less useful columns)."""

    _compact_callbacks.append(callback)


def is_compact():
    """Whether the window is below 1008 px now (for things made after the change)."""
    return _compact_state["is_compact"]


def emit_compact(compact):

    _compact_state["is_compact"] = compact

    for callback in list(_compact_callbacks):
        callback(compact)


def follow_first_column(widget, paned):
    """A bar above two columns uses the same grid as them (Víctor, 12-12: «quines desalineacions»).

    The widget (the start of the bar: tabs, a title…) takes the width of the paned's first column, so it
    ends where that column ends. Put it in a Gtk.Box with spacing GAP, the space the paned leaves between
    its columns, and what comes after it starts right over the second column. Follows the handle."""

    from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled  # pylint: disable=import-outside-toplevel

    def update(*_args):
        # The position is measured on screen, so it's already at the Windows scale
        width = paned.get_position()

        if width > 0 and widget.get_size_request()[0] != width:
            set_size_request_unscaled(widget, width, -1)

    paned.connect("notify::position", update)
    update()


def shrinkable(widget):
    """D-401: a row that doesn't set the window's minimum width (Snap, half a screen). It keeps its natural
    width when there's room; in a narrow window, what doesn't fit is cut at the end instead."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    return Gtk.ScrolledWindow(child=widget, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                              vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                              propagate_natural_height=True, hexpand=widget.get_hexpand())
