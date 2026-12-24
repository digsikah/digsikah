# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from itertools import combinations
from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from pynicotine.gtkgui.sdstatspage import StatisticsPage        # noqa: E402
from pynicotine.gtkgui.widgets.sdboard import arrange           # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import WORLD          # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_countries  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_view       # noqa: E402

SHAPES = StatisticsPage.CARDS


class BoardTest(TestCase):

    def test_original_order(self):
        self.assertEqual(arrange(SHAPES, list(SHAPES), is_default=True), [
            [("highlights", "wide"), ("artists", "wide"), ("genres", "narrow")],
            [("albums", "rest")],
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
