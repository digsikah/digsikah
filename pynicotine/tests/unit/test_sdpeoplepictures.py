# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture of each person is kept, to show it when they're offline."""

import os
import shutil
import struct
import tempfile
import time

from unittest import TestCase

from pynicotine import sdpeoplepictures
from pynicotine.config import config

PICTURE = b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sIIBBBBB", 13, b"IHDR", 64, 64, 8, 2, 0, 0, 0) + bytes(64)
OTHER_PICTURE = PICTURE + b"other"


class PeoplePicturesTest(TestCase):

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.old_data_folder_path = config.data_folder_path
        config.data_folder_path = self.temp_path

    def tearDown(self):
        config.data_folder_path = self.old_data_folder_path
        shutil.rmtree(self.temp_path)

    @staticmethod
    def make_old(username):
        old_time = time.time() - (sdpeoplepictures.KEEP_DAYS + 1) * 86400
        os.utime(sdpeoplepictures.get_path(username), (old_time, old_time))

    def test_kept_and_changed(self):

        self.assertIsNone(sdpeoplepictures.load("laia"))
        sdpeoplepictures.save("laia", PICTURE)
        self.assertEqual(sdpeoplepictures.load("laia"), PICTURE)
        self.assertIsNone(sdpeoplepictures.load("Laia"))

        sdpeoplepictures.save("laia", OTHER_PICTURE)
        self.assertEqual(sdpeoplepictures.load("laia"), OTHER_PICTURE)
        self.assertEqual(len(os.listdir(sdpeoplepictures.get_folder())), 1)

    def test_goes_when_they_take_it_away(self):

        sdpeoplepictures.save("laia", PICTURE)
        sdpeoplepictures.save("laia", None)
        self.assertIsNone(sdpeoplepictures.load("laia"))
        sdpeoplepictures.save("nobody", None)

    def test_only_who_you_follow_stays_after_30_days(self):

        for username in ("friend", "stranger", "recent"):
            sdpeoplepictures.save(username, PICTURE)

        self.make_old("friend")
        self.make_old("stranger")
        self.assertEqual(sdpeoplepictures.load("friend", is_followed=True), PICTURE)
        self.assertIsNone(sdpeoplepictures.load("stranger"))

        sdpeoplepictures.prune({"friend"})
        self.assertEqual([os.path.exists(sdpeoplepictures.get_path(username))
                          for username in ("friend", "stranger", "recent")], [True, False, True])

    def test_the_same_one_again_counts_from_today(self):

        sdpeoplepictures.save("laia", PICTURE)
        self.make_old("laia")
        sdpeoplepictures.save("laia", PICTURE)
        self.assertEqual(sdpeoplepictures.load("laia"), PICTURE)

    def test_a_damaged_file_is_no_picture(self):

        sdpeoplepictures.save("laia", PICTURE)

        with open(sdpeoplepictures.get_path("laia"), "wb") as file_handle:
            file_handle.write(b"half")

        self.assertIsNone(sdpeoplepictures.load("laia"))
