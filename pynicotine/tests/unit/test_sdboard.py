# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from itertools import permutations
from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from pynicotine.gtkgui.sdstatspage import StatisticsPage        # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import arrange           # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import get_num_columns   # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import keep_inside       # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import swap              # noqa: E402
from pynicotine.gtkgui.widgets.sdcharts import HourGrid         # noqa: E402
from pynicotine.gtkgui.widgets.sdcharts import split_width      # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import WORLD          # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_countries  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_view       # noqa: E402

SHAPES = StatisticsPage.CARDS


class BoardTest(TestCase):

    def _get_groups(self):

        groups = {}

        for card_id, shape in SHAPES.items():
            groups.setdefault(shape.group, []).append(card_id)

        return groups

    def test_groups(self):
        self.assertEqual(tuple(self._get_groups()), StatisticsPage.GROUPS)

    def test_four_columns(self):

        self.assertEqual([arrange(SHAPES, card_ids, 4) for card_ids in self._get_groups().values()], [
            [[("albums", 2), ("artists", 1), ("songs", 1)]],
            [[("map", 3), ("users", 1)]],
            [[("facts", 4)]],
            [[("genres", 2), ("decades", 1), ("new_artists", 1)]],
            [[("days", 3), ("hours", 1)]],
            [[("formats", 3), ("denied", 1)]]
        ])

    def test_two_columns(self):

        self.assertEqual(arrange(SHAPES, ["albums", "artists", "songs"], 2),
                         [[("albums", 2)], [("artists", 1), ("songs", 1)]])
        self.assertEqual(arrange(SHAPES, ["map", "users"], 2), [[("map", 2)], [("users", 2)]])

    def test_columns_for_a_width(self):

        for width, expected in ((1300, 4), (900, 4), (899, 2), (604, 2), (603, 1), (296, 1)):
            with self.subTest(width=width):
                self.assertEqual(get_num_columns(width), expected)

    def test_no_hole_whatever_is_hidden_and_in_any_order(self):

        for card_ids in self._get_groups().values():
            for num_shown in range(len(card_ids) + 1):
                for shown in permutations(card_ids, num_shown):
                    for num_columns in (1, 2, 4):
                        rows = arrange(SHAPES, list(shown), num_columns)

                        with self.subTest(shown=shown, num_columns=num_columns):
                            self.assertCountEqual([card_id for row in rows for card_id, _span in row], shown)

                            for row in rows:
                                self.assertEqual(sum(span for _card_id, span in row), num_columns)

    def test_dragged_card_is_never_cut_by_the_sides(self):

        for wanted, expected in ((-170, 0), (300, 300), (900, 800)):
            with self.subTest(wanted=wanted):
                self.assertEqual(keep_inside(wanted, 200, 1000), expected)

    def test_dragged_card_swaps_with_the_last_one_it_goes_over(self):

        start = list(SHAPES)
        over_artists = swap(SHAPES, start, "albums", start.index("artists"), start)
        self.assertEqual(over_artists[:3], ["artists", "albums", "songs"])

        # Going on to the songs, the artists are back in their place
        over_songs = swap(SHAPES, over_artists, "albums", start.index("songs"), start)
        self.assertEqual(over_songs[:3], ["songs", "artists", "albums"])

        # Back where it was, nothing has changed
        self.assertEqual(swap(SHAPES, over_songs, "albums", 0, start), start)

    def test_cards_stay_in_their_group(self):

        order = list(SHAPES)
        self.assertEqual(swap(SHAPES, order, "albums", order.index("genres")), order)


class ChartsTest(TestCase):

    def test_pieces_of_a_bar_fill_it(self):

        for fractions in ((1,), (0.85, 0.13, 0.02), (0.998, 0.001, 0.001), (0.25,) * 4):
            with self.subTest(fractions=fractions):
                sizes = split_width(fractions, 400, 2, 4)
                self.assertEqual(sum(sizes) + 2 * (len(sizes) - 1), 400)
                self.assertGreaterEqual(min(sizes), 4)

        self.assertEqual(split_width((), 400, 2, 4), [])

    def test_hour_levels(self):
        """Only the hours with nothing look empty, and the one with most is the strongest."""

        self.assertEqual([HourGrid.get_level(value, 100) for value in (0, 1, 24, 25, 60, 99, 100)],
                         [0, 1, 1, 2, 3, 4, 4])


class WorldMapTest(TestCase):

    def test_countries_are_read(self):

        codes = [country.code for country in get_countries()]
        self.assertGreater(len(codes), 150)
        self.assertTrue({"ES", "US", "JP", "AU", "BR"}.issubset(codes))

    def test_the_view_never_leaves_the_map(self):

        self.assertEqual(get_view(None), WORLD)
        left, top, width, height = WORLD

        for country in get_countries():
            view_left, view_top, view_width, view_height = get_view(country.box)

            with self.subTest(country=country.code):
                self.assertGreaterEqual(view_left, left)
                self.assertGreaterEqual(view_top, top)
                self.assertLessEqual(view_left + view_width, left + width + 0.01)
                self.assertLessEqual(view_top + view_height, top + height + 0.01)
