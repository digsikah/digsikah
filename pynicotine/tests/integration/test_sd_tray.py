# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_tray_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class TrayTest(TestCase):
    """The menu of the tray icon says your status, and Settings opens even with the window in the tray."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'traytest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\nlanguage = 'en'\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "tray.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_tray_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=60, check=False, cwd=REPO_PATH, env={**os.environ, "LANGUAGE": "en"})

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_menu(self):

        def menu(*status):
            return ["Hide Digsikah", "-", *status, "-", "Quit Digsikah"]

        self.assertEqual(self.results["offline"], menu("Connect"))
        self.assertEqual(self.results["online"], menu("✓ Connected", "Away", "Disconnect"))
        self.assertEqual(self.results["away"], menu("Connected", "✓ Away", "Disconnect"))
        self.assertEqual(self.results["back_online"], self.results["online"])

    def test_choosing_a_status(self):
        """The one you already have does nothing."""

        self.assertEqual(self.results["same_status"], [])
        self.assertEqual(self.results["chosen"], [[True, True], [False, True]])

    def test_settings_shows_the_window(self):
        self.assertTrue(self.results["hidden"])
        self.assertEqual(self.results["settings"], [True, "settings"])
