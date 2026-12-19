# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Security review 19-12 (D-832): access to a locked file ends when it should. A download
that is queued or running when access ends still finishes (D-027), but a finished or
cancelled row in Uploads must not keep the access open."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.shares import PermissionLevel
from pynicotine.transfers import Transfer
from pynicotine.transfers import TransferStatus

VIRTUAL_PATH = "Music\\Album\\01 Song.mp3"


class AccessEndsTest(TestCase):

    # pylint: disable=protected-access

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        data_folder_path = os.path.join(self.temp_path, "data")
        self.music_path = os.path.join(self.temp_path, "Music")
        self.album_path = os.path.join(self.music_path, "Album")
        self.song_path = os.path.join(self.album_path, "01 Song.mp3")

        for folder_path in (data_folder_path, self.album_path):
            os.makedirs(folder_path)

        with open(self.song_path, "wb") as file_handle:
            file_handle.write(b"\0" * 100)

        config.set_data_folder(data_folder_path)
        config.set_config_file(os.path.join(data_folder_path, "temp_config"))
        core.init_components(
            enabled_components={"users", "shares", "uploads", "buddies", "network_filter", "souldigger"})
        core.souldigger.db = SouldiggerDatabase(":memory:")
        core.souldigger.db.open()

        config.sections["transfers"]["shared"] = [("Music", self.music_path)]
        config.sections["transfers"]["buddyshared"] = []
        config.sections["transfers"]["trustedshared"] = []
        core.shares.set_locked_paths([self.album_path], PermissionLevel.BUDDY, rescan=False)
        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)

    def tearDown(self):
        core.souldigger.db.close()
        core.quit()
        shutil.rmtree(self.temp_path)

    def is_shared(self, username="friend"):
        return core.shares.file_is_shared(username, VIRTUAL_PATH, self.song_path)[0]

    def add_upload(self, status, username="friend"):

        transfer = Transfer(username=username, virtual_path=VIRTUAL_PATH, folder_path=self.album_path, size=100)
        core.uploads._append_transfer(transfer)
        transfer.status = status
        return transfer

    def test_single_use_access_is_spent(self):

        core.souldigger.db.grant(self.song_path, username="friend", single_use=True)
        self.assertTrue(self.is_shared())

        # The download finished: the row stays in Uploads (autoclear is off by default)
        self.add_upload(TransferStatus.FINISHED)
        core.souldigger.db.use_grant("friend", self.song_path)

        self.assertFalse(self.is_shared())

    def test_revoked_access_ends(self):

        grant_id = core.souldigger.db.grant(self.song_path, username="friend")
        self.add_upload(TransferStatus.FINISHED)
        core.souldigger.db.revoke_grant(grant_id)

        self.assertFalse(self.is_shared())

    def test_cancelled_upload_gives_no_access(self):

        self.add_upload(TransferStatus.CANCELLED)
        self.assertFalse(self.is_shared())

    def test_queued_upload_still_finishes(self):
        """D-027: access that ends while the download waits in the queue doesn't stop it."""

        grant_id = core.souldigger.db.grant(self.song_path, username="friend")
        transfer = self.add_upload(TransferStatus.QUEUED)
        core.uploads._enqueue_transfer(transfer)
        core.souldigger.db.revoke_grant(grant_id)

        self.assertTrue(self.is_shared())
        self.assertFalse(self.is_shared("stranger"))
