# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_download_folder_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class DownloadFolderTest(TestCase):
    """What closed the program: Download Folder in the menu of a result, the pointer over the "›" of a folder, and a
    conversation that archives itself."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'foldertest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[souldigger]\nwhats_new_enabled = False\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "folder.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_download_folder_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_search_result(self):
        self.assertEqual(self.results["search"], {
            "visible": True, "files": 3, "folder button": True, "folder": True, "downloads": 3, "visible after": False,
            "note": "3 files added to Downloads", "note again": "Already in Downloads", "note after": False})

    def test_user_files(self):
        self.assertEqual(self.results["browse"], {"visible": True, "files": 1})

    def test_choose_files(self):
        """Files chosen, everything ticked, only some ticked, and whether they can be downloaded."""

        self.assertEqual(self.results["choose"], [
            ["waiting", True], ["waiting", False],
            [4, True, False, True], [0, False, False, False], [1, False, True, True], [4, True, False, True]])

    def test_folder_list(self):
        """The songs by number, with their titles; a folder with only some ticked; and folded."""

        first = ["Song 1", "1"], ["Song 2", "2"], ["Song 10", "10"]
        second = [["Second", "", True, False], *([*song, True] for song in first)]
        self.assertEqual(self.results["list"], [
            [["First", "", True, False], *([*song, True] for song in first), *second],
            [["First", "", False, True], [*first[0], False], [*first[1], False], [*first[2], True], *second],
            [["First", "", False, True], *second]])
        self.assertTrue(self.results["list is shorter"])
        self.assertTrue(self.results["list focus"], "The keyboard stays on the folder you fold")
        self.assertEqual(self.results["list names"], ["Download 2 folders", "Other name", True])

    def test_hovering_folders(self):
        self.assertIn("sd_chevron", self.results["hovered"])

    def test_automatic_message_archives_itself(self):
        self.assertEqual(self.results["conversations left"], ["recent"])

    def test_room_wall(self):
        """The state shown, the notes, whether it can be posted and whether there is one to delete."""

        self.assertEqual(self.results["wall"], [
            "Jazz", ["empty", 0, False, False], ["empty", 0, True, False], ["list", 1, False, True],
            ["list", 2, False, True], ["list", 1, False, False], [False, True]])
        self.assertEqual(self.results["wall sent"], [["Jazz", "Hello"], ["Jazz", ""]])

    def test_file_properties(self):
        self.assertEqual(self.results["properties"], [
            ["0.flac", False, False], ["2.flac", True, False], ["0.flac", False, False], ["1.flac", True, False],
            False,
            ["someone's program didn't say the quality, and the file isn't there to read it.",
             "It's no longer in its folder", True, False]])
