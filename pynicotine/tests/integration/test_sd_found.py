# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_found_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class FoundTest(TestCase):

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'layouttest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1366\nheight = 768\nlanguage = 'en'\n"
                              "[souldigger]\nwindow_size_set = True\nwhats_new_enabled = False\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "found.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_found_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=180, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_every_result_was_opened(self):

        self.assertNotIn("error", self.results, msg=self.results.get("error"))
        self.assertGreater(len(self.results["cards"]), 80)
        self.assertGreater(len(self.results["help"]), 5)

    def test_a_setting_is_on_screen_and_lit_up(self):
        """Also at the bottom of its page and on a slow computer: it stayed at the top of the page."""

        self.assertEqual([result for result in self.results["cards"] if result[2:] != [True, True]], [])

    def test_the_player_is_found_while_it_is_off(self):

        titles = [title for section_id, title, *_rest in self.results["cards"] if section_id == "player"]
        self.assertEqual(len(titles), 12)  # 8 options and the titles of their 4 groups

    def test_a_paragraph_of_help_is_on_screen_and_lit_up(self):
        self.assertEqual([result for result in self.results["help"] if result[1:] != [True, True]], [])

    def test_a_page_or_a_window_opens(self):
        """What's new, the licenses, Help… open with one click, and the results stay under them."""

        opened = self.results["opened"]
        self.assertLessEqual({"What's new", "Help and keyboard shortcuts", "Third-party licenses", "Shared folders"},
                             {title for title, *_rest in opened})
        self.assertEqual([result for result in opened if result[1:] != [1, "search-results"]], [])

    def test_back_returns_to_the_results(self):

        results = ["settings", "search-results", "a"]
        self.assertEqual(self.results["back"], {
            "card": results, "in_help": "help", "help": results, "in_shares": "myshares", "shares": results,
            "news": [1, *results]})
