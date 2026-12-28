# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from gi.repository import Gdk                             # noqa: E402

from pynicotine.gtkgui.widgets.sdworldmap import CLOSEST_WIDTH  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import WORLD  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_level  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_level_ranges  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_nearest_small  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import has_box  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import limit_view  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import mix      # noqa: E402


class WorldMapColourTest(TestCase):
    """The more files, the closer to the accent, also when the land is a veil of white over Mica."""

    @staticmethod
    def _over(colour, background):
        """What is seen of a colour over an opaque background."""
        return tuple(value * colour.alpha + behind * (1 - colour.alpha)
                     for value, behind in zip((colour.red, colour.green, colour.blue), background))

    def test_countries_with_fewer_files_look_more_like_the_land(self):

        accent = Gdk.RGBA(red=0.21, green=0.64, blue=0.59, alpha=1)

        for name, land, background in (
            ("mica", Gdk.RGBA(red=1, green=1, blue=1, alpha=0.16), (0.13, 0.16, 0.18)),
            ("dark", Gdk.RGBA(red=0.26, green=0.26, blue=0.26, alpha=1), (0, 0, 0)),
            ("light", Gdk.RGBA(red=0.9, green=0.9, blue=0.9, alpha=1), (1, 1, 1))
        ):
            with self.subTest(theme=name):
                land_seen = self._over(land, background)
                greens = [self._over(mix(land, accent, amount / 10), background)[1] for amount in range(11)]
                self.assertAlmostEqual(greens[0], land_seen[1], places=2)
                self.assertAlmostEqual(greens[-1], 0.64, places=2)
                self.assertEqual(greens, sorted(greens, reverse=land_seen[1] > 0.64))


class WorldMapPointerTest(TestCase):
    """Small countries don't need a perfect aim, and don't take the click of the others."""

    BOXES = {"HU": (100, 100, 7, 4), "RU": (120, 20, 200, 90), "LU": (60, 100, 2, 2), "FR": (40, 95, 30, 25)}

    def test_beside_a_small_country(self):
        self.assertEqual(get_nearest_small((103, 110), self.BOXES), "HU")
        self.assertIsNone(get_nearest_small((103, 114), self.BOXES))

    def test_a_large_country_is_only_itself(self):
        # Its box takes in a lot that isn't it
        self.assertIsNone(get_nearest_small((200, 60), self.BOXES))
        self.assertEqual(get_nearest_small((200, 60), self.BOXES, exact="RU"), "RU")

    def test_a_tiny_country_inside_the_edge_of_a_larger_one(self):
        self.assertEqual(get_nearest_small((58, 103), self.BOXES, exact="FR"), "LU")
        self.assertEqual(get_nearest_small((48, 105), self.BOXES, exact="FR"), "FR")

    def test_exactly_on_a_tiny_country(self):
        boxes = {"BE": (0, 0, 6, 4), "NL": (5, 0, 4, 4)}
        self.assertEqual(get_nearest_small((5.5, 2), boxes, exact="BE"), "BE")


class WorldMapLevelTest(TestCase):

    def test_each_green_is_as_many_times_the_one_before(self):

        ranges = get_level_ranges(3125)
        self.assertEqual(ranges, [(1, 4), (5, 24), (25, 124), (125, 624), (625, 3125)])
        self.assertEqual([get_level(num_files, ranges) for num_files in (1, 4, 5, 124, 125, 625, 3125)],
                         [1, 1, 2, 3, 4, 5, 5])

    def test_few_files(self):

        for maximum in range(1, 40):
            ranges = get_level_ranges(maximum)

            with self.subTest(maximum=maximum):
                # The one with the most is always the strongest, and each number of files is in only one green
                self.assertEqual(get_level(maximum, ranges), 5)

                for num_files in range(1, maximum + 1):
                    levels = [level for level, (first, last) in enumerate(ranges, start=1)
                              if first <= num_files <= last]
                    self.assertEqual(levels, [get_level(num_files, ranges)])


class WorldMapViewTest(TestCase):

    def test_never_out_of_the_world(self):

        self.assertEqual(limit_view(-50, -50, 2000), WORLD)
        self.assertEqual(limit_view(790, 340, 400), (400, 175, 400, 175))
        self.assertEqual(limit_view(100, 100, 5)[2], CLOSEST_WIDTH)

    def test_something_in_sight(self):

        self.assertTrue(has_box((100, 100, 200, 87.5), (110, 110, 20, 20)))
        self.assertFalse(has_box((100, 100, 200, 87.5), (290, 110, 20, 20)))
