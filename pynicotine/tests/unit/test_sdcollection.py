# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your collection: how much there is, its latest albums, and which folder names say nothing about the music."""

from unittest import TestCase

from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import group_albums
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

        for name in ("12 Vinyl 01", "7'' Vinyl 02", "Vinyl 01", "Digital Media 01", "Hybrid SACD 02", "CD-R 01"):
            self.assertEqual(album_folder_name(f"/music/Janet Jackson/Runaway/{name}"), "Runaway")

        for name in ("12 Songs", "Vinyl", "Digital Media", "Cassette Tapes"):
            self.assertEqual(album_folder_name(f"/music/Someone/{name}"), name)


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


class GroupAlbumsTest(TestCase):

    @staticmethod
    def count(titles):

        albums, loose = group_albums(titles)
        return [(folder_path, len(file_paths)) for folder_path, file_paths in albums], len(loose)

    def test_an_album_is_what_the_tags_of_a_folder_agree_on(self):

        self.assertEqual(self.count({
            "/music/A/1.flac": "Zeitgeist", "/music/A/2.flac": "zeitgeist ",
            "/music/Singles/1.mp3": "One", "/music/Singles/2.mp3": "Two",   # a folder of loose songs isn't an album
            "/music/Single/1.mp3": "Only one song",
            "/music/No tags/1.mp3": None, "/music/No tags/2.mp3": ""
        }), ([("/music/A", 2)], 5))

    def test_discs_count_together(self):

        self.assertEqual(self.count({
            "/music/B/CD1/1.flac": "Coco (CD 1)", "/music/B/CD2/1.flac": "Coco (CD 2)"
        }), ([("/music/B", 2)], 0))

    def test_albums_in_a_folder_with_everything(self):

        titles = {f"/music/All/a{number}.mp3": "Dummy" for number in range(4)}
        titles.update({f"/music/All/b{number}.mp3": "Portishead" for number in range(3)})
        titles["/music/All/c.mp3"] = None
        self.assertEqual(self.count(titles), ([("/music/All", 4)], 4))

    def test_titles_without_letters(self):
        self.assertEqual(self.count({"/music/C/1.mp3": "÷", "/music/C/2.mp3": "÷"}), ([("/music/C", 2)], 0))
