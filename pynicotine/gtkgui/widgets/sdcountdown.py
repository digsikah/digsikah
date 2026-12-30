# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The line that empties while "Undo" is still possible.

A Gtk.ProgressBar told ten times a second went in leaps of whole pixels, 20 or more in a wide window, and laid out its
box again each time. This line only paints itself again, once per frame and between two pixels, and only for as long as
it lasts and is on the screen. With the animations of Windows off, it takes one step a second."""

import math

from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdmotion import monotonic


class CountdownLine(Gtk.Widget):
    """Its colour and thickness are those of the CSS. It only shows the time: whoever starts it keeps the count."""

    __gtype_name__ = "SdCountdownLine"

    def __init__(self):

        super().__init__(can_target=False, can_focus=False, valign=Gtk.Align.END,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.add_css_class("sd-countdown-line")
        self.remaining = 1
        self._duration = 0
        self._ends_at = 0
        self._tick_id = None

    def is_running(self):
        return self._tick_id is not None

    def start(self, duration):
        """duration: seconds. Started again halfway, it's full again."""

        self._duration = duration
        self._ends_at = monotonic() + duration
        self._set_remaining(1)

        if self._tick_id is None:
            self._tick_id = self.add_tick_callback(self._on_tick)

    def stop(self):
        """It stays where it is, while its box closes."""

        if self._tick_id is not None:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = None

    def _set_remaining(self, remaining):

        if remaining != self.remaining:
            self.remaining = remaining
            self.queue_draw()

    def _on_tick(self, _widget, frame_clock):

        # When the frame is for, not when its turn came: each step is as long as the one before
        seconds = max(0, min(self._ends_at - frame_clock.get_frame_time() / 1000000, self._duration))

        if not self.get_settings().props.gtk_enable_animations:
            seconds = math.ceil(seconds)

        self._set_remaining(min(seconds / self._duration, 1))

        if not seconds:
            self._tick_id = None
            return False

        return True

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        width = self.get_width() * self.remaining

        if width > 0:
            snapshot.append_color(self.get_color(), Graphene.Rect().init(0, 0, width, self.get_height()))
