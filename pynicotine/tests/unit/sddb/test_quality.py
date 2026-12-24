# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The quality of each transfer is kept in the history."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdquality import get_shared_quality
from pynicotine.sdquality import pack_quality
from pynicotine.sdquality import unpack_quality
from pynicotine.slskmessages import FileAttributes


class QualityTextTest(TestCase):

    def test_there_and_back(self):

        for attributes, text in (
            (FileAttributes(bit_depth=24, sample_rate=96000), "24/96000"),
            (FileAttributes(bitrate=320, vbr=0), "320"),
            (FileAttributes(bitrate=245, vbr=1), "245v")
        ):
            with self.subTest(text=text):
                self.assertEqual(pack_quality(attributes), text)
                self.assertEqual(pack_quality(unpack_quality(text)), text)

    def test_unknown(self):

        self.assertIsNone(pack_quality(None))
        self.assertIsNone(pack_quality(FileAttributes()))

        for text in (None, "", "FLAC 16 bits", "a/b", "1/2/3"):
            with self.subTest(text=text):
                self.assertIsNone(unpack_quality(text))

    def test_your_own_files(self):

        share_dbs = {"public_files": {"/m/1.flac": ("m\\1.flac", 5, (900, 0, 44100, 16), 200),
                                      "/m/cover.jpg": ("m\\cover.jpg", 5, None, None)}, "buddy_files": None}

        self.assertEqual(get_shared_quality(share_dbs, "/m/1.flac"), "16/44100")
        self.assertIsNone(get_shared_quality(share_dbs, "/m/cover.jpg"))
        self.assertIsNone(get_shared_quality(share_dbs, "/m/other.flac"))


class QualityHistoryTest(TestCase):

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.db = SouldiggerDatabase(os.path.join(self.temp_path, "souldigger.db"))
        self.db.open()

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.temp_path)

    def test_old_ones_are_filled_in(self):

        self.db.add_transfer("down", "anna", "m\\1.flac", "done", local_path="/m/1.flac")
        self.db.add_transfer("down", "anna", "m\\2.flac", "done", local_path="/m/2.flac", quality="16/44100")
        self.db.add_transfer("down", "anna", "m\\3.flac", "done", local_path="/gone/3.flac")
        self.db.add_transfer("up", "pol", "m\\1.flac", "denied", local_path="/m/1.flac")

        found = self.db.fill_missing_qualities({"/m/1.flac": "24/96000", "/m/2.flac": "24/96000"}.get)

        self.assertEqual(found, 1)
        self.assertEqual({row["virtual_path"]: row["quality"] for row in self.db.get_history("down")},
                         {"m\\1.flac": "24/96000", "m\\2.flac": "16/44100", "m\\3.flac": None})
        self.assertIsNone(self.db.get_history("up")[0]["quality"])

    def test_folder_says_the_quality_of_its_songs(self):
        """Not of the cover, even if it's the last one to come."""

        self.db.add_transfer("down", "anna", "m\\A\\1.flac", "done", quality="16/44100", finished_at=1)
        self.db.add_transfer("down", "anna", "m\\A\\cover.jpg", "done", finished_at=2)

        folder = self.db.get_downloaded_folders("anna")[0]
        self.assertEqual([folder["quality"], folder["quality_path"]], ["16/44100", "m\\A\\1.flac"])

        # One song that doesn't say it, and only the format is known
        self.db.add_transfer("down", "anna", "m\\A\\2.flac", "done", finished_at=3)
        folder = self.db.get_downloaded_folders("anna")[0]
        self.assertEqual([folder["quality"], folder["quality_path"]], [None, "m\\A\\1.flac"])
