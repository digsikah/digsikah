# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_search_rows_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SearchRowsTest(TestCase):
    """Many folders that make up albums, in one message, don't run out of row ids."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'rowstest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "rows.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_search_rows_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_every_file_is_in_the_list(self):
        # 1 folder of 1 file from the first person, 80 folders of 1 file from the second
        self.assertEqual(self.results["files"], 81)

    def test_the_copies_make_albums(self):
        self.assertEqual(self.results["albums"], 40)

    def test_files_that_are_not_music(self):
        """With "Only music" on, the empty page says there's something else, and how many files its button shows."""

        one, three, one_with_filter, shown, with_song = self.results["other_files"]
        self.assertEqual(one, ["No songs, but there is 1 file of another type", "Show it", 0])
        self.assertEqual(three, ["No songs, but there are 3 files of another type", "Show them", 0])
        self.assertEqual(one_with_filter, one)
        # Only that chip went off
        self.assertEqual(shown, [False, True, 1])
        # There is a song: it's the other filter that hides it
        self.assertEqual(with_song, ["Nothing matches the filters", "Clear filters", 0])

    def test_two_answers_of_a_search_with_accents(self):
        """The second answer of the same person adds what is new, and nothing twice."""
        self.assertEqual(self.results["accents"], [[2, 2, 2], [4, 4, 3], [4, 4, 3]])

    def test_late_results_count_before_they_are_shown(self):
        # 10 files each from two more people; the second answer of one of them is a repeat
        self.assertEqual(self.results["held"], {
            "tab": "papa gumbo  101", "summary": "101 results · 4 users", "in_list": 81})

    def test_showing_late_results_keeps_the_count(self):
        self.assertEqual(self.results["shown"], {
            "tab": "papa gumbo  101", "summary": "101 results · 4 users", "in_list": 101})

    def test_flags_only_with_the_option(self):

        at_start, with_option, without_option = self.results["flags"]

        self.assertEqual(at_start, 0)
        self.assertGreater(with_option, 0)
        self.assertEqual(without_option, 0)

    def test_filter_builds_the_list_out_of_sight(self):
        """Row by row on screen, a filter over 2500 results froze the program for more than a second."""

        self.assertEqual(self.results["changes_in_click"], 0)
        self.assertGreater(self.results["changes"], 0)
        self.assertLess(self.results["changes"], 6)

    def test_filter_ends_with_every_row_from_the_top(self):

        self.assertEqual(sorted(self.results["filtered_rows"]), sorted(self.results["rows_before_filter"]))
        self.assertEqual(self.results["scroll"], 0)

    def test_filter_keeps_the_order(self):
        self.assertEqual(self.results["filtered_rows"], self.results["rows_sorted_by_gtk"])
