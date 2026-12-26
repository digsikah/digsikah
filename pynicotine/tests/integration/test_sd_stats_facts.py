# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import os

from datetime import date
from types import SimpleNamespace
from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class FunFactsTest(TestCase):
    """Each fun fact shows what it says, and none at all doesn't make the program fail."""

    VISIT_DAY = date(2026, 12, 25).toordinal()
    COUNTRY_DAY = date(2026, 12, 13).toordinal()

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdstatspage import StatisticsPage  # pylint: disable=import-outside-toplevel

        page = self.page = StatisticsPage.__new__(StatisticsPage)
        page.filters = {}
        page.own_profile = SimpleNamespace(direction="up")
        page.period = SimpleNamespace(bucket_kind="day", by_month=False, today=date(2026, 12, 26))
        page.statistics = Mock()
        page.statistics.get_biggest_visit.return_value = ("abhipara", self.VISIT_DAY, 1)
        page.statistics.get_last_new_country.return_value = ("IN", self.COUNTRY_DAY)
        page.statistics.get_last_milestone.return_value = (100, self.COUNTRY_DAY)
        page._is_reading = True
        page._select = lambda: []
        page._fill = lambda: None

    def test_each_one_filters_by_its_own_day(self):

        facts = self.page._get_facts()
        facts[0].on_click()
        self.assertEqual(self.page.filters, {"username": "abhipara", "day": self.VISIT_DAY})

        self.page.filters.clear()
        facts[1].on_click()
        self.assertEqual(self.page.filters, {"country": "IN"})

    def test_no_facts_have_a_height(self):

        from pynicotine.gtkgui.sdstatspage import FactStrip  # pylint: disable=import-outside-toplevel

        strip = FactStrip()
        strip.set_facts([])

        for width in (100, 400, 1288):
            with self.subTest(width=width):
                self.assertGreater(strip.get_card_height(width), 0)
