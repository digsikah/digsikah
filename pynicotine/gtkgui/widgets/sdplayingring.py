# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The light that crosses the ring of the artist who is playing, from one side to the other, and rests before the next.
Paused, or with the animations of Windows off, the ring is still. While it rests, and out of sight, it costs nothing."""

from math import cos
from math import pi
from time import monotonic

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdplayingbars import ScreenWatch
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale

CROSS_TIME = 1.2         # seconds
REST_TIME = 2.8
FADE_TIME = 0.25         # when it's paused halfway
LIGHT_WIDTH = 0.4        # of the ring
DIRECTION = (0.94, 0.34)  # to the right and a little down
NUM_STEPS = 8            # from its edge to its middle


class PlayingRing(Gtk.Box):
    """Around a picture in a circle. The ring is the outline of .sd-artist-ring, and the light has the color of this
    one. GTK paints an outline over what its widget draws, so they are two."""

    __gtype_name__ = "DigsikahPlayingRing"

    def __init__(self, child, width, gap, **kwargs):
        """width, gap: those of the outline in the style sheet."""

        super().__init__(**kwargs)
        self.width = width
        self.gap = gap
        self.is_playing = False
        self._started_at = 0
        self._paused_at = 0      # 0 while it plays
        self._tick_id = 0        # while the light crosses
        self._rest_id = 0        # until the next one

        self.ring = Gtk.Box()
        self.ring.append(child)
        self.append(self.ring)
        add_css_class(self.ring, "sd-artist-ring")
        add_css_class(self, "sd-playing-ring")
        self._watch = ScreenWatch(self, self._update_timer)

    def set_playing(self, is_playing, is_ring_shown=True):

        if not is_ring_shown:
            # Another artist in the same place: the light doesn't wait to go out
            self.is_playing = False
            self._stop()
            return

        if is_playing == self.is_playing:
            return

        self.is_playing = is_playing
        self._paused_at = 0 if is_playing else monotonic()

        if is_playing:
            self._stop()

        self._update_timer()

    def is_crossing(self):
        return self._tick_id != 0

    def is_moving(self):
        return self._tick_id != 0 or self._rest_id != 0

    def _update_timer(self, *_args):

        if self.is_playing and self._watch.is_seen():
            if not self.is_moving():
                self._cross()

        elif not self.is_crossing() or not self._watch.is_seen():
            # A light that is paused halfway goes out by itself
            self._stop()

    def _cross(self):

        self._rest_id = 0
        self._started_at = monotonic()
        self._tick_id = self.add_tick_callback(self._on_frame)
        return GLib.SOURCE_REMOVE

    def _stop(self):

        if self._rest_id:
            GLib.source_remove(self._rest_id)
            self._rest_id = 0

        if self._tick_id:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = 0
            self.queue_draw()

    def _on_frame(self, _widget, frame_clock):

        self.queue_draw()
        now = frame_clock.get_frame_time() / 1000000

        if now - self._started_at < CROSS_TIME and self._get_strength(now) > 0:
            return GLib.SOURCE_CONTINUE

        self._tick_id = 0

        if self.is_playing:
            self._rest_id = GLib.timeout_add(int(REST_TIME * 1000), self._cross)

        return GLib.SOURCE_REMOVE

    def _get_strength(self, now):
        return max(0, 1 - (now - self._paused_at) / FADE_TIME) if self._paused_at else 1

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        Gtk.Box.do_snapshot(self, snapshot)

        if self._tick_id:
            now = self.get_frame_clock().get_frame_time() / 1000000
            self._paint_light(snapshot, min(1, max(0, now - self._started_at) / CROSS_TIME), self._get_strength(now))

    def _paint_light(self, snapshot, progress, strength):

        # As GTK rounds the outline
        width, gap = (int(size * get_ui_scale() + 0.5) for size in (self.width, self.gap))
        edge = width + gap
        size = self.get_width() + 2 * edge
        bounds = Graphene.Rect().init(-edge, -edge, size, size)
        ring = Gsk.RoundedRect()
        ring.init_from_rect(bounds, size / 2)

        progress = progress * progress * (3 - 2 * progress)
        half = size * LIGHT_WIDTH / 2
        middle = (size / 2 + half) * (2 * progress - 1)
        start, end = (
            Graphene.Point().init(*(size / 2 - edge + part * distance for part in DIRECTION))
            for distance in (middle - half, middle + half))
        color = self.get_color()
        stops = []

        for step in range(-NUM_STEPS, NUM_STEPS + 1):
            part = step / NUM_STEPS
            stop = Gsk.ColorStop()
            stop.offset = (part + 1) / 2
            stop.color = _with_alpha(color, color.alpha * strength * (0.5 + 0.5 * cos(pi * part)) ** 1.3)
            stops.append(stop)

        # Only where the ring is
        opaque = _with_alpha(color, 1)
        snapshot.push_mask(Gsk.MaskMode.ALPHA)
        snapshot.append_border(ring, [width] * 4, [opaque] * 4)
        snapshot.pop()
        snapshot.append_linear_gradient(bounds, start, end, stops)
        snapshot.pop()


def _with_alpha(color, alpha):

    new_color = Gdk.RGBA()
    new_color.red, new_color.green, new_color.blue, new_color.alpha = color.red, color.green, color.blue, alpha
    return new_color
