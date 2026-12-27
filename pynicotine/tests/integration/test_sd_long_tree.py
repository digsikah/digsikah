# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import time

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The list needs a display")
class LongTreeTest(TestCase):
    """Someone's folders can be 150000: the tree has the ones you get to, and a very long folder fills up on its own."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        self.scrolled = Gtk.ScrolledWindow()
        self.window = Gtk.Window(child=self.scrolled, default_width=300, default_height=300)
        self.view = ColumnTreeView(self.window, parent=self.scrolled, has_tree=True, columns={
            "folder": {"column_type": "text", "title": "Folder", "default_sort_type": "ascending"},
            "path": {"data_type": str, "iterator_key": True, "column_type": "text", "title": "Path"}})
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.view.destroy)
        self.children = {"music": [f"music\\{number:05d}" for number in range(3000)]}
        self.children["music\\00002"] = ["music\\00002\\cd"]
        self.view.add_rows(["music"], self.create_values, get_load_children=self.get_load_children)

    @staticmethod
    def create_values(path):
        return [path.rpartition("\\")[2], path]

    def get_load_children(self, path):

        if path not in self.children:
            return None

        return lambda row: self.view.add_rows(
            self.children[path], self.create_values, row, self.get_load_children)

    @staticmethod
    def wait(condition):

        from gi.repository import GLib

        end_time = time.monotonic() + 10

        while not condition() and time.monotonic() < end_time:
            GLib.MainContext.default().iteration(False)

    def get_shown(self):
        return [self.view.view_model.get_item(position).get_item().values[1]
                for position in range(self.view.view_model.get_n_items())]

    def test_what_is_inside_comes_when_it_is_opened(self):

        self.assertEqual(self.get_shown(), ["music"])
        self.assertTrue(self.view.is_row_expandable(self.view.iterators["music"]))

        self.view.expand_root_rows()
        self.assertEqual(len(self.view.iterators), 1 + self.view.ROWS_AT_ONCE)

        self.window.present()
        self.wait(lambda: len(self.view.iterators) >= 3001)
        self.assertEqual(self.get_shown(), ["music", *self.children["music"]])
        self.assertNotIn("music\\00002\\cd", self.get_shown())
        self.assertFalse(self.view.is_row_expandable(self.view.iterators["music\\00001"]))

    def test_a_row_that_was_still_waiting(self):

        self.view.expand_root_rows()
        row = self.view.get_row("music\\02999")
        self.view.select_row(row)
        self.assertEqual(list(self.view.get_selected_rows()), [row])

        self.view.add_all_waiting_rows()
        self.assertEqual(self.get_shown(), ["music", *self.children["music"]])
        self.assertIsNone(self.view.get_row("music\\nothing"))

    def test_cleared_while_it_fills_up(self):

        self.view.expand_root_rows()
        self.view.clear()
        self.wait(lambda: not self.view.iterators)
        self.view.add_all_waiting_rows()
        self.assertTrue(self.view.is_empty())
        self.assertEqual(self.get_shown(), [])
