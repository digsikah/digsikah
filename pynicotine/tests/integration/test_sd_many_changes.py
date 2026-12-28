# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import time

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The list needs a display")
class ManyChangesTest(TestCase):
    """Thousands of rows added or removed at once: the list you see lets go of them meanwhile, and nobody notices."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        self.scrolled = Gtk.ScrolledWindow()
        self.window = Gtk.Window(child=self.scrolled, default_width=300, default_height=300)
        self.view = ColumnTreeView(self.window, parent=self.scrolled, has_tree=True, multi_select=True, columns={
            "name": {"column_type": "text", "title": "Name", "default_sort_type": "ascending"},
            "id": {"data_type": str, "iterator_key": True, "column_type": "text", "title": "Id"}})
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.view.destroy)
        self.window.present()
        self.add(range(0, 400, 2))

        # A list that's being filled stays at the top for half a second
        self.settle(1)

    def add(self, numbers, parent=None):
        for number in numbers:
            self.view.add_row([f"{number:05d}", f"{number:05d}"], select_row=False, parent_iterator=parent)

    @staticmethod
    def settle(seconds=0.5):

        from gi.repository import GLib

        end_time = time.monotonic() + seconds

        while time.monotonic() < end_time:
            if not GLib.MainContext.default().iteration(False):
                time.sleep(0.001)

    def get_shown(self):
        return [self.view.view_model.get_item(position).get_item().values[1]
                for position in range(self.view.view_model.get_n_items())]

    def get_selected(self):
        return [self.view.get_row_value(row, "id") for row in self.view.get_selected_rows()]

    def test_the_list_lets_go_only_with_many(self):

        self.add([1, 3])
        self.assertIsNone(self.view._apart)

        self.add(range(5, 400, 2))
        self.assertIsNotNone(self.view._apart)

        self.settle()
        self.assertIsNone(self.view._apart)
        self.assertEqual(self.get_shown(), [f"{number:05d}" for number in range(400)])

    def test_selection_and_place_stay(self):

        self.view.select_row(self.view.iterators["00100"], should_scroll=False)
        self.scrolled.get_vadjustment().set_value(1000)
        self.settle()
        place = self.scrolled.get_vadjustment().get_value()
        self.assertGreater(place, 0)

        self.add(range(401, 1000))
        self.assertEqual(self.get_selected(), ["00100"])

        self.settle()
        self.assertEqual(self.get_selected(), ["00100"])
        self.assertEqual(self.scrolled.get_vadjustment().get_value(), place)

    def test_a_row_removed_meanwhile_is_not_selected(self):

        self.view.select_row(self.view.iterators["00100"], should_scroll=False)
        self.add(range(401, 1000))
        self.view.remove_row(self.view.iterators["00100"])

        self.settle()
        self.assertEqual(self.get_selected(), [])
        self.assertNotIn("00100", self.get_shown())

    def test_removing_most_of_them(self):

        for number in range(0, 398, 2):
            self.view.remove_row(self.view.iterators[f"{number:05d}"])

        self.settle()
        self.assertEqual(self.get_shown(), ["00398"])

    def test_open_rows_stay_open(self):

        self.add(range(1000, 1003), self.view.iterators["00100"])
        self.view.expand_row(self.view.iterators["00100"])
        self.settle()
        self.assertIn("01001", self.get_shown())

        self.add(range(401, 1000))
        self.settle()
        self.assertIn("01001", self.get_shown())
        self.assertTrue(self.view.is_row_expanded(self.view.iterators["00100"]))

    def test_clearing_it_or_closing_the_window_meanwhile(self):

        self.add(range(401, 1000))
        self.view.clear()
        self.settle()
        self.assertEqual(self.get_shown(), [])

        self.add(range(1000))
        self.window.destroy()
        self.view.destroy()
        self.settle()
