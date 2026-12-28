# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The new folders of the people you follow, and the numbers of the Users list."""

import os
import shutil
import tempfile

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdfollownews
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdfollownews import FollowNews


class FollowNewsTest(TestCase):

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.db = SouldiggerDatabase(os.path.join(self.temp_path, "data", "souldigger.db"))
        self.db.open()
        self.db.follow("vinil_bcn")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.temp_path)

    def test_first_list_is_the_starting_point(self):

        new_paths = self.db.record_followed_folders("vinil_bcn", {"A\\Album 1": 10, "A\\Album 2": 8}, now=1000)

        self.assertEqual(new_paths, [])
        self.assertEqual(self.db.get_followed_scan_time("vinil_bcn"), 1000)
        self.assertEqual(self.db.get_followed_news(since=0), [])

    def test_whether_there_is_music_is_known_before_the_next_list(self):

        self.assertIsNone(self.db.has_followed_music("vinil_bcn"))

        for num_scan, has_music in enumerate((None, False, True, None)):
            self.db.record_followed_folders("vinil_bcn", {"Comics\\Akira": 6}, now=1000 + num_scan, has_music=has_music)
            self.assertIs(self.db.has_followed_music("vinil_bcn"), has_music)

    def test_following_again_after_undoing_leaves_everything_as_it_was(self):

        self.db.record_followed_folders("vinil_bcn", {"A\\Album 1": 10}, now=1000)
        self.db.record_followed_folders("vinil_bcn", {"A\\Album 1": 10, "A\\Album 2": 8}, now=2000)
        since = self.db.get_person("vinil_bcn")["followed_at"]
        news = [tuple(row) for row in self.db.get_followed_news(since=0)]

        deleted = self.db.unfollow("vinil_bcn")
        self.assertEqual(self.db.get_following(), [])
        self.assertEqual(self.db.get_followed_news(since=0), [])

        with patch("pynicotine.sddb._now", return_value=since + 5):
            self.db.follow("vinil_bcn")

        self.db.follow_again("vinil_bcn", deleted)
        self.assertEqual(self.db.get_person("vinil_bcn")["followed_at"], since)
        self.assertEqual([tuple(row) for row in self.db.get_followed_news(since=0)], news)
        self.assertEqual(self.db.get_followed_scan_time("vinil_bcn"), 2000)

    def test_folders_that_show_up_later_are_new(self):

        self.db.record_followed_folders("vinil_bcn", {"A\\Album 1": 10}, now=1000)
        new_paths = self.db.record_followed_folders("vinil_bcn", {"A\\Album 1": 10, "A\\Album 2": 8}, now=2000)

        self.assertEqual(new_paths, ["A\\Album 2"])
        news = self.db.get_followed_news(since=0)
        self.assertEqual([(row["username"], row["folder_path"], row["num_files"], row["first_seen"])
                          for row in news], [("vinil_bcn", "A\\Album 2", 8, 2000)])
        self.assertEqual(self.db.count_followed_news(since=0), {"vinil_bcn": 1})
        self.assertEqual(self.db.count_followed_news(since=3000), {})

        # Seen again the next day: still new, not twice
        self.assertEqual(self.db.record_followed_folders(
            "vinil_bcn", {"A\\Album 1": 10, "A\\Album 2": 9}, now=3000), [])
        self.assertEqual(len(self.db.get_followed_news(since=0)), 1)

    def test_thousands_of_new_folders(self):
        """20000 new ones out of 150000 stopped the program for almost two minutes."""

        folders = {f"A\\Album {number}": 10 for number in range(5000)}
        self.db.record_followed_folders("vinil_bcn", folders, now=1000)
        moved = {f"B\\Album {number}": 10 for number in range(5000)}

        self.assertEqual(self.db.record_followed_folders("vinil_bcn", moved, now=2000), list(moved))
        self.assertEqual(self.db.count_followed_news(since=0), {"vinil_bcn": 5000})
        self.assertEqual(self.db.record_followed_folders("vinil_bcn", moved, now=3000), [])

    def test_gone_folders_and_unfollow_are_forgotten(self):

        self.db.record_followed_folders("vinil_bcn", {"A\\Album 1": 10}, now=1000)
        self.db.record_followed_folders("vinil_bcn", {"A\\Album 2": 8}, now=2000)
        self.db.record_followed_folders("vinil_bcn", {}, now=3000)
        self.assertEqual(self.db.get_followed_news(since=0), [])

        self.db.record_followed_folders("vinil_bcn", {"A\\Album 3": 4}, now=4000)
        self.db.unfollow("vinil_bcn")
        self.assertIsNone(self.db.get_followed_scan_time("vinil_bcn"))
        self.assertEqual(self.db.get_followed_news(since=0), [])

    def test_summary_of_people(self):

        self.db.add_transfer("down", "vinil_bcn", "@@a\\Artist\\Album 1\\01.flac", "done")
        self.db.add_transfer("down", "vinil_bcn", "@@a\\Artist\\Album 1\\02.flac", "done")
        self.db.add_transfer("down", "vinil_bcn", "@@a\\Artist\\Album 2\\01.flac", "done")
        self.db.add_transfer("down", "vinil_bcn", "@@a\\Artist\\Album 3\\01.flac", "failed")
        self.db.add_transfer("up", "vinil_bcn", "@@b\\x.flac", "done")
        self.db.add_transfer("up", "laia_m", "@@b\\y.flac", "done")

        self.assertEqual(self.db.summarize_people(), {"vinil_bcn": (3, 1), "laia_m": (0, 1)})

    def test_download_sources(self):
        """Who you downloaded from, for You might want to follow: folders, files and when, newest first."""

        for path, when in (("A\\Album 1\\01.flac", 100), ("A\\Album 1\\02.flac", 110), ("A\\Album 2\\01.flac", 120)):
            self.db.add_transfer("down", "dubvault", path, "done", finished_at=when)

        self.db.add_transfer("down", "marta_lp", "M\\Single.mp3", "done", finished_at=500)
        self.db.add_transfer("down", "failed_one", "X\\a.mp3", "failed", finished_at=900)
        self.db.add_transfer("up", "uploader", "Y\\a.mp3", "done", finished_at=900)

        self.assertEqual(self.db.get_download_sources(), [("marta_lp", 1, 1, 500), ("dubvault", 2, 3, 120)])


