# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_social_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))

CHAT, PERSON = ["user", "someone"], ["person", "other"]
FOLLOWING, DISCOVER, ROOMS = ["nav", "following"], ["nav", "discover"], ["nav", "rooms"]

# (the view chosen in the first row, whether the list of conversations shows, the ← to it, what is open)
WIDE = {
    "start": [["chats"], True, False, CHAT],
    "following": [["following"], False, False, FOLLOWING],
    "following-again": [["following"], False, False, FOLLOWING],
    "following-search": [["following"], True, False, FOLLOWING],
    "following-search-cleared": [["following"], False, False, FOLLOWING],
    "discover": [["discover"], False, False, DISCOVER],
    "rooms": [["rooms"], False, False, ROOMS],
    "back-to-chat": [["chats"], True, False, CHAT],
    "person": [["chats"], True, False, PERSON],
    "rooms-from-person": [["rooms"], False, False, ROOMS],
    "back-to-person": [["chats"], True, False, PERSON]
}
# In a narrow window the list and what's open take turns, and Conversations opens the list
NARROW = {
    **WIDE,
    "start": [["chats"], False, True, CHAT],
    "following-search": [["following"], False, False, FOLLOWING],
    "person": [["chats"], False, True, PERSON]
}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SocialTest(TestCase):
    """The views of Social: one always chosen, the list only in Conversations, and back to what you had open."""

    def tearDown(self):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def _get_results(self, width):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "social.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'socialtest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[ui]\nwidth = {width}\nheight = 720\n[souldigger]\nwindow_size_set = True\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_social_probe", output_path,
                        f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            return json.load(file_handle)

    def test_wide_window(self):
        self.assertEqual(self._get_results(1366), WIDE)

    def test_narrow_window(self):
        self.assertEqual(self._get_results(760), NARROW)
