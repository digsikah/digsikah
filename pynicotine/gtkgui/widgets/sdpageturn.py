# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""PROTOTYPE, not to merge before Víctor's choice. SD_TURN = none | fade | slide | rise

One gesture for every change of page. hold() before the change, and the next frame starts the movement by itself: the
new page is laid out once, painted to an image, and only the images move. What's in both (tabs, status bar) stays."""

import os
from time import monotonic

from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import bezier

MODE = os.environ.get("SD_TURN", "none")
DURATION = float(os.environ.get("SD_TURN_TIME", "0.12" if MODE == "fade" else "0.22"))
FADE = 1 if MODE == "fade" else float(os.environ.get("SD_TURN_FADE", "0.5"))
DISTANCE = int(os.environ.get("SD_TURN_PX", "0" if MODE == "fade" else "28"))
START = float(os.environ.get("SD_TURN_START", "0.6"))  # how much of the new page is there in the first frame
EASE = bezier(0.33, 1, 0.68, 1)
MAX_REPAINTS = 3
SLOW = 0.07  # seconds between two frames
LOG = []   # (what, milliseconds)


def rect(x, y, width, height):
    return Graphene.Rect().init(x, y, width, height)


class PageTurn(Gtk.Box):

    __gtype_name__ = "DigsikahPageTurn"

    def __init__(self):

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self._old_node = self._old = self._new = None
        self._get_region = None
        self._get_direction = None
        self._get_page = None      # what's inside the region: painted again if it changes on the way
        self._page_key = None
        self._num_repaints = 0
        self._is_held = False
        self._held_at = 0
        self._motion = Motion(self, DURATION, lambda _progress: self.queue_draw(), self._on_end)

    def set_content(self, widget):

        for child in list(self):
            self.remove(child)

        if widget is not None:
            widget.set_hexpand(True)
            widget.set_vexpand(True)
            self.append(widget)

    def hold(self, get_region, get_direction, get_page):
        """get_region(): (x, y, width, height) of what changes; get_direction(): (horizontal, vertical), -1 to 1. Both
        are called with the new page in its place."""

        if MODE == "none" or not animations_enabled() or not self.get_mapped() or self._is_held:
            return

        self._motion.stop()
        self._held_at = monotonic()
        self._old_node = self._get_node() if MODE == "fade" else None
        self._get_region = get_region
        self._get_direction = get_direction
        self._get_page = get_page
        self._is_held = True
        self.queue_draw()

    def _get_node(self):

        snapshot = Gtk.Snapshot()

        for child in self:
            self.snapshot_child(child, snapshot)

        return snapshot.to_node()

    def _flatten(self, node, region):

        if node is None:
            return None

        native = self.get_native()
        scale = native.get_surface().get_scale()
        snapshot = Gtk.Snapshot()
        snapshot.scale(scale, scale)
        snapshot.append_node(node)
        x, y, width, height = region
        return native.get_renderer().render_texture(
            snapshot.to_node(), rect(x * scale, y * scale, width * scale, height * scale))

    def _begin(self, node):

        self._is_held = False
        self.region = tuple(round(value) for value in self._get_region())
        self.direction = self._get_direction()
        started = monotonic()
        self._old = self._flatten(self._old_node, self.region)
        self._new = self._flatten(node, self.region)
        self._page_key = self._get_page_key()
        self._num_repaints = 0
        self._old_node = None
        LOG.append(("held", (started - self._held_at) * 1000, (monotonic() - started) * 1000, []))
        self._motion.start(is_ready=True)

    def _get_page_key(self):
        """The same while nothing in the page has changed: GTK keeps what each widget looks like."""

        page = self._get_page()

        if page is None or not page.get_mapped():
            return None

        snapshot = Gtk.Snapshot()
        page.get_parent().snapshot_child(page, snapshot)
        node = snapshot.to_node()
        return repr(node).rsplit("(", 1)[-1] if node is not None else None

    def _repaint(self, node):
        """Part of a page gets there a frame or two later (a box that fits the width). Not every time: something in it
        may be moving."""

        if self._num_repaints >= MAX_REPAINTS:
            return

        page_key = self._get_page_key()

        if page_key != self._page_key:
            self._page_key = page_key
            self._num_repaints += 1
            self._new = self._flatten(node, self.region)

    def _on_end(self):
        self._old = self._new = None
        self.queue_draw()

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        node = self._get_node()

        if node is None:
            return

        if self._is_held:
            self._begin(node)

        if self._new is None:
            snapshot.append_node(node)
            return

        now = monotonic()

        if LOG[-1][3] and now - LOG[-1][3][-1] > SLOW:
            # This computer doesn't get there: better the page than a jerk
            self._new = None
            LOG[-1] += ("STOP",)
            snapshot.append_node(node)
            return

        if LOG[-1][3]:
            self._repaint(node)

        LOG[-1][3].append(now)
        x, y, width, height = self.region

        for part in ((0, 0, self.get_width(), y), (0, y + height, self.get_width(), self.get_height() - y - height),
                     (0, y, x, height), (x + width, y, self.get_width() - x - width, height)):
            if part[2] > 0 and part[3] > 0:
                snapshot.push_clip(rect(*part))
                snapshot.append_node(node)
                snapshot.pop()

        progress = self._motion.progress
        fade = min(1, progress / FADE)
        # Whole pixels of the screen: sharp all the way, and nothing to interpolate
        scale = self.get_native().get_surface().get_scale()
        away = round(DISTANCE * scale * (1 - EASE(progress))) / scale
        place = rect(x + self.direction[0] * away, y + self.direction[1] * away, width, height)
        snapshot.push_clip(rect(x, y, width, height))

        if MODE == "fade":
            snapshot.push_cross_fade(fade)

            if self._old is not None:
                snapshot.append_texture(self._old, rect(x, y, width, height))

            snapshot.pop()
            snapshot.append_texture(self._new, place)
            snapshot.pop()

        elif fade < 1 and START < 1:
            # Over nothing, not mixed with the old page: a mix of two full screens takes four times as long to paint
            snapshot.push_opacity(START + (1 - START) * fade)
            snapshot.append_texture(self._new, place)
            snapshot.pop()

        else:
            snapshot.append_texture(self._new, place)

        snapshot.pop()