class DownloadedFoldersTest(TestCase):
    """Downloaded from them on the right of Following, one row per folder."""

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.db = SouldiggerDatabase(os.path.join(self.temp_path, "data", "souldigger.db"))
        self.db.open()

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.temp_path)

    def test_one_row_per_folder_newest_first(self):

        for number in range(3):
            self.db.add_transfer("down", "laia", f"@@m\\Björk\\Post\\{number}.flac", "done", size=10,
                                 quality="16/44100", finished_at=1000 + number)

        self.db.add_transfer("down", "laia", "@@m\\Björk\\Homogenic\\1.flac", "done", size=5, finished_at=2000)
        self.db.add_transfer("down", "laia", "@@m\\Björk\\Debut\\1.flac", "failed", size=5, finished_at=3000)
        self.db.add_transfer("up", "laia", "@@m\\Mine\\1.flac", "done", size=5, finished_at=4000)
        self.db.add_transfer("down", "pol", "@@m\\Radiohead\\Kid A\\1.flac", "done", size=5, finished_at=5000)

        folders = self.db.get_downloaded_folders("laia")

        self.assertEqual([folder["folder"] for folder in folders], ["@@m\\Björk\\Homogenic", "@@m\\Björk\\Post"])
        self.assertEqual(folders[1]["num_files"], 3)
        self.assertEqual(folders[1]["size"], 30)
        self.assertEqual({quality for _path, quality in folders[1]["qualities"]}, {"16/44100"})
        self.assertEqual(folders[1]["finished_at"], 1002)


class FollowNewsTimersTest(TestCase):

    def test_nothing_is_left_of_a_lost_connection(self):
        """With a connection that comes and goes, one more check was left waiting each time."""

        waiting = set()
        events = Mock(cancel_scheduled=waiting.discard)

        def schedule(**_options):
            waiting.add(len(waiting) + 1)
            return len(waiting)

        events.schedule = schedule

        with patch.object(sdfollownews, "events", events):
            news = FollowNews()

            for _round in range(3):
                news._server_login(Mock(success=True))  # pylint: disable=protected-access
                self.assertEqual(len(waiting), 2)
                news._server_disconnect()               # pylint: disable=protected-access
                self.assertEqual(waiting, set())
