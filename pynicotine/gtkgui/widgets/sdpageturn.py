# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""One movement for every change of page: the new one slides in a little from the side you're going to, and from the
other one when you go back. What is in both, as the tabs and the status bar, stays where it is.

hold() before the change, and the next frame starts it. By then the new page is laid out and in its place, where it
already answers to clicks: what moves is an image of it. The old page isn't mixed with it, because a mix of two full
windows takes four times as long to paint, and it would go in jerks."""

from time import monotonic

from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import bezier

DURATION = 0.22                 # seconds
DISTANCE = 28                   # pixels
EASE = bezier(0.33, 1, 0.68, 1)
FIRST_OPACITY = 0.6             # with less, the window blinks
FADE = 0.5                      # the page is whole at this part of the way
LONGEST_GAP = 0.07              # seconds between two frames. A slower computer sees the page at once
LONGEST_PAINT = 0.03            # seconds for the image. With more, the frames won't get there in time either
MAX_REPAINTS = 3
MAX_FAILURES = 2                # in a row: then it rests for a while, or every page would come with a jerk
REST = 10                       # changes of page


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
        self._get_page = None
        self._is_held = False
        self._image = None
        self._painted_page = None
        self._num_repaints = 0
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

    def hold(self, get_region, get_direction, get_page):
        """They are called with the new page in its place. get_page(): the widget with what changes. Of several calls
        for the same jump, the first one counts: it's the one that knows where you were."""

        if self._is_held or not animations_enabled() or not self.get_mapped():
            return

        self._motion.stop()

        if self._num_to_skip > 0:
            self._num_to_skip -= 1
            return

        self._get_region = get_region
        self._get_direction = get_direction
        self._get_page = get_page
        self._is_held = True
        self.queue_draw()

    def is_turning(self):
        return self._is_held or self._image is not None

    def finish(self):
        """Straight to the end."""

        self._is_held = False
        self._motion.stop()

    def _on_end(self):

        if self._image is not None:
            self._num_failures = 0

        self._image = self._painted_page = None
        self.queue_draw()

    def _give_up(self):

        self._image = self._painted_page = None
        self._num_failures += 1

        if self._num_failures >= MAX_FAILURES:
            self._num_failures = 0
            self._num_to_skip = REST

    def _get_node(self):

        snapshot = Gtk.Snapshot()

        for child in self:
            self.snapshot_child(child, snapshot)

        return snapshot.to_node()

    def _get_painted_page(self):
        """The same while nothing in the page changes: GTK keeps what each widget looks like."""

        page = self._get_page()

        if page is None or not page.get_mapped():
            return None

        snapshot = Gtk.Snapshot()
        page.get_parent().snapshot_child(page, snapshot)
        return snapshot.to_node()

    def _paint_image(self, node):

        native = self.get_native()
        scale = native.get_surface().get_scale()
        snapshot = Gtk.Snapshot()
        snapshot.scale(scale, scale)
        snapshot.append_node(node)
        self._image = native.get_renderer().render_texture(
            snapshot.to_node(), _rect(*(value * scale for value in self.region)))

    def _begin(self, node):

        self._is_held = False
        x, y, width, height = self._get_region()
        left, top = max(0, round(x)), max(0, round(y))
        right, bottom = min(self.get_width(), round(x + width)), min(self.get_height(), round(y + height))

        if right <= left or bottom <= top:
            return

        self.region = (left, top, right - left, bottom - top)
        self.direction = self._get_direction()
        self._num_repaints = 0
        self._painted_page = self._get_painted_page()
        start_time = monotonic()
        self._paint_image(node)

        if monotonic() - start_time > LONGEST_PAINT:
            self._give_up()
            return

        self._last_time = 0
        self._motion.start(is_ready=True)

    def _repaint_if_changed(self, node):
        """A part of the page may get there a frame or two after the rest (a box that fits the width). Only a few times:
        something in it may be moving."""

        if self._num_repaints >= MAX_REPAINTS:
            return

        painted_page = self._get_painted_page()

        if painted_page != self._painted_page:
            self._painted_page = painted_page
            self._num_repaints += 1
            self._paint_image(node)

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        node = self._get_node()

        if node is None:
            return

        if self._is_held:
            self._begin(node)

        elif self._image is not None:
            now = monotonic()

            if self._last_time and now - self._last_time > LONGEST_GAP:
                # From inside a frame it can't be stopped: the next step finds nothing to move
                self._give_up()
            else:
                self._last_time = now
                self._repaint_if_changed(node)

        if self._image is None:
            snapshot.append_node(node)
            return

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

    def _paint_moving(self, snapshot):

        left, top, width, height = self.region
        progress = self._motion.progress
        opacity = FIRST_OPACITY + (1 - FIRST_OPACITY) * min(1, progress / FADE)
        # In whole pixels of the screen, it's sharp all the way and there's nothing to calculate between them
        scale = self.get_native().get_surface().get_scale()
        distance = round(DISTANCE * scale * (1 - EASE(progress))) / scale
        horizontal, vertical = self.direction
        snapshot.push_clip(_rect(*self.region))

        if opacity < 1:
            snapshot.push_opacity(opacity)

        snapshot.append_texture(
            self._image, _rect(left + horizontal * distance, top + vertical * distance, width, height))

        if opacity < 1:
            snapshot.pop()

        snapshot.pop()
