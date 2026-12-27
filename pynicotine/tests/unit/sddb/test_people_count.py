# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase

from pynicotine.sddb import SouldiggerDatabase


class PeopleWhoDownloadedTest(TestCase):

    def test_each_user_counts_once(self):

        database = SouldiggerDatabase(":memory:")
        database.open()
        folder_path = os.path.join(os.sep, "music", "Pulp")
        song_path = os.path.join(folder_path, "Album", "1.mp3")

        for direction, username, result, path in (
            ("up", "anna", "done", song_path),
            ("up", "anna", "done", os.path.join(folder_path, "Album", "2.mp3")),
            ("up", "pol", "done", os.path.join(folder_path, "Album", "2.mp3")),
            ("up", "marta", "failed", song_path),
            ("down", "laia", "done", song_path),
            ("up", "jordi", "done", os.path.join(os.sep, "music", "Pulp live", "1.mp3")),
            ("up", "old", "done", None)
        ):
            database.add_transfer(direction, username, "x", result, local_path=path)

        self.assertEqual(database.count_people_who_downloaded(folder_path), 2)
        self.assertEqual(database.count_people_who_downloaded(song_path), 1)
        self.assertEqual(database.count_people_who_downloaded(os.path.join(os.sep, "music", "Other")), 0)

        # Who and how many files, the latest first; the same file twice counts once
        database.add_transfer("up", "anna", "x", "done", local_path=song_path)
        database._query("UPDATE transfer_history SET finished_at = 100 WHERE username = 'pol'")
        self.assertEqual(
            [(username, len(paths)) for username, _last_at, paths in database.get_people_who_downloaded(folder_path)],
            [("anna", 2), ("pol", 1)])
        self.assertEqual(database.get_people_who_downloaded(folder_path)[1][2],
                         {os.path.join(folder_path, "Album", "2.mp3"): 100})
        database.close()
