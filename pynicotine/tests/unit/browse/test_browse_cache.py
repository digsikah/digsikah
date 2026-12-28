# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Browse keeps the last list of each person for 30 days, to show it when they can't be reached."""

import json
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

    def test_locked_folders_stay_locked(self):
        """Someone's locked files still ask for access while they're away. A list saved for other clients has only the
        folder and its files."""

        file_path = sdbrowsecache.get_path("laia_m")
        public = {"music\\Album": [SharedFile(1, "a.flac", 5, None, FileAttributes())]}
        private = {"music\\Rare": [SharedFile(1, "b.flac", 7, None, FileAttributes())]}

        for mark_locked, num_public, num_private in ((True, 1, 1), (False, 2, 0)):
            # pylint: disable=protected-access
            UserBrowse._run_task_save_disk(file_path, public, private, mark_locked=mark_locked)
            msg = UserBrowse._run_task_parse_disk("laia_m", file_path)
            self.assertEqual((len(msg.public_folders), len(msg.private_folders)), (num_public, num_private))
            self.assertEqual((msg.sd_num_files, msg.sd_shared_size), (2, 12))

        with open(file_path, encoding="utf-8") as file_handle:
            self.assertTrue(all(len(folder) == 2 for folder in json.load(file_handle)))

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
