# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""How the columns of a list share the room, when a line between two titles is dragged and when the window is narrow."""

import unittest

try:
    from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

except (ImportError, ValueError):
    ColumnTreeView = None  # GTK isn't installed

# (column, width, minimum width), the nearest to the line first
LEFT = (("size", 100, 85), ("file", 600, 80))
RIGHT = (("quality", 150, 80), ("status", 170, 65))


@unittest.skipIf(ColumnTreeView is None, "GTK is missing")
class ColumnWidthsTest(unittest.TestCase):

    def resize(self, offset, left=LEFT, right=RIGHT):

        widths = ColumnTreeView._get_resized_widths(offset, left, right)  # pylint: disable=protected-access
        self.assertEqual(sum(widths.values()), sum(width for _column, width, _min_width in left + right))
        return widths

    def fit(self, view_width, sizes):
        return ColumnTreeView._get_fitted_widths(view_width, sizes)  # pylint: disable=protected-access

    def test_only_the_two_columns_beside_the_line_change(self):

        self.assertEqual(self.resize(50), {"size": 150, "file": 600, "quality": 100, "status": 170})
        self.assertEqual(self.resize(-10), {"size": 90, "file": 600, "quality": 160, "status": 170})
        self.assertEqual(self.resize(0), {"size": 100, "file": 600, "quality": 150, "status": 170})

    def test_the_next_column_gives_when_the_nearest_is_at_its_minimum(self):

        self.assertEqual(self.resize(90), {"size": 190, "file": 600, "quality": 80, "status": 150})
        self.assertEqual(self.resize(-50), {"size": 85, "file": 565, "quality": 200, "status": 170})

    def test_the_line_stops_when_nothing_is_left(self):

        self.assertEqual(self.resize(5000), {"size": 275, "file": 600, "quality": 80, "status": 65})
        self.assertEqual(self.resize(50, right=()), {"size": 100, "file": 600})

    def test_a_narrow_window_keeps_every_column_inside(self):

        # (column, wanted width, usual width, narrow width, minimum width)
        sizes = [("file", 200, 200, 200, 80), ("size", 600, 100, 100, 85), ("status", 170, 170, 170, 65),
                 ("more", 40, 40, 40, 40)]

        # With room for all of them, the widths chosen
        self.assertEqual(self.fit(1010, sizes), {"file": 200, "size": 600, "status": 170, "more": 40})

        # The one made wider than usual gives first
        self.assertEqual(self.fit(800, sizes), {"file": 200, "size": 390, "status": 170, "more": 40})

        # Then all of them, down to their minimum
        widths = self.fit(400, sizes)
        self.assertEqual(sum(widths.values()), 400)
        self.assertEqual(widths["more"], 40)

        for column, _wanted_width, _usual_width, _narrow_width, min_width in sizes:
            self.assertGreaterEqual(widths[column], min_width)

        self.assertEqual(self.fit(100, sizes), {"file": 80, "size": 85, "status": 65, "more": 40})

    def test_the_name_keeps_its_room_until_the_others_are_narrow(self):

        sizes = [("file", 240, 240, 240, 80), ("quality", 170, 170, 118, 85), ("speed", 170, 170, 134, 110)]

        self.assertEqual(self.fit(492, sizes), {"file": 240, "quality": 118, "speed": 134})

        widths = self.fit(536, sizes)
        self.assertEqual(sum(widths.values()), 536)
        self.assertEqual(widths["file"], 240)

        widths = self.fit(440, sizes)
        self.assertEqual(sum(widths.values()), 440)
        self.assertLess(widths["file"], 240)
