# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from gi.repository import Gdk                             # noqa: E402

from pynicotine.gtkgui.widgets.sdworldmap import get_nearest_small  # noqa: E402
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
