# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The album that a folder says it is, when its songs have no tags."""

import os

from unittest import TestCase

from pynicotine.sdcollection import group_albums
from pynicotine.sdfoldertags import add_folder_tags
from pynicotine.sdstats import FileTags
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdtastes import guess_folder_artists

NUMBERED = ("01 - One.mp3", "02 - Two.mp3", "03 - Three.mp3")
UNNUMBERED = ("One.mp3", "Two.mp3", "Three.mp3")


def read(folders, song_tags=None):
    """{folder: (artist, album, year)} of the ones that are an album. folders: {path in the share: its songs}."""

    tags = {os.path.join(os.sep, "music", *folder.split("/"), song): (song_tags or {}).get(song, NO_TAGS)
            for folder, songs in folders.items() for song in songs}
    artists = guess_folder_artists({os.path.dirname(path) for path in tags}, [os.path.join(os.sep, "music")])
    tags = add_folder_tags(tags, artists)
    albums, _loose = group_albums({path: file_tags.album for path, file_tags in tags.items()})
    found = {}

    for folder_path, file_paths in albums:
        file_tags = tags[file_paths[0]]
        name = os.path.relpath(folder_path, os.path.join(os.sep, "music")).replace(os.sep, "/")
        found[name] = (file_tags.artist, file_tags.album, file_tags.year)

    return found


class FolderTagsTest(TestCase):

    def test_clear_names(self):

        for folder, expected in {
            "Miles Davis/Kind of Blue (1959)": ("Miles Davis", "Kind of Blue", 1959),
            "Miles Davis/[1959] Kind of Blue": ("Miles Davis", "Kind of Blue", 1959),
            "Miles Davis/1959 - Kind of Blue": ("Miles Davis", "Kind of Blue", 1959),
            "Miles Davis - Kind of Blue": ("Miles Davis", "Kind of Blue", None),
            "Miles Davis - Kind of Blue (1959) [FLAC]": ("Miles Davis", "Kind of Blue", 1959),
            "Miles Davis/Miles Davis - 1959 - Kind of Blue": ("Miles Davis", "Kind of Blue", 1959),
            "Miles_Davis - Kind_of_Blue": ("Miles Davis", "Kind of Blue", None),
            "Jazz/Miles Davis/Kind of Blue (Legacy Edition)": ("Miles Davis", "Kind of Blue (Legacy Edition)", None),
            "Portishead/Portishead (1997)": ("Portishead", "Portishead", 1997),
            "Van Halen/1984 (1984)": ("Van Halen", "1984", 1984)
        }.items():
            with self.subTest(folder=folder):
                self.assertEqual(read({folder: UNNUMBERED}), {folder: expected})

    def test_names_that_say_nothing(self):

        for folder in ("Kind of Blue", "Jazz/Kind of Blue", "Miles Davis", "New folder", "V.A - Hits 2020",
                       "1. DRUM'N'BASS/Hits", "Miles Davis/Live", "Miles Davis/New folder", "Miles Davis/Discography",
                       "Miles Davis/01",
                       "Miles Davis/Kind of Blue (1959)/Bonus"):
            with self.subTest(folder=folder):
                self.assertEqual(read({folder: NUMBERED}), {})

    def test_two_plain_folders_need_numbered_songs(self):
        """"Party\\Summer" could be anything."""

        self.assertEqual(read({"Miles Davis/Kind of Blue": UNNUMBERED}), {})
        self.assertEqual(read({"Miles Davis/Kind of Blue": NUMBERED}),
                         {"Miles Davis/Kind of Blue": ("Miles Davis", "Kind of Blue", None)})

    def test_songs_of_many_are_not_an_album(self):
        songs = ("01 - Abba - Waterloo.mp3", "02 - Boney M - Sunny.mp3", "03 - Queen - Innuendo.mp3")
        self.assertEqual(read({"Party/Summer (2020)": songs}), {})

        songs = ("01 - Miles Davis - So What.mp3", "02 - Miles Davis - Blue in Green.mp3")
        self.assertEqual(len(read({"Miles Davis/Kind of Blue (1959)": songs})), 1)

    def test_any_tag_goes_first(self):

        folder = {"Miles Davis/Kind of Blue (1959)": NUMBERED}
        self.assertEqual(read(folder, {NUMBERED[0]: FileTags(artist="Bill Evans")}), {})
        self.assertEqual(read(folder, {NUMBERED[0]: FileTags(genre="Jazz")}),
                         {"Miles Davis/Kind of Blue (1959)": ("Miles Davis", "Kind of Blue", 1959)})

    def test_one_song_is_loose(self):
        self.assertEqual(read({"Miles Davis/Kind of Blue (1959)": NUMBERED[:1]}), {})

    def test_discs_are_one_album(self):
        self.assertEqual(read({"Pink Floyd/The Wall (1979)/CD1": NUMBERED, "Pink Floyd/The Wall (1979)/CD2": NUMBERED}),
                         {"Pink Floyd/The Wall (1979)": ("Pink Floyd", "The Wall", 1979)})

    def test_artist_with_loose_songs(self):
        """The folder of the artist isn't an album because of the songs that are beside the albums."""

        self.assertEqual(read({"Kormac": NUMBERED, "Kormac/[2016] Doorways": NUMBERED}),
                         {"Kormac/[2016] Doorways": ("Kormac", "Doorways", 2016)})
