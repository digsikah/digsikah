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
    # The list of people, the chosen one and ←
    "discover-person": [True, True, False],
    "discover-list": [True, True, False],
    "rooms": [["rooms"], False, False, ROOMS, ROOMS_FIELD],
    "rooms-search": [["rooms"], False, False, ROOMS, ["rooms", "jazz"]],
    "back-to-chat": [["users"], True, False, CHAT, USERS_FIELD],
    "person": [["users"], True, False, PERSON, USERS_FIELD],
    # Whether the name in the header is a link to the card and ··· › Profile can be chosen: not with the card beside it
    "name-link": [False, False],
    # Whether the card has the whole width, and the conversations with something new
    "name-clicked": [False, 0],
    "card-at-full-width": [True, 0],
    "message-while-hidden": [True, 1],
    "chat-again": [False, 0],
    "rooms-from-person": [["rooms"], False, False, ROOMS, ROOMS_FIELD],
    "back-to-person": [["users"], True, False, PERSON, USERS_FIELD],
    "banned": [["users"], False, False, ["nav", "banned"], BANNED_FIELD],
    "banned-person": [True, True, False],
    "banned-list": [True, True, False],
    "back-from-banned": [["users"], True, False, PERSON, USERS_FIELD],
    # Whether the songs show beside the list and the person, and whether the window keeps the width it was given
    "three-columns": [True, False],
    "narrower-elsewhere": [True, True],
    "discover-in-a-narrower-window": [False, True],
    # Their profile, asked for as soon as you connect
    "log-in": True,
    # It says they're offline even while you are in the note, and the server's 0 files aren't an answer
    "offline-in-the-note": [True, False],
    # The answer in the list, without the quote
    "reply": "You: yes, música",
    "find-without-accents": ["someone"],
    # Part of a name goes to the first room found, without creating one with what you wrote
    "return-part-of-a-name": [[], "jazz fusion"],
    "return-another-case": ["Jazz"],
    # The people of the room that show and the ones left out; nobody once you're not connected
    "hidden-people": [["laia"], ["pol"]],
    # Banned: grey with the ⊘ on the picture and the words under the name, and ⊘ in the room; and back
    "ban": [True] * 8,
    "no-ban": [False] * 8,
    # Conversations and Following: the list, who's in it, and whether nobody is open because who was isn't in it
    "following": ["following", ["friend", "other"], True],
    "pick-in-following": ["following", ["friend", "other"], False],
    "conversations": ["chats", ["someone", "other"], False],
    "someone-new": ["chats", ["stranger", "someone", "other"], False],
    "someone-you-follow": ["following", ["friend", "other"], False],
    # Each one once
    "search-in-both": ["friend", "other", "someone"],
    "leave-the-search": ["chats", ["someone", "other"], False, ""],
    "hidden-people-offline": [[], []]
}
# In a narrow window the list and what's open take turns, and Users opens the list
NARROW = {
    **WIDE,
    "start": [["users"], False, True, CHAT, None],
    "person": [["users"], False, True, PERSON, None],
    "name-link": [True, True],
    "name-clicked": [True, 0],
    "discover-person": [False, True, True],
    "discover-list": [True, False, False],
    "banned-person": [False, True, True],
    "banned-list": [True, False, False]
}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SocialTest(TestCase):
    """The views of Social: one always chosen, the list only in Users, and back to what you had open."""

    def tearDown(self):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def _get_results(self, width, height=720, scale="1"):
        """What each step shows, and the smallest window (width, height) that holds them all"""

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "social.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'socialtest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[ui]\nwidth = {width}\nheight = {height}\n[souldigger]\nwindow_size_set = True\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_social_probe", output_path,
                        f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH, env={**os.environ, "SOULDIGGER_UI_SCALE": scale})

        with open(output_path, encoding="utf-8") as file_handle:
            results = json.load(file_handle)

        # They only prepare the next ones
        for name in ("show-someone", "list-rooms"):
            del results[name]

        return results, results.pop("minimum")

    def test_wide_window(self):
        results, _minimum = self._get_results(1366)
        self.assertEqual(results, WIDE)

    def test_narrow_window(self):
        results, minimum = self._get_results(760)
        self.assertEqual(results, NARROW)
        self.assertLessEqual(minimum[0], 700)

    def test_small_screen_at_125(self):
        """A 1366×768 screen at 125 %, without the taskbar"""

        _results, minimum = self._get_results(1366, height=708, scale="1.25")
        self.assertLessEqual(minimum[0], 1366)
        self.assertLessEqual(minimum[1], 708)
