# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_whole_folder_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class WholeFolderTest(TestCase):
    """"Download" on a folder of Search takes all of it, the results say what you asked for, and closing the window
    does what Settings says."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'foldertest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\nlanguage = 'en'\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "folder.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_whole_folder_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=60, check=False, cwd=REPO_PATH, env={**os.environ, "LANGUAGE": "en"})

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_folder_of_a_single_user_can_be_downloaded(self):
        self.assertEqual(self.results["before"], {"folder": ["sd-row-download", ""], "file": ""})

    def test_whole_folder(self):
        """The song that Search found at once, and the other four when the list of the folder arrives."""

        self.assertIn(["anna", "Music\\anna - Record"], self.results["requested"])
        self.assertEqual(self.results["at_once"], 1)
        self.assertEqual(self.results["whole"], 5)
        self.assertEqual(self.results["whole_marks"], {"folder": [None, "in Downloads"], "file": "in Downloads"})
        # In words once, on the folder; on its files, only the icon
        self.assertEqual(self.results["icon_only"], [False, True])
        self.assertIn(["5 files added to Downloads", None], self.results["notes"])

    def test_list_that_does_not_arrive(self):
        """It says so, and "Download" is still there."""

        self.assertEqual(self.results["failed"], 1)
        self.assertEqual(self.results["failed_marks"], {"folder": ["sd-row-download", ""], "file": "in Downloads"})
        self.assertTrue(any(text.startswith("Only the files found by Search") for text, _button
                            in self.results["notes"]))

    def test_very_large_folder_asks_first(self):
        self.assertEqual(self.results["large"], [[150], 1])

    def test_one_song_does_not_count_as_its_folder(self):
        self.assertEqual(self.results["one_song"], {"folder": ["sd-row-download", ""], "file": "in Downloads"})

    def test_locked_folder(self):
        self.assertEqual(self.results["locked_before"], {"folder": ["sd-row-request", ""], "file": ""})
        self.assertEqual(self.results["locked"], {"folder": [None, "requested"], "file": "requested"})

    def test_access_note(self):
        """Only another Digsikah shows the request to its user; with any other program, a message helps."""

        self.assertEqual(self.results["notes"][-2:], [
            ["Access requested, but laia may not notice it", "Message"], ["Access requested", None]])

    def test_cleared_download_loses_its_mark(self):
        self.assertEqual(self.results["cleared"], {"folder": ["sd-row-download", ""], "file": ""})

    def test_closing(self):
        self.assertEqual(self.results["closing"], {
            "first": ["tray", "told"], "second": ["tray"], "while_uploading": ["tray"],
            "off": ["quit"], "off_uploading": ["ask"], "off_uploading_old_choice": ["ask"], "off_anyway": ["quit"],
            "no_tray": ["ask"]
        })
