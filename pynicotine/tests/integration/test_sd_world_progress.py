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
        self.progress = WorldProgress()

    def get_texts(self, first_days):

        self.progress.set_countries(first_days, TODAY)
        return self.progress.count_label.get_text(), self.progress.news_label.get_text()

    def test_texts(self):

        self.assertEqual(self.get_texts({}), ("0 of 195 countries", ""))
        self.assertFalse(self.progress.news_label.get_visible())
        self.assertEqual(self.get_texts({"ES": NEW_DAY}), ("1 of 195 countries", "The first one: Spain"))
        # In the first month all of them are new
        self.assertEqual(
            self.get_texts({"ES": NEW_DAY, "PL": NEW_DAY}), ("2 of 195 countries", "The latest one: Poland"))
        self.assertEqual(
            self.get_texts({"ES": OLD_DAY, "PL": OLD_DAY}), ("2 of 195 countries", "The latest one: Poland"))
        self.assertIsNone(self.progress.news_label.get_tooltip_text())

    def test_new_countries(self):

        self.assertEqual(
            self.get_texts({"ES": OLD_DAY, "PL": NEW_DAY, "FR": NEW_DAY}), ("3 of 195 countries", "2 new this month"))
        self.assertTrue(self.progress.news_label.get_visible())
        self.assertEqual(self.progress.news_label.get_tooltip_text(), "Poland, France")
        self.assertAlmostEqual(self.progress.meter._glide.goal, 3 / 195)
