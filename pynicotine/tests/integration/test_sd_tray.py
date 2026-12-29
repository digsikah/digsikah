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
        self.assertEqual(self.results["online"], menu("Away", "Disconnect"))
        self.assertEqual(self.results["away"], menu("✓ Away", "Disconnect"))

    def test_settings_shows_the_window(self):
        self.assertTrue(self.results["hidden"])
        self.assertEqual(self.results["settings"], [True, "settings"])

    def test_quitting_with_the_window_hidden(self):
        """It asks if somebody is downloading from you, unless you chose "Close anyway"."""

        asked = "asked over the window"
        self.assertEqual(self.results["quitting"], {
            "nobody": ["quit", False], "anyway": ["quit", False], "cancel": [asked, False],
            "escape": [asked, False], "quit": [asked, "quit"],
            "wait": [asked, "wait", False], "stay": [asked, False]
        })

    def test_quitting_twice_asks_once(self):
        self.assertEqual(self.results["questions"], 1)
        self.assertEqual(self.results["questions_after"], [0, True])

    def test_own_menu(self):
        """The one Digsikah draws on Windows says the same, and closes before doing what you chose."""

        for status in ("offline", "online", "away"):
            self.assertEqual(self.results[f"own_{status}"], self.results[status])

        self.assertEqual(self.results["own_offline_chosen"], [
            ["on_window_hide_unhide", False], ["on_connect", False], ["on_quit_request", False]])
        self.assertEqual(self.results["own_online_chosen"], [
            ["on_window_hide_unhide", False], ["on_disconnect", False], ["on_quit_request", False]])

    def test_away_switch(self):
        """The row stays there, the menu open, and the three menus say the same."""

        self.assertEqual(self.results["away_switch"], [
            ["away", True, [True, True, True]], ["online", True, [False, False, False]]])

    def test_own_menu_keys(self):
        self.assertEqual(self.results["own_keys"], [0, 1, 3, 0, 3, 0])
        self.assertFalse(self.results["own_escape"])

    def test_own_menu_position(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdtraymenu import menu_position  # pylint: disable=import-outside-toplevel

        def position(point, work_area):
            return menu_position(point, 285, 232, work_area, 12)

        # Taskbar at the bottom: above the click, inside the screen
        self.assertEqual(position((2000, 1200), (0, 0, 2560, 1380)), (2000, 968))
        self.assertEqual(position((2500, 1420), (0, 0, 2560, 1380)), (2263, 1136))
        # At the top: under it
        self.assertEqual(position((2000, 20), (0, 60, 2560, 1440)), (2000, 72))
        # A second screen on the left
        self.assertEqual(position((-1900, 1060), (-1920, 0, 0, 1020)), (-1900, 776))

    def test_dot(self):
        """The dot of the icon is there exactly when Social has something to read, also with what you closed."""

        nothing, private, mention = [False, 0, 0], [True, 1, 0], [True, 0, 1]
        self.assertEqual(self.results["dot"], {
            "nothing": nothing,
            "ordinary message in a room": nothing,
            "mention in a room": mention,
            "room opened": nothing,
            "room closed without reading it": nothing,
            "mention in the feed of all rooms": mention,
            "feed opened": nothing,
            "private message": private,
            "conversation opened": nothing,
            "message in the open conversation": nothing,
            "conversation closed without reading it": nothing,
            "message with the window in the tray": private,
            "window back": nothing,
            "window back in another conversation": private,
            "the one with the message opened": nothing
        })
