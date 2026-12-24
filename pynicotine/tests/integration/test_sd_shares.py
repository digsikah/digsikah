# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_shares_data")
MUSIC_FOLDER_PATH = os.path.join(DATA_FOLDER_PATH, "music")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SharesTest(TestCase):
    """The views of Shared folders, and the groups inside Users."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(os.path.join(MUSIC_FOLDER_PATH, "Locked"), exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'sharestest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[transfers]\nshared = [('Music', {MUSIC_FOLDER_PATH!r})]\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "shares.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_shares_probe", output_path,
                        MUSIC_FOLDER_PATH, f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_one_view_is_always_chosen(self):
        """A click on the chosen view leaves it chosen, and the tree and its field are only in Folders."""

        self.assertNotIn("error", self.results)
        self.assertEqual(self.results["views"], [
            [["requests"], False, False], [["people"], False, False], [["people"], False, False],
            [["files"], True, True]])

    def test_search_shortcut_goes_to_folders(self):
        self.assertEqual(self.results["search"], [["files"], True, True])

    def test_groups_are_in_users(self):

        self.assertFalse(self.results["no-groups"])
        self.assertEqual(self.results["new"], [["people"], True, True, ["Friends", [], 0]])
        self.assertEqual(self.results["filled"], [["Close friends", ["someone"], 1], True])
        self.assertEqual(self.results["emptied"], ["Close friends", [], 0])

    def test_a_user_or_a_group_is_chosen_never_both(self):

        self.assertEqual(self.results["user-chosen"], [False, True])
        self.assertEqual(self.results["group-chosen"], [["people"], True, True])
