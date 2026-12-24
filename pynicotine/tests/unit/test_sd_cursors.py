# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The hand cursor is only for links in a text, as Windows says ("it is imperative not to use the hand pointer for other
purposes"). Buttons, rows and cells keep the arrow."""

import os
import re

from unittest import TestCase

import pynicotine

# Found through the package, not this file: packaging (e.g. Debian) runs the tests from a copy of them
GTKGUI_FOLDER = os.path.join(os.path.dirname(pynicotine.__file__), "gtkgui")
HAND = re.compile(r"""["'](pointer|hand\d?)["']""")

# The links inside a text view
ALLOWED = {os.path.join("widgets", "textview.py")}


class CursorsTest(TestCase):

    def test_hand_only_for_links(self):

        found = []

        for folder_path, _folder_names, file_names in os.walk(GTKGUI_FOLDER):
            for file_name in file_names:
                file_path = os.path.join(folder_path, file_name)
                relative_path = os.path.relpath(file_path, GTKGUI_FOLDER)

                if not file_name.endswith((".py", ".ui")) or relative_path in ALLOWED:
                    continue

                with open(file_path, encoding="utf-8") as file_handle:
                    for line_number, line in enumerate(file_handle, start=1):
                        if HAND.search(line):
                            found.append(f"{relative_path}:{line_number}")

        self.assertEqual(found, [], "Use a button, with the arrow cursor")
