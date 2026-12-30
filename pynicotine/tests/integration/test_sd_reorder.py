# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A row of a list goes with the pointer when it's dragged, the others make room for it, and it falls in its place."""

import time

from unittest import TestCase
from unittest.mock import Mock

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gdk   # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import GLib  # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import Gtk   # noqa: E402  # pylint: disable=wrong-import-position

from pynicotine.gtkgui.widgets.sdreorder import RowReorder   # noqa: E402  # pylint: disable=wrong-import-position
from pynicotine.gtkgui.widgets.theme import get_grab_cursor   # noqa: E402  # pylint: disable=wrong-import-position

ROW_HEIGHT = 50


class RowList(Gtk.ListBox):

    __gtype_name__ = "DigsikahTestRowList"

    def __init__(self, names):

        super().__init__()
        self.names = names
        self.moves = []
        self.reorder = RowReorder(self, self.on_move)

        for name in names:
            self.append(Gtk.ListBoxRow(child=Gtk.Label(label=name), height_request=ROW_HEIGHT))

    def on_move(self, index, goal_index):
        self.moves.append((index, goal_index))

    def do_snapshot(self, snapshot):
        if not self.reorder.paint(snapshot):
            Gtk.ListBox.do_snapshot(self, snapshot)


class RowView(Gtk.ListView):
    """The same, in a list that only makes the rows in sight."""

    __gtype_name__ = "DigsikahTestRowView"

    def __init__(self, num_rows):

        self.names = Gtk.StringList.new([str(number) for number in range(num_rows)])
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self.on_setup)
        factory.connect("bind", lambda _factory, item: item.get_child().set_label(item.get_item().get_string()))
        super().__init__(model=Gtk.SingleSelection(model=self.names), factory=factory)
        self.reorder = RowReorder(self, self.on_move)
        self.painted_values = []

    @staticmethod
    def on_setup(_factory, item):
        item.set_child(Gtk.Label(height_request=ROW_HEIGHT))
        item.get_child().list_item = item

    def on_move(self, index, goal_index):

        names = [item.get_string() for item in self.names]
        names.insert(goal_index, names.pop(index))
        start, end = sorted((index, goal_index))
        self.names.splice(start, end - start + 1, names[start:end + 1])
        self.get_model().set_selected(goal_index)

    def do_snapshot(self, snapshot):

        self.painted_values.append(self.get_vadjustment().get_value())

        if not self.reorder.paint(snapshot):
            Gtk.ListView.do_snapshot(self, snapshot)


