# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The download folder among the shared ones, and what you download scanned as soon as it arrives."""

import os
import shutil
import tempfile
import time

from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.sdwatcher import FolderWatcher
from pynicotine.sdwatcher import forget_changed_folders


class DownloadFolderTest(TestCase):
    # pylint: disable=protected-access

    def setUp(self):

        self.temp_path = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temp_path)
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))
        core.init_components(enabled_components={"shares"})
        self.addCleanup(core.quit)

        self.music_path, self.old_path, self.new_path = (
            os.path.join(self.temp_path, name) for name in ("Music", "Old", "New"))

        for folder_path in (self.music_path, self.old_path, self.new_path):
            os.mkdir(folder_path)

        self.transfers = config.sections["transfers"]
        self.transfers["shared"] = [("Music", self.music_path)]
        self.transfers["downloaddir"] = self.old_path
        core.shares.set_share_downloads(True)

    @staticmethod
    def add_file(folder_path):
        with open(os.path.join(folder_path, "song.mp3"), "wb") as file_handle:
            file_handle.write(b"0" * 10)

    def get_shared_paths(self):
        return [folder_path for _virtual_name, folder_path in self.transfers["shared"]]

    def test_new_folder_is_shared_instead_of_an_empty_one(self):

        core.shares.set_download_folder(self.new_path)
        self.assertEqual(self.get_shared_paths(), [self.music_path, self.new_path])

    def test_folder_with_music_stays_shared(self):

        self.add_file(self.old_path)
        core.shares.set_download_folder(self.new_path)
        self.assertEqual(self.get_shared_paths(), [self.music_path, self.old_path, self.new_path])

    def test_folder_of_an_unplugged_disk_stays_shared(self):

        unplugged_path = os.path.join(self.old_path, "Unplugged", "Downloads")
        self.assertFalse(core.shares.is_empty_folder(unplugged_path))
        self.assertTrue(core.shares.is_empty_folder(os.path.join(self.old_path, "Deleted")))

    def test_new_folder_is_not_shared_without_the_switch(self):

        core.shares.set_share_downloads(False)
        core.shares.set_download_folder(self.new_path)
        self.assertEqual(self.get_shared_paths(), [self.music_path])

    def test_folder_you_share_yourself(self):
        """It isn't shared twice, and the switch doesn't take it away."""

        core.shares.set_download_folder(self.music_path)
        self.assertEqual(self.transfers["shared"], [("Music", self.music_path)])

        core.shares.set_share_downloads(False)
        self.assertEqual(self.transfers["shared"], [("Music", self.music_path)])
        self.assertFalse(self.transfers["sd_share_downloads"])

    def create_watcher(self):

        with patch("pynicotine.sdwatcher.events"):
            watcher = FolderWatcher()

        watcher._snapshot = {}
        return watcher

    def test_download_is_scanned_soon(self):

        watcher = self.create_watcher()

        with patch("pynicotine.sdwatcher.events") as sent:
            # Not shared, or it couldn't be saved
            watcher._download_finished("user", "path", os.path.join(self.new_path, "song.mp3"), 10)
            watcher._download_finished("user", "path", None, 10)
            sent.schedule.assert_not_called()

            for name in ("1.mp3", "2.mp3"):
                watcher._download_finished("user", "path", os.path.join(self.old_path, "Album", name), 10)

            sent.schedule.assert_called_once()
            self.assertLess(sent.schedule.call_args.kwargs["delay"], 5)

        # Even if the folders look the same, as the picture may have been taken after it arrived
        with patch("pynicotine.sdwatcher.events") as sent:
            watcher._checked({}, {}, [])
            sent.emit.assert_called_once_with("souldigger-folders-changed", {}, {})

            sent.emit.reset_mock()
            watcher._shares_scanning()
            watcher._checked({}, {}, [])
            sent.emit.assert_not_called()

    def test_download_during_a_scan_waits_for_the_next(self):

        watcher = self.create_watcher()
        watcher._shares_scanning()

        with patch("pynicotine.sdwatcher.events") as sent, \
                patch("pynicotine.sdwatcher.threading.Thread"), \
                patch.object(type(core.shares), "rescanning", True):
            watcher._download_finished("user", "path", os.path.join(self.old_path, "song.mp3"), 10)
            watcher._shares_scanning(20)
            sent.schedule.assert_not_called()

            watcher._timer_id = 1
            watcher._shares_ready(True)
            sent.schedule.assert_called_once()

    def test_long_scans_are_apart(self):

        watcher = self.create_watcher()
        watcher._timer_id = 1
        watcher._scan_start_time = time.time() - 20

        with patch("pynicotine.sdwatcher.events") as sent, patch("pynicotine.sdwatcher.threading.Thread"):
            watcher._shares_ready(True)
            watcher._download_finished("user", "path", os.path.join(self.old_path, "song.mp3"), 10)
            self.assertGreater(sent.schedule.call_args.kwargs["delay"], 150)

    def test_folder_changed_during_a_scan(self):

        snapshot = {"before": 50, "during": 105, "future": 900}
        forget_changed_folders(snapshot, 100, 110)
        self.assertEqual(snapshot, {"before": 50, "during": None, "future": 900})
