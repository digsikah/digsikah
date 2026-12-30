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
