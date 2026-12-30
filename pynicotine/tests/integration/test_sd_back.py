# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_back_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))

# Where each step of each jump ends (sd_back_probe.py): the place, and how many places are behind it
EXPECTED = {
    "settings-privacy-your-profile": [
        ["main", "downloads", 0], ["settings", "privacy", 1], ["own-profile", "profile", "", 2],
        ["settings", "privacy", 1], ["main", "downloads", 0]],
    "search-help": [
        ["main", "search", "searches", 0], ["help", "search", 1], ["main", "search", "searches", 0]],
    "settings-search-esc": [
        ["main", "downloads", 0], ["settings", "privacy", 1], ["settings", "privacy", 1], ["settings", "privacy", 1],
        ["main", "downloads", 0]],
    "settings-privacy-help": [
        ["main", "downloads", 0], ["settings", "privacy", 1], ["help", "privacy", 2],
        ["settings", "privacy", 1], ["main", "downloads", 0]],
    "settings-shares-my-shares": [
        ["main", "downloads", 0], ["settings", "shares", 1], ["main", "myshares", "files", 2],
        ["settings", "shares", 1], ["main", "downloads", 0]],
    "settings-esc": [
        ["main", "search", "searches", 0], ["settings", "privacy", 1], ["main", "search", "searches", 0]],
    "search-someones-profile": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "following", "someone", 1],
        ["main", "search", "searches", 0]],
    "chat-your-history": [
        # History › your profile first, then the chat
        ["main", "private", "someone", 0], ["own-profile", "history", "", 1], ["own-profile", "profile", "", 1],
        ["main", "private", "someone", 0]],
    "transfers-history": [
        ["main", "uploads", 0], ["own-profile", "history", "", 1], "up", ["own-profile", "history", "", 1],
        ["main", "uploads", 0], ["main", "downloads", 0], ["own-profile", "history", "", 1], "down",
        ["own-profile", "history", "", 1], ["own-profile", "profile", "", 1], ["main", "downloads", 0]],
    "someones-profile-history-between-you": [
        ["main", "userbrowse", "following", "someone", 0], ["main", "userbrowse", "following", "someone", 0],
        ["own-profile", "history", "someone", 1], ["main", "userbrowse", "following", "someone", 0]],
    # A section: nothing behind it, the tab comes back to the album you left open and, from inside, goes to all of it
    "collection-tab": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 0], ["own-profile", "collection", "", 0],
        ["own-profile", "collection", "", 0], ["own-profile", "album", "", 0], ["own-profile", "collection", "", 0],
        ["own-profile", "album", "", 0], ["main", "search", "searches", 0], ["own-profile", "album", "", 0],
        ["own-profile", "collection", "", 1], "collection", ["own-profile", "collection", "", 1],
        ["settings", "privacy", 2], ["own-profile", "collection", "", 1]],
    # The tab where you already are: the first screen of the section, and back to what was open
    "start-transfers": [
        ["main", "search", "searches", 0], ["main", "uploads", 0], ["main", "downloads", 1],
        ["main", "downloads", 1], ["main", "uploads", 0]],
    "start-social": [
        ["main", "downloads", 0], ["main", "userbrowse", "following", "someone", 1],
        ["main", "private", "someone", 1], "social", ["main", "private", "someone", 1],
        ["main", "userbrowse", "following", "someone", 0], ["main", "private", "someone", 1],
        ["main", "userbrowse", "following", "someone", 0]],
    "start-collection": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 0], ["own-profile", "album", "", 0],
        ["own-profile", "collection", "", 1], ["own-profile", "album", "", 0], "one",
        ["own-profile", "album", "", 0], ["own-profile", "collection", "", 1], ["main", "search", "searches", 0]],
    # Tab, search, is it scrolled, and what the back button says
    "start-collection-steps": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 0], ["own-profile", "collection", "", 0],
        ["own-profile", "collection", "", 0], ["own-profile", "album", "", 0],
        ["own-profile", "collection", "", 1],
        ["songs", "", True, "Back to one (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 2],
        ["songs", "", False, "Back (Alt+Left)"], ["own-profile", "collection", "", 2],
        ["own-profile", "collection", "", 2],
        ["albums", "", False, "Back to Songs (Alt+Left)"], ["own-profile", "collection", "", 2],
        ["own-profile", "collection", "", 2],
        ["albums", "", False, "Back to Songs (Alt+Left)"], ["own-profile", "collection", "", 2],
        ["own-profile", "collection", "", 1],
        ["songs", "", True, "Back to one (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "album", "", 0],
        ["songs", "", True, "Back to Your collection (Esc)"], ["own-profile", "album", "", 0]],
    "start-collection-search": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 0], ["own-profile", "collection", "", 0],
        ["all", "song 1", False, None], ["own-profile", "collection", "", 0],
        ["own-profile", "collection", "", 1],
        ["albums", "", False, "Back to “song 1” (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 0],
        ["all", "song 1", False, None], ["own-profile", "collection", "", 0]],
    # Tab, whether the pictures are being reviewed, and what the back button says
    "review-pictures": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 0], ["own-profile", "collection", "", 0],
        ["own-profile", "collection", "", 1], ["own-profile", "collection", "", 1],
        ["artists", False, "Back to Songs (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 1], ["artists", True, "Back to Artists (Esc)"],
        ["own-profile", "collection", "", 1], ["own-profile", "collection", "", 1],
        ["artists", False, "Back to Songs (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 1], ["artists", True, "Back to Artists (Esc)"],
        ["own-profile", "collection", "", 1], ["own-profile", "collection", "", 1],
        ["artists", False, "Back to Songs (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 1], ["own-profile", "collection", "", 2],
        ["albums", False, "Back to Artists (Alt+Left)"], ["own-profile", "collection", "", 2],
        ["own-profile", "collection", "", 1], ["artists", True, "Back to Artists (Esc)"],
        ["own-profile", "collection", "", 1], ["own-profile", "collection", "", 1],
        ["artists", False, "Back to Songs (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 0], ["songs", False, None], ["own-profile", "collection", "", 0],
        ["own-profile", "collection", "", 0]],
    "start-collection-only-songs": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 0], ["own-profile", "collection", "", 0],
        ["artists", "", False, None], ["own-profile", "collection", "", 0],
        ["own-profile", "collection", "", 1],
        ["songs", "", False, "Back to Artists (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 1],
        ["songs", "", False, "Back to Artists (Alt+Left)"], ["own-profile", "collection", "", 1],
        ["own-profile", "collection", "", 1]],
    "page-turns": [
        ["main", "downloads", 0], [1, 0], ["main", "uploads", 0], [-1, 0], ["main", "downloads", 0],
        [1, 0], ["own-profile", "collection", "", 0],
        [1, 0], ["settings", "privacy", 1], [-1, 0], ["own-profile", "collection", "", 0],
        ["own-profile", "album", "", 0], [-1, 0], ["main", "search", "searches", 0],
        [1, 0], ["settings", "privacy", 1], ["own-profile", "profile", "", 2],
        [-1, 0], ["own-profile", "collection", "", 2], [1, 0], ["own-profile", "profile", "", 3]],
    "your-profile-from-collection": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 0], ["own-profile", "album", "", 0],
        ["own-profile", "profile", "", 1], ["own-profile", "album", "", 0], ["own-profile", "profile", "", 1],
        ["own-profile", "album", "", 0], ["own-profile", "stats", "", 1], ["own-profile", "profile", "", 1],
        ["own-profile", "album", "", 0], "one", ["own-profile", "album", "", 0],
        ["own-profile", "collection", "", 0]],
    "collection-from-your-profile": [
        ["main", "downloads", 0], ["own-profile", "profile", "", 1], ["own-profile", "collection", "", 1],
        "collection", ["own-profile", "collection", "", 1], ["own-profile", "profile", "", 1],
        ["main", "downloads", 0]],
    "your-profile-wishes": [
        ["main", "downloads", 0], ["own-profile", "stats", "", 1], ["main", "search", "searches", 2],
        ["own-profile", "stats", "", 1], ["own-profile", "profile", "", 1]],
    "someones-folders-search": [
        # Their folders are in the same place as their profile: nothing to go back to between the two
        ["main", "userbrowse", "following", "someone", 0], ["main", "userbrowse", "folders", "someone", 0],
        ["main", "search", "searches", 1], ["main", "userbrowse", "folders", "someone", 0]],
    "shares-access-search": [
        ["main", "myshares", "files", 0], ["main", "myshares", ["locked", ["person", "someone"]], 0],
        ["main", "search", "searches", 1], ["main", "myshares", ["locked", ["person", "someone"]], 0]],
    "esc-writing": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "following", "someone", 1], True,
        ["main", "userbrowse", "following", "someone", 1], True, ["main", "userbrowse", "following", "someone", 1]],
    # Esc closes what is on top and stays in the section; back still goes where you were
    "esc-downloads-uploads": [
        ["main", "uploads", 0], ["main", "downloads", 1], ["main", "downloads", 1], ["main", "uploads", 0]],
    "selector-slides": [
        ["main", "downloads", 0], True, ["main", "uploads", 1], True, ["main", "downloads", 0],
        ["settings", "privacy", 1], False, ["main", "uploads", 2], ["main", "private", "someone", 0],
        True, ["main", "chatrooms", 1], False, ["main", "downloads", 2]],
    "esc-someones-folders": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "folders", "someone", 1],
        ["main", "userbrowse", "folders", "someone", 1], ["main", "userbrowse", "folders", "someone", 1],
        ["main", "search", "searches", 0]],
    "esc-shares-from-downloads": [
        ["main", "downloads", 0], ["main", "myshares", ["locked", ["person", "someone"]], 1],
        ["main", "myshares", "locked", 1], ["main", "myshares", "locked", 1], ["main", "downloads", 0]],
    "bell-from-settings": [
        ["main", "search", "searches", 0], ["settings", "notifications", 1], ["main", "downloads", 2],
        ["settings", "notifications", 1], ["main", "search", "searches", 0]],
    "help-from-your-profile": [
        ["main", "chatrooms", 0], ["own-profile", "profile", "", 1], ["help", "privacy", 2],
        ["own-profile", "profile", "", 1], ["main", "chatrooms", 0]],
    "discover-someone": [
        # Someone's profile opens in Following
        ["main", "userbrowse", "following", "someone", 0], ["main", "userbrowse", "discover", None, 1],
        ["main", "userbrowse", "following", "someone", 2], ["main", "userbrowse", "discover", None, 1]],
    "someone-someone-else": [
        ["main", "userbrowse", "discover", None, 0], ["main", "private", "someone", 1],
        ["main", "userbrowse", "following", "someone", 2], ["main", "userbrowse", "following", "other", 3],
        ["main", "userbrowse", "following", "someone", 2], ["main", "userbrowse", "following", "other", 3],
        ["main", "userbrowse", "following", "someone", 2]],
    "conversation-closed": [
        ["main", "search", "searches", 0], ["main", "private", "kept", 1],
        ["main", "userbrowse", "following", "other", 2], ["main", "userbrowse", "following", "other", 2],
        ["main", "search", "searches", 0]],
    "someones-buttons": [
        # From their folders to who they are and back isn't a jump, and nothing is left to go back to at the end
        ["main", "userbrowse", "discover", None, 0], ["main", "userbrowse", "folders", "someone", 1],
        ["main", "userbrowse", "discover", None, 0], ["main", "userbrowse", "following", "someone", 1],
        ["main", "userbrowse", "folders", "someone", 1], ["main", "userbrowse", "following", "someone", 1],
        ["main", "private", "someone", 2], ["main", "userbrowse", "following", "someone", 1],
        ["main", "userbrowse", "discover", None, 0], ["main", "userbrowse", "discover", None, 0],
        ["main", "userbrowse", "discover", None, 0]],
    "search-folders-mouse-back": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "folders", "third", 1],
        ["main", "search", "searches", 0]],
    # What has a ← of its own closes with Esc and Alt+Left too
    "subview-shares": [
        ["main", "myshares", "files", 0],
        ["main", "myshares", ["files", ["person", "someone"]], 0], ["main", "myshares", "files", 0],
        ["main", "myshares", ["files", ["person", "someone"]], 0], ["main", "myshares", "files", 0],
        ["main", "myshares", "files", 0], ["main", "myshares", "files", 0], True, ["main", "myshares", "files", 0]],
    "subview-shares-divider": [
        ["main", "myshares", "files", 0], ["main", "myshares", ["files", ["person", "someone"]], 0],
        True, ["main", "myshares", ["files", ["person", "someone"]], 0], ["main", "myshares", "files", 0]],
    "subview-shares-from-downloads": [
        ["main", "downloads", 0], ["main", "myshares", ["locked", ["person", "someone"]], 1], ["main", "downloads", 0]],
    "subview-banned": [
        # Its ← and Esc go to the list you came from, with the folders you left open, and nothing is left behind
        ["main", "userbrowse", "folders", "third", 0], ["main", "userbrowse", "banned", None, 1],
        ["main", "userbrowse", "folders", "third", 0], ["main", "userbrowse", "banned", None, 1],
        ["main", "userbrowse", "folders", "third", 0]],
    "subview-banned-from-discover": [
        ["main", "userbrowse", "discover", None, 0], ["main", "userbrowse", "banned", None, 1], "Users like you",
        ["main", "userbrowse", "banned", None, 1], ["main", "userbrowse", "discover", None, 0]],
    "ban-from-downloads": [
        ["main", "downloads", 0], ["main", "downloads", 0], ["Show banned", "banned one"],
        ["main", "userbrowse", "banned", None, 1], ["main", "downloads", 0]],
    "ban-from-history": [
        ["main", "userbrowse", "banned", None, 0], ["own-profile", "history", "", 1], ["own-profile", "history", "", 1],
        "another one", ["main", "userbrowse", "banned", None, 2], ["own-profile", "history", "", 1]],
    "esc-history": [
        ["main", "downloads", 0], ["own-profile", "history", "", 1], ["own-profile", "profile", "", 1],
        ["main", "downloads", 0]],
    "rooms-focus": [
        ["main", "private", "someone", 0], ["main", "chatrooms", 1], True, ["main", "chatrooms", 1]],
    "forward": [
        ["main", "downloads", 0], ["settings", "privacy", 1], ["own-profile", "profile", "", 2],
        ["settings", "privacy", 1], ["main", "downloads", 0],
        ["settings", "privacy", 1], ["own-profile", "profile", "", 2],
        ["settings", "privacy", 1], ["help", "privacy", 2],
        ["can-forward", False], ["help", "privacy", 2]],
    "collection-forward": [
        ["main", "downloads", 0], ["own-profile", "collection", "", 1], ["own-profile", "album", "", 1],
        ["own-profile", "artist", "", 1], ["own-profile", "album", "", 1], ["own-profile", "collection", "", 1],
        ["own-profile", "album", "", 1], ["own-profile", "artist", "", 1], ["own-profile", "album", "", 1],
        ["own-profile", "artist", "", 1], False, ["own-profile", "artist", "", 1]],
    "collection-from-player": [
        ["main", "downloads", 0], ["own-profile", "album", "", 1], ["main", "downloads", 0],
        ["own-profile", "artist", "", 1], ["own-profile", "album", "", 1], ["own-profile", "album", "", 2],
        ["own-profile", "album", "", 1], "two", ["own-profile", "album", "", 1],
        ["own-profile", "artist", "", 1], ["main", "downloads", 0]],
    "collection-from-history": [
        ["main", "downloads", 0], ["own-profile", "history", "", 1], ["own-profile", "album", "", 2],
        ["own-profile", "history", "", 1], ["main", "downloads", 0], ["own-profile", "album", "", 0], "one",
        ["own-profile", "album", "", 0]],
    "statistics-denied-history": [
        # Who it was filtered by, and whether only the denied requests show
        ["main", "downloads", 0], ["own-profile", "stats", "", 1], ["own-profile", "history", "someone", 1],
        ["someone", True], ["own-profile", "history", "someone", 1], ["own-profile", "stats", "", 1],
        ["own-profile", "history", "", 1], [None, False], ["own-profile", "history", "", 1]],
    "statistics-history": [
        ["main", "search", "searches", 0], ["own-profile", "stats", "", 1], ["own-profile", "stats", "", 1],
        ["own-profile", "history", "someone", 1], ["down", "7", "someone", False, False],
        ["own-profile", "history", "someone", 1], ["own-profile", "stats", "", 1],
        ["down", "7", True], ["own-profile", "stats", "", 1], ["own-profile", "stats", "", 1]],
    "someones-history-path": [
        ["main", "private", "someone", 0], ["own-profile", "history", "someone", 1],
        ["own-profile", "profile", "", 1], "profile", ["own-profile", "profile", "", 1],
        ["main", "private", "someone", 0]],
    "statistics-someone-else": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "following", "someone", 1],
        ["own-profile", "stats", "", 2], ["main", "userbrowse", "following", "other", 3],
        ["own-profile", "stats", "", 2]],
    "someones-folders-another-section": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "folders", "other", 1], ["main", "uploads", 2],
        ["main", "userbrowse", "folders", "other", 1]],
    "back-text": [
        ["main", "downloads", 0], ["own-profile", "stats", "", 1], "Back to your profile (Esc)",
        ["own-profile", "stats", "", 1], ["own-profile", "history", "", 1], "Back to Statistics (Esc)",
        ["own-profile", "history", "", 1], ["own-profile", "stats", "", 1], "Back to your profile (Esc)",
        ["own-profile", "stats", "", 1], ["main", "userbrowse", "following", "someone", 2],
        "Back to Statistics (Alt+Left)", ["main", "userbrowse", "following", "someone", 2],
        ["own-profile", "stats", "", 1], "Back to your profile (Esc)", ["own-profile", "stats", "", 1],
        ["own-profile", "profile", "", 1], "Back to Transfers (Esc)", ["own-profile", "profile", "", 1],
        ["main", "downloads", 0], None, ["main", "downloads", 0]],
    "your-profile-folder-history": [
        ["main", "downloads", 0], ["own-profile", "profile", "", 1],
        ["main", "myshares", "files", 2], [],
        ["main", "myshares", "files", 2], ["own-profile", "profile", "", 1]]
}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class BackTest(TestCase):
    """Each jump from one place to another goes back to the exact place it came from (the section, its tab and view,
    or the section of Settings, the topic of Help, the page of your profile)."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'backtest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "back.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_back_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=240, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_back_returns_to_where_you_were(self):

        self.assertEqual({
            name for name in self.results if not name.startswith(("link-", "focus-", "palette"))
        }, {*EXPECTED, "settings-position"})

        for name, expected in EXPECTED.items():
            with self.subTest(jump=name):
                self.assertEqual(self.results[name], expected)

    def test_place_inside_a_page(self):
        """Settings as far down as it was."""

        self.assertIn(200, self.results["settings-position"])

    def test_links_of_your_profile(self):
        """Each one goes to its section, whatever was under your profile, and back returns to your profile."""

        page_ids = {"following": {"userbrowse"}, "users": {"userbrowse"}, "shares": {"myshares"}, "album": {"myshares"},
                    "search": {"search"},
                    "genre": {"userbrowse"}, "wishes": {"search"}}
        lists = {"following": ["following", "social"], "users": ["following", "social"],
                 "genre": ["discover", "social"]}
        links = [name for name in self.results if name.startswith("link-")]
        self.assertEqual(len(links), 18)

        for name in links:
            with self.subTest(link=name):
                link_name = name.split("-")[1]
                results = self.results[name]
                self.assertEqual(results[1][:2], ["own-profile", "profile"])
                self.assertEqual(results[2][0], "main")
                self.assertIn(results[2][1], page_ids[link_name])
                self.assertEqual(results[-1][:2], ["own-profile", "profile"])

                if link_name in lists:
                    self.assertEqual(results[3], lists[link_name])

    def test_command_palette_over_any_page(self):
        """In Windows, a popover of something that isn't on the screen opens without being painted."""

        self.assertEqual([result for result in self.results["palette"] if len(result) == 2], [[True, True]] * 4)

    def test_focus_after_the_command_palette(self):
        """Settings or your profile opened from the palette, and back: the focus isn't in the palette, already closed,
        where it took every shortcut until the next click."""

        for page_name in ("settings", "your-profile"):
            with self.subTest(page=page_name):
                results = self.results[f"focus-{page_name}"]
                self.assertEqual(results[3], ["main", "downloads", 0])
                self.assertIs(results[4], True)
