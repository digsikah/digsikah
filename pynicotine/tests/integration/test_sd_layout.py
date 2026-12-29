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
SCALES = (1.0, 1.25, 1.5, 1.75)
MIN_WINDOW_WIDTH = 640
# Being redone: take them out of here when their bars fit in a narrow window
NARROW_PENDING = set()
# Under 800 px the chat shows the list or the conversation, not both (sdchatnarrow), so the width of the two side by
# side isn't the narrowest it goes. The same for every page of Social (the list on the left)
SWITCHES_WHEN_NARROW = {"chat", "chat-person", "rooms", "users", "browse", "discover", "banned"}
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class LayoutTest(TestCase):
    """The space around the big boxes of every section is the same: EDGE px at the sides, and GAP px
    between boxes, from the tabs to the first row and from the last box to the status bar."""

    @classmethod
    def setUpClass(cls):

        # At 100 % and at 125 % of Windows (GTK draws at 100 % there, and Digsikah scales the px itself). All at once,
        # each with its own data: most of the time they only wait
        cls.results = {}
        cls.covers = {}
        cls.collection = {}
        probes = {}

        for scale in SCALES:
            folder_path = os.path.join(DATA_FOLDER_PATH, str(scale))
            config_file = os.path.join(folder_path, "config")
            output_path = os.path.join(folder_path, "layout.json")
            os.makedirs(folder_path, exist_ok=True)

            with open(config_file, "w", encoding="utf-8") as file_handle:
                file_handle.write("[server]\nlogin = 'layouttest'\npassw = 'x'\nauto_connect_startup = False\n"
                                  "[ui]\nwidth = 1280\nheight = 800\n")

            probes[scale] = output_path, subprocess.Popen(  # pylint: disable=consider-using-with
                [sys.executable, "-m", "pynicotine.tests.integration.sd_layout_probe", output_path,
                 f"--config={config_file}", f"--user-data={folder_path}", "--ci-mode"],
                cwd=REPO_PATH, env=dict(os.environ, SOULDIGGER_UI_SCALE=str(scale)))

        for scale, (output_path, process) in probes.items():
            try:
                process.wait(timeout=120)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

            with open(output_path, encoding="utf-8") as file_handle:
                cls.results[scale] = json.load(file_handle)
                cls.covers[scale] = cls.results[scale].pop("covers")
                cls.collection[scale] = cls.covers[scale].pop("section")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_every_box_starts_at_the_same_height(self):
        """The main box of every section and view starts at the same height, also with notices, filters or titles.
        They go inside the box or in the first row, never between the two."""

        for scale, results in self.results.items():
            reference = results["transfers"]["box_top"] - results["transfers"]["tab_row"][3]

            for section, result in results.items():
                with self.subTest(scale=scale, section=section):
                    self.assertIsNotNone(result["box_top"], msg="no box found")
                    self.assertAlmostEqual(result["box_top"] - result["tab_row"][3], reference, delta=0.5,
                                           msg="the box starts lower or higher than in Transfers")

    def test_every_box_header_is_48_px(self):
        """The header of every box is 48 px, so the line under it is at the same height in the boxes side by side and
        in every section."""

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
                        # The You're not connected strip takes the place of the first row, with the same space, and the
                        # section goes on GAP px under it
                        self.assertAlmostEqual(banner[1] - result["tab_row"][3], gap, delta=0.5, msg="banner top")
                        self.assertAlmostEqual(banner[0], edge, delta=0.5, msg="banner left")
                        self.assertAlmostEqual(banner[2], width - edge, delta=0.5, msg="banner right")
                        self.assertAlmostEqual(result["top"] - banner[3], gap, delta=0.5,
                                               msg=f"top under the banner (what sets it: {result['top_chain']})")
                    else:
                        self.assertAlmostEqual(result["top"] - result["tab_row"][3], gap, delta=0.5,
                                               msg=f"top (what sets it: {result['top_chain']})")

                    # As much space under the last box, or under the player, as above the first row
                    player = result.get("player")

                    if player:
                        self.assertAlmostEqual(player[1] - result["bottom"], gap, delta=0.5, msg="above the player")
                        self.assertAlmostEqual(player[0], edge, delta=0.5, msg="player left")
                        self.assertAlmostEqual(player[2], width - edge, delta=0.5, msg="player right")

                    last_bottom = player[3] if player else result["bottom"]
                    self.assertAlmostEqual(result["status_bar"][1] - last_bottom, gap, delta=0.5, msg="bottom")

                    # One line on the left for the start of the title bar (the ←, else the logo), the icon of the first
                    # tab and the boxes
                    self.assertAlmostEqual(result["logo"][0], edge, delta=0.5, msg="logo")
                    self.assertAlmostEqual(result["first_tab"][0], edge, delta=0.5, msg="first tab")

                    # Whole pixels: with halves, borders blur and a field ends up half a pixel off its box
                    self.assertEqual(result["fractional"], [], msg="half pixels")

                    # A window of half a 1280 px screen still fits (Windows' small windows go to 640)
                    self.assertEqual(result["unnamed"], [], msg="buttons with an icon and no name (tooltip)")

                    if section.removesuffix("-player") not in NARROW_PENDING | SWITCHES_WHEN_NARROW:
                        self.assertLessEqual(result["min_width"], round(MIN_WINDOW_WIDTH * scale) - 2 * edge,
                                             msg="the page doesn't let the window be narrower")

                    for selector_bar in result["selector_bars"]:
                        self.assertFalse(selector_bar["in_card"], msg="in-section tabs inside a card")

                        if selector_bar.get("in_tab_row"):
                            # The views of the open tab, at the end of the row of tabs (Users)
                            continue

                        self.assertAlmostEqual(selector_bar["x"], edge, delta=0.5,
                                               msg="in-section tabs not at the edge")

                    for space in result["gaps"]:
                        self.assertAlmostEqual(space, gap, delta=0.5, msg="space between boxes")

    def test_bars_dont_move_in_your_collection(self):
        """The tabs, the small player and the status bar are where they are in any other section, before and after."""

        for scale, places in self.collection.items():
            for bar in ("tab_row", "player", "status_bar"):
                with self.subTest(scale=scale, bar=bar):
                    self.assertIsNotNone(places["before"][bar])
                    self.assertEqual(places["collection"][bar], places["before"][bar])
                    self.assertEqual(places["after"][bar], places["before"][bar])

            self.assertEqual([places[name]["active"] for name in ("before", "collection", "after")],
                             ["transfers", "collection", "transfers"])

    def test_player_under_the_pages_that_cover_the_sections(self):
        """As in the sections: GAP px over the player and GAP px under it, to the end of the window."""

        for scale, covers in self.covers.items():
            for name, result in covers.items():
                with self.subTest(scale=scale, page=name):
                    left, top, right, bottom = result["player"]
                    width, height = result["window"]
                    edge = round(EDGE * scale)
                    gap = round(GAP * scale)
                    # Your profile leaves GAP px of its own under it, the others nothing
                    own_space = gap if name.startswith("own-") else 0
                    self.assertAlmostEqual(height - bottom, gap, delta=0.5, msg="under the player")
                    self.assertAlmostEqual(top - result["page"][3] + own_space, gap, delta=0.5,
                                           msg="above the player")
                    self.assertAlmostEqual(left, edge, delta=0.5, msg="left")
                    self.assertAlmostEqual(width - right, edge, delta=0.5, msg="right")

    def test_pages_with_a_title_have_the_air_of_the_sections(self):
        """GAP px from the title bar to the title and from the title to its page, on every page that covers the
        sections, as from the tabs to the first row and from it to the box."""

        for scale, covers in self.covers.items():
            gap = round(GAP * scale)

            for name, result in covers.items():
                with self.subTest(scale=scale, page=name):
                    # A row a pixel taller than its title leaves half of it on each side
                    self.assertAlmostEqual(result["title"][1] - result["page"][1], gap, delta=1, msg="over the title")

                    # The sentence that explains a title, as in Settings, goes close to it
                    under = round(4 * scale) if name == "settings-player" else gap
                    self.assertAlmostEqual(result["under_title"][1] - result["title"][3], under, delta=1,
                                           msg="under the title")
