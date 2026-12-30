# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The covers of a page growing or shrinking to their new place when you choose another size. The list is laid out once,
already as it ends up; this widget, over it, paints the covers on their way there, so no row is measured again.

The texts are {(what it is, its place): its node}. Those that are the same in the same place, before and after, don't
fade: what you didn't change stays as it was."""

from typing import NamedTuple

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdpagemotion import flatten
from pynicotine.gtkgui.widgets.sdslide import bezier

DURATION = 0.333                  # seconds, and the curve: those of Windows for what goes from one point to another
EASE = bezier(0.55, 0.55, 0, 1)
SMALLEST = 0.8                    # what wasn't in sight appears from this size
TEXTS_OUT = 0.25                  # the old texts are gone by then
SAME_PLACE = 0.5                  # less than this, in pixels, isn't moving
TEXTS_IN = 0.4                    # and the new ones start here


class Piece(NamedTuple):
    """Something of the list that moves: where it is over the list, and what it looks like."""

    rect: tuple     # left, top, width
    size: float     # the width it was painted for
    paint: object   # paint(snapshot), from its top left corner


class GridMotion(Gtk.Widget):
    """Over the list, which it hides while it moves. hold() with what is in sight, then go() when the list has its new
    rows in place."""

    __gtype_name__ = "DigsikahGridMotion"

    def __init__(self, view):

        super().__init__(can_target=False, overflow=Gtk.Overflow.HIDDEN, visible=False,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.view = view
        self._old_pieces = {}
        self._new_pieces = {}
        self._old_texts = {}
        self._new_texts = {}
        self._motion = Motion(self, DURATION, self._on_step, self._on_end)
        self.is_held = False      # from hold() until it ends
        # Off the screen there are no frames: the list would stay hidden
        self.connect("unmap", lambda *_args: self.finish())

    def hold(self, pieces, texts):
        """What was in sight stays while the list changes. Halfway through another change, it goes on from there."""

        if self.is_held:
            if self._new_pieces:
                pieces = {key: Piece(self._get_rect(key), piece.size, piece.paint)
                          for key, piece in self._new_pieces.items()}
                # The others were halfway through their fading
                texts = {key: node for key, node in self._new_texts.items() if key in self._old_texts}
            else:
                pieces = self._old_pieces
                texts = self._old_texts

        self._stop()
        self._old_pieces = {key: Piece(piece.rect, piece.size, _keep(piece)) for key, piece in pieces.items()}
        self._new_pieces = {}
        self._old_texts = texts
        self._new_texts = {}
        self.is_held = True
        self.view.set_opacity(0)
        self.set_visible(True)
        self.queue_draw()

    def is_moving(self):
        return self._motion.is_running()

    def go(self, pieces, texts):

        if (pieces.keys() == self._old_pieces.keys() and texts.keys() == self._old_texts.keys()
                and all(self._is_still(key, piece) for key, piece in pieces.items())):
            # Another size and back, before anything moved
            self.finish()
            return

        # An image of each one, already of its size. Painted from the whole picture, each cover was made small again in
        # every frame, and only 25 of them came in a second
        self._old_pieces = {key: self._flatten(piece) if key not in pieces else piece
                            for key, piece in self._old_pieces.items()}
        self._new_pieces = {key: piece if self._is_still(key, piece) else self._flatten(piece)
                            for key, piece in pieces.items()}
        self._new_texts = texts
        self._motion.start()
        self.queue_draw()

    def _is_still(self, key, piece):
        """It doesn't move: as an image, it would only look a bit blurred meanwhile."""

        old_piece = self._old_pieces.get(key)
        return old_piece is not None and all(
            abs(start - end) < SAME_PLACE for start, end in zip(old_piece.rect, piece.rect))

    def _flatten(self, piece):

        snapshot = Gtk.Snapshot()
        piece.paint(snapshot)
        node = flatten(self, snapshot.to_node(), Gsk.ScalingFilter.LINEAR)
        return piece._replace(paint=lambda snapshot: node is not None and snapshot.append_node(node))

    def finish(self):
        """Straight to the end."""

        if self.is_held:
            self._stop()
            self._show_view()

    def _stop(self):
        self.is_held = False
        self._motion.stop()

    def _on_step(self, _progress):
        self.queue_draw()

    def _on_end(self):
        if self.is_held:
            self._show_view()

    def _show_view(self):

        self.is_held = False
        self._old_pieces = {}
        self._new_pieces = {}
        self._old_texts = {}
        self._new_texts = {}
        self.view.set_opacity(1)
        self.set_visible(False)

    def _get_rect(self, key):
        """Where one of the new ones is now."""

        amount = EASE(self._motion.progress)
        left, top, width = self._new_pieces[key].rect
        old_piece = self._old_pieces.get(key)

        if old_piece is None:
            scale = SMALLEST + (1 - SMALLEST) * amount
            offset = width * (1 - scale) / 2
            return left + offset, top + offset, width * scale

        return tuple(start + (end - start) * amount for start, end in zip(old_piece.rect, (left, top, width)))

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        progress = self._motion.progress if self._new_pieces else 0
        amount = EASE(progress)

        # Under the covers, which go over them
        still_keys = self._old_texts.keys() & self._new_texts.keys()

        for key in still_keys:
            snapshot.append_node(self._new_texts[key])

        for texts, opacity in ((self._old_texts, 1 - progress / TEXTS_OUT),
                               (self._new_texts, (progress - TEXTS_IN) / (1 - TEXTS_IN))):
            if opacity > 0:
                snapshot.push_opacity(min(1, opacity))

                for key, node in texts.items():
                    if key not in still_keys:
                        snapshot.append_node(node)

                snapshot.pop()

        for key, piece in self._old_pieces.items():
            if key not in self._new_pieces:
                _paint(snapshot, piece, piece.rect, 1 - 2 * amount)

        # What goes away and what comes don't mix: one in the first half of the way, the other in the second
        for key, piece in self._new_pieces.items():
            if key not in self._old_pieces:
                _paint(snapshot, piece, self._get_rect(key), 2 * amount - 1)

        for key, piece in self._new_pieces.items():
            if key in self._old_pieces:
                _paint(snapshot, piece, self._get_rect(key), 1)


def _keep(piece):
    """What it looks like now, as its widget is about to show something else."""

    snapshot = Gtk.Snapshot()
    piece.paint(snapshot)
    node = snapshot.to_node()
    return lambda snapshot: node is not None and snapshot.append_node(node)


def _paint(snapshot, piece, rect, opacity):

    if opacity <= 0:
        return

    left, top, width = rect
    scale = width / piece.size
    snapshot.save()
    snapshot.translate(Graphene.Point().init(left, top))
    snapshot.scale(scale, scale)

    if opacity < 1:
        snapshot.push_opacity(opacity)

    piece.paint(snapshot)

    if opacity < 1:
        snapshot.pop()

    snapshot.restore()
