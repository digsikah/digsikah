# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_only_found_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class OnlyFoundTest(TestCase):
    """The only song or album that a search of your collection finds has a page, not a row in an empty box."""

    maxDiff = None

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "found.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'collectiontest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1366\nheight = 768\n[souldigger]\nwindow_size_set = True\n"
                              "whats_new_enabled = False\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_only_found_probe", output_path,
                        f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=90, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def setUp(self):
        self.assertNotIn("error", self.results, msg=self.results.get("error"))

    def test_nothing_changes_while_you_type(self):

        waiting = ["s", False, True]
        self.assertEqual(self.results["typing"], [waiting] * 5 + [["still here", True, False]])
        self.assertEqual(self.results["same"], [["still her", True, False], True])

    def test_a_song_is_in_its_album(self):

        path = "/none/1/3.flac"
        self.assertEqual(self.results["song"], {
            "album": "Blue", "chosen": path, "is_list": True, "folder": path, "others": ["Green"], "has_side": True,
            "header": False})
        paths = [f"/none/1/{number}.flac" for number in range(1, 5)]
        self.assertEqual(self.results["played"], [[paths, path], [paths, paths[1]]])

    def test_an_album_without_others(self):
        self.assertEqual(self.results["album"], [["yellow", True, False], None, "Yellow", True, []])

    def test_tabs_with_nothing_are_off(self):

        self.assertEqual(self.results["tabs_without_search"], {
            kind: [True, False] for kind in ("all", "albums", "artists", "songs", "lists", "listened")})
        self.assertEqual(self.results["tabs"], {
            "all": [True, True], "albums": [False, False], "artists": [False, False], "songs": [True, True],
            "lists": [False, False], "listened": [True, False]})

    def test_in_and_out_of_the_page(self):

        self.assertTrue(self.results["focus"])
        self.assertEqual(self.results["opened"], ["album", "Blue"])
        self.assertEqual(self.results["back"], ["collection", "still her", True, False])
        self.assertEqual(self.results["erased"], ["", False, True, True])

    def test_the_box_is_as_high_as_its_rows(self):

        self.assertEqual(self.results["loose"], [["wanderer", False, True], True, False])
        self.assertEqual(self.results["nothing"], [["nothing like this", False, True], True])

    def test_narrow_windows(self):

        path = "/none/1/3.flac"
        self.assertEqual(self.results["layouts"], [
            [True, False, 0, 1, path], [False, False, 1, 0, path], [False, True, 1, 0, path]])
