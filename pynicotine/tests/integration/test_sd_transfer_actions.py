# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_transfer_actions_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
MUSIC = ["1 - One.mp3", "2 - Two.mp3"]


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class TransferActionsTest(TestCase):
    """Delete takes what is selected off the list, the ··· of a row is at its right edge, and red buttons stay red."""

    @classmethod
    def setUpClass(cls):

        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "actions.json")
        music_folder_path = os.path.join(DATA_FOLDER_PATH, "music")
        os.makedirs(music_folder_path, exist_ok=True)

        for basename in MUSIC:
            with open(os.path.join(music_folder_path, basename), "wb") as file_handle:
                file_handle.write(b"0123456789")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'actionstest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n"
                              # The ··· in the middle, as an earlier version saved it
                              "[columns]\nsd_upload = {'filename': {}, 'sd_more': {}, 'speed': {}, "
                              "'find_missing': {'visible': True}, 'size': {}}\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_transfer_actions_probe", output_path,
                        music_folder_path, f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_what_changed_while_you_were_on_another_page(self):

        first_state, second_state, num_logged_off, num_updated, num_updated_again = self.results["meanwhile"]
        self.assertEqual(first_state, [3, "2"])     # an album and its files
        self.assertEqual(second_state, [124, "122"])
        self.assertEqual(num_logged_off, 1)
        self.assertEqual((num_updated, num_updated_again), (121, 0))

    def test_delete_wherever_the_focus_is(self):
        """In a field, Delete is for its text."""

        for page in ("download", "upload"):
            for place, num_files in (("list", 2), ("nowhere", 2), ("button", 2), ("field", 0)):
                if (page, place) == ("upload", "field"):
                    # Without a search field
                    continue

                for key_name in ("Delete", "KP_Delete"):
                    with self.subTest(page=page, place=place, key=key_name):
                        self.assertEqual(self.results[f"{page} {place} {key_name}"], num_files)

            self.assertEqual(self.results[f"{page} nothing"], 0)

    def test_more_button_at_the_right_edge(self):

        for page in ("download", "upload"):
            with self.subTest(page=page):
                self.assertEqual(self.results[f"{page} last columns"], [["find_missing", "sd_more"]] * 2)
                width, height, icon_centre, gap = self.results[f"{page} more"]
                self.assertEqual((width, height, icon_centre), (24, 24, 12))
                self.assertLess(gap, 10)

    def test_menu_of_the_more_button_like_any_other(self):
        """8 px under it and with the right edges level. It opened as a right click under the button: 4 px away, and up
        to the edge of the screen."""

        for page in ("download", "upload"):
            with self.subTest(page=page):
                self.assertEqual(self.results[f"{page} more menu"], [8, 0])
                self.assertEqual(self.results[f"{page} right click"], [0, True])

    def test_files_stay_on_the_disk(self):

        self.assertEqual([self.results["download left"], self.results["upload left"]], [0, 0])
        self.assertEqual(self.results["files"], MUSIC)

    def test_clear_failed(self):
        """A download that waits for its user goes on by itself; an upload doesn't."""

        self.assertEqual(self.results["download failed"], ["File not shared."])
        self.assertEqual(self.results["upload failed"], ["File not shared.", "User logged off"])

    def test_album_whose_user_left(self):
        """A download goes on when they're back; an upload has stopped."""

        self.assertEqual(self.results["download user left"], "0 of 1 · offline")
        self.assertEqual(self.results["upload user left"], "0 of 1 · stopped")

    def test_row_of_who_left_is_all_grey(self):
        """Also "from someone", which was brighter than the name of the album."""

        for page in ("download", "upload"):
            texts = "".join(self.results[f"{page} grey text"])
            self.assertIn("away", texts)
            self.assertNotIn("alpha", texts)

    def test_switch_source(self):

        (offline, has_offline_hint, waiting, first, under_pointer, sorted_users, accents, is_looking, has_hint,
         is_looking_at_end) = self.results["switch source"]
        self.assertEqual(offline, "1 file missing")
        self.assertFalse(has_offline_hint)
        self.assertTrue(waiting.endswith(" · 1 file missing"), waiting)
        self.assertEqual(first, ["slow"])
        self.assertEqual(under_pointer, ["slow", "fast"], "a row moved under the pointer")
        self.assertEqual(sorted_users, ["fast", "slow"])
        self.assertEqual(accents, [True, False])
        self.assertEqual([is_looking, has_hint, is_looking_at_end], [True, True, False])

    def test_nothing_matches(self):
        self.assertEqual(self.results["no match"], [False, True, False])

    def test_quit_while_undo_waits(self):
        self.assertEqual([self.results["download left on quit"], self.results["upload left on quit"]], [2, 2])

    def test_red_stays_red(self):

        self.assertEqual(len(self.results["red"]), 12)

        for is_dark, num_classes, state, red, green, blue in self.results["red"]:
            with self.subTest(is_dark=is_dark, num_classes=num_classes, state=state):
                self.assertGreater(red, max(green, blue) + 60)
