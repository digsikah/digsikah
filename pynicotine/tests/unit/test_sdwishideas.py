# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.config import config
from pynicotine import sdwishideas


class WishIdeasTest(TestCase):
    """Ideas for wishes from searches that found nothing you can download."""

    def setUp(self):
        config.sections.setdefault("souldigger", {})
        config.sections["souldigger"]["wish_ideas_searches"] = []

    def test_only_what_you_cannot_download(self):
        sdwishideas.note_search("moondog", sdwishideas.NOT_FOUND, now=100)
        sdwishideas.note_search("miles davis", None, now=100)
        sdwishideas.note_search("Sun Ra", sdwishideas.LOCKED, now=200)
        self.assertEqual(sdwishideas.get_ideas([], now=300),
                         {"moondog": sdwishideas.NOT_FOUND, "sun ra": sdwishideas.LOCKED})

    def test_found_later_is_no_longer_an_idea(self):
        sdwishideas.note_search("moondog", sdwishideas.NOT_FOUND, now=100)
        sdwishideas.note_search("Moondog", None, now=200)
        self.assertEqual(sdwishideas.get_ideas([], now=300), {})

    def test_wishes_and_old_ones_are_not_ideas(self):
        sdwishideas.note_search("moondog", sdwishideas.NOT_FOUND, now=1000)
        sdwishideas.note_search("talk talk - spirit of eden", sdwishideas.NOT_FOUND, now=1000)
        ideas = sdwishideas.get_ideas([{"query": "Talk Talk Spirit of Eden"}], now=2000)
        self.assertEqual(ideas, {"moondog": sdwishideas.NOT_FOUND})
        self.assertEqual(sdwishideas.get_ideas([], now=2000 + sdwishideas.MAX_AGE), {})

    def test_searches_from_older_versions(self):
        """They kept the number of results: only the ones with none are still ideas."""

        config.sections["souldigger"]["wish_ideas_searches"] = [["moondog", 0, 100], ["sun ra", 1, 100]]
        self.assertEqual(sdwishideas.get_ideas([], now=200), {"moondog": sdwishideas.NOT_FOUND})
