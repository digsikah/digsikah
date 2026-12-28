# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_suggestions_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SuggestionsTest(TestCase):
    """Past searches are offered in a list; they never change what's being typed."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'suggesttest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[searches]\nhistory = ['chinese man remix', 'chinese man', 'daft punk']\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "suggestions.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_suggestions_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_the_field_keeps_what_was_typed(self):
        self.assertEqual(self.results["one_match"]["text"], "daft")
        self.assertEqual(self.results["several_matches"]["text"], "chin")

    def test_past_searches_are_offered_in_the_list(self):
        self.assertEqual(self.results["one_match"]["offered"], ["daft punk"])
        self.assertEqual(self.results["several_matches"]["offered"], ["chinese man remix", "chinese man"])

    def test_the_arrows_show_each_search_and_give_back_the_typed_text(self):
        self.assertFalse(self.results["marked_on_open"])
        self.assertEqual(self.results["after_down"], "chinese man remix")
        self.assertEqual(self.results["after_up"]["text"], "chin")
        self.assertTrue(self.results["after_up"]["open"])

    def test_typing_goes_on_after_the_arrows(self):
        self.assertTrue(self.results["focus_after_down"])
        self.assertEqual(self.results["typed_after_down"], "chinese man remixx")

    def test_repeating_a_search_keeps_it_in_the_field(self):
        self.assertEqual(self.results["repeated"]["field"], "AC/DC")
        self.assertEqual(self.results["repeated"]["tabs"].count("AC/DC"), 1)
        self.assertEqual(self.results["repeated"]["history"].count("AC/DC"), 1)

    def test_enter_searches_the_typed_text_and_picking_searches_the_suggestion(self):
        self.assertEqual(self.results["searched"], ["chin", "chi", "chinese man remix", "AC/DC", "AC/DC"])

    def test_the_list_does_not_cover_the_results(self):
        for moment, text in (("after_enter", "chin"), ("after_quick_enter", "chi"),
                             ("after_picking", "chinese man remix")):
            with self.subTest(moment=moment):
                self.assertFalse(self.results[moment]["open"])
                self.assertEqual(self.results[moment]["text"], text)

    def test_the_arrows_without_a_list_keep_the_text(self):
        self.assertEqual(self.results["down_without_list"], "AC/DC")
        self.assertEqual(set(self.results["fields_after_down"].values()), {"nobody"})

    def test_symbols_stay_as_typed_but_are_not_sent(self):
        self.assertEqual(self.results["with_symbols"], {"field": "AC/DC", "tab": ["AC/DC"], "transmitted": "AC DC"})

    def test_the_other_fields_keep_what_was_typed(self):
        self.assertEqual(self.results["fields"], dict.fromkeys(
            ("user_search", "user_browse", "user_info", "private_chat", "join_room"), "vin"))

    def test_recent_searches_are_offered_before_typing(self):
        self.assertEqual(self.results["recent"], ["one two three four", "tuesday", "Tues-day", "nina"])
        self.assertIsNone(self.results["recent_while_typing"])
        self.assertIsNone(self.results["recent_after_escape"])
        self.assertEqual(self.results["recent_when_emptied"], ["one two three four", "Tues-day", "nina"])

    def test_the_arrows_mark_a_recent_search_and_delete_forgets_it(self):
        self.assertEqual(self.results["recent_marked"], "tuesday")
        # With the text of the tab back, and without the same search written in another way
        self.assertEqual(self.results["recent_after_delete"], [
            ["one two three four", "Tues-day", "nina"], "AC/DC",
            ["AC/DC", "one two three four", "one two three", "Tues-day", "nina"]])

    def test_enter_searches_the_marked_recent_search(self):
        self.assertEqual(self.results["recent_searched"], ["one two three four", None])

    def test_results_that_arrive_leave_the_cursor_in_the_field(self):
        self.assertEqual(self.results["recent_when_results_come"], [True, True])

    def test_without_history_there_is_no_list(self):
        self.assertEqual(self.results["recent_after_clear"], [[], False])

    def test_a_click_in_the_field_opens_the_list_when_it_ends(self):
        self.assertFalse(self.results["recent_while_pressed"])
        self.assertTrue(self.results["recent_after_release"])
        self.assertFalse(self.results["recent_after_another_release"])
        self.assertFalse(self.results["recent_after_click_on_list"])
