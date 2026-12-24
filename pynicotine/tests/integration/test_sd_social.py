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

CHAT, PERSON = ["user", "someone"], ["user", "other"]
DISCOVER, ROOMS = ["nav", "discover"], ["nav", "rooms"]

USERS_FIELD, ROOMS_FIELD, BANNED_FIELD = ["users", ""], ["rooms", ""], ["banned", ""]

# (the view chosen in the first row, whether the list of users shows, the ← to it, what is open, the list with the
# search field on top and its text). The field is empty again in each list, and Discover has none
WIDE = {
    "start": [["users"], True, False, CHAT, USERS_FIELD],
    # The menu key opens the menu of a conversation, which has no button of its own
    "row-menu": [True, 0],
    "discover": [["discover"], False, False, DISCOVER, None],
    "discover-again": [["discover"], False, False, DISCOVER, None],
    "rooms": [["rooms"], False, False, ROOMS, ROOMS_FIELD],
    "rooms-search": [["rooms"], False, False, ROOMS, ["rooms", "jazz"]],
    "back-to-chat": [["users"], True, False, CHAT, USERS_FIELD],
    "person": [["users"], True, False, PERSON, USERS_FIELD],
    # Whether the card has the whole width, and the conversations with something new
    "card-at-full-width": [True, 0],
    "message-while-hidden": [True, 1],
    "chat-again": [False, 0],
    "rooms-from-person": [["rooms"], False, False, ROOMS, ROOMS_FIELD],
    "back-to-person": [["users"], True, False, PERSON, USERS_FIELD],
    "banned": [["users"], False, False, ["nav", "banned"], BANNED_FIELD],
    "back-from-banned": [["users"], True, False, PERSON, USERS_FIELD]
}
# In a narrow window the list and what's open take turns, and Users opens the list
NARROW = {
    **WIDE,
    "start": [["users"], False, True, CHAT, None],
    "person": [["users"], False, True, PERSON, None]
}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SocialTest(TestCase):
    """The views of Social: one always chosen, the list only in Users, and back to what you had open."""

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
