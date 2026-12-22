# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Windows 11 guidelines that can be measured, on every screen: the length of the lines, loose words, buttons,
fields, tooltips, pictures in rows, cards of Settings and dialogs. The values are in sd_guidelines_audit."""

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_guidelines_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
# Texts are as long as their language: English, and the ones that make the longest and most varied lines
LANGUAGES = ("en", "ca", "de")
# Two accent buttons on one screen, until it's decided which one is the main action
ACCENT_PENDING = {"access-people", "access-groups"}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class GuidelinesTest(TestCase):

    @classmethod
    def setUpClass(cls):

        cls.results = {}
        processes = []

        for language in LANGUAGES:
            folder_path = os.path.join(DATA_FOLDER_PATH, language)
            config_path = os.path.join(folder_path, "config")
            os.makedirs(folder_path, exist_ok=True)

            with open(config_path, "w", encoding="utf-8") as file_handle:
                file_handle.write("[server]\nlogin = 'guidelinestest'\npassw = 'x'\nauto_connect_startup = False\n"
                                  f"[ui]\nwidth = 1366\nheight = 768\nlanguage = {language}\n"
                                  "[souldigger]\nwhats_new_enabled = False\n")

            output_path = os.path.join(folder_path, "problems.json")
            processes.append((language, output_path, subprocess.Popen(  # pylint: disable=consider-using-with
                [sys.executable, "-m", "pynicotine.tests.integration.sd_guidelines_probe", output_path,
                 f"--config={config_path}", f"--user-data={folder_path}", "--ci-mode"],
                cwd=REPO_PATH, env=dict(os.environ, LANGUAGE=language, SOULDIGGER_UI_SCALE="1.0"))))

        for language, output_path, process in processes:
            process.wait(timeout=180)

            with open(output_path, encoding="utf-8") as file_handle:
                cls.results[language] = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_every_place_was_visited(self):

        for language, places in self.results.items():
            with self.subTest(language=language):
                self.assertGreater(len(places), 40)

    def test_nothing_breaks_a_guideline(self):

        for language, places in self.results.items():
            for place, problems in places.items():
                for rule, what in problems:
                    if rule == "card-text-lines" and place == "settings-about":
                        # The license, the donations and the systems it runs on: texts to read, not options
                        continue

                    if rule == "accent-buttons" and place in ACCENT_PENDING:
                        continue

                    with self.subTest(language=language, place=place, rule=rule):
                        self.fail(what)
