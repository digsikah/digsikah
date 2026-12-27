# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.sdhistory import MAX_SECONDS_APART
from pynicotine.sdhistory import get_group_title
from pynicotine.sdhistory import group_history


def create_row(username, virtual_path, finished_at):
    return {"username": username, "virtual_path": virtual_path, "finished_at": finished_at}


class HistoryGroupsTest(TestCase):

    def assert_groups(self, rows, sizes):
        self.assertEqual([len(group) for group in group_history(rows)], sizes)

    def test_an_album_is_one_group(self):

        rows = [create_row("anna", f"Music\\Dummy\\{number}.flac", 500 - number) for number in range(9)]
        self.assert_groups(rows, [9])

    def test_other_users_in_between(self):
        """Several uploads run at once."""

        rows = []

        for number in range(5):
            rows.append(create_row("anna", f"Music\\Dummy\\{number}.flac", 500 - 2 * number))
            rows.append(create_row("pol", f"Music\\Panic\\{number}.flac", 499 - 2 * number))

        self.assert_groups(rows, [5, 5])

    def test_other_folder_user_or_time(self):

        self.assert_groups([
            create_row("anna", "Music\\Dummy\\1.flac", 90000),
            create_row("anna", "Music\\Panic\\1.flac", 89999),
            create_row("pol", "Music\\Dummy\\1.flac", 89998),
            create_row("anna", "Music\\Dummy\\2.flac", 90000 - MAX_SECONDS_APART),
            create_row("anna", "Music\\Dummy\\3.flac", 90000 - 2 * MAX_SECONDS_APART - 1),
        ], [2, 1, 1, 1])

    def test_no_time(self):
        self.assert_groups([create_row("anna", f"Dummy\\{number}.flac", None) for number in range(2)], [2])

    def test_title(self):

        self.assertEqual(get_group_title("@@abc\\Portishead\\Dummy\\1.flac", False), "Portishead — Dummy")
        self.assertEqual(get_group_title("Music\\Portishead\\Dummy\\1.flac", True), "Portishead — Dummy")
        # The name of a shared folder isn't an artist
        self.assertEqual(get_group_title("Music\\Dummy\\1.flac", True), "Dummy")
        self.assertEqual(get_group_title("Music\\1.flac", True), "Music")
        self.assertEqual(get_group_title("1.flac", True), "")
