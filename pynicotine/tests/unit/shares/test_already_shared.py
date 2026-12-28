# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A folder you already share, by itself or inside another one, isn't shared twice."""

import ntpath
import os

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine import shares as shares_module
from pynicotine.config import config
from pynicotine.core import core

MUSIC = os.path.join(os.sep, "music")
BASS = os.path.join(MUSIC, "BASS")
HOUSE = os.path.join(MUSIC, "HOUSE")
CHASE = os.path.join(BASS, "Drum", "Chase")


class AlreadySharedTest(TestCase):

    def setUp(self):
        core.init_components(enabled_components={"shares"})
        self.set_shared([("BASS", BASS)])

    def tearDown(self):
        core.quit()

    @staticmethod
    def set_shared(public, buddy=()):
        config.sections["transfers"]["shared"] = list(public)
        config.sections["transfers"]["buddyshared"] = list(buddy)
        config.sections["transfers"]["trustedshared"] = []

    def test_same_or_inside(self):

        find = core.shares.find_shared_folder
        self.assertEqual(find(BASS + os.sep), BASS)
        self.assertEqual(find(CHASE), BASS)
        self.assertIsNone(find(HOUSE))
        self.assertIsNone(find(BASS + " 2"))

    def test_with_a_lock_from_before(self):

        self.set_shared([], [("BASS", BASS)])
        self.assertEqual(core.shares.find_shared_folder(CHASE), BASS)

    def test_the_folder_that_contains_it_can_be_added(self):
        self.assertIsNone(core.shares.find_shared_folder(MUSIC))

    def test_the_same_one_wins_over_the_one_that_contains_it(self):

        for shared in ([("BASS", BASS), ("Chase", CHASE)], [("Chase", CHASE), ("BASS", BASS)]):
            self.set_shared(shared)
            self.assertEqual(core.shares.find_shared_folder(CHASE), CHASE)

    def test_several_at_once(self):

        self.assertEqual(
            core.shares.split_shared_folders([CHASE, HOUSE, os.path.join(HOUSE, "Daft Punk"), HOUSE + os.sep]),
            ([HOUSE], [(CHASE, BASS)]))

    def test_windows(self):
        """Without telling capitals apart, and what's inside a hidden folder isn't shared by the scan."""

        hidden_paths = {"D:\\Music\\Hidden"}

        def stat(path):
            # The Python of MSYS2 writes them with / while it builds the program
            return SimpleNamespace(st_file_attributes=2 if path.replace("/", "\\") in hidden_paths else 0)

        self.set_shared([("Music", "D:\\Music"), ("Disk", "E:\\")])
        fake_os = SimpleNamespace(path=ntpath, sep="\\", stat=stat)

        with patch.object(shares_module, "os", fake_os), \
                patch.object(shares_module, "encode_path", lambda path: path), \
                patch.object(shares_module, "sys", SimpleNamespace(platform="win32")), \
                patch("pynicotine.sddb.os.path", ntpath):
            find = core.shares.find_shared_folder
            music, disk = ntpath.normpath("D:\\Music"), ntpath.normpath("E:\\")
            self.assertEqual(find("d:\\music\\Jazz"), music)
            self.assertEqual(find("E:\\Jazz"), disk)
            self.assertEqual(find("D:\\Music"), music)
            self.assertIsNone(find("D:\\Music\\Hidden\\Jazz"))
            self.assertIsNone(find("D:\\Musical"))
