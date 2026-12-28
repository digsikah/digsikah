# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.sdartistnames import apply_artist_names
from pynicotine.sdartistnames import find_artist_names
from pynicotine.sdstats import FileTags


def unify(*artists, preferred=None):
    """How each one is shown, in the same order."""

    tags = {index: FileTags(None, artist) for index, artist in enumerate(artists)}
    names = find_artist_names(tags, preferred)
    return [file_tags.artist for file_tags in apply_artist_names(tags, names).values()] if names.by_key else [*artists]


class ArtistNamesTest(TestCase):

    def test_nickname(self):

        for name in ("Damian “Jr. Gong” Marley", 'Damian "Jr. Gong" Marley', "Damian 'Jr. Gong' Marley"):
            self.assertEqual(unify("Damian Marley", "Damian Marley", name), ["Damian Marley"] * 3)

        self.assertEqual(unify("Damian Marley", "Damian “Jr. Gong” Marley", "Damian “Jr. Gong” Marley"),
                         ["Damian “Jr. Gong” Marley"] * 3)

    def test_signs(self):

        for first, second in (("Toots & The Maytals", "Toots And The Maytals"), ("blink-182", "Blink 182"),
                              ("M.I.A", "M.I.A."), ("The Beatles", "Beatles"),
                              ("AC/DC", "AC-DC")):
            self.assertEqual(unify(first, first, second), [first] * 3)

    def test_others_stay(self):

        for names in (("Yankovic", '"Weird Al" Yankovic'), ("Mia", "M.I.A."), ("THK", "T.H.K"),
                      ("John Hooker", "John Lee Hooker"),
                      ("Ziggy Marley", "Damian Marley"), ("Rag Bone Man", "Rag'n'Bone Man"), ("!!!", "???"),
                      ("Chase", "Chase & Status"), ('John "A" Smith', 'John "B" Smith', "John Smith"),
                      ("Rock", "rock"),
                      ("Kombat", "Kombat (UK)")):
            self.assertEqual(unify(*names), [*names])

    def test_the_same_ones_in_another_order(self):

        for second in ("Ed Solo, Deekline", "Ed Solo & Deekline", "Deekline x Ed Solo", "Deekline and Ed Solo"):
            self.assertEqual(unify("Deekline & Ed Solo", "Deekline & Ed Solo", second), ["Deekline & Ed Solo"] * 3)

        for names in (("Ren feat. Eden", "Eden feat. Ren"), ("Spirit & Boby", "Spirit, Boby & Kype")):
            self.assertEqual(unify(*names), [*names])

    def test_with_others(self):

        artists = ("Damian Marley", "Damian Marley", "Damian “Jr. Gong” Marley", "Nas & Damian “Jr. Gong” Marley",
                   "Stephen Marley, Damian “Jr. Gong” Marley feat. Capleton")

        self.assertEqual(unify(*artists)[3:], ["Nas & Damian Marley", "Stephen Marley, Damian Marley feat. Capleton"])

    def test_the_one_of_the_collection_goes_first(self):

        names = find_artist_names({1: FileTags(None, "AC/DC"), 2: FileTags(None, "AC/DC"), 3: FileTags(None, "AC-DC")})
        self.assertEqual(unify("AC-DC", "AC-DC", "AC/DC", preferred=names), ["AC/DC"] * 3)

    def test_album_artist(self):

        tags = {1: FileTags(None, "Damian Marley", "Stony Hill", "Damian “Jr. Gong” Marley"),
                2: FileTags(None, "Damian Marley", "Mr. Marley", "Damian Marley"), 3: None}
        names = find_artist_names({path: file_tags for path, file_tags in tags.items() if file_tags})

        self.assertEqual({file_tags.album_artist for file_tags in apply_artist_names(tags, names).values()
                          if file_tags}, {"Damian Marley"})
        self.assertEqual(names.others, {"damian marley": ['damian “jr. gong” marley']})
