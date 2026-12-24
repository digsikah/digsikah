# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_selectors_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))

# The chosen piece, and the pieces with a divider before them: none beside the chosen one, nor before the first
DIVIDERS = {
    "One": ["Three", "Four"],
    "Two": ["Four"],
    "Three": ["Two"],
    "Four": ["Two", "Three"],
    "first-hidden": ["Three"]
}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SelectorsTest(TestCase):
    """Every kind of selector draws the dividers between the pieces that aren't chosen."""

    def tearDown(self):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def _get_results(self, is_dark):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "selectors.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'selectorstest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[ui]\ndark_mode = {is_dark}\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_selectors_probe", output_path,
                        f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            return json.load(file_handle)

    def _check_dividers(self, is_dark):

        for name, dividers in self._get_results(is_dark).items():
            with self.subTest(selector=name):
                self.assertEqual(dividers, next(expected for chosen, expected in DIVIDERS.items()
                                                if name.endswith(f"-{chosen}")))

    def test_dark(self):
        self._check_dividers(is_dark=True)

    def test_light(self):
        self._check_dividers(is_dark=False)
