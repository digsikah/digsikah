# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The same albums seen in another way: each cover that is in both views goes from its place in one to its place in the
other, and what is around them changes meanwhile. What the web calls a view transition.

As GridMotion, with a new view that is laid out once and painted from images, but inside of a page that scrolls: only
what is in sight is painted, and the header of the views, with the selector that you pressed, is painted as it is in
every frame."""

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdgridmotion import GridMotion
from pynicotine.gtkgui.widgets.sdgridmotion import Piece
from pynicotine.gtkgui.widgets.sdgridmotion import paint_piece
from pynicotine.gtkgui.widgets.sdpagemotion import flatten
from pynicotine.gtkgui.widgets.sdpagemotion import get_strips
from pynicotine.gtkgui.widgets.sdslide import EASE_EVEN

DURATION = 0.333       # seconds, and the curve: those of the cover that goes to the page of its album
OLD_OUT = 0.3          # what was around the covers is gone at this part of the way
NEW_IN = 0.1           # what there will be starts to come at this one
NEW_WHOLE = 0.75       # and it's all there


class ViewMotion(GridMotion):
    """Over the column of the views, inside of the scrolled page. hold(), change the view, and go_to() it."""

    __gtype_name__ = "DigsikahViewMotion"

    ease = staticmethod(EASE_EVEN)
    texts_out = OLD_OUT

    def __init__(self, scrolled):

        super().__init__(None)
        # The old view may be longer than the column is now
        self.set_overflow(Gtk.Overflow.VISIBLE)
        self.scrolled = scrolled
        self.header = None        # what stays over both views
        self.widgets = ()         # those of the new view, hidden while it moves. The first one holds the header
        self._motion.duration = DURATION
        self._get_view = None
        self._old_top = 0         # where the column was, from the top of what is in sight
        self._strips = []
        self._tick_id = None
        self._num_frames = 0
        self._still_callback = None

    def hold_view(self, view):
        """view: what get_view() gives in go_to(). Nothing will move if this isn't on the screen."""

        if not animations_enabled() or not self.get_parent().get_mapped():
            self.finish()
            return

        self.header, widgets, covers = view
        # From where they are, if it's on its way
        old_top = self._get_top()
        self.hold(self._get_pieces(covers), self._paint_around(widgets, covers))
        self._old_top = old_top

    def go_to(self, get_view):
        """With the new view in the column. get_view(): (the header, all the widgets of the column,
        [(key, cover)]), once they have their place."""

        if not self.is_held:
            return

        self._get_view = get_view
        self.header, self.widgets, _covers = get_view()
        self._set_view_opacity(0)
        self._num_frames = 0

        if self._tick_id is None:
            self._tick_id = self.add_tick_callback(self._on_tick)

    def call_when_still(self, callback):
        """Now, or once it gets there: for the rest of the view, that would make it jerky."""

        if self.is_held:
            self._still_callback = callback
        else:
            callback()

    def _on_tick(self, *_args):

        self._num_frames += 1

        if self._num_frames < 2 and self.is_held:
            # The new view gets its place in this frame
            return GLib.SOURCE_CONTINUE

        self._tick_id = None

        if self.is_held:
            self._start()

        return GLib.SOURCE_REMOVE

    def _start(self):

        self.header, widgets, covers = self._get_view()
        self._set_view_opacity(1)
        # Only what is in sight in both views moves. The rest changes with what is around, in a single image: one for
        # each of twenty covers took 100 ms
        pieces = {key: piece for key, piece in self._get_pieces(covers).items() if key in self._old_pieces}
        around = self._paint_around(widgets, [(key, cover) for key, cover in covers if key in pieces])
        self._set_view_opacity(0)

        # A shorter page may have scrolled: they leave from where they were in the window
        offset = self._get_offset()
        old_view = Gtk.Snapshot()
        old_view.translate(Graphene.Point().init(0, offset))

        if self._old_texts is not None:
            old_view.append_node(self._old_texts)

        for key, piece in self._old_pieces.items():
            if key not in pieces:
                paint_piece(old_view, piece, piece.rect, 1)

        self._old_texts = flatten(self, old_view.to_node(), is_cut=False)
        self._old_pieces = {
            key: piece._replace(rect=(piece.rect[0], piece.rect[1] + offset, piece.rect[2]))
            for key, piece in self._old_pieces.items() if key in pieces}

        self._old_top = self._get_top()
        self._strips = get_strips(self, around)
        self.go(pieces, None, is_ready=True)

    def go(self, pieces, texts, is_ready=False):

        old_pieces = self._old_pieces
        super().go(pieces, texts, is_ready)

        for key, piece in self._new_pieces.items():
            if key in old_pieces and old_pieces[key].size > piece.size:
                # The larger one has more detail
                self._new_pieces[key] = self._flatten(old_pieces[key])._replace(rect=piece.rect)

    def _stop(self):
        super()._stop()
        self._strips = []

    def _show_view(self):

        super()._show_view()
        self._strips = []
        self.header = None
        self.widgets = ()
        self._get_view = None
        callback, self._still_callback = self._still_callback, None

        if callback is not None:
            callback()

    def _set_view_opacity(self, opacity):
        for widget in self.widgets:
            widget.set_opacity(opacity)

    # What is in sight #

    def _get_top(self):
        is_valid, point = self.get_parent().compute_point(self.scrolled, Graphene.Point())
        return point.y if is_valid else 0

    def _get_offset(self):
        return self._old_top - self._get_top()

    def _get_header_height(self):
        is_valid, bounds = self.header.compute_bounds(self.get_parent())
        return bounds.get_y() + bounds.get_height() if is_valid else 0

    def _get_pieces(self, covers):

        pieces = {}
        top = -self._get_top()
        bottom = top + self.scrolled.get_height()

        for key, cover in covers:
            is_valid, bounds = cover.compute_bounds(self.get_parent())

            if not is_valid or not bounds.get_width():
                continue

            if bounds.get_y() >= bottom or bounds.get_y() + bounds.get_height() <= top:
                continue

            pieces[key] = Piece((bounds.get_x(), bounds.get_y(), bounds.get_width()), bounds.get_width(),
                                lambda snapshot, cover=cover: _paint_widget(snapshot, cover, cover))

        return pieces

    def _paint_around(self, widgets, covers):
        """What is in sight of the view, without its header nor the covers."""

        parent = self.get_parent()
        top = -self._get_top()
        bottom = top + self.scrolled.get_height()
        top = min(bottom, max(top, self._get_header_height()))
        snapshot = Gtk.Snapshot()
        snapshot.push_clip(Graphene.Rect().init(0, top, parent.get_width(), bottom - top))

        for _key, cover in covers:
            cover.set_opacity(0)

        for widget in widgets:
            if widget.get_visible():
                _paint_widget(snapshot, widget, parent)

        for _key, cover in covers:
            cover.set_opacity(1)

        snapshot.pop()
        return snapshot.to_node()

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self.header is None:
            return

        height = self._get_header_height()
        # With the box that it's in
        snapshot.push_clip(Graphene.Rect().init(0, 0, self.get_width(), height))
        _paint_widget(snapshot, self.header.get_parent(), self)
        snapshot.pop()

        # In a page that scrolls back, the old view would go over it
        snapshot.push_clip(Graphene.Rect().init(
            0, height, self.get_width(), max(self.get_height(), self.scrolled.get_height() - self._get_top())))

        if not self._motion.is_running():
            # The old view, until the new one has its place
            snapshot.translate(Graphene.Point().init(0, self._get_offset()))
        else:
            self._paint_new_view(snapshot)

        GridMotion.do_snapshot(self, snapshot)
        snapshot.pop()

    def _paint_new_view(self, snapshot):

        opacity = (self._motion.progress - NEW_IN) / (NEW_WHOLE - NEW_IN)

        if opacity <= 0:
            return

        for place, image in self._strips:
            if opacity < 1:
                snapshot.push_opacity(opacity)

            snapshot.append_texture(image, place)

            if opacity < 1:
                snapshot.pop()


def _paint_widget(snapshot, widget, origin):
    """As it is now, in its place from the corner of another one."""

    parent = widget.get_parent()
    is_valid, point = parent.compute_point(origin, Graphene.Point())

    if is_valid:
        snapshot.save()
        snapshot.translate(point)
        parent.snapshot_child(widget, snapshot)
        snapshot.restore()
