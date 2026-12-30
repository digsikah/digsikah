# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_gestures_data")
MUSIC_FOLDER_PATH = os.path.join(DATA_FOLDER_PATH, "music")
SONG_PATH = os.path.join(MUSIC_FOLDER_PATH, "1 - One.mp3")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class GesturesTest(TestCase):
    """A double click, Enter and the menu key do the same in every list, and the menus have the same order."""

    @classmethod
    def setUpClass(cls):

        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "gestures.json")
        os.makedirs(MUSIC_FOLDER_PATH, exist_ok=True)

        with open(SONG_PATH, "wb") as file_handle:
            file_handle.write(b"0123456789")

        os.makedirs(os.path.join(MUSIC_FOLDER_PATH, "Record"), exist_ok=True)
        shutil.copy(SONG_PATH, os.path.join(MUSIC_FOLDER_PATH, "Record"))

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'gesturestest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[transfers]\nshared = [('Music', {MUSIC_FOLDER_PATH!r})]\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_gestures_probe", output_path,
                        MUSIC_FOLDER_PATH, f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def get_shortcuts(self, name):
        return {item[0]: item[1] for item in self.results[name] if item != "-"}

    def assert_order(self, name, labels):

        found = [item[0] for item in self.results[name] if item != "-" and item[0] in labels]
        self.assertEqual(found, labels)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_a_song_of_yours_opens(self):
        """The same in the three lists, and the folder for what you don't have yet."""

        for name in ("download Finished", "upload Finished", "shares"):
            with self.subTest(name=name):
                self.assertEqual(self.results[f"{name} opened"], [SONG_PATH])

        self.assertEqual(self.results["download Paused opened"], ["folder"])

    def test_menus_say_what_enter_does(self):

        for name, open_file, open_folder in (
            ("download Finished menu", "Return", None), ("upload Finished menu", "Return", None),
            ("download Paused menu", None, "Return"),
            # On an album, Enter unfolds it
            ("download Finished album menu", None, None), ("upload Finished album menu", None, None)
        ):
            with self.subTest(name=name):
                shortcuts = self.get_shortcuts(name)
                self.assertEqual(shortcuts[next(label for label in shortcuts if label.startswith("_Open"))], open_file)
                self.assertEqual(shortcuts["Open folder"], open_folder)

    def test_show_in_shared_folders(self):
        """Chosen in its folder, and back returns to where you were. Nothing to show for what you don't share."""

        song = ["myshares", "Record", ["1 - One.mp3"]]

        for name in ("upload", "download"):
            with self.subTest(name=name):
                self.assertEqual(self.results[f"{name} show"], {
                    "shared": [True, song, f"{name}s"], "gone": [True, f"{name}s"], "outside": [False]})

        self.assertEqual(self.results["history show"], [
            ["Music\\Record\\1 - One.mp3", True], ["Old\\Record\\1 - One.mp3", False], song, ["history", True]])

    def test_go_to_album(self):
        """From what you downloaded to its page in your collection, and back. Not if it isn't there."""

        self.assertEqual(self.results["go to album"], {
            "downloads": ["album", True, "downloads", False, [False, True]],
            "history": ["album", True, "history"],
            "activity menu": [False, True],
            "activity": ["album", True, True]})

    def test_same_order(self):

        self.assert_order("download Finished menu", [
            "Open folder", "Go to album", "Show in Shared folders",
            "Tell me when it's unlocked", "Copy slsk:// link", "Properties"])
        self.assert_order("search menu", [
            "download_files", "Tell me when it's unlocked", "Copy slsk:// link", "Properties"])
        self.assertEqual(self.results["search menu"][-1], ["Properties", "<Alt>Return"])

    def test_menu_key(self):
        """Shift+F10 on a row of Shared folders opens the menu of the right click."""

        was_opened, items = self.results["shares key"]
        self.assertTrue(was_opened)
        self.assertEqual(items[0][1], "Return")
        self.assertIn(["Who has access…", None], items)

    def test_shared_folder_cells(self):
        """Ctrl or Shift + click never opens the access."""

        self.assertEqual(self.results["shares who"], [False, False, "access", True])

    def test_shared_folder_ticks(self):
        """A picked row has no tick; the ones you tick stay after a refresh, and the header takes them all away."""

        num_rows = self.results["shares rows"]
        self.assertEqual(self.results["shares ticks"], [
            [1, 0, "none"], [1, 1, "some"], [num_rows, num_rows, "all"], [num_rows, num_rows, "all"], [0, 0, "none"]])
        self.assertTrue(self.results["shares ticks kept"])

    def test_room_menu(self):
        """A room you're in has the same menu in the list of rooms as in the conversations."""

        self.assertEqual(len(self.results["room"]), 1)
        self.assertEqual(self.results["joined room"], self.results["conversation room"])

    def test_double_click_opens_someone(self):
        """In a narrow window one click shows them; beside the list, a double click writes to them."""

        self.assertEqual(self.results["discover"], [
            [False, ["someone"]], [True, ["shown in place of the list"]]])
