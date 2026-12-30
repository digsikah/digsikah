# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums you don't have by an artist you do (sdmissing)."""

import os
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdmissing
from pynicotine.config import config
from pynicotine.sdmissing import MissingAlbum
from pynicotine.sdmissing import find_albums
from pynicotine.sdmissing import get_name_key
from pynicotine.sdmissing import get_search_text
from pynicotine.sdmissing import get_title_key
from pynicotine.sdmissing import keep_albums
from pynicotine.sdmissing import pick_missing
from pynicotine.sdmissing import read_kept_albums
from pynicotine.sdsources import count_own_records
from pynicotine.sdsources import get_record_key
from pynicotine.sdsources import group_copies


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

    def test_yours_with_another_folder_name(self):
        """What came out with the real network for Stromae: "Album - Racine carree" with "Racine Carrée" among yours."""

        def pick(*folders, own_title="Racine Carrée", own_paths=()):
            answers = {username: [path for folder in folders for path in get_paths(f"Music\\Stromae\\{folder}")]
                       for username in ("a", "b")}
            return [(album.title, album.year)
                    for album in pick_missing(answers, "Stromae", [(own_title, own_paths)], 6)]

        self.assertEqual(pick(
            "2013 - Album - Racine carree", "Stromae - Album - Racine Carrée (2013)", "[Album] Racine Carree",
            "Racine Carrée - Album", "Racine carree - Deluxe Edition", "Racine Carrée Deluxe [FLAC]",
            "2013 - Racine Carre\u0301e"), [])
        # Another record, and one called like that
        self.assertEqual(pick("2015 - Racine Carrée Live", "2013 - Racine Carrée (Remixes)",
                              "2022 - Album - Multitude"),
                         [("Racine Carrée (Remixes)", "2013"), ("Racine Carrée Live", "2015"), ("Multitude", "2022")])

        for name in ("Album", "Album of the Year", "The Album", "EP", "Deluxe", "Disco - Volador", "Live - Unplugged"):
            self.assertEqual(sdmissing._clean_title(name), name)  # pylint: disable=protected-access
            self.assertEqual(get_title_key(name), get_name_key(name))

        # The same songs, written without accents, in a folder that says something else
        songs = ("Ta fête", "Bâtard", "Ave Cesaria", "Tous les mêmes", "Formidable")
        shared_songs = ("Ta fete", "Batard", "Ave Cesaria", "Tous les memes", "Formidable")
        answers = {username: [f"Music\\Stromae\\2013 - Square Root\\{number:02d} {name}.mp3"
                              for number, name in enumerate(shared_songs, 1)] for username in ("a", "b")}
        own_albums = [("Racine Carrée", [f"/music/{number}. {name}.flac" for number, name in enumerate(songs, 1)])]
        self.assertEqual(pick_missing(answers, "Stromae", own_albums, 6), [])

    def test_copies_without_accents(self):
        """"You have it" too, on the pages of other people."""

        owned = count_own_records([("Racine Carrée", "Stromae", 13)])
        groups = group_copies([("Stromae - Racine carree (2013)", "", "Stromae")])
        self.assertEqual(len(groups), 1)
        self.assertEqual(owned, {get_record_key(groups[0][3]): 13})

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

        # How it was copied, after a dash and out of brackets
        self.assertEqual(pick("Bunji Garlin\\Bunji Garlin - Revelation - 2002 - CD - FLAC",
                              "Bunji Garlin\\Bunji Garlin - Aylian - WEB", artist="Bunji Garlin"),
                         [("Revelation", "2002"), ("Aylian", "")])

        for name, title in (
                ("Revelation - - CD - FLAC", "Revelation"), ("Aylian - WEB", "Aylian"),
                ("Aylian - WEB [FLAC]", "Aylian"),
                ("Meddle - 24-96", "Meddle"), ("Meddle – 2LP – Vinyl", "Meddle"), ("Meddle - WEB FLAC", "Meddle"),
                ("Meddle - 320 kbps", "Meddle"), ("Meddle FLAC", "Meddle"), ("Meddle - 16 bit - FLAC", "Meddle"),
                ("Dark Web", None), ("Black Vinyl", None), ("Vinyl", None), ("24", None), ("Flac", None),
                ("Live - Unplugged", None), ("Chapter - 24", None), ("Re-Vinyl", None), ("Spider-Web", None),
                ("Songs - Part 2", None), ("Blue Lines - EP", None), ("Area 128", None), ("Webs - Spider", None)):
            self.assertEqual(sdmissing._clean_title(name), title or name)  # pylint: disable=protected-access
            self.assertEqual(get_title_key(name), get_title_key(title or name))

        # Someone else playing it
        self.assertEqual(pick("Karaoke\\Pink Floyd - The Wall", "Pink Floyd - The Wall (Tribute)"), [])
        self.assertEqual(pick("The Beatles\\1965 - Help!", "Beatles, The\\1966 - Revolver",
                              "Beatles\\1969 - Abbey Road", artist="The Beatles"),
                         [("Help!", "1965"), ("Revolver", "1966"), ("Abbey Road", "1969")])


class KeptAlbumsTest(TestCase):

    def test_kept_for_the_next_time(self):

        albums = [MissingAlbum("Hold Your Colour", "2005", 3), MissingAlbum("À contresens", "", 2)]

        with tempfile.TemporaryDirectory() as folder_path, patch.object(config, "data_folder_path", folder_path):
            self.assertEqual(read_kept_albums("The Someone"), ([], False))
            keep_albums("The Someone", albums)
            self.assertEqual(read_kept_albums("Someone"), (albums, True))
            self.assertEqual(read_kept_albums("Another"), ([], False))

            kept_path = os.path.join(folder_path, "missing-albums")
            path = os.path.join(kept_path, os.listdir(kept_path)[0])
            os.utime(path, (1000, 1000))
            self.assertEqual(read_kept_albums("Someone"), (albums, False))

            for content in ("", "[1]", '[["A", "2001", "many"]]', "{}"):
                with open(path, "w", encoding="utf-8") as file_handle:
                    file_handle.write(content)

                self.assertEqual(read_kept_albums("Someone")[0], [])

    def test_names_that_an_older_version_kept(self):

        with tempfile.TemporaryDirectory() as folder_path, patch.object(config, "data_folder_path", folder_path):
            keep_albums("Someone", [MissingAlbum("Aylian - WEB", "", 1)])
            self.assertEqual(read_kept_albums("Someone")[0], [MissingAlbum("Aylian", "", 1)])

            # Once clean, they were the same
            keep_albums("Someone", [MissingAlbum("Multitude", "2022", 3), MissingAlbum("Album - Multitude", "2022", 2)])
            self.assertEqual(read_kept_albums("Someone")[0], [MissingAlbum("Multitude", "2022", 3)])
