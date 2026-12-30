# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""One movement for every change of page: the new one slides in a little from the side you're going to, and from the
other one when you go back. What is in both, as the tabs and the status bar, stays where it is.

hold() before the change. For one frame the new page is laid out with the old one still on the screen, because some of
its parts fit the width or get their picture a frame later: they jumped halfway. The next one starts the movement.
The page is already in its place, where it answers to clicks: what moves is an image of it. The old page isn't mixed
with it, because a mix of two full windows takes four times as long to paint, and it would go in jerks."""

from time import monotonic

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import EASE_EVEN

DURATION = 0.25                 # seconds, with the same curve as the piece of a selector: they move together
DISTANCE = 28                   # pixels
# At an even pace. One that starts fast did most of the way in the first four frames, that are also the longest
EASE = EASE_EVEN
FIRST_OPACITY = 0.6             # with less, the window blinks
FADE = 0.5                      # the page is whole at this part of the way
LONGEST_GAP = 0.07              # seconds between two frames. A slower computer sees the page at once
# Seconds for the image. A page full of covers takes 30 or 40 ms, but only once: the frames that follow paint one flat
# image, whatever is in it
LONGEST_PAINT = 0.07
STRIP = 64                      # pixels of the screen
SETTLE_FRAMES = 1               # with the new page laid out and not shown yet
MAX_FAILURES = 2                # in a row: then it rests for a while, or every page would come with a jerk
REST = 10                       # changes of page


_painting = set()               # the ones whose image can still change
_turning = set()                # the ones on their way


def is_page_coming():
    """What gets to the page now will be in its image: it comes in with it."""
    return bool(_painting)


def is_page_moving():
    """What gets to the page now wouldn't be seen until it's there."""
    return bool(_turning) and not _painting


def _rect(x, y, width, height):
    return Graphene.Rect().init(x, y, width, height)


class PageTurn(Gtk.Box):
    """Holds the content of the window."""

    __gtype_name__ = "DigsikahPageTurn"

    def __init__(self):

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.region = None        # (x, y, width, height) of what moves
        self.direction = (0, 0)   # where it comes from: 1 is the right or the bottom, -1 the left or the top
        self._get_region = None
        self._get_direction = None
        self._is_held = False
        self._image = None
        self._last_node = None
        self._num_settled = 0
        self._settle_id = None
        self._last_time = 0
        self._num_failures = 0
        self._num_to_skip = 0
        self._motion = Motion(self, DURATION, lambda _progress: self.queue_draw(), self._on_end)
        self.connect("unmap", lambda *_args: self.finish())

    def set_content(self, widget):

        for child in list(self):
            self.remove(child)

        if widget is not None:
            widget.set_hexpand(True)
            widget.set_vexpand(True)
            self.append(widget)

    def hold(self, get_region, get_direction):
        """They are called with the new page in its place. Of several calls for the same jump, the first one counts:
        it's the one that knows where you were."""

        if self._is_held or not animations_enabled() or not self.get_mapped():
            return

        self._motion.stop()

        if self._num_to_skip > 0:
            self._num_to_skip -= 1
            return

        self._get_region = get_region
        self._get_direction = get_direction
        self._is_held = True
        self._num_settled = -1
        _painting.add(self)
        _turning.add(self)

        if self._settle_id is None:
            self._settle_id = self.add_tick_callback(self._on_settle)

    def _on_settle(self, *_args):

        self._num_settled += 1
        self.queue_draw()

        if self._is_held and self._num_settled < SETTLE_FRAMES:
            return GLib.SOURCE_CONTINUE

        self._settle_id = None
        return GLib.SOURCE_REMOVE

    def is_turning(self):
        return self._is_held or self._image is not None

    def finish(self):
        """Straight to the end."""

        self._is_held = False
        self._motion.stop()
        self._drop_image()

    def _on_end(self):

        if self._image is not None:
            self._num_failures = 0

        self._drop_image()
        self.queue_draw()

    def _drop_image(self):

        self._image = None
        _painting.discard(self)
        _turning.discard(self)

    def _give_up(self):

        self._drop_image()
        self._num_failures += 1

        if self._num_failures >= MAX_FAILURES:
            self._num_failures = 0
            self._num_to_skip = REST

    def _get_node(self):

        snapshot = Gtk.Snapshot()

        for child in self:
            self.snapshot_child(child, snapshot)

        return snapshot.to_node()

    def _paint_image(self, node):

        native = self.get_native()
        scale = native.get_surface().get_scale()
        snapshot = Gtk.Snapshot()
        snapshot.scale(scale, scale)
        snapshot.append_node(node)
        texture = native.get_renderer().render_texture(
            snapshot.to_node(), _rect(*(value * scale for value in self.region)))
        self._image = self._cut(texture, scale)

    @staticmethod
    def _cut(texture, scale):
        """[(top, height, texture)]. The same pixels in strips that fit in the cache of the processor: painting them
        takes half the time that the whole image does."""

        width, height = texture.get_width(), texture.get_height()

        if scale != int(scale):
            # The edges of a strip would be between two pixels, and they would show
            return [(0, height / scale, texture)]

        downloader = Gdk.TextureDownloader.new(texture)
        downloader.set_format(texture.get_format())
        pixels, stride = downloader.download_bytes()
        strips = []

        for top in range(0, height, STRIP):
            strip_height = min(STRIP, height - top)
            strips.append((top / scale, strip_height / scale, Gdk.MemoryTexture.new(
                width, strip_height, texture.get_format(),
                GLib.Bytes.new_from_bytes(pixels, top * stride, strip_height * stride), stride)))

        return strips

    def _update_region(self):
        """False if there's nothing to move."""

        x, y, width, height = self._get_region()
        left, top = max(0, round(x)), max(0, round(y))
        right, bottom = min(self.get_width(), round(x + width)), min(self.get_height(), round(y + height))
        self.region = (left, top, right - left, bottom - top)
        return right > left and bottom > top

    def _begin(self, node):

        self._is_held = False
        _painting.discard(self)

        if not self._update_region():
            self._drop_image()
            return

        self.direction = self._get_direction()
        start_time = monotonic()
        self._paint_image(node)

        if monotonic() - start_time > LONGEST_PAINT:
            self._give_up()
            return

        self._last_time = 0
        self._motion.start(is_ready=True)

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        node = self._get_node()

        if node is None:
            return

        if self._is_held:
            if self._num_settled < SETTLE_FRAMES and self._last_node is not None:
                # All of it: when what stays has another size in each page, a mix of the two is neither
                snapshot.append_node(self._last_node)
                return

            self._begin(node)

        elif self._image is not None:
            now = monotonic()

            if self._last_time and now - self._last_time > LONGEST_GAP:
                # From inside a frame it can't be stopped: the next step finds nothing to move
                self._give_up()
            elif self._get_distance() == 0 and self._get_opacity() == 1:
                # It's there: from now on, the page itself
                self._drop_image()
                self._num_failures = 0
            else:
                self._last_time = now

        if self._image is None:
            self._last_node = node
            snapshot.append_node(node)
            return

        self._last_node = node
        self._paint_around(snapshot, node)
        self._paint_moving(snapshot)

    def _paint_around(self, snapshot, node):

        left, top, width, height = self.region
        right, bottom = left + width, top + height

        for part in ((0, 0, self.get_width(), top), (0, bottom, self.get_width(), self.get_height() - bottom),
                     (0, top, left, height), (right, top, self.get_width() - right, height)):
            if part[2] > 0 and part[3] > 0:
                snapshot.push_clip(_rect(*part))
                snapshot.append_node(node)
                snapshot.pop()

    def _get_opacity(self):
        """It slows down at the end, as the movement does."""

        missing = 1 - min(1, self._motion.progress / FADE)
        return 1 - (1 - FIRST_OPACITY) * missing ** 2

    def _get_distance(self):
        """In whole pixels of the screen, it's sharp all the way and there's nothing to calculate between them."""

        scale = self.get_native().get_surface().get_scale()
        return round(DISTANCE * scale * (1 - EASE(self._motion.progress))) / scale

    def _paint_moving(self, snapshot):

        left, top, width, _height = self.region
        opacity, distance = self._get_opacity(), self._get_distance()
        horizontal, vertical = self.direction
        snapshot.push_clip(_rect(*self.region))

        left += horizontal * distance
        top += vertical * distance

        for strip_top, strip_height, texture in self._image:
            if opacity < 1:
                snapshot.push_opacity(opacity)

            snapshot.append_texture(texture, _rect(left, top + strip_top, width, strip_height))

            if opacity < 1:
                snapshot.pop()

        snapshot.pop()
