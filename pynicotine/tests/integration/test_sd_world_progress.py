# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import os

from datetime import date
from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch

TODAY = date(2026, 12, 29)
OLD_DAY = date(2026, 11, 30).toordinal()
NEW_DAY = date(2026, 12, 1).toordinal()


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class WorldProgressTest(TestCase):
    """How many countries of the world, and what is new, from none at all to many."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")

        from pynicotine.gtkgui.sdstatspage import WorldProgress  # pylint: disable=import-outside-toplevel

        names = {"ES": "Spain", "PL": "Poland", "FR": "France"}
        patcher = patch("pynicotine.gtkgui.sdstatspage.get_country_name", names.get)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clicked = []
        self.progress = WorldProgress(self.clicked.append)

    def get_texts(self, first_days, is_up=True):

        self.progress.set_countries(first_days, TODAY, is_up)
        country = " ".join(label.get_text() for label in (
            self.progress.before_label, self.progress.country_label, self.progress.after_label) if label.get_text())
        return (self.progress.count_label.get_text(), self.progress.news_label.get_text(),
                country if self.progress.country_box.get_visible() else "")

    def test_texts(self):

        self.assertEqual(self.get_texts({}), ("0 of 195 countries", "", ""))
        self.assertFalse(self.progress.news_label.get_visible())
        self.assertEqual(self.get_texts({"ES": NEW_DAY}), ("1 of 195 countries", "", "The first one: Spain"))
        # In the first month all of them are new
        self.assertEqual(
            self.get_texts({"ES": NEW_DAY, "PL": NEW_DAY}), ("2 of 195 countries", "", "The latest one: Poland"))
        self.assertEqual(
            self.get_texts({"ES": OLD_DAY, "PL": OLD_DAY}), ("2 of 195 countries", "", "The latest one: Poland"))
        self.assertIsNone(self.progress.news_label.get_tooltip_text())

    def test_new_countries(self):

        self.assertEqual(
            self.get_texts({"ES": OLD_DAY, "PL": NEW_DAY, "FR": NEW_DAY}),
            ("3 of 195 countries", "2 new this month", "The latest one: France"))
        self.assertTrue(self.progress.news_label.get_visible())
        self.assertEqual(self.progress.news_label.get_tooltip_text(), "Poland, France")
        self.assertAlmostEqual(self.progress.meter._glide.goal, 3 / 195)

    def test_the_latest_one_is_a_link(self):

        self.get_texts({"ES": OLD_DAY, "PL": NEW_DAY, "FR": NEW_DAY})
        self.progress.country_button.emit("clicked")
        self.assertEqual(self.clicked, ["FR"])

    def test_without_room_the_bar_stays(self):
        """How many are new goes to the tooltip of the latest one, and comes back when the window is larger."""

        self.get_texts({"ES": OLD_DAY, "PL": NEW_DAY, "FR": NEW_DAY})
        self.progress.set_width(300)
        self.assertFalse(self.progress.news_label.get_visible())
        self.assertEqual(self.progress.country_button.get_tooltip_text(), "2 new this month\nPoland, France")
        self.progress.set_width(2000)
        self.assertTrue(self.progress.news_label.get_visible())
        self.assertIsNone(self.progress.country_button.get_tooltip_text())

    def test_all_countries(self):
        """The bar makes way for a message, and comes back if it was only of other statistics."""

        from pynicotine.sdstats import WORLD_COUNTRIES  # pylint: disable=import-outside-toplevel

        codes = sorted(WORLD_COUNTRIES - {"ES"}) + ["ES"]

        with patch("pynicotine.gtkgui.sdstatspage.get_country_name", {"ES": "Spain"}.get):
            self.assertEqual(self.get_texts(dict.fromkeys(codes, OLD_DAY)), (
                "World complete! They have downloaded from you in all 195 countries", "", ""))
            self.assertEqual(self.get_texts(dict.fromkeys(codes, OLD_DAY), is_up=False), (
                "World complete! You have downloaded from all 195 countries", "", ""))

        self.assertFalse(self.progress.meter.get_visible())
        self.assertFalse(self.progress.news_label.get_visible())
        self.assertEqual(self.progress.count_label.get_tooltip_text(), "The latest one: Spain")

        self.assertEqual(self.get_texts({"ES": OLD_DAY})[0], "1 of 195 countries")
        self.assertTrue(self.progress.meter.get_visible())
        self.assertIsNone(self.progress.count_label.get_tooltip_text())
