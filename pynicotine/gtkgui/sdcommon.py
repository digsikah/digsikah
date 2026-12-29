# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small helpers shared by the Digsikah views."""

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.sdlinebreaks import add_no_hyphens
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class

BAN_MOMENT = 400  # ms: the 250 of the change, and some room for a slow screen


def get_database():
    """The Digsikah database, or None while it isn't open (before startup ends, or while quitting)."""

    if core.souldigger is None or core.souldigger.db is None or not core.souldigger.db.is_open:
        return None

    return core.souldigger.db


def is_banned(username):
    """Whether you banned them from your files, from writing to you or from both."""
    return core.network_filter.is_user_banned(username) or core.network_filter.is_user_ignored(username)


def show_ban_moment(widget):
    """You have just banned someone, or removed the ban: what changes in widget does it softly, so it's noticed. Call it
    before the change."""

    def finish():
        remove_css_class(widget, "sd-ban-moment")
        widget.sd_ban_timer = None
        return GLib.SOURCE_REMOVE

    if getattr(widget, "sd_ban_timer", None) is not None:
        GLib.source_remove(widget.sd_ban_timer)

    add_css_class(widget, "sd-ban-moment")
    widget.sd_ban_timer = GLib.timeout_add(BAN_MOMENT, finish)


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


def limit_lines(label, num_lines=3):
    """A name that wraps, but not without end: what is under it doesn't leave the page."""

    label.set_wrap(True)
    label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    add_no_hyphens(label)
    label.set_ellipsize(Pango.EllipsizeMode.END)
    label.set_lines(num_lines)
    return label if label.get_has_tooltip() else full_text_when_cut(label)


def is_collection_shown():
    """If Your collection is one of the sections, or only a page of your profile."""
    return bool(config.sections["souldigger"]["collection_tab"])
