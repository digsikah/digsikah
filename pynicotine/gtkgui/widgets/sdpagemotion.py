# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""From the cover of an album to its page and back: the cover goes from one place to the other and changes its size, as
the connected animations of Windows, and the rest of the page changes under it. The new page is laid out once, already
as it ends up; this widget, over it, paints both and the cover on its way."""

from math import ceil
from math import floor

from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdpageturn import FIRST_OPACITY
from pynicotine.gtkgui.widgets.sdpageturn import cut
from pynicotine.gtkgui.widgets.sdslide import EASE_EVEN

DURATION = 0.333                  # seconds: the cover may cross the whole window
EASE = EASE_EVEN
FADE = 0.45                       # the pages have changed at this part of the way, and the cover gets there alone


def _get_area(widget, page, is_cut=True):
    """The part of the page that is over this widget: (left, top, width, height). is_cut=False: all of it."""

    bounds = page.get_bounds()

    if not is_cut:
        left, top = floor(bounds.get_x()), floor(bounds.get_y())
        return (left, top, ceil(bounds.get_x() + bounds.get_width()) - left,
                ceil(bounds.get_y() + bounds.get_height()) - top)

    left, top = max(0, floor(bounds.get_x())), max(0, floor(bounds.get_y()))
    right = min(widget.get_width(), ceil(bounds.get_x() + bounds.get_width()))
    bottom = min(widget.get_height(), ceil(bounds.get_y() + bounds.get_height()))
    return left, top, right - left, bottom - top


def _paint_area(widget, page, area):
    """(texture, scale). As sharp as the page: when the movement ends you don't see the change."""

    native = widget.get_native()
    scale = native.get_surface().get_scale()
    snapshot = Gtk.Snapshot()
    snapshot.scale(scale, scale)
    snapshot.append_node(page)
    texture = native.get_renderer().render_texture(
        snapshot.to_node(), Graphene.Rect().init(*(value * scale for value in area)))
    return texture, scale


def flatten(widget, page, scaling_filter=None, is_cut=True):
    """A page over this widget, of its size, as a single image. Painting a hundred covers again in every frame, each one
    to its size, is what would make it jerky.

    scaling_filter: a quicker one, for an image that changes its size on its way. is_cut=False: also what is outside of
    the widget."""

    if page is None:
        return None

    area = _get_area(widget, page, is_cut)

    if area[2] <= 0 or area[3] <= 0:
        return None

    texture, _scale = _paint_area(widget, page, area)
    snapshot = Gtk.Snapshot()
    bounds = Graphene.Rect().init(*area)

    if scaling_filter is None:
        snapshot.append_texture(texture, bounds)
    else:
        snapshot.append_scaled_texture(texture, scaling_filter, bounds)

    return snapshot.to_node()


def get_strips(widget, page):
    """[(place, image)] of a page over this widget, a few lines each (see cut)."""

    if page is None:
        return []

    left, top, width, height = area = _get_area(widget, page)

    if width <= 0 or height <= 0:
        return []

    texture, scale = _paint_area(widget, page, area)
    return [(Graphene.Rect().init(left, top + strip_top, width, strip_height), image)
            for strip_top, strip_height, image in cut(texture, scale)]


