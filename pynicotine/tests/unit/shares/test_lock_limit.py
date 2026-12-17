# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-806: at most half of what you share, in bytes, can have a lock."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.shares import PermissionLevel


class LockLimitTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        data_folder_path = os.path.join(self.temp_path, "data")
        self.music_path = os.path.join(self.temp_path, "Music")
        self.big_path = os.path.join(self.music_path, "Big")
        self.small_path = os.path.join(self.music_path, "Small")
        self.other_path = os.path.join(self.music_path, "Other")

        for folder_path in (data_folder_path, self.big_path, self.small_path, self.other_path):
            os.makedirs(folder_path)

        # 600 + 100 + 300 bytes: 1000 in all
        for folder_path, size in ((self.big_path, 600), (self.small_path, 100), (self.other_path, 300)):
            with open(os.path.join(folder_path, "song.mp3"), "wb") as file_handle:
                file_handle.write(b"\0" * size)

        config.set_data_folder(data_folder_path)
        config.set_config_file(os.path.join(data_folder_path, "temp_config"))
        core.init_components(enabled_components={"users", "shares", "buddies", "network_filter", "souldigger"})
        core.souldigger.db = SouldiggerDatabase(":memory:")
        core.souldigger.db.open()

        config.sections["transfers"]["shared"] = [("Music", self.music_path)]
        config.sections["transfers"]["buddyshared"] = []
        config.sections["transfers"]["trustedshared"] = []
        self.rescan()

    def tearDown(self):
        core.souldigger.db.close()
        core.quit()
        shutil.rmtree(self.temp_path)

    def rescan(self):
        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)

    def test_more_than_half_is_refused(self):
        self.assertTrue(core.shares.lock_exceeds_limit([self.big_path], PermissionLevel.BUDDY))
        self.assertTrue(core.shares.lock_exceeds_limit([self.big_path], PermissionLevel.TRUSTED))

    def test_up_to_half_is_allowed(self):

        self.assertFalse(core.shares.lock_exceeds_limit([self.other_path, self.small_path], PermissionLevel.BUDDY))

        core.shares.set_locked_paths([self.other_path], PermissionLevel.BUDDY, rescan=False)
        self.rescan()

        self.assertEqual(core.shares.get_lock_usage()[:2], (300, 1000))
        self.assertFalse(core.shares.lock_exceeds_limit([self.small_path], PermissionLevel.TRUSTED))
        self.assertTrue(core.shares.lock_exceeds_limit([self.big_path], PermissionLevel.BUDDY))

    def test_opening_and_changing_degree_are_always_allowed(self):

        core.shares.set_locked_paths([self.other_path], PermissionLevel.BUDDY, rescan=False)
        self.rescan()

        self.assertFalse(core.shares.lock_exceeds_limit([self.big_path], PermissionLevel.PUBLIC))
        self.assertFalse(core.shares.lock_exceeds_limit([self.big_path], None))
        # Already locked: making it hidden adds nothing
        self.assertFalse(core.shares.lock_exceeds_limit([self.other_path], PermissionLevel.TRUSTED))
