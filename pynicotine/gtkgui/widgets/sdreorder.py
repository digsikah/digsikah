# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The rows of a list change places when you drag them. The whole row goes with the pointer, up and down, over the
others, which slide away and leave the place where it will fall. When you drop it, it slides there.

The rows don't really move until then: the list only paints them somewhere else, so what is under the pointer doesn't
change by itself. The list, a Gtk.ListBox or a Gtk.ListView, has to be painted by this:

    def do_snapshot(self, snapshot):
        if not self.reorder.paint(snapshot):
            Gtk.ListBox.do_snapshot(self, snapshot)
"""

from math import copysign
from math import exp
from math import trunc

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_grab_cursor
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class

DRAG_THRESHOLD = 6
SLIDE_TIME = 0.05       # seconds in which a row does two thirds of its way: it's there in about 200 ms
EDGE_HEIGHT = 48        # how near the edge of the page the pointer makes it scroll
EDGE_START = 12         # how near the edge of the page a dragged row makes it scroll
EDGE_END = 36           # how far beyond the edge it goes at full speed
EDGE_SPEED = 900        # pixels per second
EDGE_GIVE = 8           # a row that is pulled out of the list only gives this much: what is written in it isn't cut
LIFT_INSET = 4          # a lifted row is a card, a bit narrower than the list
LIFT_RADIUS = 4
SHADOWS = ((8, 16, 0.28), (2, 4, 0.28))  # those of a card of the statistics: how far below, how wide, how dark


def keep_scroll(view, change, *args):
    """change(*args) moves, takes out or puts rows, and the others stay where you see them. By itself, a list view holds
    on to one of its rows, that may be the one that goes away, and the list jumps."""

    adjustment = view.get_vadjustment()
    value = adjustment.get_value()
    result = change(*args)
    after_layout(view, adjustment.set_value, value)
    return result


class RowReorder:

    def __init__(self, view, on_move, inset=LIFT_INSET):
        """on_move(index of the one dragged, index where it goes)"""

        self.view = view
        self.on_move = on_move
        self.inset = inset
        self.is_dragging = False
        self._is_falling = False
        self._index = self._goal_index = 0
        self._row = None
        self._pressed = None         # the widget under the pointer when it was pressed
        self._card = None            # (what is painted of the row, its rectangle)
        self._grab_y = 0             # of the pointer, inside the row
        self._pointer_y = 0          # in the page
        self._start_y = 0            # where the pointer took it
        self._is_far = False         # has it been far from the edges?
        self._scroll_rest = 0        # what is left of a pixel: lists only scroll whole ones
        self._card_y = 0             # in the list
        self._lift = 0
        self._offsets = {}           # {index: how far from its place the row is painted}
        self._last_time = 0
        self._tick_id = 0
        self._keys = self._root = None

        gesture = Gtk.GestureDrag(button=Gdk.BUTTON_PRIMARY)
        gesture.connect("drag-begin", self._on_drag_begin)
        gesture.connect("drag-update", self._on_drag_update)
        gesture.connect("drag-end", self._on_drag_end)
        gesture.connect("cancel", lambda *_args: self.cancel())
        view.add_controller(gesture)
        view.connect("unmap", lambda *_args: self.cancel())

    # Rows #

    def _get_rows(self):
        """[(index, row, top, height)], those that there are now."""

        rows = []
        row = self.view.get_first_child()

        while row is not None:
            index = self._get_index(row)

            if index >= 0 and row.get_mapped():
                success, bounds = row.compute_bounds(self.view)

                if success:
                    rows.append((index, row, bounds.get_y(), bounds.get_height()))

            row = row.get_next_sibling()

        rows.sort(key=lambda place: place[0])
        return rows

    @staticmethod
    def _get_index(row):

        if isinstance(row, Gtk.ListBoxRow):
            return row.get_index()

        list_item = getattr(row.get_first_child(), "list_item", None)
        position = list_item.get_position() if list_item is not None else Gtk.INVALID_LIST_POSITION
        return position if position != Gtk.INVALID_LIST_POSITION else -1

    def _get_page(self):
        return self.view.get_ancestor(Gtk.ScrolledWindow)

    def _to_page(self, pos_y):

        success, point = self.view.compute_point(self._get_page(), Graphene.Point().init(0, pos_y))
        return point.y if success else pos_y

    # Gesture #

    def _on_drag_begin(self, gesture, pos_x, pos_y):

        self.finish()
        device = gesture.get_device()
        row = None

        # With a finger, dragging scrolls the list
        if self._get_page() is not None and (
                device is None or device.get_source() != Gdk.InputSource.TOUCHSCREEN):
            row = self._pick_row(pos_x, pos_y)

        if row is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return

        self._row = row
        self._pressed = self.view.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

    def _set_cursor(self, cursor):
        """While a button is held, GTK only looks at the cursor of what was pressed, not of what is around it. If that
        row goes out of sight, it's the list's turn."""

        self.view.set_cursor(cursor)

        if self._pressed is not None:
            self._pressed.set_cursor(cursor)

    def _pick_row(self, pos_x, pos_y):

        widget = self.view.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

        while widget is not None and widget.get_parent() is not self.view:
            if isinstance(widget, Gtk.Button):
                # A press on a button is a click, also when the pointer moves a little
                return None

            widget = widget.get_parent()

        return widget if widget is not None and self._get_index(widget) >= 0 else None

    def _on_drag_update(self, gesture, _offset_x, offset_y):

        if self._row is None:
            return

        _success, _start_x, start_y = gesture.get_start_point()

        if not self.is_dragging:
            if abs(offset_y) < DRAG_THRESHOLD or not self._start(start_y):
                return

            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        self._pointer_y = self._to_page(start_y + offset_y)

    def _get_scroll_y(self, card_y, height):
        """What to scroll for a row to be whole in sight."""

        top = self._to_page(card_y)
        return min(0, top) or max(0, min(top, top + height - self._get_page().get_height()))

    def _start(self, start_y):

        index = self._get_index(self._row)
        rows = self._get_rows()
        place = next((place for place in rows if place[0] == index), None)

        if place is None:
            self._row = None
            return False

        _index, _row, top, _height = place
        self.is_dragging = True
        self._index = self._goal_index = index
        self._grab_y = start_y - top
        self._card_y = top
        self._start_y = self._to_page(start_y)
        self._is_far = False
        self._scroll_rest = 0
        self._lift = 0
        self._offsets = {place[0]: 0 for place in rows}
        self._last_time = 0
        add_css_class(self.view, "sd-reordering")
        add_css_class(self._row, "sd-lifted")
        self._set_cursor(get_grab_cursor(is_grabbing=True))
        self._tick_id = self.view.add_tick_callback(self._on_tick)

        self._keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self._keys.connect("key-pressed", self._on_key_pressed)
        self._root = self.view.get_root()
        self._root.add_controller(self._keys)
        return True

    def _on_key_pressed(self, _controller, keyval, *_args):

        if keyval == Gdk.KEY_Escape:
            self._goal_index = self._index
            self._fall()

        # Nothing else, until it's dropped
        return True

    def _on_drag_end(self, *_args):

        if self.is_dragging and not self._is_falling:
            self._fall()

        elif not self.is_dragging:
            self._row = None

    def _fall(self):
        """The row slides from the pointer to its place."""

        self._is_falling = True
        self._set_cursor(None)

    def finish(self):
        """What was falling is already there."""

        if self.is_dragging:
            self._stop(self._goal_index)

    def cancel(self):
        """Everything as it was. The list calls it when its rows change by themselves."""

        if self.is_dragging and not self._is_falling:
            self._stop(self._index)
        else:
            self.finish()

        self._row = None

    def _stop(self, goal_index):

        index = self._index
        self.is_dragging = self._is_falling = False
        self.view.remove_tick_callback(self._tick_id)
        self._root.remove_controller(self._keys)
        self._keys = self._root = None
        self._set_cursor(None)

        remove_css_class(self.view, "sd-reordering")
        self._lift_row(None)
        self._card = None
        self._offsets = {}
        self.view.queue_draw()

        if goal_index == index:
            return

        if isinstance(self.view, Gtk.ListView):
            keep_scroll(self.view, self.on_move, index, goal_index)
        else:
            self.on_move(index, goal_index)

    def _lift_row(self, row):
        """A list view uses the rows that are out of sight for others: the one of the card may come and go."""

        if row is self._row:
            return

        if self._row is not None:
            remove_css_class(self._row, "sd-lifted")

        self._row = row

        if row is not None:
            add_css_class(row, "sd-lifted")

    # Movement #

    def _on_tick(self, _view, clock):

        frame_time = clock.get_frame_time() / 1_000_000
        elapsed = min(0.05, frame_time - self._last_time) if self._last_time else 0
        self._last_time = frame_time
        part = 1 - exp(-elapsed / SLIDE_TIME) if animations_enabled() else 1

        if not self._is_falling and self._card is not None:
            self._scroll(elapsed)

        rows = self._get_rows()
        self._lift_row(next((row for index, row, _top, _height in rows if index == self._index), None))

        if not rows or self._card is None:
            # Not painted yet
            self.view.queue_draw()
            return GLib.SOURCE_CONTINUE

        height = self._card[1].get_height()
        is_there = True

        if self._is_falling:
            goal_y = self._get_goal_y(rows, height)
            self._card_y += (goal_y - self._card_y) * part
            self._lift -= self._lift * part
            is_there = abs(goal_y - self._card_y) < 0.5 and self._lift < 0.05

            # You see where it falls: at an edge, its place may be cut
            scroll_y = self._get_scroll_y(goal_y, height)

            if abs(scroll_y) >= 1 and self._scroll_by(scroll_y * part):
                is_there = False

        else:
            self._follow_pointer(rows, height)
            self._lift += (1 - self._lift) * part

        for index, _other_row, _other_top, _other_height in rows:
            goal = 0

            if self._index < index <= self._goal_index:
                goal = -height

            elif self._goal_index <= index < self._index:
                goal = height

            # The ones that come into sight are already in their place
            offset = self._offsets.get(index, goal)
            offset += (goal - offset) * part
            self._offsets[index] = offset
            is_there = is_there and (index == self._index or abs(goal - offset) < 0.5)

        self.view.queue_draw()

        if self._is_falling and is_there:
            # Not in the middle of a frame: the rows are made again
            idle_add(self.finish)

        return GLib.SOURCE_CONTINUE

    def _follow_pointer(self, rows, height):

        page = self._get_page()
        list_y = self._to_page(0)
        first_top, (_index, _row, last_top, last_height) = rows[0][2], rows[-1]
        card_y = self._pointer_y - list_y - self._grab_y

        # Always inside the list, and in sight
        pulled_y = card_y
        card_y = max(first_top, -list_y, min(card_y, last_top + last_height - height,
                                             page.get_height() - list_y - height))
        pulled_y -= card_y
        give = EDGE_GIVE * get_ui_scale()
        self._card_y = card_y + copysign(give * (1 - exp(-abs(pulled_y) / (4 * give))), pulled_y)
        goal_index = self._index

        # A row leaves its place when half of it is covered
        for index, _other_row, top, other_height in rows:
            middle = top + other_height / 2

            if index < self._index and card_y < middle:
                goal_index = min(goal_index, index)

            elif index > self._index and card_y + height > middle:
                goal_index = max(goal_index, index)

        self._goal_index = goal_index

    def _get_goal_y(self, rows, height):

        goal_top, goal_height = next(
            ((top, row_height) for index, _row, top, row_height in rows if index == self._goal_index),
            (self._card_y, height))
        return goal_top + goal_height - height if self._goal_index > self._index else goal_top

    def _scroll(self, elapsed):
        """Either the row or the pointer reaches the edge first, depending on where you took it."""

        scale = get_ui_scale()
        start, end, near = EDGE_START * scale, EDGE_END * scale, EDGE_HEIGHT * scale
        page_height = self._get_page().get_height()
        top = self._pointer_y - self._grab_y
        bottom = top + self._card[1].get_height()
        up = max((start - top) / (start + end), 1 - self._pointer_y / near)
        down = max((bottom - page_height + start) / (start + end), 1 - (page_height - self._pointer_y) / near)
        part = max(up, down)

        if part <= 0:
            self._is_far = True
            return

        direction = -1 if up > down else 1

        # One that was already at the edge when you took it only scrolls if you pull that way
        if self._is_far or (self._pointer_y - self._start_y) * direction >= DRAG_THRESHOLD:
            self._scroll_by(direction * EDGE_SPEED * scale * min(1, part) * elapsed)

    def _scroll_by(self, distance):
        """False if the list is at its end."""

        adjustment = self._get_page().get_vadjustment()
        distance += self._scroll_rest
        pixels = trunc(distance)
        self._scroll_rest = distance - pixels
        value = adjustment.get_value()
        adjustment.set_value(value + pixels)
        return not pixels or adjustment.get_value() != value

    # Painting #

    def paint(self, snapshot):
        """False if there is nothing being dragged: the list paints itself as always."""

        if not self.is_dragging:
            return False

        row = self.view.get_first_child()

        while row is not None:
            if row.get_mapped():
                index = self._get_index(row)

                if index == self._index:
                    self._read_card(row)
                else:
                    snapshot.save()
                    snapshot.translate(Graphene.Point().init(0, round(self._offsets.get(index, 0))))
                    self.view.snapshot_child(row, snapshot)
                    snapshot.restore()

            row = row.get_next_sibling()

        if self._card is not None:
            self._paint_card(snapshot)

        return True

    def _read_card(self, row):

        success, bounds = row.compute_bounds(self.view)

        if success:
            card = Gtk.Snapshot()
            self.view.snapshot_child(row, card)
            self._card = (card.to_node(), bounds)

    def _paint_card(self, snapshot):

        node, bounds = self._card
        scale = get_ui_scale()
        inset = self.inset * scale * self._lift
        top = round(self._card_y)
        outline = Gsk.RoundedRect()
        outline.init_from_rect(
            Graphene.Rect().init(bounds.get_x() + inset, top, bounds.get_width() - 2 * inset, bounds.get_height()),
            round(LIFT_RADIUS * scale * self._lift))  # GTK keeps the shadow of each radius until you close the program

        for offset_y, blur, opacity in SHADOWS:
            color = Gdk.RGBA(0, 0, 0, opacity * self._lift)
            snapshot.append_outset_shadow(outline, color, 0, offset_y * scale, 0, blur * scale)

        snapshot.push_rounded_clip(outline)
        snapshot.translate(Graphene.Point().init(0, top - bounds.get_y()))

        if node is not None:
            snapshot.append_node(node)

        snapshot.pop()
