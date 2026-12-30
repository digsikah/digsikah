# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_collection_keys_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class CollectionKeysTest(TestCase):
    """You can go over "Your collection" with the keyboard, and all its menus open."""

    maxDiff = None

    def tearDown(self):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_keyboard_and_menus(self):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "keys.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'collectiontest'\npassw = 'x'\nauto_connect_startup = False\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_collection_keys_probe", output_path,
                        f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=90, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            results = json.load(file_handle)

        self.assertEqual(results, {
            # The first one, Page Down, End, Page Up and Home
            "steps": [True] * 5, "opened": "album", "search_in_album": False, "is_back": True,
            "search": [True, True], "found": [True, 0], "not_found": True,
            "is_same_decade": [True, False, True],
            "tab": [True, 0], "next_tab": [True, "albums", "artists", "albums", True, "albums"],
            "letters": [False, True], "suggested": "album", "num_suggested": True,
            "genre": [True, True],
            "menus": {
                "pile": ["play-pile", "shuffle-pile"], "song": ["play", "favorite", "lists", "|", "artist", "show"],
                "found_song": ["play", "favorite", "lists", "|", "artist", "album", "show"],
                "album": ["play-album", "lists", "|", "artist", "show"],
                "big_cover": ["play-album", "lists", "|", "artist", "show", "|", "embed-cover"],
                "album_of_artist": ["play-album", "lists", "|", "show"]},
            "arrows": [True, False], "space": [True, 0],
            # On a song it stays, and where there's nothing it goes
            "empty_click": {"album": [True, True], "artist": [True, True], "loose": [True, True]}})
