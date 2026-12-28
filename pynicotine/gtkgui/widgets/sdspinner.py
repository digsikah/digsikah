# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The ring of what takes a moment.

GtkSpinner waits 400 ms before it appears, so that quick things don't blink. But if it goes off the screen in the
meantime (a page that moves, a list that came at once), in GTK 4.24 it never appears again, whatever is done with it.
Here, when it goes before it was seen, a new one takes its place. One already seen comes back at once, so a page
that is built again while you wait doesn't lose it.

Whether it was seen is told by a timer and not by the clock: a window busy for a second, with a long list, hasn't
painted anything in the meantime."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class


class Spinner(Gtk.Box):
    """As GtkSpinner. css_class: "sd-state-spinner" (32 px) or "sd-inline-spinner" (16 px, beside a text)."""

    __gtype_name__ = "DigsikahSpinner"

    APPEAR_TIME = 600  # milliseconds, a bit more than what GtkSpinner waits

    def __init__(self, css_class=None, size=-1, **kwargs):

        super().__init__(**kwargs)
        self._css_class = css_class
        self._size = size
        self._is_spinning = False
        self._is_seen = False
        self._seen_timer = 0  # running while it's on the screen and spinning, without a pause
        self._ring = None

        self._create_ring()
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _restart_timer(self):

        if self._seen_timer:
            GLib.source_remove(self._seen_timer)
            self._seen_timer = 0

        self._is_seen = False

        if self._is_spinning and self.get_mapped():
            self._seen_timer = GLib.timeout_add(self.APPEAR_TIME, self._on_seen)

    def _on_seen(self):

        self._seen_timer = 0
        self._is_seen = True
        return GLib.SOURCE_REMOVE

    def _on_map(self, *_args):
        self._restart_timer()

    def _on_unmap(self, *_args):

        is_seen = self._is_seen
        self._restart_timer()

        if not is_seen:
            self._create_ring()

    def _create_ring(self):

        if self._ring is not None:
            self.remove(self._ring)

        self._ring = Gtk.Spinner(spinning=self._is_spinning, width_request=self._size, height_request=self._size)

        if self._css_class:
            add_css_class(self._ring, self._css_class)

        self.append(self._ring)

    def get_spinning(self):
        return self._is_spinning

    def set_spinning(self, is_spinning):

        has_changed = (is_spinning != self._is_spinning)
        self._is_spinning = is_spinning
        self._ring.set_spinning(is_spinning)

        if has_changed:
            self._restart_timer()

    def start(self):
        self.set_spinning(True)

    def stop(self):
        self.set_spinning(False)
