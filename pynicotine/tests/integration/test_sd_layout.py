# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import GAP

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_layout_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
SCALES = (1.0, 1.25, 1.5, 1.75)
MIN_WINDOW_WIDTH = 640
# Being redone (D-379, D-380): take them out of here when their bars fit in a narrow window
NARROW_PENDING = set()
# D-579: under 800 px the chat shows the list or the conversation, not both (sdchatnarrow), so the width of the
# two side by side isn't the narrowest it goes. D-748: the same for every page of Social (the list on the left)
SWITCHES_WHEN_NARROW = {"chat", "chat-person", "rooms", "users", "browse", "discover", "banned"}
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class LayoutTest(TestCase):
    """D-373, D-375: the air around the big boxes of every section is the same EDGE px at the four sides,
    and GAP px between boxes."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'layouttest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        # At 100 % and at 125 % of Windows (GTK draws at 100 % there, and Digsikah scales the px itself)
        cls.results = {}

        for scale in SCALES:
            output_path = os.path.join(DATA_FOLDER_PATH, f"layout-{scale}.json")
            env = dict(os.environ, SOULDIGGER_UI_SCALE=str(scale))
            subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_layout_probe", output_path,
                            f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                           timeout=90, check=False, cwd=REPO_PATH, env=env)

            with open(output_path, encoding="utf-8") as file_handle:
                cls.results[scale] = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_every_box_starts_at_the_same_height(self):
        """D-622 (D-500, Víctor's rule): the main box of every section and view starts at the same height, also
        with notices, filters or titles. They go inside the box or in the first row, never between the two."""

        for scale, results in self.results.items():
            reference = results["transfers"]["box_top"] - results["transfers"]["tab_row"][3]

            for section, result in results.items():
                with self.subTest(scale=scale, section=section):
                    self.assertIsNotNone(result["box_top"], msg="no box found")
                    self.assertAlmostEqual(result["box_top"] - result["tab_row"][3], reference, delta=0.5,
                                           msg="the box starts lower or higher than in Transfers")

    def test_every_box_header_is_48_px(self):
        """D-625 (Víctor's card, completes D-546): the header of every box is 48 px, so the line under it is at
        the same height in the boxes side by side and in every section."""

        for scale, results in self.results.items():
            for section, result in results.items():
                for line in result["header_lines"]:
                    with self.subTest(scale=scale, section=section, what=line["what"]):
                        self.assertAlmostEqual(line["y"], round(48 * scale), delta=1,
                                               msg="the line under the box header isn't 48 px under its top")

    def test_every_section_has_the_same_air(self):

        for scale, results in self.results.items():
            edge = round(EDGE * scale)
            gap = round(GAP * scale)

            for section, result in results.items():
                width = result["window"][0]
                why = f"(what sets it: {result['left_chain']})"

                with self.subTest(scale=scale, section=section):
                    self.assertAlmostEqual(result["left"], edge, delta=0.5, msg=f"left {why}")
                    self.assertAlmostEqual(result["right"], width - edge, delta=0.5, msg="right")
                    banner = result.get("offline_banner")

                    if banner:
                        # U-1: the strip «You're not connected» takes the place of the first row, with the
                        # same air, and the section goes on GAP px under it
                        self.assertAlmostEqual(banner[1] - result["tab_row"][3], edge, delta=0.5, msg="banner top")
                        self.assertAlmostEqual(banner[0], edge, delta=0.5, msg="banner left")
                        self.assertAlmostEqual(banner[2], width - edge, delta=0.5, msg="banner right")
                        self.assertAlmostEqual(result["top"] - banner[3], gap, delta=0.5,
                                               msg=f"top under the banner (what sets it: {result['top_chain']})")
                    else:
                        self.assertAlmostEqual(result["top"] - result["tab_row"][3], edge, delta=0.5,
                                               msg=f"top (what sets it: {result['top_chain']})")
                    self.assertAlmostEqual(result["status_bar"][1] - result["bottom"], edge, delta=0.5,
                                           msg="bottom")

                    # D-395: one line on the left for the start of the title bar (the ←, always there since
                    # coherència 17-12, else the logo), the icon of the first tab and the boxes
                    self.assertAlmostEqual(result["logo"][0], edge, delta=0.5, msg="logo")
                    self.assertAlmostEqual(result["first_tab"][0], edge, delta=0.5, msg="first tab")

                    # Whole pixels: with halves, borders blur and a field ends up half a pixel off its box
                    self.assertEqual(result["fractional"], [], msg="half pixels")

                    # D-401: a window of half a 1280 px screen still fits (Windows' «small» windows go to 640)
                    self.assertEqual(result["unnamed"], [], msg="buttons with an icon and no name (tooltip)")

                    if section not in NARROW_PENDING | SWITCHES_WHEN_NARROW:
                        self.assertLessEqual(result["min_width"], round(MIN_WINDOW_WIDTH * scale) - 2 * edge,
                                             msg="the page doesn't let the window be narrower")

                    for selector_bar in result["selector_bars"]:
                        self.assertFalse(selector_bar["in_card"], msg="in-section tabs inside a card (D-407)")

                        if selector_bar.get("in_tab_row"):
                            # D-500: the views of the open tab, at the end of the row of tabs (Users)
                            continue

                        self.assertAlmostEqual(selector_bar["x"], edge, delta=0.5,
                                               msg="in-section tabs not at the edge")

                    for space in result["gaps"]:
                        self.assertAlmostEqual(space, gap, delta=0.5, msg="space between boxes")
