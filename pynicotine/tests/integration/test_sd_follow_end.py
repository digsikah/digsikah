# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import os
import time

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The list needs a display")
class FollowEndTest(TestCase):
    """Downloads and Uploads fill up downwards, as a chat: they open at the end and stay there if you were there."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        self.ascending, self.descending = Gtk.SortType.ASCENDING, Gtk.SortType.DESCENDING
        self.scrolled = Gtk.ScrolledWindow()
        self.window = Gtk.Window(child=self.scrolled, default_width=300, default_height=300)
        self.view = ColumnTreeView(self.window, parent=self.scrolled, has_tree=True, multi_select=True, columns={
            "name": {"column_type": "text", "title": "Name"},
            "id": {"data_type": int, "iterator_key": True, "default_sort_type": "ascending"}})
        self.view.default_sort_key_callback = lambda row: 0
        self.view.follows_end = True
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.view.destroy)

    def add(self, numbers, parent=None):
        for number in numbers:
            self.view.add_row([f"{number * 7 % 100:03d}", number], select_row=False, parent_iterator=parent)

    @staticmethod
    def settle(seconds=0.8):

        from gi.repository import GLib

        end_time = time.monotonic() + seconds

        while time.monotonic() < end_time:
            if not GLib.MainContext.default().iteration(False):
                time.sleep(0.001)

    def open(self, num_rows=60):
        self.add(range(num_rows))
        self.window.present()
        self.settle()

    def is_at_end(self):
        adjustment = self.view._vadjustment
        return adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - 1

    def get_ids(self):
        return [self.view.view_model.get_item(position).get_item().values[1]
                for position in range(self.view.view_model.get_n_items())]

    def test_opens_at_the_end_and_follows(self):

        self.open()
        self.assertGreater(self.view._vadjustment.get_value(), 0)
        self.assertTrue(self.is_at_end())

        self.add([60])
        self.settle()
        self.assertTrue(self.is_at_end())
        self.assertEqual(self.get_ids()[-1], 60)

        self.add(range(61, 500))
        self.settle()
        self.assertTrue(self.is_at_end())

    def test_a_short_list_that_grows(self):

        self.open(2)

        for number in range(2, 40):
            self.add([number])
            self.settle(0.05)

        self.settle()
        self.assertTrue(self.is_at_end())

    def test_does_not_move_while_you_look_further_up(self):

        self.open()

        for place in (0, 400):
            self.view._vadjustment.set_value(place)
            self.settle(0.2)
            self.add([100 + place])
            self.view._resort()
            self.settle()
            self.assertEqual(self.view._vadjustment.get_value(), place)

    def test_comes_back_to_where_it_was(self):

        self.open()
        self.view._vadjustment.set_value(400)
        self.settle(0.2)
        self.scrolled.set_visible(False)
        self.settle(0.2)
        self.add([100])
        self.scrolled.set_visible(True)
        self.settle()
        self.assertEqual(self.view._vadjustment.get_value(), 400)

    def test_opening_the_last_group_does_not_move_it_away(self):

        self.open()
        last_row = self.view.iterators[59]
        self.add(range(200, 230), parent=last_row)
        self.settle()
        place = self.view._vadjustment.get_value()
        self.view.expand_row(last_row)
        self.settle()
        self.assertEqual(self.view._vadjustment.get_value(), place)

    def test_sorted_by_a_column_it_does_not_follow(self):

        self.open()
        self.view.widget.sort_by_column(self.view._view_columns["name"], self.ascending)
        self.view._vadjustment.set_value(400)
        self.settle(0.2)
        self.add([100])
        self.settle()
        self.assertFalse(self.is_at_end())

    def test_third_click_on_a_title_goes_back_to_its_own_order(self):

        self.open()
        column = self.view._view_columns["name"]
        orders = []

        for _click in range(4):
            # What GTK does when you click a title
            sorter = self.view.widget.get_sorter()
            is_ascending = (sorter.get_primary_sort_column() is column
                            and sorter.get_primary_sort_order() == self.ascending)
            self.view.widget.sort_by_column(column, self.descending if is_ascending else self.ascending)
            self.settle(0.2)
            orders.append(self.get_ids())

        self.assertEqual(orders[0], sorted(range(60), key=lambda number: number * 7 % 100))
        self.assertEqual(orders[1], orders[0][::-1])
        self.assertEqual(orders[2], list(range(60)))
        self.assertEqual(orders[3], orders[0])
        self.assertIs(self.view.widget.get_sorter().get_primary_sort_column(), column)