class ReorderTest(TestCase):
    # pylint: disable=protected-access

    def setUp(self):

        self.rows = RowList([str(number) for number in range(12)])
        self.scrolled = Gtk.ScrolledWindow(child=self.rows, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.window = Gtk.Window(child=self.scrolled, default_width=200, default_height=300)
        self.window.present()
        self.wait_for(lambda: self.rows.get_mapped() and self.rows.get_height() > 0)
        self.reorder = self.rows.reorder
        self.addCleanup(self.window.destroy)

    def wait_for(self, is_ready, seconds=5):

        context = GLib.MainContext.default()
        end = time.monotonic() + seconds

        while not is_ready():
            self.assertLess(time.monotonic(), end, f"It takes too long: {vars(self.rows.reorder)}")
            context.iteration(False)
            time.sleep(0.001)

    def drag(self, start_y, offset_y):

        gesture = Mock()
        gesture.get_device.return_value = None
        gesture.get_start_point.return_value = (True, 20, start_y)
        self.reorder._on_drag_begin(gesture, 20, start_y)
        self.reorder._on_drag_update(gesture, 0, offset_y)
        return gesture

    def get_height(self):
        return self.rows.get_row_at_index(0).compute_bounds(self.rows)[1].get_height()

    def test_the_others_make_room_and_it_falls(self):

        height = self.get_height()
        gesture = self.drag(height * 1.5, height * 2)
        gesture.set_state.assert_called_with(Gtk.EventSequenceState.CLAIMED)
        self.wait_for(lambda: self.reorder._goal_index == 3 and abs(self.reorder._offsets.get(3, 0) + height) < 0.5)
        self.assertAlmostEqual(self.reorder._card_y, height * 3, delta=1)
        self.assertAlmostEqual(self.reorder._offsets[2], -height, delta=0.5)
        self.assertEqual(self.reorder._offsets[4], 0)
        self.assertEqual(self.rows.moves, [])

        self.reorder._on_drag_end()
        self.wait_for(lambda: not self.reorder.is_dragging)
        self.assertEqual(self.rows.moves, [(1, 3)])
        self.assertFalse(self.rows.get_row_at_index(1).has_css_class("sd-lifted"))

    def test_the_shadow_has_few_shapes(self):
        """GTK keeps in memory the shadow of each radius it paints, and never lets it go. Here, one for each frame of
        a row that is lifted or falls."""

        snapshot = Mock()
        self.reorder._card = (None, self.rows.get_row_at_index(0).compute_bounds(self.rows)[1])

        for step in range(101):
            self.reorder._lift = step / 100
            self.reorder._paint_card(snapshot)

        radii = {call.args[0].corner[0].width for call in snapshot.append_outset_shadow.call_args_list}
        self.assertGreater(len(radii), 1)
        self.assertLess(len(radii), 10)
        self.assertEqual({radius % 1 for radius in radii}, {0})

    def test_escape_leaves_it_where_it_was(self):

        height = self.get_height()
        self.drag(height * 2.5, -height * 2)
        self.wait_for(lambda: self.reorder._goal_index == 0)
        self.reorder._on_key_pressed(None, Gdk.KEY_Escape)
        self.wait_for(lambda: not self.reorder.is_dragging)
        self.assertEqual(self.rows.moves, [])

    def test_the_hand_closes_only_while_it_is_dragged(self):

        # GTK only looks at the cursor of what was pressed: the label of the row, not the list
        height = self.get_height()
        label = self.rows.get_row_at_index(1).get_child()
        self.assertIsNone(label.get_cursor())

        for end in (lambda: self.reorder._on_drag_end(),
                    lambda: self.reorder._on_key_pressed(None, Gdk.KEY_Escape), self.reorder.cancel):
            self.drag(height * 1.5, 3)
            self.assertIsNone(label.get_cursor())
            self.reorder._on_drag_end()
            self.drag(height * 1.5, height)
            self.assertIsNotNone(label.get_cursor())
            self.assertEqual(label.get_cursor(), get_grab_cursor(is_grabbing=True))
            end()
            self.assertIsNone(label.get_cursor())
            self.assertIsNone(self.rows.get_cursor())
            self.wait_for(lambda: not self.reorder.is_dragging)

    def test_a_click_is_not_a_drag(self):

        gesture = self.drag(self.get_height() * 1.5, 3)
        self.assertFalse(self.reorder.is_dragging)
        gesture.set_state.assert_not_called()
        self.reorder._on_drag_end()
        self.assertEqual(self.rows.moves, [])

    def test_the_list_scrolls_near_its_edge_and_stops(self):

        height = self.get_height()
        self.drag(height * 0.5, self.scrolled.get_height() - height * 0.5 - 4)
        adjustment = self.scrolled.get_vadjustment()
        end = adjustment.get_upper() - adjustment.get_page_size()
        self.wait_for(lambda: adjustment.get_value() >= end - 1)
        self.wait_for(lambda: self.reorder._goal_index == 11)
        self.reorder._on_drag_end()
        self.wait_for(lambda: not self.reorder.is_dragging)
        self.assertEqual(self.rows.moves, [(0, 11)])

    def test_the_list_changes_by_itself(self):

        height = self.get_height()
        self.drag(height * 1.5, height)
        self.wait_for(lambda: self.reorder._goal_index == 2)
        self.reorder.cancel()
        self.assertFalse(self.reorder.is_dragging)
        self.assertEqual(self.rows.moves, [])
        self.assertIsNone(self.reorder._keys)

    def test_the_row_scrolls_the_list_and_not_the_pointer(self):

        # Taken by its top, it reaches the bottom of the page while the pointer is still far from it
        height = self.get_height()
        adjustment = self.scrolled.get_vadjustment()
        self.drag(height * 0.1, self.scrolled.get_height() - height)
        self.wait_for(lambda: adjustment.get_value() > height)

    def test_one_that_was_at_the_edge_only_scrolls_if_you_pull(self):

        height = self.get_height()
        adjustment = self.scrolled.get_vadjustment()
        adjustment.set_value(height * 3.5)
        self.wait_for(lambda: self.rows.reorder._to_page(0) < -height * 3)
        start_y = height * 3.8
        self.drag(start_y, 10)
        self.wait_for(lambda: self.reorder._lift > 0.9)
        self.assertEqual(adjustment.get_value(), height * 3.5)
        gesture = Mock()
        gesture.get_start_point.return_value = (True, 20, start_y)
        self.reorder._on_drag_update(gesture, 0, -10)
        self.wait_for(lambda: adjustment.get_value() < height * 2)

    def fill_rows_at_1010(self, rows):

        self.scrolled.get_vadjustment().set_value(1010)
        rows[:] = [row for row in self.reorder._get_rows() if row[2] >= 0]
        return len(rows) > 4 and rows[0][0] > 15 and rows[0][2] < rows[0][3]

    def test_the_view_stays_where_it_falls(self):

        self.rows = RowView(60)
        self.scrolled.set_child(self.rows)
        self.reorder = self.rows.reorder
        self.wait_for(lambda: len(self.reorder._get_rows()) > 3)
        adjustment = self.scrolled.get_vadjustment()
        rows = []

        for direction in (1, -1):
            with self.subTest(direction=direction):
                self.wait_for(lambda: self.fill_rows_at_1010(rows))
                index, _row, top, height = rows[1 if direction > 0 else 3]
                name = self.rows.names.get_string(index)
                self.drag(top + height / 2, height * 2 * direction)
                self.wait_for(
                    lambda goal_index=index + 2 * direction: self.reorder._goal_index == goal_index)
                value = adjustment.get_value()
                self.reorder._on_drag_end()
                self.wait_for(lambda: not self.reorder.is_dragging)
                self.rows.painted_values.clear()
                self.rows.queue_draw()
                self.wait_for(lambda: len(self.rows.painted_values) >= 1)
                self.rows.queue_draw()
                self.wait_for(lambda: len(self.rows.painted_values) >= 2)
                self.assertEqual(self.rows.names.get_string(index + 2 * direction), name)
                self.assertEqual(set(self.rows.painted_values), {value})
