# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The quality of each transfer is kept in the history."""

import os
import shutil
import tempfile

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdquality import get_shared_file
from pynicotine.sdquality import get_shared_quality
from pynicotine.sdquality import pack_quality
from pynicotine.sdquality import unpack_quality
from pynicotine.slskmessages import FileAttributes
from pynicotine.transfers import Transfer
from pynicotine.transfers import TransferStatus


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
        virtual_path, attributes = get_shared_file(share_dbs, "/m/1.flac")
        self.assertEqual((virtual_path, attributes.length, attributes.bit_depth), ("m\\1.flac", 200, 16))
        virtual_path, attributes = get_shared_file(share_dbs, "/m/cover.jpg")
        self.assertEqual((virtual_path, attributes.length, attributes.bit_depth), ("m\\cover.jpg", None, None))
        self.assertIsNone(get_shared_file(share_dbs, "/m/other.flac"))


class SharesReadyTest(TestCase):
    """After a scan, in the order of the real program: our part gets the event before the shared folders open."""

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "temp_config"))
        core.init_components(enabled_components={"souldigger", "leechrules", "shares"})
        core.souldigger.db = SouldiggerDatabase(":memory:")
        core.souldigger.db.open()

    def tearDown(self):

        core.quit()
        # The tests after this one don't expect it
        core.leechrules = None
        shutil.rmtree(self.temp_path)

    def test_the_shared_folders_are_open(self):

        core.souldigger.db.add_transfer("up", "pol", "m\\1.flac", "done", local_path="/m/1.flac")
        core.shares.share_dbs = {}
        retried = []
        config.sections["souldigger"]["min_shared_files"] = 1
        core.downloads = SimpleNamespace(
            transfers={"": Transfer("pol", "m\\2.flac", "", 1, status=TransferStatus.NOT_ENOUGH_SHARED_FILES)},
            retry_downloads=retried.append)

        def open_shares(*_args, **_kwargs):
            core.shares.share_dbs = {"public_files": {"/m/1.flac": ("m\\1.flac", 5, (900, 0, 44100, 16), 200)}}

        with patch.object(type(core.shares), "load_shares", open_shares), \
                patch.object(type(core.shares), "send_num_shared_folders_files"), \
                patch.object(type(core.leechrules), "get_own_grace_days_left", return_value=0):
            events.emit("shares-ready", True)
            events.process_thread_events()

        core.downloads = None
        core.shares.share_dbs = {}
        self.assertEqual(core.souldigger.db.get_history("up")[0]["quality"], "16/44100")
        self.assertEqual(len(retried), 1)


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

    def test_folder_has_the_quality_of_its_files(self):

        self.db.add_transfer("down", "anna", "m\\A\\1.flac", "done", quality="16/44100", finished_at=1)
        self.db.add_transfer("down", "anna", "m\\A\\cover.jpg", "done", finished_at=2)

        folder = self.db.get_downloaded_folders("anna")[0]
        self.assertEqual(folder["qualities"], [("m\\A\\cover.jpg", None), ("m\\A\\1.flac", "16/44100")])
