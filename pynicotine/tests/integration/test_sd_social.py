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

CHAT, OTHER_CHAT = ["user", "someone"], ["user", "other"]
FOLLOWING, DISCOVER, ROOMS = ["nav", "following"], ["nav", "discover"], ["nav", "rooms"]

CHATS_FIELD, FOLLOWING_FIELD, ROOMS_FIELD = ["users", ""], ["following", ""], ["rooms", ""]

# (the part chosen in the first row, whether the list of conversations shows, the ← to it, what is open, the list with
# the search field on top and its text). The field is empty again in each list, and Discover has none
WIDE = {
    # Nobody written with before
    "on-start": None,
    "unread-on-start": {},
    "requests-on-start": [],
    "start": [["chat"], True, False, CHAT, CHATS_FIELD],
    # The menu key opens the menu of a conversation, which has no button of its own
    "row-menu": [True, 0],
    "discover": [["users"], False, False, DISCOVER, None],
    "discover-again": [["users"], False, False, DISCOVER, None],
    "chat-from-discover": [["chat"], True, False, ["user", "someone"], ["users", ""]],
    "users-where-you-left": [["users"], False, False, DISCOVER, None],
    "users-to-following": [["users"], False, False, ["nav", "following"], ["following", ""]],
    # The list of people, the chosen one and ←
    "discover-person": [True, True, False],
    "back-to-discover-person": [True, True, False],
    "discover-list": [True, True, False],
    "rooms": [["chat"], False, False, ROOMS, ROOMS_FIELD],
    "rooms-search": [["chat"], False, False, ROOMS, ["rooms", "jazz"]],
    "back-to-chat": [["chat"], True, False, CHAT, CHATS_FIELD],
    # Someone's profile opens in Following, and their folders in the same place
    "person": [["users"], False, False, FOLLOWING, FOLLOWING_FIELD],
    "folders": [["users"], False, False, FOLLOWING, FOLLOWING_FIELD],
    # The conversations with something new
    "message-while-hidden": 1,
    # Its number is in one place: the next click on the way to it
    "news-from-another-section": ["tab"],
    "news-from-rooms": ["view"],
    "news-in-sight": ["other"],
    "news-filtered-out": ["view"],
    "news-back-in-sight": ["other"],
    "message-read": 0,
    # Whose conversations show, which ones say you haven't answered, and the chips; until you say it needs no answer.
    # You opened someone's and never wrote: it isn't a conversation, and it's gone once you leave it
    "unanswered": [["other"], ["other"], True, "all"],
    "only-unanswered": [["other"], ["other"], True, "unanswered"],
    "no-reply-needed": [["other"], [], False, "all"],
    "needs-it-again": [["other"], ["other"], True, "all"],
    "answered": [["other"], [], False, "all"],
    # Each part opens in the view where you left it
    "rooms-from-chat": [["chat"], False, False, ROOMS, ROOMS_FIELD],
    "users-part": [["users"], False, False, FOLLOWING, FOLLOWING_FIELD],
    "chat-part": [["chat"], False, False, ROOMS, ROOMS_FIELD],
    "chats-from-rooms": [["chat"], True, False, OTHER_CHAT, CHATS_FIELD],
    # The title of the page you get to: chosen, with its grey on the way from the one you left, as the icon of
    # its button
    "title-slides": [["rooms", True, True, True], ["chats", True, True, True]],
    "banned": [["users"], False, False, ["nav", "banned"], ["banned", ""]],
    "banned-person": [True, True, False],
    "banned-list": [True, True, False],
    "back-from-banned": [["users"], False, False, FOLLOWING, FOLLOWING_FIELD],
    # Whether the songs show beside the list and the person, and whether the window keeps the width it was given
    # The line between them goes from the header, 48 px and its line, to the edge
    "three-columns": [True, False, [49, 0]],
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
    # The people of the room that show and the ones left out; nobody once you're not connected. And what the row of the
    # room says as soon as you're in it: not that you're still entering
    "hidden-people": [["laia"], ["pol"], "3 users"],
    # The flag before each name, and sorted by country: France, Spain and who we don't know
    "room-flags": [True, False,
                   {"laia": "nplus-flag-fr", "pol": "nplus-flag-es", "nowhere": "nplus-flag-xx"},
                   ["laia", "pol", "nowhere"]],
    # A country without anybody left stays in the list until GTK has finished with what you chose instead
    # The filter is only an icon with everyone in sight, and tinted with someone chosen
    "room-choice": [True, True, True, True],
    # Banned: grey with the ⊘ on the picture and the words under the name, and ⊘ in the room; and back
    "ban": [True] * 8,
    "no-ban": [False] * 8,
    # Following: the list, who's in it and who is open. Someone you don't follow is open without being in it
    "following": ["following", ["friend", "other"], "someone"],
    "pick-in-following": ["following", ["friend", "other"], "friend"],
    # A 1366 px window has no room for the column of who they are
    "who-in-the-header": [True, False, "friend", True],
    "users-like-you": [True, False, True, "discover", "following"],
    "only-lossless": [["Flac", "Mostly", "Mp3"], "3 albums", ["Flac", "Mostly"], "2 of 3 albums", True,
                      True, "2 of 3", "", [], True, ["Mp3"]],
    # The mixed folder is one, and its book shows with the chip; without it, the text that isn't locked too
    "only-locked": [False, "Locked · 1", 3, ["Open", "Rare"], ["Rare"], "1 of 2 albums",
                    "3 locked files", "Music\\Mixed", ["b.pdf", "book.pdf"], ["b.pdf", "book.pdf", "open.txt"],
                    False, ["open.txt"], False, False, ["Open"]],
    # Coming back leaves the rows of their folders and doesn't look at them yet; a refresh leaves them too, and only
    # turns on the button you had clicked; with a new list, new rows
    "kept-folders": [True, False, True, True, 3, False],
    "someone-new": ["following", ["friend", "other"], "stranger"],
    "follow-who-is-open": [True, [["friend", "other", "stranger"], "stranger", "stranger"],
                           [["friend", "other"], None, "stranger"]],
    "someone-you-follow": ["following", ["friend", "other"], "friend"],
    # Before their list comes: who, their albums, and the folder that Folders will open
    "from-a-download": ["downloader", "albums", ["Someone - Record"], "Music\\Someone - Record\\"],
    "back-to-who-you-follow": ["following", ["friend", "other"], "friend"],
    # The record open in Following, the folder that opens, their list and the half of the selector; and no record when
    # it's not among what they share any more
    "folders-of-a-record": ["Music\\Someone - Record", "Music\\Someone - Record",
                            ["Music\\Other", "Music\\Someone - Record"], "folders", None],
    # The button over the files says what it downloads. At the top of the list there's none
    "download-button": ["Download the folder", "Download the song", "Download the 2 selected",
                        "Download the selection", "Download the folder", "Request access", None,
                        # [accent, can be clicked]: files to get, a folder of folders, an empty one, all yours
                        [True, True], [False, True], [False, False], [False, True]],
    "back-from-folders": "albums",
    # What was asked for: nothing, with the list that Users like you had; once for someone new; again to refresh; and
    # again when what there was is the saved copy
    "requested-lists": [["Music\\Someone - Record"], ["unknown"], "Receiving unknown's list…",
                        ["unknown", "known"], ["known"]],
    # Only whom you've written with; a search finds whom you follow too, each one once
    "conversations": ["chats", ["someone", "other"], "someone"],
    "search-in-both": ["friend", "other", "someone"],
    "leave-the-search": ["chats", ["someone", "other"], "someone", ""],
    # Nobody has answered what the program sent by itself, with its prefix or as people who don't share get it: a
    # search finds them, and an answer makes it a conversation
    "automatic-messages": ["chats", ["someone", "other"], "someone"],
    "find-automatic-messages": ["locked", "taker"],
    "answer-to-an-automatic-message": ["chats", ["taker", "someone", "other"], "someone"],
    "hidden-people-offline": [[], [], "3 users"]
}
# In a narrow window the list and what's open take turns, and choosing a view opens its list
NARROW = {
    **WIDE,
    "start": [["chat"], False, True, CHAT, None],
    "person": [["users"], False, True, FOLLOWING, None],
    "folders": [["users"], False, True, FOLLOWING, None],
    "discover-person": [False, True, True],
    "back-to-discover-person": [False, True, True],
    "discover-list": [True, False, False],
    "banned-person": [False, True, True],
    "banned-list": [True, False, False]
}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SocialTest(TestCase):
    maxDiff = None
    """The parts of Social and their views: one always chosen, each with its list, and back to what you had open."""

    def tearDown(self):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def _get_results(self, width, height=720, scale="1", more_config=""):
        """What each step shows, and the smallest window (width, height) that holds them all"""

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "social.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'socialtest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[ui]\nwidth = {width}\nheight = {height}\n"
                              f"[souldigger]\nwindow_size_set = True\n{more_config}")

        process = subprocess.run(
            [sys.executable, "-m", "pynicotine.tests.integration.sd_social_probe", output_path,
             f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
            timeout=120, check=False, cwd=REPO_PATH, env={**os.environ, "SOULDIGGER_UI_SCALE": scale})
        self.assertEqual(process.returncode, 0, "The program closed by itself (-11 is a segmentation fault)")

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

        results, minimum = self._get_results(
            1366, height=708, scale="1.25",
            more_config="last_chat = middle\nunread_chats = {'last': 2}\nchat_requests = ['last']\n"
                        "[privatechat]\nusers = ['first', 'middle', 'last']\n")
        self.assertLessEqual(minimum[0], 1366)
        self.assertLessEqual(minimum[1], 708)
        # Chat opens the last conversation you had open
        self.assertEqual(results["on-start"], "middle")
        # And what you hadn't seen when you closed the program is still new, and a request still a request
        self.assertEqual(results["unread-on-start"], {"last": 2})
        self.assertEqual(results["requests-on-start"], ["last"])
