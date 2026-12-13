# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ast
import os
import re

from unittest import TestCase

BASE_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "gtkgui")
ICONS_PATH = os.path.join(BASE_PATH, "icons", "hicolor", "scalable", "actions")


def _read_glyph(icon_name):
    """The drawing of an icon without its comments, so that two names for the same glyph count as one."""

    with open(os.path.join(ICONS_PATH, f"{icon_name}.svg"), encoding="utf-8") as file_handle:
        return re.sub(r"<!--.*?-->", "", file_handle.read(), flags=re.S).strip()


class SettingsIconsTest(TestCase):
    """D-504: in Settings, no option repeats the icon of another option or of a section of the sidebar."""

    def test_no_icon_repeats(self):

        with open(os.path.join(BASE_PATH, "sdsettings.py"), encoding="utf-8") as file_handle:
            source = file_handle.read()

        option_icons = {}
        section_option_icons = {}

        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id == "OPTION_ICONS":
                    option_icons = ast.literal_eval(node.value)
                elif node.targets[0].id == "SECTION_OPTION_ICONS":
                    section_option_icons = ast.literal_eval(node.value)

        section_icons = re.findall(r'^\s+\("[a-z]+", _\("[^"]+"\), "(sd-[a-z-]+)", [a-z]+\),?$', source, flags=re.M)

        self.assertEqual(len(section_icons), 12)
        self.assertTrue(option_icons)

        seen = {}

        for owner, icon_name in ([(f"section {icon}", icon) for icon in section_icons]
                                 + list(option_icons.items())
                                 + [(f"{section}: {title}", icon)
                                    for (section, title), icon in section_option_icons.items()]):
            glyph = _read_glyph(icon_name)
            self.assertNotIn(glyph, seen, msg=f"«{owner}» repeats the icon of «{seen.get(glyph)}» ({icon_name})")
            seen[glyph] = owner
