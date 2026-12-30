# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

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

    def test_removing_many_leaves_the_others_open(self):

        self.add(range(1000, 1003), self.view.iterators["00300"])
        self.view.expand_row(self.view.iterators["00300"])
        self.view.select_row(self.view.iterators["01001"], should_scroll=False)
        self.settle()

        for number in [*range(0, 100, 2), *range(200, 290, 4), 398]:
            self.view.remove_row(self.view.iterators[f"{number:05d}"])

        self.settle()
        stay = [f"{number:05d}" for number in [*range(100, 200, 2), *range(202, 290, 4), *range(290, 398, 2)]]
        stay[stay.index("00300") + 1:stay.index("00300") + 1] = ["01000", "01001", "01002"]
        self.assertEqual(self.get_shown(), stay)
        self.assertEqual(self.get_selected(), ["01001"])

    def test_open_rows_stay_open(self):

        self.add(range(1000, 1003), self.view.iterators["00100"])
        self.view.expand_row(self.view.iterators["00100"])
        self.settle()
        self.assertIn("01001", self.get_shown())

        self.add(range(401, 1000))
        self.settle()
        self.assertIn("01001", self.get_shown())
        self.assertTrue(self.view.is_row_expanded(self.view.iterators["00100"]))

    def test_the_rows_that_stay_keep_their_cells(self):
        """Building again the rows on screen took half a second."""

        cells = {row: set(row.cells) for row in self.view.iterators.values() if row.cells}
        self.assertTrue(cells)

        self.add(range(401, 1000))
        self.settle()
        self.assertEqual({row: set(row.cells) for row in cells}, cells)

    def test_many_files_in_an_open_row(self):

        parent = self.view.iterators["00100"]
        self.add([1000], parent)
        self.view.expand_row(parent)
        self.settle()
        self.add(range(1001, 1200), parent)

        # Someone asks before they are all in
        self.view.remove_row(self.view.iterators["01150"])
        self.add(range(1200, 1300), parent)
        self.settle()

        files = [f"{number:05d}" for number in range(1000, 1300) if number != 1150]
        shown = self.get_shown()
        self.assertEqual(shown[shown.index("00100") + 1:][:len(files)], files)

    def test_expected_rows(self):

        self.view.expect_new_rows(10)
        self.assertIsNone(self.view._apart)
        self.view.expect_new_rows(1000)
        self.assertIsNotNone(self.view._apart)
        self.settle()
        self.assertIsNone(self.view._apart)
        self.assertEqual(len(self.get_shown()), 200)

    def test_expected_rows_shown_and_sorted_at_once(self):

        places = {}
        self.view.default_sort_key_callback = lambda row: places.get(row, 1)
        self.view._resort()
        self.settle()
        row = self.view.iterators["00100"]
        self.view.expect_new_rows(1000)
        self.add(range(401, 500))
        places[row] = 0
        self.view.set_row_value(row, "id", "faster")
        self.view.show_new_rows()

        self.assertIsNone(self.view._apart)
        self.assertIsNone(self.view._resort_timer_id)
        shown = self.get_shown()
        self.assertEqual(len(shown), 299)
        self.assertEqual(shown[0], "faster")

    def test_the_first_row_is_at_the_top_in_every_frame(self):
        """GTK went on from the row that was first before, and for a moment the list had a gap on top, or nothing."""

        tops = []

        def note_top(*_args):

            row = self.view.view_model.get_item(0).get_item()
            tops.append(next(
                (cell.widget.compute_bounds(self.view.widget)[1].get_y() for cell in row.cells
                 if cell.widget is not None and cell.widget.get_mapped()), None))

        clock = self.window.get_frame_clock()
        handler_id = clock.connect("after-paint", note_top)
        self.addCleanup(clock.disconnect, handler_id)

        for first in range(-100, -1100, -100):
            # Above all the others
            self.view.expect_new_rows(1000)

            for number in range(first, first + 100):
                self.view.add_row([f"!{number + 5000:05d}", f"!{number:05d}"], select_row=False)

            self.view.show_new_rows()
            self.settle(0.1)

        self.assertGreater(len(tops), 5)
        self.assertNotIn(None, tops)
        self.assertLess(max(tops) - min(tops), 5)

    def test_only_sorted_again_when_its_place_changes(self):

        places = {}
        self.view.default_sort_key_callback = lambda row: places.get(row, 1)
        self.view._resort()
        self.settle()
        row = self.view.iterators["00100"]
        round_number = self.view.sort_round

        self.view.set_row_value(row, "id", "faster")
        self.settle(1.2)
        self.assertEqual(self.view.sort_round, round_number)

        places[row] = 0
        self.view.set_row_value(row, "id", "finished")
        self.settle(1.2)
        self.assertGreater(self.view.sort_round, round_number)
        self.assertEqual(self.get_shown()[:2], ["finished", "00000"])

    def test_filter_only_while_something_is_hidden(self):

        asked = []
        self.assertIsNone(self.view._filter_model.get_filter())
        self.add(range(1000, 1010), self.view.iterators["00100"])
        self.view.expand_row(self.view.iterators["00100"])
        self.view.set_root_filter(lambda row: asked.append(row) or row.values[1] < "00110")
        self.assertEqual(len(self.get_shown()), 55 + 10)
        self.assertEqual(len(asked), 200)  # once for each group, not for each of its files

        self.view.set_hidden_rows([self.view.iterators["00100"]])
        self.assertEqual(len(self.get_shown()), 54)

        self.view.set_hidden_rows(())
        self.view.set_root_filter(None)
        self.assertIsNone(self.view._filter_model.get_filter())
        self.assertEqual(len(self.get_shown()), 210)

    def test_filled_again_a_few_rows_at_a_time(self):
        """Only the rows that fit at first, and all of them in the end, whatever happens in between."""

        def fill(numbers):
            self.view.begin_rebuild()
            self.add(numbers)
            self.view.end_rebuild()

        everyone = [f"{number:05d}" for number in range(500)]

        fill(range(500))
        self.assertLess(len(self.get_shown()), 30)
        self.assertEqual(self.get_shown(), everyone[:len(self.get_shown())])

        # Sorted by a column meanwhile
        self.view.widget.sort_by_column(self.view.widget.get_columns()[0], 1)
        self.assertEqual(self.get_shown()[0], everyone[-1])
        self.settle()
        self.assertEqual(self.get_shown(), everyone[::-1])
        self.view.widget.sort_by_column(None, 0)

        # Filled again meanwhile, with fewer rows than fit
        fill(range(500))
        fill(range(5))
        self.assertEqual(self.get_shown(), everyone[:5])
        self.add(range(5, 500))
        self.settle()
        self.assertEqual(self.get_shown(), everyone)

        # Emptied meanwhile
        fill(range(500))
        self.view.clear()
        self.add(range(100))
        self.settle()
        self.assertEqual(self.get_shown(), everyone[:100])

    def test_clearing_it_or_closing_the_window_meanwhile(self):

        self.add(range(401, 1000))
        self.view.clear()
        self.settle()
        self.assertEqual(self.get_shown(), [])

        self.add(range(1000))
        self.window.destroy()
        self.view.destroy()
        self.settle()
