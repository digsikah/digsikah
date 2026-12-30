# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_search_tabs_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SearchTabsTest(TestCase):
    """The tabs of the open searches: those that fit, the menu with the rest, and a search made again."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'tabstest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n[souldigger]\nwhats_new_enabled = False\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "tabs.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_search_tabs_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_row(self):
        """As tall as the field, 4 px apart, with "+N" and "+" before Wishes."""

        row = self.results["all"]

        self.assertFalse(self.results["add on the start page"])
        self.assertEqual(row["current"], "tenth")
        self.assertIn("tenth", row["shown"])
        self.assertEqual(row["more"], f"+{10 - len(row['shown'])}")
        self.assertGreaterEqual(len(row["shown"]), 3)

        for (left, top, width, height), (next_left, *_rest) in zip(row["tabs"], row["tabs"][1:]):
            self.assertEqual([top, height], [row["field"][1], 32])
            self.assertEqual(next_left - left - width, 4)

        self.assertLess(row["add"][0] + row["add"][2], row["wishes"][0])

    def test_fitting_again_shows_the_same(self):

        first, *rest = self.results["fitted again"]

        self.assertLess(len(first["shown"]), 10)

        for row in rest:
            # The number of the open tab changes, and its width with it
            self.assertEqual([row["shown"], row["more"]], [first["shown"], first["more"]])

            tabs = sorted(row["tabs"])

            for (left, _top, width, _height), (next_left, *_rest) in zip(tabs, tabs[1:]):
                self.assertGreaterEqual(next_left, left + width)

    def test_repeated_search_goes_back_to_its_tab(self):

        repeated = self.results["repeated"]

        self.assertTrue(self.results["hidden before"])
        self.assertTrue(repeated["is current"])
        self.assertEqual(repeated["num searches"], 10)
        self.assertIn("first search", repeated["row"]["shown"])
        self.assertTrue(repeated["close button"])
        self.assertEqual(repeated["count beside the close button"], "4")
        # The others also show both, with or without the pointer over them
        self.assertEqual(self.results["other"], [True, True])
        self.assertTrue(repeated["filters here"])
        # The person who had answered counts once
        self.assertEqual(repeated["tab"], "first search  4")

    def test_repeating_a_full_search_makes_room(self):
        self.assertEqual(self.results["full"], ["first search  4+", "first search  5"])

    def test_every_search_can_be_reached(self):
        self.assertEqual(len(set(self.results["cycled"])), 10)

    def test_what_waits_for_the_connection(self):
        """[search, whether results have stopped coming, whether it says that it goes out when you connect]"""

        self.assertEqual(self.results["states"], {
            "offline": ["without connection", True, True],
            "connected": ["without connection", False, False],
            "nobody": ["without connection", True, False],
            "interrupted": ["interrupted", False, True],
            "sent again": ["interrupted", False, False]
        })

    def test_search_of_a_user_needs_the_user(self):
        self.assertEqual(self.results["no user"], [])

    def test_filters_and_repeated_search(self):
        """Accents don't count, and a user whose files are hidden isn't added twice."""

        self.assertEqual(self.results["accents"], [1, 0, 1])

    def test_closing(self):

        self.assertEqual(self.results["one left"]["shown"], ["first search"])
        self.assertIsNone(self.results["one left"]["more"])
        self.assertEqual(self.results["closed"], [0, False, True])
        self.assertTrue(self.results["filters after closing all"])

    def test_closing_the_last_one_goes_straight_to_the_start(self):
        """Not one frame of an empty notebook, without the first row."""

        self.assertEqual(self.results["closed at once"], [1, True, True, ""])
        self.assertEqual(self.results["start tab"], [True, False])

    def test_answers_go_in_between_frames(self):
        """None at once, all of them in the end, and the same rows as added in one go."""

        in_steps = self.results["in steps"]

        self.assertEqual(in_steps["at once"], 0)
        self.assertEqual(in_steps["halfway"], 12)
        self.assertEqual(in_steps["all"], [480, 480, "in steps  480"])
        self.assertTrue(in_steps["same rows"])
        self.assertTrue(in_steps["unique ids"])
        self.assertEqual(in_steps["closed"], [0, True])

    def test_rows_never_vanish_while_more_arrive(self):
        """For a moment the list was drawn with a gap on top, or nothing at all, and then the rows came back."""

        tops = self.results["tops"]
        self.assertGreater(len(tops), 20)
        self.assertNotIn(None, tops)
        self.assertLess(max(tops) - min(tops), 10)

    def test_only_late_results_wait(self):
        """Those that came in time and are still in the queue go in the list, not behind "Show new results"."""

        self.assertEqual(self.results["in time"], {"holds at once": False, "shown": [480, 0], "late": [480, True]})

    def test_results_arrive_while_it_draws(self):
        """"Searching…" pulses without a pause: the results can't wait for a free moment."""

        self.assertEqual(self.results["in steps"]["always drawing"], 480)

        # And neither can the rest of a long list, once it's made again
        self.assertEqual(self.results["in steps"]["rows left out"], 0)

    def test_add_button_never_leaves_its_tab(self):
        """4 px after the last tab in every frame, also while the tab opens and its number grows."""

        self.assertEqual(self.results["in steps"]["gaps"], [4])
