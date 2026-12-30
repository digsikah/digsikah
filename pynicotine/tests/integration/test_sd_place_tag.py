# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_place_tag_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class PlaceTagTest(TestCase):
    """Where an artist is from says the state until you choose something else, for all of them or for one."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nauto_connect_startup = False\n[souldigger]\nwhats_new_enabled = False\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "place.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_place_tag_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH, env={**os.environ, "LANGUAGE": "en"})

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_for_all_of_the_region(self):

        for name, expected in (
            ("at first", ["Spain", True, []]),
            ("set", ["Catalan Countries", True, ["PPCC"]]),
            ("region", ["Catalonia", True, ["PPCC", "ES-CT"]]),
            ("state", ["Spain", True, []]),
            ("region again", ["Catalonia", True, ["ES-CT"]]),
            ("closed", ["Catalonia", True, ["ES-CT"]])
        ):
            with self.subTest(name=name):
                self.assertEqual(self.results[name], expected)

        self.assertTrue(self.results["list"])

    def test_only_for_one(self):

        self.assertEqual(self.results["unknown"], ["Spain", False, ["ES-CT"]])
        self.assertEqual(self.results["rows"], [
            [None, ""], ["Those you already use", "ES-CT"], ["In the same state", "ES-AN"]])
        self.assertEqual(self.results["nothing"], 0)
        self.assertEqual(self.results["own"], ["Euskal Herria", False, ["ES-CT"]])
        self.assertEqual(self.results["saved"], {"unknown": "EH"})
        self.assertEqual(self.results["own no more"], ["Spain", False, ["ES-CT"]])

    def test_city(self):

        one_line = "L'Hospitalet de Llobregat, Catalan Countries"
        self.assertEqual(self.results["lines"], [one_line, one_line, one_line.replace(", ", ",\n")])
        # Once, when both are called the same
        self.assertEqual(self.results["texts"], ["Luxembourg", "Madrid", "Spain"])
