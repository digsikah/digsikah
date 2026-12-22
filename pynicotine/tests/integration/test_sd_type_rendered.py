# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Type ramp, as it is really drawn: every text of the sections, the floating menus, Settings, Help, the guided tour
and a dialog has a size and weight of the ramp. test_sd_type_ramp checks the CSS; this one also sees the texts
that take no size from it (popovers at GTK's 13.3 px, dialog titles at 14 px bold 700)."""

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_type_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))

# Size (px at the Normal size and 100 %) and weight of the ramp. 13: the tabs at the top (--sd-fs-tab)
RAMP = {(12, 400), (12, 600), (13, 400), (13, 600), (14, 400), (14, 600), (20, 600), (28, 600)}
# Letters inside a shape of fixed size: they follow the shape, not the text (as GLYPHS in test_sd_type_ramp)
GLYPH_CLASSES = {"sd-person-avatar", "sd-profile-picture-empty", "sd-me-initial", "sd-me-header-initial",
                 "sd-avatar"}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class TypeRenderedTest(TestCase):

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'typetest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "type.json")
        env = dict(os.environ, SOULDIGGER_UI_SCALE="1.0")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_type_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH, env=env)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_every_place_was_visited(self):
        self.assertFalse([page for page in self.results if page.endswith("-error")], self.results)
        self.assertGreater(len(self.results), 10)

    def test_lines_to_read_have_60_letters_at_most(self):
        """The limit of the Windows typography guidelines, in the pages with texts to read. The descriptions of
        Settings are as wide as their card instead, as in a SettingsCard (test_sd_settings_align)."""

        self.assertFalse(any(text["card_text"] for text in self.results["help"]))

        for page in ("settings", "help"):
            for text in self.results[page]:
                if text["card_text"]:
                    continue

                for line in text["lines"]:
                    with self.subTest(page=page, line=line):
                        self.assertLessEqual(len(line.strip()), 60)

    def test_no_word_is_left_alone(self):
        """Neither at the end of a line, when it opens a sentence, nor in the last line."""

        for page in ("settings", "help"):
            for text in self.results[page]:
                for line, next_line in zip(text["lines"], text["lines"][1:]):
                    with self.subTest(page=page, line=line, next_line=next_line):
                        self.assertNotRegex(line, r"[.!?…:] \S{1,12} $")

                        if next_line is text["lines"][-1] and len(next_line.strip()) <= 16:
                            self.assertRegex(next_line.strip(), r"\s")

    def test_every_text_is_drawn_with_a_size_of_the_ramp(self):

        wrong = set()

        for page, texts in self.results.items():
            if page.endswith("-error"):
                continue

            for text in texts:
                if GLYPH_CLASSES & set(text["classes"]):
                    continue

                if (round(text["px"]), text["weight"]) not in RAMP or text["px"] != round(text["px"]):
                    wrong.add((page, text["text"], text["px"], text["weight"]))

        self.assertFalse(sorted(wrong))
