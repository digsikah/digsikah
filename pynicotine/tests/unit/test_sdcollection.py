# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The health of your collection (D-555): which folder names say nothing about the music in them."""

from unittest import TestCase

from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import is_confusing_folder_name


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
