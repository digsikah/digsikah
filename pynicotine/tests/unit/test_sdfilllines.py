# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import random
import time

from unittest import TestCase

from pynicotine.sdfilllines import count_lines
from pynicotine.sdfilllines import fill_lines


class FillLinesTest(TestCase):

    def get_lines(self, widths, line_width=288):

        order = fill_lines(widths, line_width, 8)
        self.assertEqual(sorted(order), list(range(len(widths))))
        return order, count_lines([widths[index] for index in order], line_width, 8)

    def test_none_alone(self):
        """Ten artists that, as they were added, need five lines with one alone in the last."""

        widths = [107, 123, 120, 152, 95, 76, 90, 104, 100, 74]
        self.assertEqual(count_lines(widths, 288, 8)[-1], 1)
        _order, lines = self.get_lines(widths)
        self.assertEqual(len(lines), 4)
        self.assertGreater(lines[-1], 1)

    def test_same_order(self):
        """It isn't changed when nothing is won."""

        for widths in ([], [100], [100, 100], [140, 140, 140, 140], [280, 280, 280], [100, 80, 90, 120, 100]):
            self.assertEqual(self.get_lines(widths)[0], list(range(len(widths))))

    def test_too_wide(self):
        self.assertEqual(sum(self.get_lines([400, 100, 90, 350])[1]), 4)

    def test_never_worse_nor_slow(self):

        generator = random.Random(1)
        start = time.monotonic()

        for _number in range(30):
            widths = [generator.randint(40, 200) for _index in range(generator.randint(2, 60))]
            line_width = generator.choice((288, 860))
            self.assertLessEqual(
                len(self.get_lines(widths, line_width)[1]), len(count_lines(widths, line_width, 8)))

        self.assertLess(time.monotonic() - start, 10)
