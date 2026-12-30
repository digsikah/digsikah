# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2021-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import errno
import json
import os
import shutil
import threading

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.events import events
from pynicotine.core import core
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile
from pynicotine.slskmessages import TransferDirection
from pynicotine.slskmessages import TransferRequest
from pynicotine.slskmessages import UploadDenied
from pynicotine.slskmessages import UserStatus
from pynicotine.slskproto import NetworkThread
from pynicotine.transfers import TransferStatus
from pynicotine.userbrowse import BrowsedUser

CURRENT_FOLDER_PATH = os.path.dirname(os.path.realpath(__file__))
DATA_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH, "temp_data")
TRANSFERS_BASENAME = "downloads.json"
TRANSFERS_FILE_PATH = os.path.join(CURRENT_FOLDER_PATH, TRANSFERS_BASENAME)
SAVED_TRANSFERS_FILE_PATH = os.path.join(DATA_FOLDER_PATH, TRANSFERS_BASENAME)


class DownloadsTest(TestCase):

    # pylint: disable=protected-access

    def setUp(self):

        config.set_data_folder(DATA_FOLDER_PATH)
        config.set_config_file(os.path.join(DATA_FOLDER_PATH, "temp_config"))

        if not os.path.exists(DATA_FOLDER_PATH):
            os.makedirs(DATA_FOLDER_PATH)

        shutil.copy(TRANSFERS_FILE_PATH, os.path.join(DATA_FOLDER_PATH, TRANSFERS_BASENAME))

        core.init_components(
            enabled_components={"users", "downloads", "userbrowse", "statistics", "pluginhandler", "notifications"})
        config.sections["transfers"]["downloaddir"] = DATA_FOLDER_PATH
        config.sections["transfers"]["incompletedir"] = DATA_FOLDER_PATH

        core.start()

    def tearDown(self):
        core.quit()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH)

    def test_folder_list_is_waited_for_longer_than_connecting(self):
        """Someone slow to connect to isn't taken for someone who hasn't sent the list of a folder."""

        core.users.login_status = UserStatus.ONLINE

        with patch("pynicotine.downloads.events") as fake_events:
            schedule = fake_events.schedule
            schedule.return_value = 7
            core.downloads.request_folder("slowuser", "Music\\Record")

            for num_requests in (1, 2):
                self.assertEqual(schedule.call_count, num_requests)
                fake_events.emit.assert_not_called()
                callback_args = schedule.call_args.kwargs["callback_args"]
                core.downloads._requested_folder_timeout(*callback_args)

        delays = [call.kwargs["delay"] for call in schedule.call_args_list]
        self.assertEqual(len(delays), 2)
        self.assertGreater(sum(delays), NetworkThread.INDIRECT_REQUEST_TIMEOUT)
        fake_events.emit.assert_called_once_with("folder-contents-failed", "slowuser", "Music\\Record", False)

    def test_new_downloads_are_saved_soon(self):
        """What you add is written a few seconds later, once, so a power cut doesn't lose it."""

        core.downloads._save_transfers()

        with patch("pynicotine.downloads.events") as fake_events:
            schedule = fake_events.schedule
            schedule.return_value = 7
            core.downloads.enqueue_download("newuser", "Hello\\Path\\File1.mp3")
            core.downloads.enqueue_download("newuser", "Hello\\Path\\File2.mp3")

        saves = [call for call in schedule.call_args_list
                 if call.kwargs.get("callback") == core.downloads._save_transfers]
        self.assertEqual(len(saves), 1)
        saves[0].kwargs["callback"]()

        with open(SAVED_TRANSFERS_FILE_PATH, encoding="utf-8") as handle:
            saved = handle.read()

        self.assertIn("File1.mp3", saved)
        self.assertIn("File2.mp3", saved)
        self.assertIsNone(core.downloads._save_soon_id)

    def test_load_downloads(self):
        """Test loading a downloads.json file."""

        transfers = list(core.downloads.transfers.values())
        self.assertEqual(len(transfers), 17)

        transfer = transfers[16]

        self.assertEqual(transfer.username, "user17")
        self.assertEqual(transfer.virtual_path, "Downloaded\\Song17.mp3")
        self.assertEqual(transfer.status, TransferStatus.USER_LOGGED_OFF)
        self.assertEqual(transfer.size, 0)
        self.assertIsNone(transfer.current_byte_offset)
        self.assertIsNone(transfer.file_attributes.bitrate)
        self.assertIsNone(transfer.file_attributes.length)
        self.assertIsNone(transfer.file_attributes.vbr)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

        transfer = transfers[0]

        self.assertEqual(transfer.username, "user1")
        self.assertEqual(transfer.virtual_path, "Downloaded\\Song1.mp3")
        self.assertEqual(transfer.status, TransferStatus.PAUSED)
        self.assertEqual(transfer.size, 10093741)
        self.assertEqual(transfer.current_byte_offset, 5000)
        self.assertEqual(transfer.file_attributes.bitrate, 320)
        self.assertEqual(transfer.file_attributes.length, 252)
        self.assertIsNone(transfer.file_attributes.vbr)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

        # File attribute dictionary represented as string (downgrade from >=3.3.0 to earlier and upgrade again)
        transfer = transfers[15]

        self.assertEqual(transfer.file_attributes.bitrate, 256)
        self.assertEqual(transfer.file_attributes.length, 476)
        self.assertIsNone(transfer.file_attributes.vbr)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

        # Legacy bitrate/duration strings (Nicotine+ <3.3.0)
        transfer = transfers[14]

        self.assertEqual(transfer.file_attributes.bitrate, 128)
        self.assertEqual(transfer.file_attributes.length, 290)
        self.assertIsNone(transfer.file_attributes.vbr)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

        # Legacy bitrate/duration strings (vbr) (Nicotine+ <3.3.0)
        transfer = transfers[13]

        self.assertEqual(transfer.file_attributes.bitrate, 238)
        self.assertEqual(transfer.file_attributes.length, 173)
        self.assertEqual(transfer.file_attributes.vbr, 1)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

        # Empty legacy bitrate/duration strings (Nicotine+ <3.3.0)
        transfer = transfers[12]

        self.assertIsNone(transfer.file_attributes.bitrate)
        self.assertIsNone(transfer.file_attributes.length)
        self.assertIsNone(transfer.file_attributes.vbr)
        self.assertIsNone(transfer.file_attributes.sample_rate)
        self.assertIsNone(transfer.file_attributes.bit_depth)

    def test_save_downloads(self):
        """Verify that the order of the download list at the end of the session
        is identical to the one we loaded.

        Ignore the last four transfers, since their missing properties
        will be added at the end of the session.
        """

        old_transfers = core.downloads._load_transfers_file(TRANSFERS_FILE_PATH)[:12]
        core.downloads._save_transfers()
        saved_transfers = core.downloads._load_transfers_file(SAVED_TRANSFERS_FILE_PATH)[:12]

        self.assertEqual(old_transfers, saved_transfers)

    def test_queue_download(self):
        """Verify that new downloads are prepended to the list."""

        config.sections["transfers"]["usernamesubfolders"] = False

        core.downloads.enqueue_download("newuser", "Hello\\Path\\File.mp3", "")
        transfer = list(core.downloads.transfers.values())[-1]

        self.assertEqual(transfer.username, "newuser")
        self.assertEqual(transfer.virtual_path, "Hello\\Path\\File.mp3")
        # A file on its own goes inside a folder named like the one it comes from
        self.assertEqual(transfer.folder_path, os.path.join(config.data_folder_path, "Path"))

        config.sections["transfers"]["sd_download_layout"] = "flat"
        core.downloads.enqueue_download("newuser2", "Hello\\Path\\File.mp3", "")
        transfer = list(core.downloads.transfers.values())[-1]
        config.sections["transfers"]["sd_download_layout"] = "origin"

        self.assertEqual(transfer.folder_path, config.data_folder_path)

    def test_programs_in_a_folder(self):
        """A folder never brings programs, whatever the filters say. One picked on its own is downloaded, and so is a
        skipped one that you retry alone."""

        config.sections["transfers"]["enablefilters"] = False
        core.downloads.update_download_filters()
        downloads = core.downloads
        statuses = {}

        for basename, paused in (("01.flac", False), ("setup.exe", False), ("Album.lnk", True), ("Album.iso", False)):
            downloads.enqueue_download(
                "newuser", f"music\\Album\\{basename}", folder_path="", size=100, paused=paused, from_folder=True)
            statuses[basename] = downloads.transfers[f"newusermusic\\Album\\{basename}"].status

        self.assertEqual(statuses["setup.exe"], TransferStatus.FILTERED)
        self.assertEqual(statuses["Album.lnk"], TransferStatus.FILTERED)
        self.assertNotEqual(statuses["01.flac"], TransferStatus.FILTERED)
        self.assertNotEqual(statuses["Album.iso"], TransferStatus.FILTERED)

        program = downloads.transfers["newusermusic\\Album\\setup.exe"]
        song = downloads.transfers["newusermusic\\Album\\01.flac"]

        # Along with the rest, it stays out
        downloads.retry_downloads({song: None, program: None})
        self.assertEqual(program.status, TransferStatus.FILTERED)

        downloads.retry_downloads({program: None})
        self.assertNotEqual(program.status, TransferStatus.FILTERED)

        # Later, when it's retried by itself, it isn't left out again
        downloads.retry_download(program)
        self.assertNotEqual(program.status, TransferStatus.FILTERED)

        downloads.enqueue_download("newuser", "music\\Tools\\setup.exe", folder_path="", size=100)
        alone = downloads.transfers["newusermusic\\Tools\\setup.exe"]
        self.assertNotEqual(alone.status, TransferStatus.FILTERED)

    def test_programs_in_a_browsed_folder(self):

        browsed_user = core.userbrowse.users["newuser"] = BrowsedUser("newuser")
        browsed_user.public_folders["music\\Album"] = [
            SharedFile(1, path, 100, None, FileAttributes()) for path in ("01.flac", "setup.exe")]
        core.userbrowse.download_folder("newuser", "music\\Album")

        self.assertEqual(
            core.downloads.transfers["newusermusic\\Album\\setup.exe"].status, TransferStatus.FILTERED)
        self.assertNotEqual(
            core.downloads.transfers["newusermusic\\Album\\01.flac"].status, TransferStatus.FILTERED)

    def test_reason_of_a_file_already_started(self):
        """Their program stops a file that had started: the reason it sends stays, before or after the connection
        closes, and it never touches what is finished or paused."""

        core.downloads.enqueue_download("newuser", "Hello\\Path\\first.mp3", folder_path="", size=100)
        transfer = core.downloads.transfers["newuserHello\\Path\\first.mp3"]

        def deny(reason):
            message = UploadDenied(file_path=transfer.virtual_path, reason=reason)
            message.username = "newuser"
            core.downloads._upload_denied(message)

        core.downloads._dequeue_transfer(transfer)
        core.downloads._activate_transfer(transfer, 123)
        deny("Share at least 10 files")
        self.assertEqual(transfer.status, "Share at least 10 files")
        self.assertNotIn(123, core.downloads.active_users.get("newuser", {}))

        core.downloads._abort_transfer(transfer, status=TransferStatus.CANCELLED)
        deny("Share at least 10 files")
        self.assertEqual(transfer.status, "Share at least 10 files")

        for status in (TransferStatus.FINISHED, TransferStatus.PAUSED):
            core.downloads._abort_transfer(transfer, status=status)
            deny("Share at least 10 files")
            self.assertEqual(transfer.status, status)

    def test_empty_basename(self):
        """Verify that an appropriate basename is used if virtual path is empty."""

        username = "abc"
        virtual_path = ""
        finished_folder_path = os.path.join(os.sep, "path", "to", "somewhere", "downloads")

        # Incomplete download
        incomplete_file_path = core.downloads.get_incomplete_download_file_path(username, virtual_path)
        incomplete_basename = os.path.basename(incomplete_file_path)

        self.assertEqual(incomplete_basename, "INCOMPLETE900150983cd24fb0d6963f7d28e17f72_")

        # Finished download
        finished_basename = core.downloads.get_download_basename(virtual_path, finished_folder_path)
        self.assertEqual(finished_basename, "_")

    def test_long_basename(self):
        """Verify that the basename in download paths doesn't exceed 255 bytes.

        The basename can be shorter than 255 bytes when a truncated
        multi-byte character is discarded.
        """

        username = "abc"
        finished_folder_path = os.path.join(os.sep, "path", "to", "somewhere", "downloads")

        # Short file extension
        virtual_path = ("Music\\Test\\片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                        "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                        "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片.mp3")
        incomplete_file_path = core.downloads.get_incomplete_download_file_path(username, virtual_path)
        incomplete_basename = os.path.basename(incomplete_file_path)

        self.assertLessEqual(
            len(incomplete_basename.encode()),
            core.downloads.get_basename_byte_limit(config.data_folder_path)
        )
        self.assertTrue(incomplete_basename.startswith("INCOMPLETE42d26e9276e024cdaeac645438912b88"))
        self.assertTrue(incomplete_basename.endswith(".mp3"))

        # Long file extension
        virtual_path = ("Music\\Test\\abc123456.片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                        "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                        "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片")
        incomplete_file_path = core.downloads.get_incomplete_download_file_path(username, virtual_path)
        incomplete_basename = os.path.basename(incomplete_file_path)

        self.assertLessEqual(
            len(incomplete_basename.encode()),
            core.downloads.get_basename_byte_limit(config.data_folder_path)
        )
        self.assertTrue(incomplete_basename.startswith("INCOMPLETEf98e3f07a3fc60e114534045f26707d2."))
        self.assertTrue(incomplete_basename.endswith("片"))

        # Finished download
        basename = ("片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                    "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                    "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片.mp3")
        finished_basename = core.downloads.get_download_basename(basename, finished_folder_path)

        self.assertLessEqual(
            len(finished_basename.encode()),
            core.downloads.get_basename_byte_limit(config.data_folder_path)
        )
        self.assertTrue(finished_basename.startswith("片"))
        self.assertTrue(finished_basename.endswith(".mp3"))

        basename = ("abc123456.片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                    "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片"
                    "片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片片")
        finished_basename = core.downloads.get_download_basename(basename, finished_folder_path)

        self.assertLessEqual(
            len(finished_basename.encode()),
            core.downloads.get_basename_byte_limit(config.data_folder_path)
        )
        self.assertTrue(finished_basename.startswith(".片"))
        self.assertTrue(finished_basename.endswith("片"))

    def test_download_folder_destination(self):
        """Verify that the correct download destination is used."""

        base = os.path.abspath(".")
        username = "newuser"
        folder_path = "Hello\\Path"
        config.sections["transfers"]["usernamesubfolders"] = False
        destination_default = core.downloads.get_folder_destination(username, folder_path)

        destination_custom = core.downloads.get_folder_destination(
            username, folder_path, download_folder_path="Hello Test Path 2")

        config.sections["transfers"]["usernamesubfolders"] = True
        destination_user = core.downloads.get_folder_destination(username, folder_path)

        folder_path = "Hello"
        destination_root = core.downloads.get_folder_destination(username, folder_path)

        folder_path = "Hello\\Path\\Depth\\Hello Depth Test Path"
        destination_depth = core.downloads.get_folder_destination(username, folder_path)

        self.assertEqual(destination_default, os.path.join(config.data_folder_path, "Path"))
        self.assertEqual(destination_custom, os.path.join(base, "Hello Test Path 2", "Path"))
        self.assertEqual(destination_user, os.path.join(config.data_folder_path, "newuser", "Path"))
        self.assertEqual(destination_root, os.path.join(config.data_folder_path, "newuser", "Hello"))
        self.assertEqual(destination_depth, os.path.join(config.data_folder_path, "newuser", "Hello Depth Test Path"))

    def test_download_subfolders(self):
        """Verify that subfolders are downloaded to the correct location."""

        base = os.path.abspath(".")
        username = "random"
        browsed_user = core.userbrowse.users[username] = BrowsedUser(username)
        browsed_user.public_folders = dict([
            ("share", [
                SharedFile(code=1, path="root1.mp3", size=1000, extension=None, attributes=FileAttributes())
            ]),
            ("share\\Music", [
                SharedFile(code=1, path="music1.mp3", size=1000000, extension=None, attributes=FileAttributes()),
                SharedFile(code=1, path="music2.mp3", size=2000000, extension=None, attributes=FileAttributes())
            ]),
            ("share\\Soulseek", [
                SharedFile(code=1, path="file1.mp3", size=3000000, extension=None, attributes=FileAttributes()),
                SharedFile(code=1, path="file2.mp3", size=4000000, extension=None, attributes=FileAttributes())
            ]),
            ("share\\Soulseek\\folder1", [
                SharedFile(code=1, path="file3.mp3", size=5000000, extension=None, attributes=FileAttributes())
            ]),
            ("share\\Soulseek\\folder1\\sub1", [
                SharedFile(code=1, path="file4.mp3", size=6000000, extension=None, attributes=FileAttributes())
            ]),
            ("share\\Soulseek\\folder2", [
                SharedFile(code=1, path="file5.mp3", size=7000000, extension=None, attributes=FileAttributes())
            ]),
            ("share\\Soulseek\\folder2\\sub2", [
                SharedFile(code=1, path="file6.mp3", size=8000000, extension=None, attributes=FileAttributes())
            ]),
            ("share\\SoulseekSecond", [
                SharedFile(code=1, path="file7.mp3", size=9000000, extension=None, attributes=FileAttributes()),
                SharedFile(code=1, path="file8.mp3", size=10000000, extension=None, attributes=FileAttributes())
            ])
        ])

        # Share root
        target_folder_path = "share"

        core.downloads.transfers.clear()
        core.userbrowse.download_folder(username, target_folder_path, download_folder_path="test", recurse=True)

        transfers = list(core.downloads.transfers.values())
        self.assertEqual(len(transfers), 11)

        self.assertEqual(transfers[10].folder_path, os.path.join(base, "test", "share", "SoulseekSecond"))
        self.assertEqual(transfers[9].folder_path, os.path.join(base, "test", "share", "SoulseekSecond"))
        self.assertEqual(transfers[8].folder_path, os.path.join(base, "test", "share", "Soulseek", "folder2", "sub2"))
        self.assertEqual(transfers[7].folder_path, os.path.join(base, "test", "share", "Soulseek", "folder2"))
        self.assertEqual(transfers[6].folder_path, os.path.join(base, "test", "share", "Soulseek", "folder1", "sub1"))
        self.assertEqual(transfers[5].folder_path, os.path.join(base, "test", "share", "Soulseek", "folder1"))
        self.assertEqual(transfers[4].folder_path, os.path.join(base, "test", "share", "Soulseek"))
        self.assertEqual(transfers[3].folder_path, os.path.join(base, "test", "share", "Soulseek"))
        self.assertEqual(transfers[2].folder_path, os.path.join(base, "test", "share", "Music"))
        self.assertEqual(transfers[1].folder_path, os.path.join(base, "test", "share", "Music"))
        self.assertEqual(transfers[0].folder_path, os.path.join(base, "test", "share"))

        # Share subfolder
        target_folder_path = "share\\Soulseek"

        core.downloads.transfers.clear()
        core.userbrowse.download_folder(username, target_folder_path, download_folder_path="test2", recurse=True)

        transfers = list(core.downloads.transfers.values())
        self.assertEqual(len(transfers), 6)

        self.assertEqual(transfers[5].folder_path, os.path.join(base, "test2", "Soulseek", "folder2", "sub2"))
        self.assertEqual(transfers[4].folder_path, os.path.join(base, "test2", "Soulseek", "folder2"))
        self.assertEqual(transfers[3].folder_path, os.path.join(base, "test2", "Soulseek", "folder1", "sub1"))
        self.assertEqual(transfers[2].folder_path, os.path.join(base, "test2", "Soulseek", "folder1"))
        self.assertEqual(transfers[1].folder_path, os.path.join(base, "test2", "Soulseek"))
        self.assertEqual(transfers[0].folder_path, os.path.join(base, "test2", "Soulseek"))

    def test_large_folder_asks_first(self):
        """From the configured number of files on, ask before downloading a folder. 0 never asks."""

        username = "large"
        browsed_user = core.userbrowse.users[username] = BrowsedUser(username)
        browsed_user.public_folders = {
            "share": [SharedFile(code=1, path=f"{number}.mp3", size=1000, extension=None,
                                 attributes=FileAttributes()) for number in range(5)]
        }
        asked = []

        def on_large_folder(*args):
            asked.append(args)

        events.connect("download-large-folder", on_large_folder)

        try:
            config.sections["transfers"]["sd_large_folder_files"] = 5
            core.downloads.transfers.clear()
            core.userbrowse.download_folder(username, "share", download_folder_path="test3")

            self.assertEqual(len(asked), 1)
            self.assertEqual(asked[0][2], 5)
            self.assertEqual(len(core.downloads.transfers), 0)

            config.sections["transfers"]["sd_large_folder_files"] = 0
            core.userbrowse.download_folder(username, "share", download_folder_path="test3")

            self.assertEqual(len(asked), 1)
            self.assertEqual(len(core.downloads.transfers), 5)

        finally:
            events.disconnect("download-large-folder", on_large_folder)
            config.sections["transfers"]["sd_large_folder_files"] = 1000

    def _finish_with_file(self, transfer, content=b"x"):

        incomplete_file_path = os.path.join(DATA_FOLDER_PATH, "INCOMPLETE-" + transfer.virtual_path[-6:])

        with open(incomplete_file_path, "wb") as file_handle:
            file_handle.write(content)

        transfer.file_handle = open(incomplete_file_path.encode(), "ab")  # pylint: disable=consider-using-with
        core.downloads._finish_transfer(transfer)  # pylint: disable=protected-access

    def test_album_arrives_whole(self):
        """The files of a folder download wait aside, and the album moves to its folder when the last file is
        finished."""

        destination = os.path.join(DATA_FOLDER_PATH, "Whole Album")
        core.downloads.transfers.clear()

        for number in range(1, 4):
            core.downloads.enqueue_download("albumuser", f"music\\Album\\0{number}.mp3", folder_path=destination,
                                            size=1)

        transfers = list(core.downloads.transfers.values())

        for transfer, bit_depth in zip(transfers, (16, 24, 16)):
            transfer.file_attributes = FileAttributes(bit_depth=bit_depth, sample_rate=44100)

        qualities = {}
        events.connect("souldigger-download-finished",
                       lambda _user, path, _local_path, _size, quality: qualities.update({path[-6:]: quality}))
        self._finish_with_file(transfers[0])
        self._finish_with_file(transfers[1])

        self.assertFalse(os.path.isdir(destination))
        staging = core.downloads._get_album_staging_folder(destination)  # pylint: disable=protected-access
        self.assertEqual(len([name for name in os.listdir(staging) if name.endswith(".mp3")]), 2)

        self._finish_with_file(transfers[2])

        self.assertEqual(sorted(os.listdir(destination)), ["01.mp3", "02.mp3", "03.mp3"])
        self.assertEqual(qualities, {"01.mp3": "16/44100", "02.mp3": "24/44100", "03.mp3": "16/44100"})
        self.assertFalse(os.path.isdir(staging))

    def test_album_with_a_planted_info_file(self):
        """A file of the album called like our own notes about it can't choose where the album goes."""

        destination = os.path.join(DATA_FOLDER_PATH, "Planted Album")
        elsewhere = os.path.join(DATA_FOLDER_PATH, "Elsewhere")
        info_name = core.downloads.ALBUM_STAGING_INFO
        planted = json.dumps({
            "destination": elsewhere, "final_destination": elsewhere, "moved": {"x": "y"}, "files": {}}).encode()
        core.downloads.transfers.clear()

        for basename in (info_name, "01.mp3", "02.mp3"):
            core.downloads.enqueue_download("albumuser", f"music\\Album\\{basename}", folder_path=destination, size=1)

        first, second, third = core.downloads.transfers.values()
        self._finish_with_file(first, planted)
        self._finish_with_file(second)
        self._finish_with_file(third)

        self.assertFalse(os.path.exists(elsewhere))
        self.assertEqual(sorted(os.listdir(destination)), ["01.mp3", "02.mp3", info_name])

    def test_album_with_a_skipped_file(self):
        """A file that your filters skip never arrives: the album doesn't wait for it."""

        destination = os.path.join(DATA_FOLDER_PATH, "Filtered Album")
        config.sections["transfers"]["enablefilters"] = True
        config.sections["transfers"]["downloadfilters"] = [["*.db", 1]]
        core.downloads.transfers.clear()
        core.downloads.update_download_filters()

        for basename in ("01.mp3", "02.mp3", "Thumbs.db"):
            core.downloads.enqueue_download("albumuser", f"music\\Album\\{basename}", folder_path=destination, size=1)

        first, second, skipped = core.downloads.transfers.values()

        self.assertEqual(skipped.status, TransferStatus.FILTERED)
        self._finish_with_file(first)
        self.assertFalse(os.path.isdir(destination))
        self._finish_with_file(second)
        self.assertEqual(sorted(os.listdir(destination)), ["01.mp3", "02.mp3"])

    def test_download_again_while_undo_waits(self):
        """Taken off the list and downloaded again before it's really cleared: it's a new download."""

        destination = os.path.join(DATA_FOLDER_PATH, "Again")
        core.downloads.transfers.clear()
        core.downloads.enqueue_download("someone", "music\\Again\\01.mp3", folder_path=destination, size=1)
        old_transfer = next(iter(core.downloads.transfers.values()))
        core.downloads.abort_downloads([old_transfer], status=TransferStatus.FINISHED)
        core.downloads.downloads_being_cleared = frozenset([old_transfer])
        core.downloads.enqueue_download("someone", "music\\Again\\01.mp3", folder_path=destination, size=1)
        transfer = next(iter(core.downloads.transfers.values()))

        self.assertIsNot(transfer, old_transfer)
        self.assertNotEqual(transfer.status, TransferStatus.FINISHED)

    def test_quality_read_from_the_file(self):
        """Nobody said the quality (many clients don't with a whole folder): the song itself says it when it finishes,
        and those finished before are read when the program starts."""

        destination = os.path.join(DATA_FOLDER_PATH, "No Quality")
        content = (b"\xff\xfb\xe0\x00" + bytes(1040)) * 100  # MP3, 320 kbps
        core.downloads.transfers.clear()

        for name in ("01.mp3", "cover.jpg"):
            core.downloads.enqueue_download("albumuser", f"music\\Quality\\{name}", folder_path=destination,
                                            size=len(content))

        song, cover = core.downloads.transfers.values()
        qualities = {}
        events.connect("souldigger-download-finished",
                       lambda _user, path, _local_path, _size, quality: qualities.update({path: quality}))
        self._finish_with_file(song, content)
        self._finish_with_file(cover, content)

        self.assertEqual(song.file_attributes.bitrate, 320)
        self.assertIsNone(cover.file_attributes.bitrate)
        self.assertEqual(qualities, {song.virtual_path: "320", cover.virtual_path: None})

        song.file_attributes = FileAttributes()
        core.downloads._find_missing_qualities()  # pylint: disable=protected-access

        for thread in threading.enumerate():
            if thread.name == "DigsikahQualities":
                thread.join()

        events.process_thread_events()
        self.assertEqual(song.file_attributes.bitrate, 320)

    def test_album_moves_when_missing_files_are_removed(self):
        """If files are missing and you take them off the list, what's there moves."""

        destination = os.path.join(DATA_FOLDER_PATH, "Partial Album")
        core.downloads.transfers.clear()

        for number in range(1, 3):
            core.downloads.enqueue_download("albumuser", f"music\\Partial\\0{number}.mp3", folder_path=destination,
                                            size=1)

        transfers = list(core.downloads.transfers.values())
        finished, missing = transfers[0], transfers[1]
        self._finish_with_file(finished)
        self.assertFalse(os.path.isdir(destination))

        core.downloads.clear_downloads(downloads=[missing])
        self.assertEqual(os.listdir(destination), ["01.mp3"])

    def _get_finished(self, names, folder, **enqueue_args):
        """What is said when these files of a folder arrive: [(number of songs, is it an album?, title and text of the
        notice)]"""

        said, notices = [], []
        events.connect("folder-download-finished",
                       lambda _path, num_songs, is_album, _title, _is_wish: said.append((num_songs, is_album)))
        events.connect("show-notification", lambda text, title=None, **_kwargs: notices.append((title, text)))
        config.sections["notifications"]["notification_popup_folder"] = True

        for name in names:
            core.downloads.enqueue_download("albumuser", f"music\\{folder}\\{name}",
                                            folder_path=os.path.join(DATA_FOLDER_PATH, folder), size=1, **enqueue_args)

        for name in names:
            # The user isn't connected in the tests: each file is taken out of what waits, as when it starts to arrive
            transfer = core.downloads.transfers[f"albumusermusic\\{folder}\\{name}"]
            core.downloads._dequeue_transfer(transfer)
            core.downloads._unfail_transfer(transfer)
            self._finish_with_file(transfer)

        return [(*finished, *notice) for finished, notice in zip(said, notices, strict=True)]

    def test_one_song_is_not_an_album(self):

        self.assertEqual(self._get_finished(["01 - 07 - Boy.mp3"], "Vol.1"), [
            (1, False, "Song downloaded", "Boy downloaded from albumuser")])

    def test_some_songs_are_not_an_album(self):
        """Said once, when the last one arrives. The cover isn't a song."""

        self.assertEqual(self._get_finished(["01.mp3", "02.mp3", "cover.jpg"], "Vol.2"), [
            (2, False, "Songs downloaded", "2 songs of Vol.2, from albumuser")])

    def test_whole_folder_is_an_album(self):

        self.assertEqual(self._get_finished(["01.mp3", "02.mp3", "cover.jpg"], "Vol.3", num_folder_songs=2), [
            (2, True, "Album finished", "Vol.3 downloaded from albumuser")])

    def test_whole_folder_cleared_as_it_finishes(self):

        config.sections["transfers"]["autoclear_downloads"] = True

        try:
            self.assertEqual(self._get_finished(["01.mp3", "02.mp3"], "Vol.6", num_folder_songs=2), [
                (2, True, "Album finished", "Vol.6 downloaded from albumuser")])

        finally:
            config.sections["transfers"]["autoclear_downloads"] = False

    def test_whole_folder_with_a_song_left_out(self):

        self.assertEqual(self._get_finished(["01.mp3", "02.mp3"], "Vol.4", num_folder_songs=3), [
            (2, False, "Songs downloaded", "2 songs of Vol.4, from albumuser")])

    def test_artist_in_the_notice(self):
        """The files of the tests have no tags: the artist is the folder above, never the one they share ("music")."""

        self.assertEqual(self._get_finished(
            ["01.mp3", "02.mp3"], "Maldonados\\2013 - Primeres", num_folder_songs=2), [
            (2, True, "Album finished", "Maldonados — Primeres downloaded from albumuser")])

        self.assertEqual(self._get_finished(["03. Maldonados - Boy.mp3"], "Maldonados\\2013 - Segones"), [
            (1, False, "Song downloaded", "Maldonados — Boy downloaded from albumuser")])

    def test_only_a_cover(self):

        self.assertEqual(self._get_finished(["cover.jpg"], "Vol.5"), [
            (0, False, "Download finished", "Vol.5 downloaded from albumuser")])

    def test_asked_for_a_whole_folder_is_kept(self):
        """Browse says so for each folder, and it isn't forgotten when the program closes."""

        core.userbrowse.users["albumuser"] = BrowsedUser("albumuser")
        core.userbrowse.users["albumuser"].public_folders = {"music\\Whole": [
            SharedFile(1, name, 1, None, FileAttributes()) for name in ("1.mp3", "2.mp3", "cover.jpg")]}
        core.userbrowse.download_folder("albumuser", "music\\Whole")
        core.downloads.enqueue_download("albumuser", "music\\Loose\\1.mp3", size=1)

        core.downloads._allow_saving_transfers = True
        core.downloads._save_transfers()
        core.downloads.transfers.clear()
        core.downloads._load_transfers()
        self.assertEqual(core.downloads.transfers["albumusermusic\\Whole\\1.mp3"].num_folder_songs, 2)
        self.assertEqual(core.downloads.transfers["albumusermusic\\Loose\\1.mp3"].num_folder_songs, 0)

    @staticmethod
    def _flac_bytes(tags):
        """A tiny FLAC file with only its STREAMINFO and Vorbis comments, enough to read the tags."""

        import struct  # pylint: disable=import-outside-toplevel

        streaminfo = struct.pack(">HH", 4096, 4096) + b"\x00" * 6 + bytes.fromhex("0ac442f00000ac44") + b"\x00" * 16
        comments = [f"{key}={value}".encode() for key, value in tags.items()]
        vendor = b"souldigger"
        body = struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(comments))
        body += b"".join(struct.pack("<I", len(comment)) + comment for comment in comments)
        return (b"fLaC" + bytes([0]) + len(streaminfo).to_bytes(3, "big") + streaminfo
                + bytes([0x84]) + len(body).to_bytes(3, "big") + body)

    def test_album_names_cleaned_up(self):
        """With Clean up the names, the album folder and its files get their names from the tags; a file without tags
        loses the junk of its name; Transfers still finds them."""

        destination = os.path.join(DATA_FOLDER_PATH, "[FLAC] stereolab__dots (1997) www.musicz.ru")
        config.sections["souldigger"]["rename_enabled"] = True
        core.downloads.transfers.clear()

        tags = {"ARTIST": "Stereolab", "ALBUM": "Dots and Loops", "DATE": "1997", "TRACKNUMBER": "3",
                "TITLE": "Brakhage"}
        flac = self._flac_bytes(tags)

        try:
            core.downloads.enqueue_download("albumuser", "music\\Dots\\03_stereolab-brakhage.flac",
                                            folder_path=destination, size=len(flac))
            core.downloads.enqueue_download("albumuser", "music\\Dots\\[320] bonus__track_albumuser.mp3",
                                            folder_path=destination, size=1)
            transfers = list(core.downloads.transfers.values())
            tagged, untagged = transfers[0], transfers[1]
            self._finish_with_file(tagged, flac)
            self._finish_with_file(untagged)

            album_folder = os.path.join(DATA_FOLDER_PATH, "Stereolab", "1997 - Dots and Loops")
            self.assertEqual(sorted(os.listdir(album_folder)), ["03 - Brakhage.flac", "bonus track.mp3"])
            self.assertFalse(os.path.isdir(destination))
            self.assertEqual(core.downloads.get_current_download_file_path(tagged),
                             os.path.join(album_folder, "03 - Brakhage.flac"))

        finally:
            config.sections["souldigger"]["rename_enabled"] = False

    def test_place_of_a_file_changed_outside(self):
        """With its tags changed, a file has another size and is still the same one; once deleted, the place where it
        was saved is known, not the folder it was going to, and only then Clear › Deleted takes it off the list."""

        folder_path = os.path.join(DATA_FOLDER_PATH, "Renamed Album")
        file_path = os.path.join(folder_path, "01 - Song.mp3")
        os.makedirs(folder_path, exist_ok=True)

        with open(file_path, "wb") as file_handle:
            file_handle.write(b"with new tags")

        core.downloads.transfers.clear()
        core.downloads.enqueue_download(
            "albumuser", "music\\Other\\01.mp3", folder_path=os.path.join(DATA_FOLDER_PATH, "Never Made"), size=1)
        transfer = next(iter(core.downloads.transfers.values()))
        core.downloads._abort_transfer(transfer, status=TransferStatus.FINISHED)  # pylint: disable=protected-access
        database = SimpleNamespace(get_download_path=lambda _username, _virtual_path: file_path)

        with patch.object(core, "souldigger", SimpleNamespace(db=database)):
            self.assertEqual(core.downloads.get_current_download_file_path(transfer), file_path)
            core.downloads.clear_downloads(clear_deleted=True)
            self.assertEqual(len(core.downloads.transfers), 1)

            os.remove(file_path)
            self.assertEqual(core.downloads.get_current_download_file_path(transfer), file_path)
            core.downloads.clear_downloads(clear_deleted=True)
            self.assertEqual(len(core.downloads.transfers), 0)

    def test_delete_stale_incomplete_downloads(self):
        """Verify that only files matching the pattern for incomplete downloads are deleted."""

        file_names = (
            ("test_file.txt", True),
            ("test_file.mp3", True),
            ("INCOMPLETEsomefilename.mp3", True),
            ("INCOMPLETE435ed7e9f07f740abf511a62c00eef6e", True),
            ("INCOMPLETE435ed7e9f07f740abf511a62c00eef6efile.mp3", False)
        )

        for basename, _exists in file_names:
            file_path = os.path.join(DATA_FOLDER_PATH, basename)

            with open(file_path, "wb"):
                pass

            self.assertTrue(os.path.isfile(file_path))

        core.downloads._delete_stale_incomplete_downloads()

        for basename, exists in file_names:
            self.assertEqual(os.path.isfile(os.path.join(DATA_FOLDER_PATH, basename)), exists)

    # The disk #

    def _download_with_full_disk(self, is_refused, clean_up_names=False):
        """An album of three songs, when the disk refuses some. What's said: the notices of the album, those of the
        disk, and the download folder. Then, the same once there's room."""

        folder_path = os.path.join(DATA_FOLDER_PATH, "Full Disk")
        shutil.rmtree(folder_path, ignore_errors=True)
        shutil.rmtree(core.downloads._get_album_staging_folder(folder_path), ignore_errors=True)
        core.downloads.transfers.clear()
        core.downloads._folder_errors.clear()
        finished, errors = [], []
        events.connect("folder-download-finished", lambda *args: finished.append(args[1:3]))
        events.connect("souldigger-folder-error", lambda *args: errors.append(args))
        move = shutil.move
        is_full = True

        def move_or_fail(source, target):

            # On Windows, the path to move to starts with \\?\ and has only backslashes
            target_path = os.fsdecode(target)

            if is_full and os.path.normpath(folder_path) in os.path.normpath(target_path) and is_refused(target_path):
                with open(target, "wb"):
                    # What a copy between two disks leaves when it stops halfway
                    pass

                raise OSError(errno.ENOSPC, "No space left on device")

            return move(source, target)

        with (patch("pynicotine.downloads.shutil.move", move_or_fail),
              patch("pynicotine.downloads.sdrename.is_enabled", lambda: clean_up_names)):
            for number in range(1, 4):
                core.downloads.enqueue_download(
                    "albumuser", f"music\\Full Disk\\0{number}.mp3", folder_path=folder_path, size=1,
                    num_folder_songs=3)

            for transfer in list(core.downloads.transfers.values()):
                core.downloads._dequeue_transfer(transfer)
                core.downloads._unfail_transfer(transfer)
                self._finish_with_file(transfer)

            before = (list(finished), list(errors), sorted(os.listdir(folder_path)))
            is_full = False
            core.downloads._retry_failed_io_downloads()

        return before, (finished, errors, sorted(os.listdir(folder_path)))

    def test_album_that_does_not_fit_is_not_finished(self):

        folder_path = os.path.join(DATA_FOLDER_PATH, "Full Disk")

        for clean_up_names in (False, True):
            with self.subTest(clean_up_names=clean_up_names):
                before, after = self._download_with_full_disk(
                    lambda path: not path.endswith("01.mp3"), clean_up_names=clean_up_names)

                self.assertEqual(before[0], [])
                self.assertEqual(before[1], [(folder_path, True)])  # once, not for each song
                self.assertNotIn("02.mp3", before[2])

        # With the names cleaned up, the three were waiting: they move by themselves when there's room
        self.assertEqual(after[0], [(3, True)])
        self.assertEqual(after[1], [(folder_path, True)])
        self.assertEqual(after[2], ["01.mp3", "02.mp3", "03.mp3"])

    def test_last_song_fits_but_the_others_do_not(self):

        before, after = self._download_with_full_disk(lambda path: not path.endswith("03.mp3"))

        self.assertEqual((before[0], before[2]), ([], ["03.mp3"]))
        self.assertEqual((after[0], after[2]), ([(3, True)], ["01.mp3", "02.mp3", "03.mp3"]))

    def test_disk_problem_is_told_again_once_solved(self):

        errors = []
        events.connect("souldigger-folder-error", lambda *args: errors.append(args))
        full, unplugged = OSError(errno.ENOSPC, "full"), OSError(errno.ENOENT, "gone")

        for error in (full, full, unplugged, full):
            core.downloads._report_folder_error(error, "folder")

        self.assertEqual(errors, [("folder", True), ("folder", False)])

        core.downloads._forget_folder_errors()  # a small file that still fits, right after
        core.downloads._report_folder_error(full, "folder")
        self.assertEqual(len(errors), 2)

        core.downloads._folder_errors = dict.fromkeys(core.downloads._folder_errors, float("-inf"))
        core.downloads._forget_folder_errors()
        core.downloads._report_folder_error(full, "folder")
        self.assertEqual(len(errors), 3)

    # Bad connections #

    def _add_half_download(self, content=b"old old", size=10):
        """A download that stopped halfway, with the part of the file that arrived."""

        core.users.login_status = UserStatus.ONLINE
        core.shares = SimpleNamespace(initialized=True)
        self.addCleanup(setattr, core, "shares", None)
        core.downloads.transfers.clear()
        core.downloads.enqueue_download("user", "music\\song.mp3", folder_path=DATA_FOLDER_PATH, size=size)
        transfer = core.downloads.transfers["usermusic\\song.mp3"]
        transfer.current_byte_offset = len(content)
        incomplete_file_path = core.downloads.get_incomplete_download_file_path("user", transfer.virtual_path)

        with open(incomplete_file_path, "wb") as file_handle:
            file_handle.write(content)

        self.addCleanup(lambda: os.path.exists(incomplete_file_path) and os.remove(incomplete_file_path))
        return transfer, incomplete_file_path

    def _offer(self, transfer, size, token=1):
        """The other user has the file ready for us."""

        message = TransferRequest(
            direction=TransferDirection.UPLOAD, token=token, file_path=transfer.virtual_path, file_size=size)
        message.username = transfer.username
        self.assertTrue(core.downloads._transfer_request_downloads(message).allowed)

    def _start(self, transfer, token=1):
        """The file starts to arrive. Returns where it starts from."""

        core.downloads._file_download_init(transfer.username, token, object())
        self.assertEqual(transfer.status, TransferStatus.TRANSFERRING)
        self.addCleanup(core.downloads._close_file, transfer)
        return transfer.file_handle.seek(0, os.SEEK_END)

    def test_resumes_the_same_file(self):

        transfer, _path = self._add_half_download()
        self._offer(transfer, size=10)
        self.assertEqual(self._start(transfer), 7)

    def test_file_changed_and_first_attempt_failed(self):
        """The beginning of the old file and the rest of the new one don't get mixed, however many attempts it takes."""

        for size in (12, 5):
            with self.subTest(size=size):
                transfer, _path = self._add_half_download()
                self._offer(transfer, size=size)
                core.downloads._abort_transfer(transfer, status=TransferStatus.CONNECTION_TIMEOUT)
                core.downloads._retry_failed_connection_downloads()

                self.assertNotEqual(transfer.status, TransferStatus.FINISHED)
                self._offer(transfer, size=size, token=2)
                self.assertEqual(self._start(transfer, token=2), 0)
                core.downloads._close_file(transfer)

    def test_changed_file_that_cannot_be_deleted(self):

        transfer, _path = self._add_half_download()

        with patch("pynicotine.downloads.os.remove", side_effect=PermissionError):
            self._offer(transfer, size=12)

        core.downloads._abort_transfer(transfer, status=TransferStatus.CONNECTION_TIMEOUT)
        core.downloads._retry_failed_connection_downloads()
        self._offer(transfer, size=12, token=2)
        self.assertEqual(self._start(transfer, token=2), 0)

    def test_taken_off_the_list_and_added_with_another_size(self):

        for size, is_kept in ((10, True), (12, False)):
            with self.subTest(size=size):
                transfer, path = self._add_half_download()
                core.downloads.clear_downloads([transfer])
                core.downloads.enqueue_download("user", transfer.virtual_path, folder_path=DATA_FOLDER_PATH, size=size)
                self.assertEqual(os.path.exists(path), is_kept)

    def test_last_bytes_that_do_not_fit(self):
        """With the disk full, a file without its end isn't finished."""

        transfer, path = self._add_half_download(content=b"0123456")
        self._offer(transfer, size=10)
        self._start(transfer)
        errors = []
        events.connect("souldigger-folder-error", lambda *args: errors.append(args[1]))
        file_handle = transfer.file_handle
        transfer.file_handle = SimpleNamespace(
            name=file_handle.name, fileno=file_handle.fileno, close=file_handle.close,
            flush=lambda: (_ for _ in ()).throw(OSError(errno.ENOSPC, "No space left on device")))
        core.downloads._finish_transfer(transfer)

        self.assertEqual(transfer.status, TransferStatus.LOCAL_FILE_ERROR)
        self.assertEqual(transfer.current_byte_offset, 7)
        self.assertEqual(errors, [True])
        self.assertTrue(os.path.exists(path))

        core.downloads._retry_failed_io_downloads()
        self.assertEqual(transfer.status, TransferStatus.QUEUED)

    def test_connection_that_dies_is_tried_again(self):
        """If they close it, they stopped it. If it just goes silent, nobody did: it's tried again by itself."""

        for timed_out, status in ((False, TransferStatus.CANCELLED), (True, TransferStatus.CONNECTION_TIMEOUT)):
            with self.subTest(timed_out=timed_out):
                transfer, _path = self._add_half_download()
                self._offer(transfer, size=10)
                self._start(transfer)
                core.downloads._file_connection_closed("user", 1, transfer.sock, timed_out=timed_out)
                self.assertEqual(transfer.status, status)

                core.downloads._retry_failed_connection_downloads()
                self.assertEqual(transfer.status == TransferStatus.QUEUED, timed_out)

    def test_album_file_downloaded_again_after_a_power_cut(self):
        """It was already aside, but the list wasn't saved in time: the album doesn't get it twice."""

        destination = os.path.join(DATA_FOLDER_PATH, "Power Cut")
        core.downloads.transfers.clear()

        for number in range(1, 3):
            core.downloads.enqueue_download("albumuser", f"music\\Cut\\0{number}.mp3", folder_path=destination, size=1)

        first, second = core.downloads.transfers.values()
        self._finish_with_file(first)
        first.status = TransferStatus.QUEUED
        self._finish_with_file(first)
        self._finish_with_file(second)
        self.assertEqual(sorted(os.listdir(destination)), ["01.mp3", "02.mp3"])
