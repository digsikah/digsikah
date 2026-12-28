# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import os

from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch

from pynicotine.sddb import SouldiggerDatabase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class HistorySourceTest(TestCase):
    """The history of your profile and Statistics. With years of it, reading it all each time a page was opened stopped
    the window for two seconds."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")

        from pynicotine.gtkgui import sdstatsdata  # pylint: disable=import-outside-toplevel

        self.database = SouldiggerDatabase(":memory:")
        self.database.open()
        self.addCleanup(self.database.close)
        self.countries = {"anna": "ES"}

        for name, function in (("get_database", lambda: self.database), ("get_user_country", self.countries.get)):
            patcher = patch.object(sdstatsdata, name, function)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.source = sdstatsdata.StatisticsSource(lambda: None)
        self.add("up", 1, finished_at=100)
        self.add("down", 2, finished_at=200)
        self.source.load()

    def add(self, direction, number, finished_at):
        self.database.add_transfer(direction, "anna", f"m\\{number}.txt", "done", size=number, finished_at=finished_at)

    def get_sizes(self, direction):
        return [row["size"] for row in self.source.get_rows(direction)]

    def test_nothing_new(self):

        rows, statistics = self.source.get_rows("up"), self.source.get_statistics("up")
        self.source.load()

        self.assertIs(self.source.get_rows("up"), rows)
        self.assertIs(self.source.get_statistics("up"), statistics)

    def test_only_what_is_new_is_read(self):

        down, down_statistics = self.source.get_rows("down"), self.source.get_statistics("down")
        first_row = self.source.get_rows("up")[0]
        self.source.get_statistics("up")
        self.add("up", 3, finished_at=300)
        self.add("up", 4, finished_at=300)
        self.source.load()

        self.assertEqual(self.get_sizes("up"), [4, 3, 1])
        self.assertIs(self.source.get_rows("up")[-1], first_row)
        self.assertEqual(len(self.source.get_statistics("up").transfers), 3)
        self.assertIs(self.source.get_rows("down"), down)
        self.assertIs(self.source.get_statistics("down"), down_statistics)

    def test_older_than_what_there_was(self):
        """The clock of the computer was put back."""

        self.add("up", 5, finished_at=50)
        self.source.load()
        self.assertEqual(self.get_sizes("up"), [1, 5])

    def test_something_changed(self):

        self.assertIsNone(self.source.get_rows("down")[0]["quality"])
        self.database.set_missing_qualities([("anna", "m\\2.txt", "16/44100")])
        self.source.load()
        self.assertEqual(self.source.get_rows("down")[0]["quality"], "16/44100")

    def test_a_country_is_known_later(self):

        self.source.get_statistics("up")
        self.countries["anna"] = "FR"
        self.source.load()
        self.assertEqual(self.source.get_statistics("up").transfers[0].country, "FR")
