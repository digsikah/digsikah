# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_shortcuts_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ShortcutsTest(TestCase):
    """No keyboard shortcut closes Digsikah, whatever is on screen."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'keystest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n[souldigger]\nwhats_new_enabled = False\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "shortcuts.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_shortcuts_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_all_pressed(self):
        """Every page has its own, or the probe isn't looking at anything."""

        for name in ("search", "downloads", "uploads", "shares", "folders", "chat", "room"):
            self.assertTrue(self.results["pressed"].get(name), name)

    def test_start_pages(self):
        """F6 and Ctrl+W were pressed on both. What they do there is in test_no_error."""

        self.assertEqual(self.results["starts"], {"search": True, "users": True})

    def test_only_what_is_on_screen_closes(self):
        """Ctrl+W on Settings closed the search underneath, without anyone seeing it."""

        self.assertEqual(self.results["covered"], [1, 1, 0])

    def test_settings_keep_the_focus(self):
        """Each time Settings opened, the focus went one control further, until the page scrolled by itself."""

        self.assertEqual(self.results["reopened"], [True, True, True])

    def test_no_inspector(self):
        """Ctrl+Shift+I and Ctrl+Shift+D would open a window for developers, in English, that can close Digsikah."""

        self.assertEqual(self.results["inspector"], [])

    def test_areas(self):
        """The bar of the page (0) and its content (1), in turns. With nothing in the content, it stays in the bar."""

        self.assertEqual(self.results["areas"]["search"], [0, 0, 0])

        for name in ("chat", "shares"):
            self.assertEqual(self.results["areas"][name], [0, 1, 0], name)

        self.assertEqual(self.results["areas"]["uploads"][0], 0)
        self.assertNotIn(None, self.results["areas"]["uploads"])

    def test_text_is_not_selected(self):
        """Tab passes by a text that can be copied without selecting it."""

        self.assertFalse(self.results["selected"])
