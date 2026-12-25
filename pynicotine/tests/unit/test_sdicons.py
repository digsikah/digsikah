# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re

from unittest import TestCase

BASE_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "gtkgui")
ICONS_PATH = os.path.join(BASE_PATH, "icons", "hicolor", "scalable", "actions")


class IconsTest(TestCase):

    def test_every_icon_exists(self):
        """A name without its file shows the broken picture of GTK, and only where it is used."""

        missing = set()

        for folder_path, _folders, file_names in os.walk(BASE_PATH):
            for file_name in file_names:
                if not file_name.endswith((".py", ".css", ".ui")):
                    continue

                with open(os.path.join(folder_path, file_name), encoding="utf-8") as file_handle:
                    names = re.findall(r"[\">](sd-[a-z0-9-]+-symbolic)[\"<]", file_handle.read())

                missing.update((name, file_name) for name in names
                               if not os.path.isfile(os.path.join(ICONS_PATH, name + ".svg")))

        self.assertEqual(missing, set())

    def test_lines_are_equally_thick(self):
        """Fluent draws its regular icons with a line of 1 px at 16 and 20, and of 1.5 at 24. At our 16 px, those of
        20 come out thinner than the ones beside them, so only the drawings of 16 and 24 are used. The marks of a check box are never beside another icon: they are the
        drawings of 12, the size of WinUI's."""

        for file_name in os.listdir(ICONS_PATH):
            if file_name.startswith("sd-tick-") or not file_name.startswith("sd-") or not file_name.endswith(".svg"):
                continue

            with open(os.path.join(ICONS_PATH, file_name), encoding="utf-8") as file_handle:
                self.assertRegex(file_handle.read(), r'viewBox="0 0 (16|24) \1"', file_name)
