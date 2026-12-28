# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The ring of what takes a moment.

GtkSpinner waits 400 ms before it appears, so that quick things don't blink. But if it goes off the screen in the
meantime (a page that moves, a list that came at once), in GTK 4.24 it never appears again, whatever is done with it.
Here, when it goes before it was seen, a new one takes its place. One already seen comes back at once, so a page
that is built again while you wait doesn't lose it."""

import time

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class


class Spinner(Gtk.Box):
    """As GtkSpinner. css_class: "sd-state-spinner" (32 px) or "sd-inline-spinner" (16 px, beside a text)."""

    __gtype_name__ = "DigsikahSpinner"

    APPEAR_TIME = 0.6  # seconds, a bit more than what GtkSpinner waits

    def __init__(self, css_class=None, size=-1, **kwargs):

        super().__init__(**kwargs)
        self._css_class = css_class
        self._size = size
        self._is_spinning = False
        self._waiting_since = None  # on the screen and spinning, without a pause
        self._ring = None

        self._create_ring()
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, *_args):
        self._waiting_since = time.monotonic() if self._is_spinning else None

    def _on_unmap(self, *_args):

        is_seen = self._waiting_since is not None and time.monotonic() - self._waiting_since > self.APPEAR_TIME
        self._waiting_since = None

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

        if is_spinning != self._is_spinning:
            self._waiting_since = time.monotonic() if is_spinning and self.get_mapped() else None

        self._is_spinning = is_spinning
        self._ring.set_spinning(is_spinning)

    def start(self):
        self.set_spinning(True)

    def stop(self):
        self.set_spinning(False)
