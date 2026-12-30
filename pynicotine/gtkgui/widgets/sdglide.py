# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The thumb of the song's bar, which glides instead of advancing in jumps.

A song moves it one or two pixels a second, and GTK only places it on whole pixels: however often it was told, it went
in small jumps. So GTK still places it, and after that it's drawn where it really is, between two pixels. That changes
nothing in the layout of the window, and is done only as often as the eye needs. Paused or out of sight it costs
nothing, and with the animations of Windows off it moves when the player says where it is, twice a second."""

from time import monotonic

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdplayingbars import ScreenWatch

STEP = 1 / 8             # pixels: smaller ones aren't seen
SHORTEST_WAIT = 16       # milliseconds, for songs of a few seconds
LONGEST_WAIT = 250
CORRECTION_TIME = 0.5    # seconds
LARGEST_CORRECTION = 0.3  # seconds: with more, the song has gone somewhere else


class SongClock:
    """Where the song is now, from what the player said last. The answers come a few hundredths early or late: they are
    corrected little by little, and without going back."""

    def __init__(self):

        self.is_running = False
        self.duration = 0
        self.callbacks = []
        self._position = 0
        self._said_at = 0
        self._ahead = 0
        self._was_playing = False

    def set(self, position, duration, is_running):

        now = monotonic()
        was_running = self.is_running
        ahead = self._get(now) - position if was_running and is_running else 0

        # It says that it plays, but it's waiting for the file
        is_stuck = self._was_playing and is_running and position == self._position

        self._ahead = ahead if abs(ahead) <= LARGEST_CORRECTION and not is_stuck else 0
        self._position = position
        self._said_at = now
        self.duration = duration
        self.is_running = is_running and not is_stuck
        self._was_playing = is_running

        for callback in self.callbacks:
            callback()

    def _get(self, now):

        if not self.is_running:
            return self._position

        elapsed = now - self._said_at
        return self._position + elapsed + self._ahead * max(0, 1 - elapsed / CORRECTION_TIME)

    def get_fraction(self):
        """How much of the song has been heard, from 0 to 1."""
        return max(0, min(self._get(monotonic()) / self.duration, 1)) if self.duration > 0 else 0


class GlidingThumb:
    """on_move(left, width): for what has to go with the thumb, in pixels of the bar."""

    def __init__(self, scale, clock, on_move=None):

        self.scale = scale
        self.clock = clock
        self.on_move = on_move
        self._wait = 0
        self._timer_id = 0
        self._layout_handler = None
        trough = scale.get_first_child()
        self._trough = trough
        self._thumb = next((child for child in trough if child.get_css_name() == "slider"), None)

        clock.callbacks.append(self._update)
        scale.connect("map", self._on_map)
        scale.connect("unmap", self._on_unmap)
        self._watch = ScreenWatch(scale, self._update)

    def is_moving(self):
        return self._timer_id != 0

    def destroy(self):

        self.clock.callbacks.remove(self._update)
        self._stop()
        self._on_unmap()

    def _on_map(self, *_args):

        if self._layout_handler is None:
            # Each time GTK gives the thumb its whole pixel, before it's painted there
            frame_clock = self.scale.get_frame_clock()
            self._layout_handler = (frame_clock, frame_clock.connect_after("layout", self._place))

    def _on_unmap(self, *_args):

        if self._layout_handler is not None:
            frame_clock, handler_id = self._layout_handler
            frame_clock.disconnect(handler_id)
            self._layout_handler = None

    def _stop(self):

        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0

    def _update(self, *_args):

        self._place()
        wait = self._get_wait() if self.clock.is_running and self._watch.is_seen() else 0

        if wait != self._wait or not wait:
            self._stop()

        self._wait = wait

        if wait and not self._timer_id:
            self._timer_id = GLib.timeout_add(wait, self._on_step)

    def _get_wait(self):

        native = self.scale.get_native()
        width = self._trough.get_width() * (native.get_surface().get_scale() if native is not None else 1)

        if width <= 0 or self.clock.duration <= 0:
            return LONGEST_WAIT

        return round(max(SHORTEST_WAIT, min(1000 * STEP * self.clock.duration / width, LONGEST_WAIT)))

    def _on_step(self):
        self._place()
        return GLib.SOURCE_CONTINUE

    def _place(self, *_args):

        if (self._thumb is None or not self.scale.get_mapped() or self._trough.get_width() <= 0
                or self.scale.get_direction() == Gtk.TextDirection.RTL):
            return

        # The same sum as GTK's, without rounding
        width = self._thumb.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        height = self._thumb.measure(Gtk.Orientation.VERTICAL, width)[0]
        left = (self._trough.get_width() - width) * self.clock.get_fraction()
        point = Graphene.Point().init(left, (self._trough.get_height() - height) // 2)
        self._thumb.allocate(width, height, -1, Gsk.Transform().translate(point))

        if self.on_move is not None:
            self.on_move(left, width)
