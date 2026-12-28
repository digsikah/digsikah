# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import time

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The list needs a display")
class NarrowColumnsTest(TestCase):
    """In a narrow list, some columns step aside so the names can be read, and come back when there's room."""

    # pylint: disable=protected-access

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.config import config
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        previous_columns = config.sections["columns"]
        config.sections["columns"] = {}
        self.addCleanup(config.sections.__setitem__, "columns", previous_columns)

        # Every width is asked of the list, not of the window: its size depends on the window manager
        self.scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, halign=Gtk.Align.START)
        self.window = Gtk.Window(child=self.scrolled, default_width=1100, default_height=300)
        self.view = ColumnTreeView(self.window, parent=self.scrolled, name="narrow_test", columns={
            "file": {"column_type": "text", "title": "File", "width": 200, "expand_column": True, "narrow_width": 240},
            "quality": {"column_type": "text", "title": "Quality", "width": 170, "hide_when_narrow": True},
            "status": {"column_type": "text", "title": "Status", "width": 170},
            "path": {"data_type": str, "iterator_key": True, "column_type": "text", "title": "Path", "width": 170,
                     "default_visible": False}})
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.view.destroy)
        self.view.add_row(["01 - So What.flac", "FLAC", "Finished", "a"], select_row=False)
        self.window.present()

    def resize(self, width):

        from gi.repository import GLib

        self.scrolled.set_size_request(width, -1)
        self.scrolled.set_property("max-content-width", width)
        end_time = time.monotonic() + 0.5

        while time.monotonic() < end_time:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)

    def get_visible_columns(self):
        return [column_id for column_id, column in self.view._view_columns.items() if column.get_visible()]

    def toggle(self, column_id):

        action = self.view._column_actions.lookup_action(f"toggle-{column_id}")
        self.view._show_column_menu(10, 10)
        action.activate(None)
        self.view._column_popover.popdown()

    def test_steps_aside_and_comes_back(self):

        from pynicotine.config import config

        self.resize(900)
        self.assertEqual(self.get_visible_columns(), ["file", "quality", "status"])

        # 240 for the name and 170 for each of the others
        self.resize(500)
        self.assertEqual(self.get_visible_columns(), ["file", "status"])

        # The choice of columns doesn't change
        self.view.save_columns()
        self.assertTrue(config.sections["columns"]["sd_narrow_test"]["quality"]["visible"])

        self.resize(900)
        self.assertEqual(self.get_visible_columns(), ["file", "quality", "status"])

    def test_shown_from_the_menu_it_stays(self):

        self.resize(500)
        self.toggle("quality")
        self.resize(480)
        self.assertEqual(self.get_visible_columns(), ["file", "quality", "status"])

    def test_hidden_by_hand_it_does_not_come_back(self):

        self.resize(900)
        self.toggle("quality")
        self.resize(500)
        self.resize(900)
        self.assertEqual(self.get_visible_columns(), ["file", "status"])

    def test_a_column_made_wider_hides_nothing(self):

        self.resize(900)
        self.view._wanted_widths["status"] = 600
        self.view._queue_fit_columns()
        self.resize(890)
        self.assertEqual(self.get_visible_columns(), ["file", "quality", "status"])
