# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_column_lines_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
SCALES = (1, 1.25)


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ColumnLinesTest(TestCase):
    """Every column of a list starts at the same distance from its line, and moves with it."""

    @classmethod
    def setUpClass(cls):

        cls.results = {}

        for scale in SCALES:
            folder_path = os.path.join(DATA_FOLDER_PATH, str(scale))
            config_file = os.path.join(folder_path, "config")
            output_path = os.path.join(folder_path, "lines.json")
            os.makedirs(folder_path, exist_ok=True)

            with open(config_file, "w", encoding="utf-8") as file_handle:
                file_handle.write("[server]\nlogin = 'linestest'\npassw = 'x'\nauto_connect_startup = False\n"
                                  "[ui]\nwidth = 1700\nheight = 900\n")

            subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_column_lines_probe", output_path,
                            f"--config={config_file}", f"--user-data={folder_path}", "--ci-mode"],
                           timeout=120, check=True, cwd=REPO_PATH,
                           env={**os.environ, "SOULDIGGER_UI_SCALE": str(scale)})

            with open(output_path, encoding="utf-8") as file_handle:
                cls.results[scale] = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def iterate(self):

        for scale, lists in self.results.items():
            self.assertEqual(set(lists), {"downloads", "uploads", "search"})

            for name, states in lists.items():
                for state, columns in states.items():
                    self.assertIn("size", columns)
                    yield scale, f"{name}, {state}, {scale}", columns

    def test_every_title_is_as_far_from_its_line(self):

        for scale, name, columns in self.iterate():
            for column_id, (title_distance, _text_distances) in columns.items():
                with self.subTest(name, column=column_id):
                    self.assertAlmostEqual(title_distance, 8 * scale, delta=1)

    def test_the_data_starts_near_its_title(self):
        """Figures line up on the right, so a short one ("5,2 MB") starts a little later, never far away."""

        num_columns_with_data = 0

        for scale, name, columns in self.iterate():
            for column_id, (title_distance, text_distances) in columns.items():
                if not text_distances:
                    continue

                num_columns_with_data += 1

                with self.subTest(name, column=column_id):
                    self.assertGreaterEqual(min(text_distances), title_distance)
                    self.assertLessEqual(min(text_distances) - title_distance, 16 * scale)

        self.assertGreater(num_columns_with_data, 0)

    def test_dragging_a_line_moves_its_data(self):

        for scale, lists in self.results.items():
            for name, states in lists.items():
                for state in ("narrow_file", "wide_file"):
                    with self.subTest(f"{name}, {state}, {scale}"):
                        self.assertEqual(states[state]["size"], states["start"]["size"])
