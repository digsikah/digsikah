# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_album_picker_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class AlbumPickerTest(TestCase):
    """The albums you recommend are picked by their cover, and nothing changes until it's saved."""

    maxDiff = None

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "picker.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'pickertest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1366\nheight = 768\n[souldigger]\nwindow_size_set = True\n"
                              "whats_new_enabled = False\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_album_picker_probe", output_path,
                        f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=90, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def setUp(self):
        self.assertNotIn("error", self.results, msg=self.results.get("error"))

    def test_the_ones_you_recommend_come_first(self):
        """Also a folder of books, and an album that is recommended by one of its discs. Then, by artist."""

        self.assertEqual(self.results["order"], [["Books", True], ["Album 7", True], ["Album 0", False],
                                                 ["Album 1", False]])
        self.assertEqual(self.results["opened"], ["2 of 5", False, True])

    def test_a_click_picks_and_another_takes_out(self):

        self.assertEqual(self.results["picked"], ["3 of 5", True])
        self.assertEqual(self.results["taken_out"], ["2 of 5", False])
        self.assertTrue(self.results["disc_taken_out"])

    def test_with_five_the_others_wait(self):

        self.assertEqual(self.results["full"], ["5 of 5 · take one out to add another", 5, False, False])

    def test_search_and_keyboard(self):

        self.assertEqual(self.results["search"], ["Album 3"])
        self.assertTrue(self.results["focus_in_covers"])
        self.assertEqual(self.results["nothing"], ["text", "No results"])
        self.assertEqual(self.results["books"], ["Books"])

    def test_a_folder_from_the_folder_chooser(self):

        self.assertEqual(self.results["folder"], [["Games", True], "2 of 5"])

    def test_it_is_saved_only_with_the_button(self):

        self.assertEqual(self.results["cancelled"], ["Books", "7"])
        self.assertEqual(self.results["saved"], ["Books", "7", "0"])
        self.assertTrue(self.results["is_closed"])

    def test_while_the_tags_are_read(self):

        self.assertEqual(self.results["reading"], ["text", "Reading the tags of the files…"])
        self.assertEqual(self.results["read"], ["albums", 13])
        self.assertTrue(self.results["read_when_closed"])

    def test_without_albums_the_folder_chooser(self):
        self.assertEqual(self.results["without_albums"], ["folder chooser", False])
