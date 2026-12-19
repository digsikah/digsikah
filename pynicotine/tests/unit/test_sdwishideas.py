# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.config import config
from pynicotine import sdwishideas


class WishIdeasTest(TestCase):
    """D-632: ideas for wishes from searches that found (almost) nothing and unfinished downloads."""

    def setUp(self):
        config.sections.setdefault("souldigger", {})
        config.sections["souldigger"]["wish_ideas_searches"] = []
        config.sections["souldigger"]["wish_ideas_dismissed"] = []

    def test_folder_query(self):
        self.assertEqual(sdwishideas.folder_query("@@m\\Miles Davis\\Kind of Blue (1959)\\01 - So What.flac"),
                         "Miles Davis - Kind of Blue")
        self.assertEqual(sdwishideas.folder_query("@@m\\Radiohead\\In Rainbows [2007]\\CD1\\01.flac"),
                         "Radiohead - In Rainbows")
        self.assertEqual(sdwishideas.folder_query("@@m\\Bonobo - Black Sands\\01.flac"), "Bonobo - Black Sands")
        self.assertEqual(sdwishideas.folder_query("song.mp3"), "")

    def test_only_searches_with_few_results(self):
        sdwishideas.note_search("moondog", 0, now=100)
        sdwishideas.note_search("miles davis", 250, now=100)
        sdwishideas.note_search("sun ra", 2, now=200)
        sdwishideas.note_search("Moondog", 1, now=300)
        terms = [item[0] for item in config.sections["souldigger"]["wish_ideas_searches"]]
        self.assertEqual(terms, ["Moondog", "sun ra"])

    def test_wishes_and_dismissed_are_not_ideas(self):
        sdwishideas.note_search("moondog", 0, now=1000)
        sdwishideas.note_search("sun ra", 0, now=1000)
        sdwishideas.dismiss("Sun Ra")
        ideas = sdwishideas.get_ideas(None, [{"query": "MOONDOG"}], now=2000)
        self.assertEqual(ideas, [])