class PageMotion(Gtk.Widget):
    """Over the Gtk.Stack of the pages, which it hides while it moves: hold(), change the page, and go() once it's
    ready."""

    __gtype_name__ = "DigsikahPageMotion"

    def __init__(self, stack, header):
        """header: what is above the pages, and may change of height with them."""

        super().__init__(can_target=False, visible=False,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.stack = stack
        self.header = header
        self.is_held = False      # from hold() until it ends
        self.texture = None       # the image of the cover that is on its way, meanwhile
        self._old_page = None     # with what was above it
        self._old_top = 0         # where the pages started
        self._strips = []
        self._old_cover = None    # (what it looks like, its place)
        self._new_cover = None
        self._hidden_cover = None
        self._motion = Motion(self, DURATION, self._on_step, self._on_end)
        # Off the screen there are no frames: the page would stay hidden
        self.connect("unmap", lambda *_args: self.finish())

    def hold(self, cover):
        """The page stays in sight while it changes. cover: where the movement leaves from, or None. False if there
        will be no movement."""

        self.finish()

        if not animations_enabled() or not self.stack.get_mapped():
            return False

        self._old_cover = self._keep(cover)

        if self._old_cover is not None:
            cover.set_opacity(0)
            self.texture = cover.picture.texture if cover.picture is not None else None

        self._old_top = self._get_top()
        self._old_page = self._paint_all()

        if self._old_cover is not None:
            cover.set_opacity(1)

        self.is_held = True
        self.header.set_opacity(0)
        self.stack.set_opacity(0)
        self.set_visible(True)
        self.queue_draw()
        return True

    def go(self, cover, can_wait=False):
        """False if the page has no place yet, the first time it's opened: with can_wait, nothing moves."""

        if not self.is_held or self._motion.is_running():
            return True

        self._new_cover = self._keep(cover) if self._old_cover is not None else None

        if self._new_cover is not None:
            self._hidden_cover = cover
            cover.set_opacity(0)

        snapshot = Gtk.Snapshot()
        self.stack.snapshot_child(self.stack.get_visible_child(), snapshot)
        new_page = snapshot.to_node()

        if new_page is None and can_wait:
            if self._hidden_cover is not None:
                # In sight for the next try, or it wouldn't be found
                self._hidden_cover.set_opacity(1)
                self._hidden_cover = None

            return False

        if self._old_cover is not None:
            # It leaves from where it was in the window
            node, (left, top, size) = self._old_cover
            self._old_cover = node, (left, top + self._old_top - self._get_top(), size)

        self._strips = get_strips(self.stack, new_page)
        self._old_page = None
        self.header.set_opacity(1)
        self._motion.start(is_ready=True)
        self.queue_draw()
        return True

    def is_moving(self):
        return self._motion.is_running()

    def finish(self):
        """Straight to the end."""

        if self.is_held:
            self.is_held = False
            self._motion.stop()
            self._show_page()

    def _on_step(self, _progress):
        self.queue_draw()

    def _on_end(self):
        if self.is_held:
            self._show_page()

    def _show_page(self):

        self.is_held = False
        self.texture = None
        self._old_page = self._old_cover = self._new_cover = None
        self._strips = []

        if self._hidden_cover is not None:
            self._hidden_cover.set_opacity(1)
            self._hidden_cover = None

        self.header.set_opacity(1)
        self.stack.set_opacity(1)
        self.set_visible(False)

    def _get_top(self):
        """Where the pages start, from the top of what is above them."""

        parent = self.header.get_parent()
        is_valid, bounds = self.stack.compute_bounds(parent)
        return bounds.get_y() if is_valid else 0

    def _paint_all(self):
        """The page with what is above it, as they are now, from the corner of the page."""

        parent = self.header.get_parent()
        snapshot = Gtk.Snapshot()
        snapshot.push_clip(Graphene.Rect().init(0, 0, self.stack.get_width(), self.stack.get_height()))
        self.stack.snapshot_child(self.stack.get_visible_child(), snapshot)
        snapshot.pop()

        if self.header.get_mapped():
            is_valid, bounds = self.stack.compute_bounds(parent)

            if is_valid:
                snapshot.translate(Graphene.Point().init(-bounds.get_x(), -bounds.get_y()))
                parent.snapshot_child(self.header, snapshot)

        return snapshot.to_node()

    def _keep(self, cover):
        """(What it looks like, from its corner; its place over the pages), or None if it isn't in sight."""

        if cover is None or not cover.get_mapped():
            return None

        is_valid, bounds = cover.compute_bounds(self.stack)
        is_placed, place = cover.compute_bounds(cover.get_parent())

        if not is_valid or not is_placed or not bounds.get_width():
            return None

        if bounds.get_y() + bounds.get_height() <= 0 or bounds.get_y() >= self.stack.get_height():
            return None

        snapshot = Gtk.Snapshot()
        snapshot.translate(Graphene.Point().init(-place.get_x(), -place.get_y()))
        cover.get_parent().snapshot_child(cover, snapshot)
        node = snapshot.to_node()

        if node is None:
            return None

        return node, (bounds.get_x(), bounds.get_y(), bounds.get_width())

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        progress = self._motion.progress if self._motion.is_running() else 0
        fade = min(1, progress / FADE)

        if self._old_page is not None:
            # Until the new one is ready, all of it where it was: what is above it may have another height already
            snapshot.save()
            snapshot.translate(Graphene.Point().init(0, self._old_top - self._get_top()))
            snapshot.append_node(self._old_page)

            if self._old_cover is not None:
                _paint_cover(snapshot, self._old_cover, self._old_cover[1], 1)

            snapshot.restore()
            return

        snapshot.push_clip(Graphene.Rect().init(0, 0, self.get_width(), self.get_height()))

        # As every other page that comes in. Mixing it with the old one takes 30 ms of each frame in a large window, and
        # the cover began its way in jumps
        opacity = 1 - (1 - FIRST_OPACITY) * (1 - fade) ** 2

        for place, image in self._strips:
            if opacity < 1:
                snapshot.push_opacity(opacity)

            snapshot.append_texture(image, place)

            if opacity < 1:
                snapshot.pop()

        self._paint_moving_cover(snapshot, progress, 1 - fade)
        snapshot.pop()

    def _paint_moving_cover(self, snapshot, progress, opacity):

        if self._old_cover is None:
            return

        if self._new_cover is None:
            # It has nowhere to go
            _paint_cover(snapshot, self._old_cover, self._old_cover[1], opacity)
            return

        amount = EASE(progress)
        rect = tuple(start + (end - start) * amount for start, end in zip(self._old_cover[1], self._new_cover[1]))
        # The larger one has more detail
        _paint_cover(snapshot, max(self._old_cover, self._new_cover, key=lambda cover: cover[1][2]), rect, 1)


def _paint_cover(snapshot, cover, rect, opacity):

    if opacity <= 0:
        return

    node, (_left, _top, node_width) = cover
    left, top, width = rect
    scale = width / node_width
    snapshot.save()
    snapshot.translate(Graphene.Point().init(left, top))
    snapshot.scale(scale, scale)

    if opacity < 1:
        snapshot.push_opacity(opacity)

    snapshot.append_node(node)

    if opacity < 1:
        snapshot.pop()

    snapshot.restore()
