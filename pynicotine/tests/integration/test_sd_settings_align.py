# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_settings_align_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SettingsAlignTest(TestCase):

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'layouttest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1366\nheight = 768\n[souldigger]\nwindow_size_set = True\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "align.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_settings_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_sections_were_visited(self):

        self.assertNotIn("error", self.results, msg=self.results.get("error"))
        self.assertGreater(len(self.results), 5, msg="the sections of Settings weren't visited")

    def test_everything_ends_at_the_margin_of_its_card(self):
        """As in Windows 11 Settings, what ends a card (a switch, a button, a ˅ or a ›) is at the card's own margin,
        with no empty slot after it."""

        for section_id, result in self.results.items():
            with self.subTest(section=section_id):
                self.assertTrue(all(16 <= space <= 18 for space in result["spaces"]),
                                msg=f"the space after the controls is {result['spaces']}")

    def test_descriptions_reach_the_control_of_their_card(self):
        """As in a Windows 11 SettingsCard, 24 px before it. Cut at 60 letters they left half of the card empty."""

        spaces = [space for result in self.results.values() for space in result["texts"]]
        self.assertGreater(len(spaces), 50)
        self.assertTrue(all(abs(space - 24) <= 1 for space in spaces), msg=f"the spaces are {spaces}")

    def test_no_card_repeats_an_icon(self):
        """An option without an icon of its own gets that of its section, and looks like the next one without it."""

        icons = [icon for result in self.results.values() for icon in result["icons"]]
        self.assertGreater(len(icons), 50)
        self.assertEqual(sorted({icon for icon in icons if icons.count(icon) > 1}), [])

    def test_options_under_a_card_end_under_its_control(self):

        self.assertTrue(any(result["options"] for result in self.results.values()), msg="no card with ˅ was measured")

        for section_id, result in self.results.items():
            with self.subTest(section=section_id):
                self.assertTrue(all(abs(offset) <= 1 for offset in result["options"]),
                                msg=f"the options end {result['options']} px away from the control of their card")

    def test_cards_keep_a_readable_width_and_centred(self):
        """On a 1366 px screen the cards leave free space on both sides; on a big one they stop at 1000 px."""

        for section_id, result in self.results.items():
            with self.subTest(section=section_id):
                self.assertEqual(result["wide"], 1000)
                self.assertEqual(result["narrow"], 796)

                for start, width, end in result["cards"]:
                    self.assertTrue(780 <= width <= 800, msg=f"a card is {width} px wide")
                    self.assertGreaterEqual(min(start, end), 120)
                    self.assertLessEqual(abs(start - end), 8, msg="the cards aren't centred")
