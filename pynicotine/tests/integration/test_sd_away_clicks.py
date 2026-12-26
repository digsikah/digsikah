# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipUnless
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_away_clicks_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipUnless(sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS"),
            reason="Moves the real pointer of Windows: only on GitHub's")
class AwayClicksTest(TestCase):
    """The "Away" switch can be clicked as many times as you want: its menu stays open until Esc. On Windows a click on
    a popover took the activation from the window, and the menu closed as if you had gone to another program."""

    def test_clicks(self):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        self.addCleanup(shutil.rmtree, DATA_FOLDER_PATH, ignore_errors=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'awaytest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 900\nheight = 600\nlanguage = 'en'\n"
                              "[souldigger]\nwhats_new_enabled = False\nwindow_size_set = True\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "clicks.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_away_clicks_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=60, check=False, cwd=REPO_PATH, env={**os.environ, "LANGUAGE": "en"})

        with open(output_path, encoding="utf-8") as file_handle:
            results = json.load(file_handle)

        clicked = ["away", "online"] * 3 + ["closed"]
        self.assertEqual(results, {"errors": [], "status bar": clicked, "avatar": clicked, "tray": clicked,
                                   "profile": [[True, False]] * 3})
