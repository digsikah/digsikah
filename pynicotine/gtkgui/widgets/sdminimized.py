# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Coming back from the taskbar without a blank window.

On Windows, a maximized window stops being "maximized" for GTK while it's minimized, and is again once it's back. That
CSS class is on the window, so the style of every widget inside is worked out again, and nothing is painted until it's
done: with the folders of someone open (almost 6,000 widgets) it took over 100 ms, with the window blank. The same
happens with the state of a window that isn't the active one (:backdrop).

Here the window looks active again, and maximized if it was, as soon as it's minimized, and the styles are worked out then, a few at
a time, when nobody is looking. Back on screen, there's next to nothing left to do."""

import time

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdidle import idle_add

CSS_CLASS = "maximized"
MAX_SLICE = 0.008  # Seconds. It keeps downloading and sharing meanwhile


def install(widget):
    widget.connect("notify::suspended", _on_suspended)


def _on_suspended(widget, *_args):

    if not widget.is_suspended():
        idle_add(_check_active, widget)

    else:
        # GTK takes the class away right after this signal
        idle_add(keep_styles, widget, widget.has_css_class(CSS_CLASS))


def keep_styles(widget, is_maximized):

    if not widget.is_suspended():
        return False

    if is_maximized:
        # If the window comes back in another size, GTK takes the class away itself
        widget.add_css_class(CSS_CLASS)

    widget.unset_state_flags(Gtk.StateFlags.BACKDROP)
    idle_add(_style_some, widget, _get_widgets(widget))
    return False


def _check_active(widget):
    """Back without being the active one (Win+D twice): GTK only changes this state when the focus does."""

    if not widget.is_suspended() and not widget.is_active():
        widget.set_state_flags(Gtk.StateFlags.BACKDROP, False)

    return False


def _get_widgets(widget):
    """Parents first: the style of a widget comes from its parent's. GTK leaves out the hidden ones too."""

    yield widget
    child = widget.get_first_child()

    while child is not None:
        if child.get_visible():
            yield from _get_widgets(child)

        child = child.get_next_sibling()


def _style_some(window, widgets):

    if not window.is_suspended():
        # Back already: GTK does the rest at once
        return False

    end_time = time.monotonic() + MAX_SLICE

    for widget in widgets:
        # Asking for the colour makes GTK bring the style up to date
        widget.get_color()

        if time.monotonic() > end_time:
            return True

    return False
