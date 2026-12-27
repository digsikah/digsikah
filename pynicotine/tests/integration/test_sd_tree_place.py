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
