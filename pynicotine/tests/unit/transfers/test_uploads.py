# SPDX-FileCopyrightText: 2021-2025 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil

from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.slskmessages import GetUserStatus
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import Transfer
from pynicotine.transfers import TransferStatus

CURRENT_FOLDER_PATH = os.path.dirname(os.path.realpath(__file__))
DATA_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH, "temp_data_uploads")
TRANSFERS_BASENAME = "uploads.json"
TRANSFERS_FILE_PATH = os.path.join(CURRENT_FOLDER_PATH, TRANSFERS_BASENAME)
SAVED_TRANSFERS_FILE_PATH = os.path.join(DATA_FOLDER_PATH, TRANSFERS_BASENAME)


class UploadsTest(TestCase):

    # pylint: disable=protected-access

    def setUp(self):

        config.set_data_folder(DATA_FOLDER_PATH)
        config.set_config_file(os.path.join(DATA_FOLDER_PATH, "temp_config"))

        if not os.path.exists(DATA_FOLDER_PATH):
            os.makedirs(DATA_FOLDER_PATH)

        shutil.copy(TRANSFERS_FILE_PATH, os.path.join(DATA_FOLDER_PATH, TRANSFERS_BASENAME))

        core.init_components(enabled_components={"users", "shares", "uploads", "buddies"})
        core.start()

    def tearDown(self):
        core.quit()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH)

    def test_load_uploads(self):
        """Test loading a uploads.json file."""

        transfers = list(core.uploads.transfers.values())

        # Only finished uploads are loaded, other types should never be stored
        self.assertEqual(len(transfers), 3)

        transfer = transfers[2]

        self.assertEqual(transfer.username, "user5")
        self.assertEqual(transfer.virtual_path, "Junk\\Song5.mp3")
        self.assertEqual(transfer.status, TransferStatus.FINISHED)
        self.assertEqual(transfer.size, 11733776)
        self.assertEqual(transfer.current_byte_offset, 11733776)
        self.assertIsNone(transfer.file_attributes.bitrate)
        self.assertIsNone(transfer.file_attributes.length)
        self.assertIsNone(transfer.file_attributes.vbr)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

        transfer = transfers[0]

        self.assertEqual(transfer.username, "user3")
        self.assertEqual(transfer.virtual_path, "Junk\\Song3.flac")
        self.assertEqual(transfer.status, TransferStatus.FINISHED)
        self.assertEqual(transfer.size, 27231044)
        self.assertEqual(transfer.current_byte_offset, 27231044)
        self.assertEqual(transfer.file_attributes.bitrate, 792)
        self.assertEqual(transfer.file_attributes.length, 268)
        self.assertIsNone(transfer.file_attributes.vbr)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

    def test_save_uploads(self):
        """Verify that the order of the upload list at the end of the session
        is identical to the one we loaded.

        Ignore the first two unfinished uploads, since only finished uploads are
        saved to file.
        """

        old_transfers = core.uploads._load_transfers_file(TRANSFERS_FILE_PATH)[2:]
        core.uploads._save_transfers()
        saved_transfers = core.uploads._load_transfers_file(SAVED_TRANSFERS_FILE_PATH)

        self.assertEqual(old_transfers, saved_transfers)

    def test_push_upload(self):
        """Verify that non-existent files are not added to the list."""

        core.uploads.enqueue_upload("newuser2", "Hello\\Upload\\File.mp3")
        core.uploads.enqueue_upload("newuser99", "Home\\None.mp3")

        self.assertEqual(len(core.uploads.transfers.values()), 3)

    def test_queued_again_starts_over(self):
        """A file sent whole that is asked for again doesn't wait with a full progress bar."""

        sent = Transfer("user", "sent.flac", "", 1000, current_byte_offset=1000)
        half = Transfer("user", "half.flac", "", 1000, current_byte_offset=400)

        for transfer in (sent, half):
            core.uploads._enqueue_transfer(transfer)

        self.assertIsNone(sent.current_byte_offset)
        self.assertEqual(half.current_byte_offset, 400)

    def test_queue_size_of_a_file_that_changed(self):
        """What leaves the queue is what went in, or the user would end up over the limit of MB with nothing queued."""

        real_path = os.path.join(DATA_FOLDER_PATH, "changed.flac")

        with open(real_path, "wb") as file_handle:
            file_handle.write(bytes(300))

        transfer = Transfer("user", "Shared\\changed.flac", "", 1000)
        core.users.login_status = UserStatus.ONLINE
        core.uploads._append_transfer(transfer)
        core.uploads._enqueue_transfer(transfer)

        with (patch.object(type(core.shares), "virtual2real", return_value=real_path),
              patch.object(type(core.shares), "file_is_shared", return_value=(True, 1000)),
              patch.object(type(core.uploads), "is_new_upload_accepted", return_value=True)):
            core.uploads._check_upload_queue(transfer)

        self.assertEqual(transfer.status, TransferStatus.GETTING_STATUS)
        self.assertEqual(transfer.size, 300)
        self.assertEqual(dict(core.uploads._user_queue_sizes), {})

    def _lose_upload(self, name="lost.flac", timed_out=True):
        """An upload in progress whose connection closes."""

        transfer = core.uploads.transfers.get(f"user{name}")

        if transfer is None:
            transfer = Transfer("user", name, "", 1000)
            core.uploads._append_transfer(transfer)

        core.uploads._dequeue_transfer(transfer)
        core.uploads._unfail_transfer(transfer)
        core.uploads._activate_transfer(transfer, 1)
        transfer.sock = sock = object()
        transfer.current_byte_offset = 400

        with (patch.object(type(core), "send_message_to_peer"),
              patch.object(type(core), "send_message_to_network_thread")):
            core.uploads._file_connection_closed("user", 1, sock, timed_out)

        return transfer

    def test_connection_lost(self):
        """An upload that dies in silence is offered again, a few times, until they ask for it themselves."""

        for autoclear in (False, True):
            with self.subTest(autoclear=autoclear):
                config.sections["transfers"]["autoclear_uploads"] = autoclear
                name = f"lost-{autoclear}.flac"

                for _attempt in range(core.uploads.MAX_LOST_CONNECTION_RETRIES):
                    transfer = self._lose_upload(name)
                    self.assertEqual(transfer.status, TransferStatus.CONNECTION_TIMEOUT)

                    core.uploads._retry_failed_uploads()
                    self.assertEqual(transfer.status, TransferStatus.QUEUED)

                transfer = self._lose_upload(name)
                core.uploads._retry_failed_uploads()
                self.assertEqual(transfer.status, TransferStatus.CONNECTION_TIMEOUT)
                self.assertEqual(f"user{name}" in core.uploads.transfers, not autoclear)

        config.sections["transfers"]["autoclear_uploads"] = False
        transfer = self._lose_upload()
        core.uploads.retry_upload(transfer)
        self.assertEqual((transfer.is_connection_lost, transfer.num_retries), (False, 0))

    def test_lost_upload_of_someone_who_left_is_cleared(self):
        """It was only kept to offer it again."""

        for autoclear in (False, True):
            with self.subTest(autoclear=autoclear):
                config.sections["transfers"]["autoclear_uploads"] = autoclear
                name = f"left-{autoclear}.flac"
                transfer = self._lose_upload(name)
                core.uploads._user_status(GetUserStatus("user", UserStatus.OFFLINE))
                self.assertEqual(f"user{name}" in core.uploads.transfers, not autoclear)

                if not autoclear:
                    self.assertEqual(transfer.status, TransferStatus.USER_LOGGED_OFF)

        # One that failed for another reason stays, as always
        failed = self._lose_upload("cancelled.flac")
        failed.is_connection_lost = False
        core.uploads._user_status(GetUserStatus("user", UserStatus.OFFLINE))
        self.assertIn("usercancelled.flac", core.uploads.transfers)

    def test_stopped_upload_is_not_offered_again(self):

        config.sections["transfers"]["autoclear_uploads"] = False

        # They cancelled it: their program closes the connection
        cancelled = self._lose_upload("cancelled.flac", timed_out=False)

        # You stopped it while it waited for the next attempt
        stopped = self._lose_upload("stopped.flac")
        core.uploads.abort_uploads({stopped: None})

        core.uploads._retry_failed_uploads()

        for transfer in (cancelled, stopped):
            self.assertEqual(transfer.status, TransferStatus.CANCELLED)
