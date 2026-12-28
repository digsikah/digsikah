# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class StatisticsListTest(TestCase):
    """The lists of Statistics open at the first row when they have others, however far down they were."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdstatspage import RowList  # pylint: disable=import-outside-toplevel

        self.context = GLib.MainContext.default()
        self.list = RowList(lambda _key: None, lambda *_args: False)
        self.window = Gtk.Window(child=self.list, default_width=300, default_height=250)
        self.window.present()

    def tearDown(self):
        self.window.destroy()

    def _wait(self, milliseconds=250):

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel

        done = []
        GLib.timeout_add(milliseconds, lambda: done.append(True))

        while not done:
            self.context.iteration(True)

    @staticmethod
    def _rows(names):

        from pynicotine.gtkgui.sdstatspage import Row  # pylint: disable=import-outside-toplevel
        return [Row(name, name, 0.5, "1") for name in names]

    def test_other_rows_start_at_the_top(self):

        names = [f"user{number}" for number in range(60)]
        adjustment = self.list.scrolled.get_vadjustment()
        self.list.set_rows(self._rows(names))
        self._wait()

        for value in (200, 2000, 0):
            with self.subTest(scrolled=value):
                adjustment.set_value(value)
                self._wait(100)
                names.reverse()
                self.list.set_rows(self._rows(names))
                self._wait()
                self.assertEqual(adjustment.get_value(), 0)

    def test_the_same_rows_stay_where_they_were(self):

        rows = self._rows([f"user{number}" for number in range(60)])
        adjustment = self.list.scrolled.get_vadjustment()
        self.list.set_rows(rows)
        self._wait()
        adjustment.set_value(200)
        self.list.set_rows(list(rows))
        self._wait()
        self.assertEqual(adjustment.get_value(), 200)

    def test_the_chosen_row_is_whole_and_not_faded(self):

        rows = self._rows([f"user{number}" for number in range(60)])
        self.list.set_rows(rows)
        self._wait()

        for number in (30, 5, 6, 59, 0):
            with self.subTest(row=number):
                self.list.set_rows(rows, selected=f"user{number}")
                self._wait()
                cell = next(cell for cell, _item in self.list._cells  # pylint: disable=protected-access
                            if cell.row.key == f"user{number}")
                _is_valid, bounds = cell.compute_bounds(self.list.scrolled)
                room = 0 if number == 59 else self.list.scrolled.HEIGHT
                self.assertGreaterEqual(bounds.get_y(), 0)
                self.assertLessEqual(bounds.get_y() + bounds.get_height(), self.list.scrolled.get_height() - room)
