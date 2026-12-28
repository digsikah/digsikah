# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small helpers shared by the Digsikah views."""

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.widgets.sdlinebreaks import add_no_hyphens
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.theme import add_css_class


def get_database():
    """The Digsikah database, or None while it isn't open (before startup ends, or while quitting)."""

    if core.souldigger is None or core.souldigger.db is None or not core.souldigger.db.is_open:
        return None

    return core.souldigger.db


def call_from_thread(callback, *args):
    """Runs callback once in the main thread, with what a thread has found. Before painting: something that moves all
    the time (the grey bars while it's read) can take a slow or large screen all its time, and what has less priority,
    as plain GLib.idle_add(), would never run. The bars would stay there for good."""

    def run():
        callback(*args)
        return GLib.SOURCE_REMOVE

    GLib.idle_add(run, priority=GLib.PRIORITY_HIGH_IDLE)


def new_label(text="", css_classes=(), xalign=0, ellipsize=True, wrap=False, hexpand=False):
    """A label that wraps anywhere in a word, or else is cut with "…" at the end."""

    widget = Gtk.Label(label=text, xalign=xalign, wrap=wrap, hexpand=hexpand)

    if wrap:
        widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        add_no_hyphens(widget)
        tie_label_words(widget)

    elif ellipsize:
        widget.set_ellipsize(Pango.EllipsizeMode.END)

    for css_class in css_classes:
        add_css_class(widget, css_class)

    return widget


def clear_box(box):

    child = box.get_first_child()

    while child is not None:
        next_child = child.get_next_sibling()
        box.remove(child)
        child = next_child
