# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The groups of the genres in "Your collection"."""

from unittest import TestCase

from pynicotine.sdgenres import get_family
from pynicotine.sdgenres import group_genres
from pynicotine.sdgenres import split_columns


class GenresTest(TestCase):

    def test_families(self):
        """The same genre however it's written, and the words that would send it to another family."""

        for family, genres in {
            "rap": ("Hip-Hop", "hip hop", "HipHop", "Jazz Rap", "Trap", "G-Funk", "Latin Rap", "Gangsta"),
            "reggae": ("Dub", "Dancehall", "Ska Punk", "Roots Reggae", "Digidub", "Two-Tone"),
            "rock": ("Rock", "Pop Rock", "Nu Metal", "Oi!", "Hardcore Punk", "Dream Pop", "Metalcore",
                     "Cançó d'autor", "Rockabilly", "Krautrock"),
            "dance": ("Dance", "Eurodance", "Euro House", "Synth-Pop", "Pop", "K-Pop",
                      "EDM", "Big Room", "Retrowave"),
            "electro": ("Electro", "Elektro", "Electro Swing", "Big Beat", "Glitch Hop", "Electronic",
                        "Folktronica", "Chiptune"),
            "bass": ("Drum & Bass", "Drum'n'Bass", "DnB", "Dubstep", "UK Garage", "Ragga Jungle", "Techstep"),
            "house": ("House", "Dub Techno", "Psytrance", "Hardcore", "Happy Hardcore", "Makina",
                      "Hardtek", "Tekno", "Hardbass", "Hard Bass",
                      "Electro House", "Rave"),
            "chill": ("Trip-Hop", "Downtempo", "Lo-Fi", "Ambient"),
            "soul": ("Soul", "R&B", "Acid Jazz", "Funk", "Popcorn"),
            "latin": ("Cumbia Electrónica", "Reggaetón", "Rumba Catalana", "World Music", "Bhangra", "Raï",
                      "Amapiano", "Boogaloo"),
            "classical": ("Classical", "Música Clàssica", "Soundtrack"),
            None: ("", "Podcast", "Xyz", "Other", "Live", "Unknown")
        }.items():
            for genre in genres:
                with self.subTest(genre):
                    self.assertEqual(get_family(genre), family)

    def test_group_genres(self):
        """What there is more of goes first, and what nobody knows at the end."""

        self.assertEqual(group_genres({"Dub": 3, "Xyz": 90, "Trap": 2, "Rap": 8, "Ska": 3}),
                         [("rap", ["Rap", "Trap"]), ("reggae", ["Dub", "Ska"]), (None, ["Xyz"])])
        self.assertEqual(group_genres({}), [])
        # The order of the page, and after it the rest
        self.assertEqual([family for family, _genres in group_genres(
            {"Xyz": 9, "Rap": 8, "Dub": 3, "Soul": 5}, ["reggae", "soul"])], ["reggae", "soul", "rap", None])

    def test_split_columns(self):

        self.assertEqual(split_columns([5, 3, 1, 1, 9], 3), [0, 1, 2, 2, 2])
        self.assertEqual(split_columns([], 3), [])
