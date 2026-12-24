# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your collection: how much there is, its latest albums, and which folder names say nothing about the music."""

import time

from unittest import TestCase

from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import count_added_this_month
from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdcollection import summarize_collection


class CollectionHealthTest(TestCase):

    def test_confusing_names(self):

        for name in ("New folder", "New Folder (2)", "Nova carpeta - còpia", "Untitled", "Unknown Artist", "01",
                     "2019-05-12", "___", "Album (2)", "mp3"):
            self.assertTrue(is_confusing_folder_name(name), name)

    def test_clear_names(self):

        for name in ("Kind of Blue", "Miles Davis - Kind of Blue", "Music for Airports", "Untitled Unmastered",
                     "Cardiacs", "Disco Inferno"):
            self.assertFalse(is_confusing_folder_name(name), name)

    def test_disc_folders_use_the_album_name(self):

        self.assertEqual(album_folder_name("/music/Radiohead - OK Computer/CD1"), "Radiohead - OK Computer")
        self.assertEqual(album_folder_name("/music/Radiohead - OK Computer/Disc 2"), "Radiohead - OK Computer")
        self.assertEqual(album_folder_name("/music/Cardiacs/Sing to God"), "Sing to God")


class CollectionSummaryTest(TestCase):

    FILES = {
        "/music/Old/01.flac": (10, 100),
        "/music/Old/02.flac": (10, 900),       # one more song of an album from long ago
        "/music/Two discs/CD1/01.mp3": (5, 500),
        "/music/Two discs/CD2/01.mp3": (5, 600),
        "/music/Two discs/cover.jpg": (1, 950),
        "/music/New/01.FLAC": (20, 800),
        "/music/notes.txt": (2, 999)
    }

    def test_summary(self):

        summary = summarize_collection(tuple(self.FILES), self.FILES.__getitem__)

        self.assertEqual(summary["files"], 7)
        self.assertEqual(summary["bytes"], 53)
        self.assertEqual(summary["folders"], 6)
        self.assertEqual(summary["formats"], [("FLAC", 3), ("MP3", 2)])
        self.assertEqual([album.folder_path for album in summary["albums"]],
                         ["/music/New", "/music/Two discs", "/music/Old"])

        two_discs = summary["albums"][1]
        self.assertEqual(two_discs.added_at, 500)
        self.assertEqual(two_discs.folder_paths,
                         ("/music/Two discs", "/music/Two discs/CD1", "/music/Two discs/CD2"))
        self.assertEqual((two_discs.file_path, two_discs.last_file_path),
                         ("/music/Two discs/CD1/01.mp3", "/music/Two discs/CD2/01.mp3"))

    def test_files_that_are_gone(self):

        def get_file_info(_file_path):
            raise FileNotFoundError

        summary = summarize_collection(("/music/New/01.flac",), get_file_info)

        self.assertEqual(summary["bytes"], 0)
        self.assertEqual(summary["albums"][0].added_at, 0)

    def test_added_this_month(self):

        def at(*date):
            return time.mktime((*date, 12, 0, 0, 0, 0, -1))

        files = {f"/music/{index}/01.mp3": (1, at(*date)) for index, date in enumerate(
            ((2026, 12, 1), (2026, 12, 24), (2026, 11, 30), (2025, 12, 24)))}
        albums = summarize_collection(tuple(files), files.__getitem__)["albums"]

        self.assertEqual(count_added_this_month(albums, at(2026, 12, 24)), 2)
        self.assertEqual(count_added_this_month(albums, at(2027, 1, 1)), 0)
