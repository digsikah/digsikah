# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_undo_data")
MUSIC_FOLDER_PATH = os.path.join(DATA_FOLDER_PATH, "music")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class UndoTest(TestCase):
    """What you take away with a click says so, and comes back as it was with Undo."""

    @classmethod
    def setUpClass(cls):

        for name in ("one", "two"):
            os.makedirs(os.path.join(MUSIC_FOLDER_PATH, "Locked", name), exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'undotest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[transfers]\nshared = [('Music', {MUSIC_FOLDER_PATH!r})]\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "undo.json")
        cls.output = subprocess.run(
            [sys.executable, "-m", "pynicotine.tests.integration.sd_undo_probe", output_path, MUSIC_FOLDER_PATH,
             f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
            timeout=120, check=False, cwd=REPO_PATH, stderr=subprocess.STDOUT, stdout=subprocess.PIPE, text=True
        ).stdout

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def check_undone(self, name, text, before, after):
        self.assertEqual(self.results[name], [[text, "Undo"], [before, after, before]])

    def test_no_errors(self):
        self.assertNotIn("error", self.results)
        self.assertNotIn("Traceback", self.output)
        # GTK says the first one by itself when the popover of a button opens without a click
        self.assertEqual([line for line in self.output.splitlines()
                          if "CRITICAL" in line and "gtk_widget_is_ancestor" not in line], [])

    def test_access(self):
        """Also until when it lasts, which isn't written anywhere else."""

        both = [["Friends", False], ["other", True]]

        for name in ("access", "panel-access", "popover-access"):
            self.check_undone(name, "Access removed", both, [["Friends", False]])

        self.assertTrue(self.results["popover-stays"])
        self.check_undone("group-access", "Access removed", both, [["other", True]])

    def test_group_member(self):
        self.check_undone("member", "someone is no longer in “Friends”", ["someone"], [])

    def test_public_note(self):
        self.check_undone("public-note", "Note removed", "Rare", None)
        self.check_undone("changed-note", "Saved", "Rare", "Common")

    def test_nothing_to_give(self):
        """An answer with everything switched off was a refusal behind a button that says Give access."""

        self.assertEqual(self.results["give"], [
            [2, True], [1, True, True, None], [0, False, False, "Turn on something to give access"],
            [1, True, True, None]])

    def test_quick_filters(self):
        """A right click opens a menu, as everywhere, instead of removing the filter."""

        self.assertEqual(self.results["filter-menu"], [True, 3, 1])
        self.check_undone("filter", "Filter removed", [["320", ">5m", ">2:00"], 3], [["320", ">2:00"], 2])
        self.check_undone("all-filters", "3 filters removed", [["320", ">5m", ">2:00"], 3, True], [[], 0, False])

    def test_search_history(self):
        self.check_undone("history", "Recent searches deleted", [["third", "first", "second"], True], [[], False])

    def test_archived_conversation(self):
        self.check_undone(
            "conversation", "Conversation archived",
            [["carles", "berta", "anna"], ["carles", "berta"], True, "Half a message"],
            [["carles", "anna"], ["carles"], False, None])
