# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_search_sort_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SearchSortTest(TestCase):
    """Search results go by the column you click, also the rows of albums and folders."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'sorttest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "rows.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_search_sort_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def _assert_groups(self, name, expected):
        """The first letter of the user of each row at the top level (emma's is the album of emma and fina)."""

        groups = "".join(user[0] for depth, user, _filename in self.results[name] if depth == 0)
        self.assertEqual(groups, expected, name)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_order_never_contradicts_itself(self):
        self.assertEqual(self.results["contradictions"], [])

    def test_very_long_search_does_not_widen_the_window(self):
        self.assertLessEqual(self.results["long_tab"], 26)

    def test_a_closed_search_frees_its_cells(self):
        self.assertEqual(self.results["cells_left"], 0)

    def test_groups_by_length(self):
        # By their shortest song, or their longest one; the one that doesn't say its length, last
        self._assert_groups("grouped_length_up", "badec")
        self._assert_groups("grouped_length_down", "aedbc")

    def test_songs_inside_a_folder_by_length(self):

        for name, expected in (("up", ["01 Papa Gumbo.flac", "02 Papa Gumbo Long.flac"]),
                               ("down", ["02 Papa Gumbo Long.flac", "01 Papa Gumbo.flac"])):
            files = [filename for _depth, user, filename in self.results[f"grouped_length_{name}"]
                     if user == "anna" and filename]
            self.assertEqual(files, expected)

    def test_groups_by_other_columns(self):

        self._assert_groups("grouped_size_up", "bcaed")
        self._assert_groups("grouped_size_down", "deacb")
        self._assert_groups("grouped_quality_up", "ebadc")
        self._assert_groups("grouped_quality_down", "dabec")
        self._assert_groups("grouped_speed_up", "edcba")
        self._assert_groups("grouped_speed_down", "abcde")
        # The album goes by its name (G), the folders by their user
        self._assert_groups("grouped_filename_up", "abcde")
        self._assert_groups("grouped_filename_down", "edcba")

    def test_results_that_arrive_later_go_in_their_place(self):
        self._assert_groups("late", "gbadec")
        self._assert_groups("rebuilt", "gbadec")

    def test_songs_without_groups(self):

        def get_users(name):
            return "".join(user[0] for _depth, user, filename in self.results[name] if filename)

        self.assertTrue(get_users("flat_length_up").startswith("gbgad"))
        self.assertTrue(get_users("flat_length_up").endswith("ac"))
        self.assertTrue(get_users("flat_length_down").startswith("af"))
        self.assertTrue(get_users("flat_length_down").endswith("dagbgc"))

    def test_only_songs_show_their_length(self):

        for is_file, text in self.results["length_texts"]:
            if not is_file:
                self.assertEqual(text, "")

        self.assertIn([True, "3:20"], self.results["length_texts"])
