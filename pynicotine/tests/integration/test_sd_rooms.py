# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class RoomsLikeYourSharesTest(TestCase):
    """D-541, D-547: «Like what you share» in «Find a room»."""

    def rooms(self, counts, rooms):

        from pynicotine.gtkgui import sdchat

        with patch.object(sdchat._OwnShareWords, "get", return_value=counts):  # pylint: disable=protected-access
            return [name for name, _word, _num in sdchat.rooms_like_your_shares(rooms)]

    def test_two_words_need_both(self):
        counts = {"hop": 20, "soul": 9}
        rooms = [(40, "Hip Hop", False), (30, "Trip-Hop", False), (12, "Soul", False)]
        self.assertEqual(self.rooms(counts, rooms), ["Soul"])

    def test_two_words_both_match(self):
        counts = {"hip": 5, "hop": 20}
        self.assertEqual(self.rooms(counts, [(40, "Hip Hop", False)]), ["Hip Hop"])

    def test_stop_words_dont_count(self):
        counts = {"jazz": 7}
        self.assertEqual(self.rooms(counts, [(10, "Jazz Lovers", False)]), ["Jazz Lovers"])

    def test_near_empty_rooms_and_capitals(self):
        counts = {"dance": 4}
        rooms = [(3, "House", False), (8, "dance", False), (20, "Dance", False)]
        self.assertEqual(self.rooms(counts, rooms), ["Dance"])
