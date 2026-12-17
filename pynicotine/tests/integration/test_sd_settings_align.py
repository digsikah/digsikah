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
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "align.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_settings_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_controls_of_a_group_end_on_one_column(self):
        """D-683 (Víctor): in a group of Settings, every switch, list and button ends on the same column, also
        when a card of the group has the ˅ of its options or the › of a link."""

        self.assertNotIn("error", self.results, msg=self.results.get("error"))
        self.assertGreater(len(self.results), 5, msg="the sections of Settings weren't visited")

        for section_id, groups in self.results.items():
            for number, group in enumerate(groups, start=1):
                with self.subTest(section=section_id, group=number):
                    self.assertEqual(len(set(group)), 1, msg=f"the controls end at {group}")

    def test_controls_of_a_page_end_on_one_column(self):
        """D-797 (Víctor, 17-12: «Per pàgina sencera»): the groups of one page end on the same column too, so
        nothing jumps 36 px from one group to the next."""

        for section_id, groups in self.results.items():
            with self.subTest(section=section_id):
                ends = {end for group in groups for end in group}
                self.assertLessEqual(len(ends), 1, msg=f"the controls of the page end at {sorted(ends)}")
