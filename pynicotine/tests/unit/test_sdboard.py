# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from itertools import permutations
from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from gi.repository import Graphene                              # noqa: E402
from gi.repository import Gsk                                   # noqa: E402

from pynicotine.gtkgui.sdstatspage import StatisticsPage        # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import arrange           # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import get_num_columns   # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import keep_inside       # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import swap              # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import WORLD          # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_countries  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_view       # noqa: E402
from pynicotine.sdstats import WORLD_COUNTRIES                  # noqa: E402

SHAPES = StatisticsPage.CARDS

PLACES = (
    ("Gaza", "PS", 473.66, 122.08),
    ("West Bank", "PS", 475.3, 120.0),
    ("East Jerusalem", "PS", 475.5, 121.1),
    ("Tel Aviv", "IL", 474.6, 120.4),
    ("Golan Heights", "SY", 476.3, 117.9),
    ("Crimea", "UA", 469.4, 86.2),
    ("North of Cyprus", "CY", 470.6, 111.9),
    ("Somaliland", "SO", 499.7, 178.8),
    ("West of Western Sahara", "EH", 367.1, 142.8)
)


class BoardTest(TestCase):

    def _get_groups(self):

        groups = {}

        for card_id, shape in SHAPES.items():
            groups.setdefault(shape.group, []).append(card_id)

        return groups

    def test_groups(self):
        self.assertEqual(tuple(self._get_groups()), StatisticsPage.GROUPS)

    def test_activity_second(self):
        """The numbers are seen without scrolling, right after what they download, or what you do."""

        for groups in (StatisticsPage.GROUPS, StatisticsPage.DOWN_GROUPS):
            self.assertEqual(groups[1], "activity")

    def test_fun_facts_last(self):
        """They close the page. What a country likes, in the same card, goes under the map."""

        for groups in (StatisticsPage.GROUPS, StatisticsPage.DOWN_GROUPS):
            self.assertEqual(groups[-1], "facts")

        groups = StatisticsPage.COUNTRY_GROUPS
        self.assertEqual(groups[groups.index("users") + 1], "facts")
        self.assertEqual(set(groups), set(StatisticsPage.GROUPS))

    def test_four_columns(self):

        self.assertEqual([arrange(SHAPES, card_ids, 4) for card_ids in self._get_groups().values()], [
            [[("albums", 2), ("artists", 1), ("songs", 1)]],
            [[("activity", 4)]],
            [[("map", 3), ("users", 1)]],
            [[("genres", 1), ("decades", 1), ("formats", 1), ("new_artists", 1)]],
            [[("facts", 4)]]
        ])

    def test_map_in_the_same_place_for_downloads(self):

        self.assertEqual(StatisticsPage.DOWN_GROUPS.index("users"), StatisticsPage.GROUPS.index("users"))

        for card_id in ("map", "users"):
            self.assertEqual(StatisticsPage.DOWN_CARDS[card_id], StatisticsPage.CARDS[card_id])

        shown = [card_id for card_id, shape in StatisticsPage.DOWN_CARDS.items()
                 if shape.group == "own_tastes" and card_id not in StatisticsPage.DOWN_HIDDEN]
        self.assertEqual(arrange(StatisticsPage.DOWN_CARDS, shown, 4),
                         [[("artists", 1), ("genres", 1), ("decades", 1), ("formats", 1)]])

    def test_more_cards_than_columns(self):
        """Of your downloads, once the hidden ones are shown: in rows as alike as possible, without holes."""

        card_ids = [card_id for card_id, shape in StatisticsPage.DOWN_CARDS.items() if shape.group == "own_tastes"]

        for num_shown, expected in ((4, [4]), (5, [3, 2])):
            rows = arrange(StatisticsPage.DOWN_CARDS, card_ids[:num_shown], 4)

            with self.subTest(num_shown=num_shown):
                self.assertEqual([len(cards) for cards in rows], expected)
                self.assertEqual([card_id for cards in rows for card_id, _span in cards], card_ids[:num_shown])
                self.assertEqual({sum(span for _card_id, span in cards) for cards in rows}, {4})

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


class WorldMapTest(TestCase):

    def test_countries_are_read(self):

        codes = [country.code for country in get_countries()]
        self.assertGreater(len(codes), 150)
        # None that is counted can be missing
        self.assertFalse(WORLD_COUNTRIES - set(codes))
        self.assertEqual(len(codes), len(set(codes)))

    def test_borders_are_the_ones_of_the_united_nations(self):
        """Not of who controls each place, which is what most maps with a free licence draw."""

        countries = {country.code: country for country in get_countries()}

        # On the map, not in degrees
        for place, code, pos_x, pos_y in PLACES:
            with self.subTest(place=place):
                point = Graphene.Point().init(pos_x, pos_y)
                self.assertEqual([country.code for country in countries.values()
                                  if country.path.in_fill(point, Gsk.FillRule.WINDING)], [code])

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
