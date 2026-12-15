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
    "settings-privacy-help": [
        ["main", "downloads", 0], ["settings", "privacy", 1], ["help", "privacy", 2],
        ["settings", "privacy", 1], ["main", "downloads", 0]],
    "settings-shares-my-shares": [
        ["main", "downloads", 0], ["settings", "shares", 1], ["main", "myshares", "files", "people", 2],
        ["settings", "shares", 1], ["main", "downloads", 0]],
    "settings-esc": [
        ["main", "search", "searches", 0], ["settings", "privacy", 1], ["main", "search", "searches", 0]],
    "search-someones-profile": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "someone", "profile", 1],
        ["main", "search", "searches", 0]],
    "chat-your-history": [
        # History › your profile first (D-509), then the chat
        ["main", "private", 0], ["own-profile", "history", "", 1], ["own-profile", "profile", "", 1],
        ["main", "private", 0]],
    "someones-profile-history-between-you": [
        ["main", "userbrowse", "someone", "profile", 0], ["main", "userbrowse", "someone", "profile", 0],
        ["own-profile", "history", "someone", 1], ["main", "userbrowse", "someone", "profile", 0]],
    "your-profile-wishes": [
        ["main", "downloads", 0], ["own-profile", "stats", "", 1], ["main", "search", "searches", 2],
        ["own-profile", "stats", "", 1], ["own-profile", "profile", "", 1]],
    "someones-folders-chat": [
        ["main", "userbrowse", "someone", "profile", 0], ["main", "userbrowse", "someone", "folders", 0],
        ["main", "private", 1], ["main", "userbrowse", "someone", "folders", 0]],
    "shares-access-search": [
        ["main", "myshares", "files", "people", 0], ["main", "myshares", "access", "requests", 0],
        ["main", "search", "searches", 1], ["main", "myshares", "access", "requests", 0]],
    "bell-from-settings": [
        ["main", "search", "searches", 0], ["settings", "notifications", 1], ["main", "downloads", 2],
        ["settings", "notifications", 1], ["main", "search", "searches", 0]],
    "help-from-your-profile": [
        ["main", "chatrooms", 0], ["own-profile", "profile", "", 1], ["help", "privacy", 2],
        ["own-profile", "profile", "", 1], ["main", "chatrooms", 0]],
    "discover-someone": [
        ["main", "userbrowse", "home", "following", 0], ["main", "userbrowse", "home", "discover", 0],
        ["main", "userbrowse", "someone", "profile", 1], ["main", "userbrowse", "home", "discover", 0]],
    "someone-someone-else-closed": [
        ["main", "userbrowse", "home", "discover", 0], ["main", "userbrowse", "home", "following", 0],
        ["main", "userbrowse", "someone", "profile", 1], ["main", "userbrowse", "other", "profile", 2],
        ["main", "userbrowse", "someone", "profile", 1], ["main", "userbrowse", "other", "profile", 2],
        ["main", "userbrowse", "other", "profile", 2], ["main", "userbrowse", "home", "following", 0]],
    "search-folders-mouse-back": [
        ["main", "search", "searches", 0], ["main", "userbrowse", "third", "folders", 1],
        ["main", "search", "searches", 0]],
    "forward": [
        ["main", "downloads", 0], ["settings", "privacy", 1], ["own-profile", "profile", "", 2],
        ["settings", "privacy", 1], ["main", "downloads", 0],
        ["settings", "privacy", 1], ["own-profile", "profile", "", 2],
        ["settings", "privacy", 1], ["help", "privacy", 2],
        ["can-forward", False], ["help", "privacy", 2]]
}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class BackTest(TestCase):
    """D-517: each jump from one place to another goes back to the exact place it came from (the section, its
    tab and view, or the section of Settings, the topic of Help, the page of your profile)."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'backtest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "back.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_back_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_back_returns_to_where_you_were(self):

        self.assertEqual(set(self.results), set(EXPECTED))

        for name, expected in EXPECTED.items():
            with self.subTest(jump=name):
                self.assertEqual(self.results[name], expected)
