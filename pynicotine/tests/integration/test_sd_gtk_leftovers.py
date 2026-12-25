# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Nothing on the screen comes from GTK's own theme or its built-in icons: only from our style and our icons. Without
libadwaita, as on Windows, where they show. GTK's theme is painted in magenta and its icons are cyan squares, and no
piece may have those colours."""

import json
import os
import re
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_gtk_leftovers_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
ICONS_PATH = os.path.join(REPO_PATH, "pynicotine", "gtkgui", "icons", "hicolor", "scalable", "actions")

# Names in GTK's theme that no control of the program has
UNUSED_ICONS = {"system-run-symbolic"}


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY") or sys.platform == "win32",
        reason="Needs a display (e.g. xvfb-run)")
class GtkLeftoversTest(TestCase):

    @classmethod
    def setUpClass(cls):

        cls.results = {}
        cls.theme_path = os.path.join(DATA_FOLDER_PATH, "theme")
        environment = dict(
            os.environ, LANGUAGE="en", SOULDIGGER_UI_SCALE="1.0", NICOTINE_LIBADWAITA="0",
            G_RESOURCE_OVERLAYS=f"/org/gtk/libgtk={cls.theme_path}")
        probe = [sys.executable, "-m", "pynicotine.tests.integration.sd_gtk_leftovers_probe"]
        processes = []

        os.makedirs(cls.theme_path, exist_ok=True)
        subprocess.run([*probe, "theme", cls.theme_path], cwd=REPO_PATH, timeout=60, check=True)

        for mode in ("controls", "places"):
            folder_path = os.path.join(DATA_FOLDER_PATH, mode)
            config_path = os.path.join(folder_path, "config")
            output_path = os.path.join(folder_path, "leftovers.json")
            os.makedirs(folder_path, exist_ok=True)

            with open(config_path, "w", encoding="utf-8") as file_handle:
                file_handle.write("[server]\nlogin = 'leftoverstest'\npassw = 'x'\nauto_connect_startup = False\n"
                                  "[ui]\nwidth = 1366\nheight = 768\nlanguage = en\ndark_mode = True\n"
                                  "[souldigger]\nwhats_new_enabled = False\n")

            processes.append((mode, output_path, subprocess.Popen(  # pylint: disable=consider-using-with
                [*probe, mode, output_path, f"--config={config_path}", f"--user-data={folder_path}", "--ci-mode"],
                cwd=REPO_PATH, env=environment)))

        for mode, output_path, process in processes:
            process.wait(timeout=180)

            with open(output_path, encoding="utf-8") as file_handle:
                cls.results[mode] = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_gtk_theme_is_painted_over(self):
        """The magenta is there: if GTK moved its theme, the other tests would pass without looking at anything."""

        with open(os.path.join(self.theme_path, "theme", "Default", "Default-dark.css"), encoding="utf-8") as file:
            self.assertGreater(file.read().count("#ff00ff"), 100)

    def test_icons_of_gtk_theme_are_ours(self):

        with open(os.path.join(self.theme_path, "theme", "Default", "Default-dark.css"), encoding="utf-8") as file:
            names = set(re.findall(r'-gtk-icontheme\("([^"]+?)(?:-rtl)?"\)', file.read())) - UNUSED_ICONS

        self.assertIn("pan-down-symbolic", names)

        for name in sorted(names):
            with self.subTest(icon=name):
                self.assertTrue(os.path.isfile(os.path.join(ICONS_PATH, f"{name}.svg")))

    def test_controls_have_our_style(self):

        for state, leftovers in self.results["controls"].items():
            if state != "field-menu-items":
                with self.subTest(state=state):
                    self.assertEqual(leftovers, [])

    def test_field_menu_has_our_icons(self):

        items = self.results["controls"]["field-menu-items"]
        self.assertIn("sd-mi-fl-cut", items["Cut"])
        self.assertIn("sd-mi-fl-document-copy", items["Copy"])
        self.assertIn("sd-mi-fl-clipboard-paste", items["Paste"])
        self.assertFalse(any("direction" in text.lower() for text in items))

    def test_places_have_our_style(self):

        self.assertGreater(len(self.results["places"]), 40)

        for place, leftovers in self.results["places"].items():
            if place == "dialog-color":
                # A spectrum with every colour, magenta and cyan too
                continue

            with self.subTest(place=place):
                self.assertEqual(leftovers, [])
