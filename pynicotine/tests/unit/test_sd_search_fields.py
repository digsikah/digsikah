# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Search fields: the same one everywhere. Esc empties it (and only then does Esc leave the page), and the magnifying
glass is 12 px, except over a list of pages with icons of 16 px, where it's in line with them."""

import os
import re

from unittest import TestCase

GUI_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "gtkgui")

# The Esc of the page empties the field first
PAGE_ESCAPE = {"sdcollectionpage.py", "sdprofile.py", "sdsettings.py", "sdhelp.py"}

# Settings and Help: over the icons of their pages. The palette and the wishes: inside a flyout.
# Downloads: in the line of the chips
OTHER_ICON = {"sdsettings.py", "sdhelp.py", "sdpalette.py", "sdsearchhome.py", "transfers.py"}


class SearchFieldsTest(TestCase):

    def get_fields(self):

        for file_name in sorted(os.listdir(GUI_PATH)):
            if not file_name.endswith(".py"):
                continue

            with open(os.path.join(GUI_PATH, file_name), encoding="utf-8") as file_handle:
                source = file_handle.read()

            for match in re.finditer(r"^ +(.+?) = (?:(\w+) = )?Gtk\.SearchEntry\(", source, re.MULTILINE):
                yield file_name, match.group(2) or match.group(1), source

            if file_name == "userbrowse.py":
                # Its field comes from the .ui
                yield file_name, "self.search_entry", source

    def test_escape_empties_it(self):

        fields = list(self.get_fields())
        self.assertGreater(len(fields), 8)

        for file_name, name, source in fields:
            if file_name in PAGE_ESCAPE:
                continue

            name = re.escape(name)
            self.assertRegex(source, fr'clear_on_escape\({name}\)|{name}\.connect\("stop-search"|clear_text\({name}\)',
                             file_name)

    def test_same_icon(self):

        for file_name, name, source in self.get_fields():
            if file_name not in OTHER_ICON:
                name = re.escape(name)
                self.assertRegex(source, fr'{name}, "sd-panel-search"|{name}\.add_css_class\("sd-panel-search"\)',
                                 file_name)
