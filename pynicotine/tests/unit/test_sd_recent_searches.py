# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.sdrecentsearches import MAX_RECENT
from pynicotine.sdrecentsearches import get_recent_searches


class RecentSearchesTest(TestCase):

    def test_the_last_ones(self):
        history = [f"artist{num}" for num in range(20)]
        self.assertEqual(get_recent_searches(history), history[:MAX_RECENT])

    def test_open_searches_are_left_out(self):
        self.assertEqual(
            get_recent_searches(["Natasza Oscarsix One Day", "Natasza & Oscarsix – One Day", "eminem"],
                                open_terms=["natasza oscarsix one day"]), ["eminem"])

    def test_only_the_last_attempt_stays(self):
        self.assertEqual(
            get_recent_searches(["DJ Jose - Stepping To The Beat dave", "DJ Jose - Stepping To The Beat", "eminem"]),
            ["DJ Jose - Stepping To The Beat dave", "eminem"])

    def test_different_searches_stay(self):
        history = ["eminem stan", "eminem", "one two three four", "nina simone", "one two three", "ニーナ", "???", "!!!"]
        self.assertEqual(get_recent_searches(history), history)
