# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import math

from types import SimpleNamespace
from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from gi.repository import Gdk                             # noqa: E402
from gi.repository import Graphene                        # noqa: E402
from gi.repository import Gsk                             # noqa: E402

from pynicotine.gtkgui.widgets.sdworldmap import CLOSEST_WIDTH  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import WORLD  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import WorldMap  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_closer_view  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_countries  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_hop  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_level  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_level_ranges  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_nearest_small  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_outline  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_traced  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_trip  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_view  # noqa: E402
from pynicotine.gtkgui.widgets.sdworldmap import get_zoom  # noqa: E402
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

    def test_a_country_chosen_on_the_map_comes_closer(self):

        boxes = {country.code: country.box for country in get_countries()}
        listed = get_view(boxes["PL"])

        for view in ((300, 20, 400, 175), (380, 60, 200, 87.5), (420, 70, 100, 43.75)):
            with self.subTest(width=view[2]):
                closer = get_closer_view(view, boxes["PL"])
                self.assertTrue(has_box(closer, boxes["PL"]))
                self.assertLessEqual(closer[2], view[2])
                self.assertGreaterEqual(closer[2], min(view[2], listed[2]))

                # Also where there's nowhere closer to go, it goes up and comes down on it
                get_view_at = get_hop(view, closer)[0]
                widths = [get_view_at(step / 40)[2] for step in range(41)]
                self.assertGreater(max(widths), closer[2] * 1.15)
                self.assertAlmostEqual(widths[0], view[2])
                self.assertAlmostEqual(widths[-1], closer[2])

    def test_something_in_sight(self):

        self.assertTrue(has_box((100, 100, 200, 87.5), (110, 110, 20, 20)))
        self.assertFalse(has_box((100, 100, 200, 87.5), (290, 110, 20, 20)))


class WorldMapNameTest(TestCase):
    """Every country has a name under the pointer, also those with no files."""

    WIDTH = 700
    HEIGHT = 300

    def _get_at(self, view, values, pos_x, pos_y):
        """What the map says at a point of the world, with this part of it in sight."""

        world_map = SimpleNamespace(_view=view, values=values, get_width=lambda: self.WIDTH,
                                    get_height=lambda: self.HEIGHT)
        world_map._get_transform = lambda: WorldMap._get_transform(world_map)
        scale, left, top = world_map._get_transform()
        world_map.get_land_at = lambda *point: WorldMap.get_land_at(world_map, *point)
        point = (left + pos_x * scale, top + pos_y * scale)
        return WorldMap.get_land_at(world_map, *point), WorldMap.get_country_at(world_map, *point)

    @staticmethod
    def _get_inside(country):
        """The point of a grid over the country, inside it, nearest to its centre."""

        left, top, width, height = country.box
        points = sorted(((left + width * (column + 0.5) / 12, top + height * (row + 0.5) / 12)
                         for column in range(12) for row in range(12)),
                        key=lambda point: math.hypot(point[0] - left - width / 2, point[1] - top - height / 2))
        return next(point for point in points if country.path.in_fill(
            Graphene.Point().init(*point), Gsk.FillRule.WINDING))

    def test_every_country_from_close(self):

        for values in ({}, {"ES": 1, "FR": 1, "IL": 1, "IT": 1, "HR": 1, "RS": 1, "ZA": 1}):
            for country in get_countries():
                if country.code:
                    with self.subTest(country=country.code, num_painted=len(values)):
                        land, chosen = self._get_at(get_view(country.box), values, *self._get_inside(country))
                        self.assertEqual(land, country.code)
                        self.assertEqual(chosen, country.code if country.code in values else None)

    def test_nothing_in_the_ocean(self):
        self.assertEqual(self._get_at(WORLD, {"ES": 1}, 270, 150), (None, None))


class WorldMapListTest(TestCase):

    def test_the_name_is_not_said_twice(self):
        """From the list of countries, that says it, only the outline. From the one of users, the name too."""

        said = []
        world_map = SimpleNamespace(highlighted=None, _pointer=(5, 5), queue_draw=lambda: None,
                                    _show_bubble=said.append, _hide_bubble=lambda: said.append(None))

        WorldMap.set_highlighted(world_map, "ES", "Spain")
        self.assertEqual((world_map.highlighted, said.pop()), ("ES", "Spain"))

        WorldMap.set_highlighted(world_map, "NO")
        self.assertEqual((world_map.highlighted, said.pop()), ("NO", None))


class WorldMapMoveTest(TestCase):

    CLOSE = (455.0, 110.0, 20.0, 8.75)

    def test_zoom_never_leaps(self):

        for way in (get_zoom(self.CLOSE, WORLD), get_trip(self.CLOSE, WORLD)[0]):
            views = [way(step / 40) for step in range(41)]

            for expected, value in zip((*self.CLOSE, *WORLD), (*views[0], *views[-1])):
                self.assertAlmostEqual(expected, value, places=3)

            self.assertLess(max(after[2] / before[2] for before, after in zip(views, views[1:])), 1.2)

    def test_zoom_keeps_the_point_in_its_place(self):

        goal = (100.0, 43.75, 400.0, 175.0)

        for step in range(11):
            left, _top, width, _height = get_zoom(WORLD, goal)(step / 10)
            self.assertAlmostEqual((200 - left) / width, 0.25, places=6)  # 200 is at a quarter of both

    def test_far_trip_goes_up_to_see_the_way(self):

        way, length = get_trip((330.0, 60.0, 60.0, 26.25), (700.0, 260.0, 60.0, 26.25))
        widths = [way(step / 20)[2] for step in range(21)]

        self.assertGreater(length, 0)
        self.assertGreater(max(widths), 200)
        self.assertLessEqual(max(widths), WORLD[2])
        self.assertEqual(way(1), (700.0, 260.0, 60.0, 26.25))


class WorldMapLightTest(TestCase):

    # A square, and an island beside it
    COUNTRY = "M0,0L10,0L10,10L0,10ZM20,0L21,0L21,1L20,1Z"

    def test_outline_closes_each_piece(self):

        pieces, longest = get_outline(Gsk.Path.parse(self.COUNTRY))

        self.assertEqual([lengths[-1] for _points, lengths in pieces], [40, 4])
        self.assertEqual(longest, 40)
        self.assertEqual(pieces[0][0][0], pieces[0][0][-1])

    def test_light_goes_along_the_country_and_not_the_island(self):

        outline = get_outline(Gsk.Path.parse(self.COUNTRY))
        traced, islands = get_traced(outline, 0.375)  # a side and a half
        points, lengths = get_outline(traced)[0][0]

        self.assertEqual(points[:3], [(0, 0), (10, 0), (10, 5)])
        self.assertEqual(lengths[2], 15)
        self.assertEqual([lengths[-1] for _points, lengths in get_outline(islands)[0]], [4])
        self.assertEqual(get_outline(get_traced(outline, 1.0)[0])[1], 40)

    def test_every_country_can_be_gone_along(self):

        for country in get_countries():
            for path in (country.path, country.coarse_path):
                self.assertNotRegex(path.to_string(), "[CQOAHVchvqa]")  # get_outline() only knows straight lines
                self.assertGreater(get_outline(path)[1], 0)
