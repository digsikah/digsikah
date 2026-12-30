# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""You already have it and better quality in search results."""

from unittest import TestCase

from pynicotine.sdowned import BETTER
from pynicotine.sdowned import OWNED
from pynicotine.sdowned import OwnedFiles
from pynicotine.sdowned import get_quality_rank
from pynicotine.sdowned import normalize_title
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile


class OwnedFilesTest(TestCase):

    def setUp(self):

        self.owned = OwnedFiles()
        self.owned._dirty = False  # pylint: disable=protected-access
        self.owned._titles = {  # pylint: disable=protected-access
            "brakhage": [(5_000_000, 290, get_quality_rank("Brakhage.mp3", bitrate=320), "/music/Dots/01.mp3")],
            "miss modular": [(29_000_000, None, get_quality_rank("Miss Modular.flac", bit_depth=16), None)]
        }

    def test_normalize_title(self):

        self.assertEqual(normalize_title("03 - The Flower Called Nowhere.flac"), "the flower called nowhere")
        self.assertEqual(normalize_title("1-02. Miss_Modular.mp3"), "miss modular")
        self.assertEqual(normalize_title("Brakhage.flac"), "brakhage")

    def test_same_song_same_quality_is_owned(self):

        attributes = FileAttributes(bitrate=320, length=291)
        self.assertEqual(self.owned.check("01 - Brakhage.mp3", 5_100_000, attributes), OWNED)

    def test_flac_of_an_mp3_you_have_is_better(self):

        attributes = FileAttributes(length=289, sample_rate=44100, bit_depth=16)
        self.assertEqual(self.owned.check("01 - Brakhage.flac", 38_000_000, attributes), BETTER)

    def test_other_length_is_another_song(self):
        self.assertIsNone(self.owned.check("Brakhage.mp3", 5_000_000, FileAttributes(bitrate=320, length=400)))

    def test_without_lengths_the_size_decides(self):

        self.assertEqual(self.owned.check("02 Miss Modular.flac", 29_000_000, None), OWNED)
        self.assertIsNone(self.owned.check("02 Miss Modular.flac", 31_000_000, None))

    def test_name_with_or_without_the_artist(self):

        titles = self.owned._titles = {}  # pylint: disable=protected-access
        path = "/music/Parov Stelar/[2008] Daylight/01. Parov Stelar - Kiss Kiss.flac"
        self.owned._add("01. Parov Stelar - Kiss Kiss.flac", 1, 325, 116044, path)  # pylint: disable=protected-access
        self.owned._add("05 - Así me gusta.mp3", 1, 365, 320, "/a.mp3")  # pylint: disable=protected-access
        length = FileAttributes(bitrate=320, length=326)

        for basename in ("01-01 - Kiss Kiss.mp3", "01 -  Kiss Kiss.mp3", "01. Parov Stelar - Kiss Kiss.mp3"):
            self.assertEqual(self.owned.check(basename, 9, length), OWNED)
            self.assertEqual(self.owned.find_copy(basename, 9, length), path)

        # The other way round, and without accents
        other = FileAttributes(bitrate=128, length=365)
        self.assertEqual(self.owned.check("1-01 Chimo Bayo - Asi Me Gusta.mp3", 9, other), OWNED)
        self.assertEqual(self.owned.check("Asi Me Gusta.mp3", 9, other), OWNED)

        # Of another artist, of another length, or without a length to be sure
        self.assertIsNone(self.owned.check("01 - Holly Valance - Kiss Kiss.mp3", 9, length))
        self.assertIsNone(self.owned.check("Kiss Kiss.mp3", 9, FileAttributes(length=200)))
        self.assertIsNone(self.owned.check("Kiss Kiss.flac", 1, None))
        self.assertIn(("kiss kiss",), titles)

    def test_unknown_title(self):
        self.assertIsNone(self.owned.check("Percolator.flac", 1, None))

    def test_your_copy_of_a_folder(self):

        titles = self.owned.get_titles()
        titles["brakhage"].append((9_000_000, 290, 0, "/music/Mix/07.mp3"))
        titles["percolator"] = [(1, 200, 0, "/music/Dots/02.mp3")]
        brakhage = ("01 - Brakhage.flac", 38_000_000, FileAttributes(length=289))
        percolator = ("02 - Percolator.flac", 1, FileAttributes(length=200))

        # The folder with more of its songs, never one of a mix with a single one
        self.assertEqual(self.owned.find_folder_file([percolator, brakhage]), "/music/Dots/02.mp3")
        self.assertEqual(self.owned.find_folder_file([brakhage, percolator]), "/music/Dots/01.mp3")

        # Another recording, or a download that isn't shared: nothing to open
        self.assertIsNone(self.owned.find_folder_file([("Brakhage.mp3", 1, FileAttributes(length=400))]))
        self.assertIsNone(self.owned.find_folder_file([("Miss Modular.flac", 29_000_000, None)]))
        self.assertIsNone(self.owned.find_folder_file([]))

    def test_your_copy_of_a_song(self):

        titles = self.owned.get_titles()
        titles["brakhage"].append((30_000_000, 290, get_quality_rank("Brakhage.flac"), "/music/Dots/01.flac"))
        attributes = FileAttributes(bitrate=192, length=291)

        # The best one, and in words when its format is another
        self.assertEqual(self.owned.find_copy("Brakhage.mp3", 1, attributes), "/music/Dots/01.flac")
        self.assertEqual(self.owned.describe_owned("Brakhage.mp3", 1, attributes), "you have it, in FLAC")
        self.assertEqual(self.owned.describe_owned("Brakhage.FLAC", 1, attributes), "you have it")

        # Downloaded and not shared, or another recording: nothing to open
        self.assertIsNone(self.owned.find_copy("Miss Modular.flac", 29_000_000))
        self.assertEqual(self.owned.describe_owned("Miss Modular.flac", 29_000_000), "you have it")
        self.assertIsNone(self.owned.find_copy("Brakhage.mp3", 1, FileAttributes(length=400)))

    def test_missing_files_of_a_folder(self):

        def create(path, size=1, length=None):
            return SharedFile(1, path, size, None, FileAttributes(length=length))

        brakhage, other, cover = create("Brakhage.mp3", 5_000_000, 290), create("Other.mp3", 9, 100), create("c.jpg")
        files = [brakhage, other, cover]

        for item, missing in (
            ({"audio_files": [brakhage, other], "files": files}, [other]),
            # None of it, all of it, or a record that is yours with other names
            ({"audio_files": [other], "files": [other, cover]}, None),
            ({"audio_files": [brakhage], "files": [brakhage, cover]}, None),
            ({"audio_files": [brakhage, other], "files": files, "is_owned": True}, None),
            # Without music, its files; and in Browse, always the whole folder
            ({"audio_files": [], "files": files}, [other, cover]),
            ({"files": files}, None)
        ):
            self.assertEqual(self.owned.get_missing_files(item), missing)
