# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_album_files_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class AlbumFilesTest(TestCase):
    """The songs of a record go before its covers and other files in every list, and they say its quality."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'filestest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "files.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_album_files_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_songs_first(self):

        for name in ("download", "upload", "search", "folders", "dialog"):
            with self.subTest(name):
                self.assertEqual(self.results[name], [
                    ["2 - Two.mp3", "10 - Ten.mp3", "cover.jpg", "Folder.jpg", "rip.log"],
                    ["10 - Ten.mp3", "2 - Two.mp3", "Folder.jpg", "cover.jpg", "rip.log"],
                    ["2 - Two.mp3", "10 - Ten.mp3", "rip.log", "cover.jpg", "Folder.jpg"]
                ])

    def test_the_songs_say_the_quality(self):

        for name in ("download", "upload"):
            with self.subTest(name):
                self.assertEqual(self.results[f"{name} quality"], "MP3 320 kbps")
                self.assertEqual(self.results[f"{name} qualities"],
                                 ["JPG", "JPG", "LOG", "MP3 192 kbps", "MP3 320 kbps"])
