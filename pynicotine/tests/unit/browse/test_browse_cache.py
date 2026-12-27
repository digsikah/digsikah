# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Browse keeps the last list of each person for 30 days, to show it when they can't be reached."""

import os
import shutil
import tempfile
import time

from unittest import TestCase

from pynicotine import sdbrowsecache
from pynicotine.config import config
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile
from pynicotine.userbrowse import UserBrowse


class BrowseCacheTest(TestCase):

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.old_data_folder_path = config.data_folder_path
        config.data_folder_path = self.temp_path

    def tearDown(self):
        config.data_folder_path = self.old_data_folder_path
        shutil.rmtree(self.temp_path)

    def test_kept_list_round_trip(self):

        files = [SharedFile(1, "01 - Song.flac", 1000, None, FileAttributes())]
        # pylint: disable=protected-access
        UserBrowse._run_task_save_disk(sdbrowsecache.get_path("laia_m"), {"music\\Album": files}, {})

        self.assertIsNotNone(sdbrowsecache.get_saved_time("laia_m"))
        self.assertIsNone(sdbrowsecache.get_saved_time("nobody"))

        msg = UserBrowse._run_task_parse_disk("laia_m", sdbrowsecache.get_path("laia_m"))
        self.assertEqual(msg.username, "laia_m")
        self.assertEqual([folder_path for folder_path, _files in msg.public_folders], ["music\\Album"])

    def test_the_lines_of_a_list(self):
        """Read folder by folder, or whole if another program wrote it."""

        file_path = sdbrowsecache.get_path("laia_m")
        folders = {f"music\\Album {number}": [SharedFile(1, "a\n, ].flac", 5, None, FileAttributes(length=9))]
                   for number in range(3)}
        # pylint: disable=protected-access
        UserBrowse._run_task_save_disk(file_path, folders, {})

        with open(file_path, encoding="utf-8") as file_handle:
            text = file_handle.read()

        for new_text in (text, text.replace(",\n", ", ")):
            with open(file_path, "w", encoding="utf-8") as file_handle:
                file_handle.write(new_text)

            msg = UserBrowse._run_task_parse_disk("laia_m", file_path)
            self.assertEqual([folder_path for folder_path, _files in msg.public_folders], list(folders))
            self.assertEqual(msg.public_folders[2][1][0].path, "a\n, ].flac")
            self.assertEqual((msg.sd_num_files, msg.sd_shared_size), (3, 15))

        UserBrowse._run_task_save_disk(file_path, {}, {})
        self.assertEqual(UserBrowse._run_task_parse_disk("laia_m", file_path).public_folders, [])

    def test_old_lists_are_forgotten(self):

        file_path = sdbrowsecache.get_path("old_friend")
        # pylint: disable=protected-access
        UserBrowse._run_task_save_disk(file_path, {"music\\Album": []}, {})
        old_time = time.time() - (sdbrowsecache.KEEP_DAYS + 1) * 86400
        os.utime(file_path, (old_time, old_time))

        self.assertIsNone(sdbrowsecache.get_saved_time("old_friend"))
        sdbrowsecache.prune()
        self.assertFalse(os.path.exists(file_path))

    def test_prune_without_folder(self):
        sdbrowsecache.prune()

    def test_number_of_files_of_the_saved_list(self):
        """They share shows it in grey while they're away."""

        # pylint: disable=protected-access
        UserBrowse._run_task_save_disk(sdbrowsecache.get_path("laia_m"), {"music\\Album": []}, {})
        sdbrowsecache.save_num_files("laia_m", 1240)
        self.assertEqual(sdbrowsecache.get_saved_num_files("laia_m"), 1240)

        # Without a list from the last 30 days, the number isn't shown either
        sdbrowsecache.save_num_files("nobody", 12)
        self.assertIsNone(sdbrowsecache.get_saved_num_files("nobody"))

        count_path = sdbrowsecache._get_count_path("laia_m")
        old_time = time.time() - (sdbrowsecache.KEEP_DAYS + 1) * 86400
        os.utime(count_path, (old_time, old_time))
        sdbrowsecache.prune()
        self.assertFalse(os.path.exists(count_path))
