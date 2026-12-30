# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_a11y_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class AccessibilityTest(TestCase):
    """Everything can be reached with Tab and named by a screen reader, as in Windows 11."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'a11ytest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1100\nheight = 720\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "a11y.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_a11y_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)
        cls.output_path = output_path

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        if not os.environ.get("SD_KEEP_PROBE"):
            shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertNotIn("error", self.results, msg=self.results.get("error"))

    def test_every_control_has_a_name(self):
        """Narrator reads "Start with Windows, toggle switch", never a bare "button" or "toggle switch"."""

        for place, result in self.results.items():
            if place != "error":
                with self.subTest(place=place):
                    self.assertEqual(result["unnamed"], [])

    def test_tooltips_of_the_top_tabs(self):
        """None that repeats the name in sight. In a narrow window, only icons, the tooltip and the name"""

        self.assertEqual(self.results["search"]["wide_tabs"], [[None, False]] * 5)

        for tooltip, has_name in self.results["search"]["compact_tabs"]:
            self.assertRegex(tooltip, r"^.+ \(Ctrl\+[1-5]\)$")
            self.assertTrue(has_name)

    def test_every_stop_of_tab_can_be_seen(self):
        """No stop of Tab where nothing is drawn: the focus would seem lost"""

        for place, result in self.results.items():
            if place != "error":
                with self.subTest(place=place):
                    hidden = [stop["what"] for stop in result["tab"] if not stop["visible"] or not stop["ring"]]
                    self.assertEqual(hidden, [])

    def test_tab_goes_round_the_window(self):
        """No stop where Tab stays for ever: with the keyboard only, there was no way out of your own profile"""

        for place, result in self.results.items():
            if place != "error":
                with self.subTest(place=place):
                    self.assertIsNone(result["trapped_at"])

    def test_the_tour_keeps_the_focus(self):
        """Tab goes round the buttons of its bubble, not to the dimmed program behind it"""

        self.assertEqual(self.results["tour"]["keys"], ["close", "back", "next", "back"])

    def test_the_tour_leaves_you_where_you_were(self):
        """Back to the Help it was opened from, with the same places to go back to. From the welcome, in Search"""

        self.assertEqual(self.results["tour"]["ends"], {
            "stops": 6, "returns_to_help": True, "keeps_back": True,
            "stops_without_collection": 5, "first_time": "search", "first_time_back": 0
        })

    def test_a_text_is_no_stop_of_tab(self):
        """The licences are texts you can select with the mouse: Tab goes only through their links and buttons"""

        for place, result in self.results.items():
            if place != "error":
                with self.subTest(place=place):
                    self.assertEqual([stop["what"] for stop in result["tab"] if stop["what"].startswith("Label")], [])

    def test_a_row_of_choices_is_one_stop_of_tab(self):
        """As the radio buttons of Windows: Tab stops at the chosen one; the arrows go to the others"""

        for place, result in self.results.items():
            if place == "error":
                continue

            with self.subTest(place=place):
                tabs = [stop for stop in result["tab"] if "SdSelectorBar['sd-subtabs'" in stop["what"]]
                self.assertLessEqual(len(tabs), 1, msg=[stop["what"] for stop in tabs])

    def test_a_list_is_one_stop_of_tab(self):
        """As in Windows: Tab enters a list and the next Tab leaves it; the arrows move inside"""

        for place, result in self.results.items():
            if place == "error":
                continue

            with self.subTest(place=place):
                rows = [stop for stop in result["tab"] if stop["what"].startswith("ListBoxRow")]
                lists = {stop["what"].split(" @ ", 1)[1] for stop in rows}
                self.assertEqual(len(rows), len(lists), msg=[stop["what"] for stop in rows])
