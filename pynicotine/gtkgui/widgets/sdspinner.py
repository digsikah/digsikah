# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The ring of what takes a moment.

It's drawn as that of GtkSpinner, and waits the same 400 ms before it appears, so that quick things don't blink. But
that of GTK 4.24 stays out for ever if it leaves the screen in the meantime (a page that moves, a card that is built
again) and, on Windows, sometimes even without leaving it. Here the wait is a matter of time alone: whatever happens to
the widget meanwhile, once it has passed the ring is there."""

import math

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class


class Spinner(Gtk.Widget):
    """As GtkSpinner. css_class: "sd-state-spinner" (32 px) or "sd-inline-spinner" (16 px, beside a text)."""

    __gtype_name__ = "DigsikahSpinner"

    APPEAR_TIME = 400_000  # microseconds
    TURN_TIME = 2_000_000
    DEFAULT_SIZE = 16

    def __init__(self, css_class=None, size=-1, **kwargs):

        super().__init__(accessible_role=Gtk.AccessibleRole.PROGRESS_BAR, **kwargs)
        self._size = size
        self._is_spinning = False
        self._waiting_since = None
        self._left_at = None
        self._tick_id = 0

        if css_class:
            add_css_class(self, css_class)

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, *_args):

        now = GLib.get_monotonic_time()

        if self._left_at is not None and now - self._left_at > self.APPEAR_TIME:
            # It comes back for something else. A card that is built again only takes it out for an instant
            self._waiting_since = now

        self._left_at = None
        self._update_tick()

    def _on_unmap(self, *_args):
        self._left_at = GLib.get_monotonic_time()
        self._update_tick()

    def _update_tick(self):

        is_moving = self._is_spinning and self.get_mapped()

        if is_moving and not self._tick_id:
            if self._waiting_since is None:
                self._waiting_since = GLib.get_monotonic_time()

            self._tick_id = self.add_tick_callback(self._on_tick)

        elif not is_moving and self._tick_id:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = 0

    def _on_tick(self, *_args):
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def do_measure(self, _orientation, _for_size):  # pylint: disable=arguments-differ
        size = self._size if self._size > 0 else self.DEFAULT_SIZE
        return size, size, -1, -1

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        now = self.get_frame_clock().get_frame_time()

        if not self._is_spinning or self._waiting_since is None or now - self._waiting_since < self.APPEAR_TIME:
            return

        width, height = self.get_width(), self.get_height()
        size = min(width, height)
        line_width = size / 8
        radius = (size - line_width) / 2

        builder = Gsk.PathBuilder()
        builder.add_circle(Graphene.Point().init(width / 2, height / 2), radius)
        path = builder.to_path()

        # The whole circle, faint, and a fifth of it that goes round
        color = self.get_color()
        track_color = color.copy()
        track_color.alpha *= 0.2
        snapshot.append_stroke(path, Gsk.Stroke(line_width), track_color)

        snapshot.save()
        snapshot.translate(Graphene.Point().init(width / 2, height / 2))
        snapshot.rotate(360 * (now % self.TURN_TIME) / self.TURN_TIME)
        snapshot.translate(Graphene.Point().init(-width / 2, -height / 2))
        length = math.tau * radius
        stroke = Gsk.Stroke(line_width)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        stroke.set_dash([length * 0.2, length * 0.8])
        snapshot.append_stroke(path, stroke, color)
        snapshot.restore()

    def get_spinning(self):
        return self._is_spinning

    def set_spinning(self, is_spinning):

        if is_spinning == self._is_spinning:
            return

        self._is_spinning = is_spinning
        self._waiting_since = None
        self._update_tick()
        self.queue_draw()

    def start(self):
        self.set_spinning(True)

    def stop(self):
        self.set_spinning(False)


Spinner.set_css_name("spinner")
