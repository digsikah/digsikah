# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums you don't have by an artist you do (sdmissing)."""

from unittest import TestCase

from pynicotine.sdmissing import find_albums
from pynicotine.sdmissing import get_name_key
from pynicotine.sdmissing import get_search_text
from pynicotine.sdmissing import get_title_key
from pynicotine.sdmissing import pick_missing


def get_paths(folder_path, num_songs=10):
    return [f"{folder_path}\\{number:02d} - Song {number}.flac" for number in range(1, num_songs + 1)]


class MissingAlbumsTest(TestCase):

    def test_albums_in_an_answer(self):

        self.assertEqual(find_albums([
            *get_paths("Music\\Pendulum\\2005 - Hold Your Colour"),
            *get_paths("Music\\Pendulum - In Silico (2008)"),
            *get_paths("Music\\Somebody Else\\2008 - Pendulum Swings"),
            "Music\\Pendulum\\2010 - Scans\\cover.jpg"
        ], "Pendulum"), {
            "hold your colour": ("Hold Your Colour", "2005"), "in silico": ("In Silico", "2008")})

    def test_what_is_not_an_album(self):
        """Singles, everything by the artist in one folder, and folders that only sort what's inside."""

        self.assertEqual(find_albums([
            *get_paths("Music\\Pendulum\\2007 - Granite", 2),
            *get_paths("Music\\Pendulum\\Singles", 12),
            *get_paths("Music\\Pendulum", 20),
            *get_paths("Music\\Pendulum\\Best Of", 80)
        ], "Pendulum"), {})

    def test_discs_are_one_album(self):
        """The songs of each disc alone wouldn't be enough."""

        self.assertEqual(list(find_albums([
            *get_paths("Music\\Pink Floyd\\1979 - The Wall\\CD1", 3),
            *get_paths("Music\\Pink Floyd\\1979 - The Wall\\CD2", 3)
        ], "Pink Floyd").values()), [("The Wall", "1979")])

    def test_names(self):

        self.assertEqual(get_name_key("Chase & Status"), get_name_key("chase_and_status"))
        self.assertEqual(get_title_key("Hold Your Colour (Reissue)"), get_title_key("Hold Your Colour"))
        self.assertNotEqual(get_title_key("In Silico (Remixes)"), get_title_key("In Silico"))
        self.assertEqual(get_search_text("Chase & Status"), "Chase Status")
        self.assertEqual(get_search_text("Björk"), "Björk")

    def test_the_ones_you_have_are_left_out(self):

        answers = {username: [*get_paths("Music\\Pendulum\\2005 - Hold Your Colour (Reissue)"),
                              *get_paths("Music\\Pendulum\\2008 - In Silico")] for username in ("a", "b")}

        self.assertEqual(
            [tuple(album) for album in pick_missing(answers, "Pendulum", [("Hold Your Colour", [])], 5)],
            [("In Silico", "2008", 2)])

    def test_what_most_people_have_first(self):

        answers = {
            "a": [*get_paths("Music\\Pendulum\\2005 - Hold Your Colour"),
                  *get_paths("Music\\Pendulum\\2008 - In Silico"),
                  *get_paths("Music\\Pendulum\\new stuff from john")],
            "b": [*get_paths("Music\\Pendulum\\2005 - Hold Your Colour"),
                  *get_paths("Music\\Pendulum\\2008 - In Silico"),
                  *get_paths("Music\\Pendulum\\2010 - Immersion")],
            "c": [*get_paths("Music\\Pendulum\\2005 - Hold Your Colour"),
                  *get_paths("Music\\Pendulum\\2010 - Immersion"),
                  *get_paths("Music\\Pendulum\\2008 - In Silico")]}

        self.assertEqual([album.title for album in pick_missing(answers, "Pendulum", [], 2)],
                         ["Hold Your Colour", "In Silico"])
        self.assertEqual([album.title for album in pick_missing(answers, "Pendulum", [], 5)],
                         ["Hold Your Colour", "In Silico", "Immersion"])

        # Nothing that two people have: what there is
        self.assertEqual([album.title for album in pick_missing(
            {"d": get_paths("Music\\Pendulum\\2010 - Immersion")}, "Pendulum", [], 5)], ["Immersion"])

    def test_the_same_record_with_another_name(self):
        """What came out with the real network for Caravan Palace: an album you have, under its other name, and a record
        with and without "EP"."""

        songs = ["Lone Digger", "Comics", "Mighty", "Aftermath", "Wonderland"]

        def get_album(folder, names, prefix=""):
            return [f"Music\\Caravan Palace\\{folder}\\{number:02d} - {prefix}{name}.flac"
                    for number, name in enumerate(names, 1)]

        answers = {
            username: [
                *get_album("2015 - Robot Face", songs, prefix="Caravan Palace - "),
                *get_album("2015 - Live in Paris", songs),
                *get_album(clash, ["Clash", "Rock It", "Maniac", "Panic"])
            ] for username, clash in (("a", "2011 - Clash"), ("b", "2011 - Clash EP"), ("c", "Clash EP 320kbps"))}
        own_albums = [("<|°_°|>", [f"/music/Caravan Palace/2015/{number}. {name}.flac"
                                   for number, name in enumerate(songs, 1)])]

        self.assertEqual([tuple(album) for album in pick_missing(answers, "Caravan Palace", own_albums, 5)],
                         [("Clash", "2011", 3), ("Live in Paris", "2015", 3)])

    def test_untidy_names(self):
        """Two ways of writing the same album are one, and it's shown without what only tells the copy."""

        def pick(*folders, artist="Pink Floyd", own_albums=()):
            answers = {username: [path for folder in folders for path in get_paths(f"Music\\{folder}")]
                       for username in ("a", "b")}
            return [(album.title, album.year) for album in pick_missing(answers, artist, own_albums, 6)]

        self.assertEqual(pick("Pink Floyd\\1975 - Wish You Were Here (Immersion Box Set)",
                              "Pink Floyd\\Wish You Were Here [SACD]"), [("Wish You Were Here", "1975")])
        self.assertEqual(pick("Pink Floyd\\1979 - The Wall (Disc 1)", "Pink Floyd\\1979 - The Wall (Disc 2)",
                              "Pink Floyd\\The Wall CD1"), [("The Wall", "1979")])
        self.assertEqual(pick("Pink Floyd\\The Wall (Remastered 2011)", own_albums=[("The Wall", [])]), [])
        self.assertEqual(pick("Pink Floyd\\1977 - Animals", "Pink Floyd\\Pink_Floyd-Animals-1977-GRP"),
                         [("Animals", "1977")])

        # Someone else playing it
        self.assertEqual(pick("Karaoke\\Pink Floyd - The Wall", "Pink Floyd - The Wall (Tribute)"), [])
        self.assertEqual(pick("The Beatles\\1965 - Help!", "Beatles, The\\1966 - Revolver",
                              "Beatles\\1969 - Abbey Road", artist="The Beatles"),
                         [("Help!", "1965"), ("Revolver", "1966"), ("Abbey Road", "1969")])
