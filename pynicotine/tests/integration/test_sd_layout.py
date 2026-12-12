# SPDX-FileCopyrightText: 2026 Souldigger Contributors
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

        output_path = os.path.join(DATA_FOLDER_PATH, "layout.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_layout_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=90, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_every_section_has_the_same_air(self):

        for section, result in self.results.items():
            width = result["window"][0]

            with self.subTest(section=section):
                self.assertAlmostEqual(result["left"], EDGE, delta=0.5, msg="left")
                self.assertAlmostEqual(result["right"], width - EDGE, delta=0.5, msg="right")
                self.assertAlmostEqual(result["top"] - result["tab_row"][3], EDGE, delta=0.5, msg="top")
                self.assertAlmostEqual(result["status_bar"][1] - result["bottom"], EDGE, delta=0.5, msg="bottom")

                for gap in result["gaps"]:
                    self.assertAlmostEqual(gap, GAP, delta=0.5, msg="space between boxes")
