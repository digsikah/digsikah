# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from itertools import combinations
from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from pynicotine.gtkgui.sdstatspage import StatisticsPage        # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import arrange           # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import keep_inside       # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import place_rows        # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import swap              # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import WORLD          # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_countries  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_view       # noqa: E402

SHAPES = StatisticsPage.CARDS


class BoardTest(TestCase):

    def test_original_order(self):
        self.assertEqual(arrange(SHAPES, list(SHAPES), is_default=True), [
            [("highlights", "wide"), ("artists", "wide"), ("genres", "narrow")],
            [("albums", "rest")],
            [("songs", "wide"), ("new_artists", "wide"), ("decades", "narrow")],
            [("users", "wide"), ("map", "wide"), ("countries", "narrow")],
            [("days", "wide"), ("formats", "wide"), ("hours", "narrow")]
        ])

    def test_no_card_hidden_leaves_a_hole(self):
        """Whatever is hidden, every card left is shown once and every row is full."""

        for num_hidden in range(len(SHAPES) + 1):
            for hidden in combinations(SHAPES, num_hidden):
                card_ids = [card_id for card_id in SHAPES if card_id not in hidden]

                for is_default in (True, False):
                    rows = arrange(SHAPES, card_ids, is_default)
                    self.assertCountEqual([card_id for row in rows for card_id, _width in row], card_ids)

                    for row in rows:
                        widths = [width for _card_id, width in row]
                        self.assertTrue("rest" in widths or widths == ["wide", "wide", "narrow"], row)

                        for card_id, width in row:
                            self.assertFalse(SHAPES[card_id].is_never_narrow and width == "narrow", row)

    def test_chosen_order_is_kept(self):

        card_ids = ["hours", "countries", "artists", "genres"]
        rows = arrange(SHAPES, card_ids, is_default=False)
        self.assertEqual([card_id for row in rows for card_id, _width in row], card_ids)

    def test_albums_stay_in_the_middle(self):
        """Three cards over them, whatever is hidden and wherever they were saved."""

        order = list(SHAPES)
        self.assertEqual(place_rows(SHAPES, order), order)
        self.assertEqual(place_rows(SHAPES, ["albums", *(card_id for card_id in order if card_id != "albums")]), order)

        placed = place_rows(SHAPES, order, hidden={"artists"})
        shown = [card_id for card_id in placed if card_id != "artists"]
        self.assertEqual(shown[:4], ["highlights", "genres", "songs", "albums"])

        # With fewer than three, they go last
        self.assertEqual(place_rows(SHAPES, ["albums", "users", "map"]), ["users", "map", "albums"])

    def test_dragged_card_is_never_cut_by_the_sides(self):

        for wanted, expected in ((-170, 0), (300, 300), (900, 800)):
            with self.subTest(wanted=wanted):
                self.assertEqual(keep_inside(wanted, 200, 1000), expected)

    def test_dragged_card_swaps_with_the_last_one_it_goes_over(self):

        start = list(SHAPES)
        over_genres = swap(SHAPES, start, "highlights", start.index("genres"), start)
        self.assertEqual(over_genres[:3], ["genres", "artists", "highlights"])

        # Going on to the users, the genres are back in their place
        over_users = swap(SHAPES, over_genres, "highlights", start.index("users"), start)
        self.assertEqual(over_users[:4], ["users", "artists", "genres", "albums"])
        self.assertEqual(over_users[start.index("users")], "highlights")

        # Back where it was, nothing has changed
        self.assertEqual(swap(SHAPES, over_users, "highlights", 0, start), start)

    def test_albums_are_not_swapped(self):

        order = list(SHAPES)
        self.assertEqual(swap(SHAPES, order, "highlights", order.index("albums")), order)
        self.assertEqual(swap(SHAPES, order, "albums", 0), order)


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
