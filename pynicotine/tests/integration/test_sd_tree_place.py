# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import time

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The list needs a display")
class TreePlaceTest(TestCase):
    """The folder you open from an album is in sight in the tree, also when the tree was filled before it showed."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        self.stack = Gtk.Stack()
        self.stack.add_named(Gtk.Box(), "waiting")
        self.scrolled = Gtk.ScrolledWindow()
        self.stack.add_named(self.scrolled, "tree")
        self.window = Gtk.Window(child=self.stack, default_width=300, default_height=300)
        self.view = ColumnTreeView(self.window, parent=self.scrolled, columns={
            "folder": {"column_type": "text", "title": "Folder"},
            "path": {"data_type": str, "iterator_key": True, "column_type": "text", "title": "Path"}})
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.view.destroy)

    def fill(self):
        for number in range(300):
            self.view.add_row([f"Folder {number}", f"path {number}"], select_row=False)

    @staticmethod
    def wait(seconds):

        from gi.repository import GLib

        end_time = time.monotonic() + seconds

        while time.monotonic() < end_time:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)

    def assert_in_sight(self, number):

        adjustment = self.scrolled.get_vadjustment()
        row_y = adjustment.get_upper() * number / 300
        self.assertGreaterEqual(row_y, adjustment.get_value() - 40)
        self.assertLess(row_y, adjustment.get_value() + adjustment.get_page_size())

    def test_filled_before_it_shows(self):

        self.window.present()
        self.fill()
        self.view.select_row(self.view.iterators["path 200"])
        self.stack.set_visible_child_name("tree")
        self.wait(1.2)
        self.assert_in_sight(200)

    def test_without_a_row_it_stays_on_top(self):

        self.window.present()
        self.fill()
        self.stack.set_visible_child_name("tree")
        self.wait(1.2)
        self.assertEqual(self.scrolled.get_vadjustment().get_value(), 0)


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The list needs a display")
class OpenGroupPlaceTest(TestCase):
    """What is inside a group shows under it, also when it opens while the list waits to be sorted again."""

    def test_opened_before_the_list_is_sorted_again(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        scrolled = Gtk.ScrolledWindow()
        window = Gtk.Window(child=scrolled, default_width=300, default_height=300)
        view = ColumnTreeView(window, parent=scrolled, has_tree=True, columns={
            "name": {"column_type": "text", "title": "Name", "iterator_key": True},
            "speed": {"data_type": int, "column_type": "text", "title": "Speed", "default_sort_type": "ascending"}})
        self.addCleanup(window.destroy)
        self.addCleanup(view.destroy)

        for number in range(1, 6):
            row = view.add_row([f"album {number}", number], select_row=False)
            view.add_row([f"song {number}", number], select_row=False, parent_iterator=row)

        window.present()
        TreePlaceTest.wait(0.3)

        # Sorted a moment ago: the next time is in a second
        view._last_resort_time = time.monotonic()  # pylint: disable=protected-access
        view.set_row_value(view.iterators["album 1"], "speed", 9)
        view.expand_row(view.iterators["album 4"])
        TreePlaceTest.wait(0.3)

        self.assertEqual(
            [view.view_model.get_item(position).get_item().values[0]
             for position in range(view.view_model.get_n_items())],
            ["album 2", "album 3", "album 4", "song 4", "album 5", "album 1"])
