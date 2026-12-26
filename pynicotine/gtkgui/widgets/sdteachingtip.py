# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Teaching tips, like WinUI's TeachingTip. A small bubble that points at a control the first time you see it, with a
title, one or two lines and ✕. It shows only once: closing it is saved, so it never comes back. It takes the place
of long texts that would always be there, such as How do locks work?."""

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.theme import add_css_class


def was_seen(tip_id):
    return tip_id in config.sections["souldigger"].get("seen_tips", [])


def mark_as_seen(tip_id):

    seen_tips = config.sections["souldigger"].setdefault("seen_tips", [])

    if tip_id not in seen_tips:
        seen_tips.append(tip_id)
        config.write_configuration()


class TeachingTip:

    def __init__(self, tip_id, target, title, text=None, position=Gtk.PositionType.TOP, get_area=None):
        """get_area(): the part of the control it points at, (x, y, width, height). None: all of it."""

        self.tip_id = tip_id
        self.target = target
        self.popover = None
        self.title = title
        self.text = text
        self.position = position
        self.get_area = get_area
        self._pending = False

    def show_when_mapped(self):
        """Shows it once the control is on screen (now, if it already is)."""

        if was_seen(self.tip_id):
            return

        if self.target.get_mapped():
            self._queue_show()
            return

        self.target.connect("map", lambda *_args: self._queue_show())

    def _queue_show(self):

        if not self._pending and self.popover is None:
            self._pending = True
            GLib.timeout_add(400, self._show)

    def _show(self):

        self._pending = False

        if was_seen(self.tip_id) or self.popover is not None or not self.target.get_mapped():
            return False

        # It doesn't go away with a click elsewhere: only with ✕ or Esc, as in Windows
        self.popover = popover = Gtk.Popover(autohide=False, has_arrow=True, position=self.position)
        add_css_class(popover, "sd-teaching-tip")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_row = Gtk.Box(spacing=8)
        title = Gtk.Label(label=self.title, xalign=0, hexpand=True, wrap=True, max_width_chars=36)
        add_css_class(title, "sd-body-strong")
        title_row.append(title)

        close_button = Gtk.Button(icon_name="sd-caption-close-symbolic", valign=Gtk.Align.START,
                                  tooltip_text=_("Close"))
        add_css_class(close_button, "flat")
        add_css_class(close_button, "sd-icon-button")
        close_button.connect("clicked", lambda *_args: popover.popdown())
        title_row.append(close_button)
        content.append(title_row)

        if self.text:
            text = Gtk.Label(label=self.text, xalign=0, wrap=True, max_width_chars=36)
            add_css_class(text, "sd-t2")
            tie_label_words(text)
            content.append(text)

        popover.set_child(content)
        popover.set_parent(self.target)

        if self.get_area is not None:
            area = Gdk.Rectangle()
            area.x, area.y, area.width, area.height = (int(value) for value in self.get_area())
            popover.set_pointing_to(area)

        popover.connect("closed", self.on_closed)
        popover.popup()
        return False

    def close(self):
        """Once you do what it says, or the control moves away."""

        if self.popover is not None:
            self.popover.popdown()

    def on_closed(self, popover):

        mark_as_seen(self.tip_id)
        idle_add(popover.unparent)
