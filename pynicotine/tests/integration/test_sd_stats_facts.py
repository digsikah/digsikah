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
    """What a click on each fun fact opens, and none at all doesn't make the program fail."""

    DAY = date(2026, 12, 25).toordinal()

    def test_each_one_opens_what_it_says(self):

        from pynicotine.gtkgui.sdstatspage import StatisticsPage  # pylint: disable=import-outside-toplevel

        page = StatisticsPage.__new__(StatisticsPage)
        page.own_profile = Mock(direction="up")
        page.period = SimpleNamespace(today=date(2026, 12, 26))
        page.statistics = Mock()
        page.statistics.get_biggest_visit.return_value = ("abhipara", self.DAY, 1)
        page.statistics.get_last_new_country.return_value = ("IN", self.DAY)
        page.statistics.get_last_milestone.return_value = (100, self.DAY)
        page._is_reading = True
        page._transfers = []

        # The visit, the country and the milestone
        facts = page._get_facts()
        self.assertEqual(len(facts), 3)
        facts[0].on_click()
        page.own_profile.show_user.assert_called_once_with("abhipara")
        self.assertIsNone(facts[1].on_click)
        self.assertIsNone(facts[2].on_click)

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")

    def test_no_facts_have_a_height(self):

        from pynicotine.gtkgui.sdstatspage import FactStrip  # pylint: disable=import-outside-toplevel

        strip = FactStrip()
        strip.set_facts([])

        for width in (100, 400, 1288):
            with self.subTest(width=width):
                self.assertGreater(strip.get_card_height(width), 0)

    def test_no_hand_over_the_buttons_of_a_header(self):
        """The hand says the card can be dragged: not over its "…", nor over what the card adds, greyed out or not."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdboard import BoardCard  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdboard import CardShape  # pylint: disable=import-outside-toplevel

        card = BoardCard("albums", CardShape("music"), Gtk.Box())
        arrows = Gtk.Box()
        arrows.append(Gtk.Button(sensitive=False))
        card.add_controls(arrows)
        card.set_can_move(True)

        self.assertIsNotNone(card.header.get_cursor())
        self.assertEqual(card.controls, [card.menu_button, arrows])

        for control in card.controls:
            self.assertEqual(control.get_cursor().get_name(), "default")
