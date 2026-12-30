# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bubble of the guided tour, painted inside the window. A popover is a window of its own: it can't travel with the
light from one stop to the next, it can only show up in the new place."""

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class

TAIL_WIDTH = 18
TAIL_HEIGHT = 9
CORNER = 8
MARGIN = 8             # to the edges of the window
RISE = 12              # it comes up a little as it shows
TOP, LEFT = "top", "left"


class Room(Gtk.Widget):
    """Holds a text and grows or shrinks to the height of the next one, little by little."""

    __gtype_name__ = "SdTourRoom"

    def __init__(self, child):

        super().__init__(overflow=Gtk.Overflow.HIDDEN)
        self.child = child
        self.height = None      # None: as high as the text
        child.set_parent(self)

    def set_height(self, height):

        if height != self.height:
            self.height = height
            self.queue_resize()

    def do_dispose(self):
        self.child.unparent()

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):  # pylint: disable=arguments-differ

        minimum, natural, _minimum_baseline, _natural_baseline = self.child.measure(orientation, for_size)

        if orientation == Gtk.Orientation.VERTICAL and self.height is not None:
            minimum = natural = self.height

        return minimum, natural, -1, -1

    def do_size_allocate(self, width, height, _baseline):  # pylint: disable=arguments-differ
        needed_height = self.child.measure(Gtk.Orientation.VERTICAL, width)[0]
        self.child.allocate(width, max(height, needed_height), -1, None)


class _Tail(Gtk.Widget):
    """Only for its colour, which is that of the piece it comes out of."""

    __gtype_name__ = "SdTourTail"


class TourBubble(Gtk.Widget):
    """As large as the window, and empty but for the bubble."""

    __gtype_name__ = "SdTourBubble"

    def __init__(self, child):

        super().__init__(hexpand=True, vexpand=True, opacity=0)
        add_css_class(self, "sd-tour-bubble")
        self.lift = 0                   # how far under its place it is
        self.rect = None                # (x, y, width, height) of the box, without its tail
        self.tail = (TOP, 0, 0, 0)      # side, where on the box (x, y), how much is out (0 to 1)
        self.child = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.child, "sd-tour-box")
        self.child.append(child)
        self.child.set_parent(self)
        self.tail_piece = _Tail()
        add_css_class(self.tail_piece, "sd-tour-tail")
        self.tail_piece.set_parent(self)

    def do_dispose(self):

        self.child.unparent()
        self.tail_piece.unparent()

    def do_measure(self, _orientation, _for_size):  # pylint: disable=arguments-differ
        return 0, 0, -1, -1

    def set_shown(self, amount):
        """From 0 to 1, as the dim comes and goes."""

        self.set_opacity(amount)
        lift = round(RISE * get_ui_scale() * (1 - amount))

        if lift != self.lift:
            self.lift = lift
            self.queue_allocate()
            self.queue_draw()

    def do_contains(self, x, y):  # pylint: disable=arguments-differ

        if self.rect is None:
            return False

        left, top, width, height = self.rect
        return left <= x <= left + width and top <= y <= top + height

    def get_size(self):
        """(width, height) of the box with what it has now."""

        width = self.child.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        return width, self.child.measure(Gtk.Orientation.VERTICAL, width)[1]

    def get_place(self, side, target, size):
        """(rect, tail) of a box of that size for a target (left, top, right, bottom, the point where it's looked at)"""

        left, _top, right, bottom, point = target
        width, height = size
        scale = get_ui_scale()
        tail_height = round(TAIL_HEIGHT * scale)
        margin = round(MARGIN * scale)
        away = round((CORNER + TAIL_WIDTH / 2) * scale)

        if side == LEFT:
            x = right + tail_height
            y = point - height / 2
        else:
            # On the right of the window it grows to the left, so its edge doesn't cut it
            x = left if point <= self.get_width() * 0.75 else right - width
            y = bottom + tail_height

        x = round(max(margin, min(x, self.get_width() - width - margin)))
        y = round(max(margin, min(y, self.get_height() - height - margin)))

        if side == LEFT:
            tail = (side, 0, max(away, min(point - y, height - away)), 1)
        else:
            tail = (side, max(away, min(point - x, width - away)), 0, 1)

        return (x, y, width, height), tail

    def place(self, rect, tail):

        if (rect, tail) == (self.rect, self.tail):
            return

        self.rect, self.tail = rect, tail

        if tail[0] == TOP:
            add_css_class(self.tail_piece, "sd-on-art")
        else:
            remove_css_class(self.tail_piece, "sd-on-art")

        self.queue_allocate()
        self.queue_draw()

    def do_size_allocate(self, _width, _height, _baseline):  # pylint: disable=arguments-differ

        self.tail_piece.measure(Gtk.Orientation.HORIZONTAL, -1)
        self.tail_piece.allocate(0, 0, -1, None)

        if self.rect is None:
            width, height = self.get_size()
            left = top = 0
        else:
            left, top, width, height = self.rect

        needed_height = self.child.measure(Gtk.Orientation.VERTICAL, width)[0]
        self.child.allocate(
            width, max(height, needed_height), -1,
            Gsk.Transform.new().translate(Graphene.Point().init(left, top + self.lift)))

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self.rect is None:
            return

        self.snapshot_child(self.child, snapshot)
        side, x, y, amount = self.tail
        x += self.rect[0]
        y += self.rect[1] + self.lift

        if amount <= 0:
            return

        scale = get_ui_scale()
        half = TAIL_WIDTH * scale / 2 * amount
        height = TAIL_HEIGHT * scale * amount
        # From inside the edge of the box, whose line it opens
        points = [(-half, 1), (0, -height), (half, 1)]

        if side == LEFT:
            points = [(across, along) for along, across in points]

        builder = Gsk.PathBuilder.new()
        builder.move_to(x + points[0][0], y + points[0][1])

        for point_x, point_y in points[1:]:
            builder.line_to(x + point_x, y + point_y)

        path = builder.to_path()
        snapshot.append_fill(path, Gsk.FillRule.WINDING, self.tail_piece.get_color())
        snapshot.append_stroke(path, Gsk.Stroke.new(1), self.get_color())
