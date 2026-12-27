# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ast
import os
import re

from unittest import TestCase

BASE_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "gtkgui")
# Settings and Help go in a centred reading column, never from edge to edge, so the switches don't end up far from their
# texts
CENTRED_PAGES = ("sdsettings.py", "sdhelp.py")
RESULTS_PAGE = os.path.join("widgets", "sdfindpage.py")
MAXIMUM_WIDTH = 1000  # Of the cards you see, as in Windows 11 Settings


def _read(file_name):
    with open(os.path.join(BASE_PATH, file_name), encoding="utf-8") as file_handle:
        return file_handle.read()


def _get_content_width(source):

    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], "id", None) == "CONTENT_WIDTH"):
            return ast.literal_eval(node.value)

    return None


class CentredPagesTest(TestCase):
    """Every page of Settings and Help is a PageColumn of CONTENT_WIDTH, always centred, and its cards are never
    wider than MAXIMUM_WIDTH. test_sd_settings_align measures the cards on a real window."""

    def test_column_is_a_reading_width(self):

        for file_name in CENTRED_PAGES:
            width = _get_content_width(_read(file_name))
            self.assertIsNotNone(width, f"{file_name} has no CONTENT_WIDTH")
            self.assertLessEqual(width, MAXIMUM_WIDTH, f"{file_name}: the column is too wide ({width} px)")

    def test_pages_are_clamped_and_centred(self):

        for file_name in CENTRED_PAGES:
            source = _read(file_name)
            # The menu on the left is the only scrolled part that isn't a page
            scrolled_children = [child for child in re.findall(r"Gtk\.ScrolledWindow\(child=([^\n]*)", source)
                                 if not child.startswith("self.sidebar")]
            self.assertTrue(scrolled_children, f"{file_name} has no scrolled pages")

            for child in scrolled_children:
                with self.subTest(file_name=file_name, child=child):
                    self.assertTrue(child.startswith("PageColumn("),
                                    f"{file_name}: a page isn't in a PageColumn: {child}")
                    self.assertIn("CONTENT_WIDTH", child)
                    self.assertNotIn("start=True", child)

    def test_results_use_the_same_column(self):

        self.assertIn("Gtk.ScrolledWindow(child=PageColumn(self.box, width)", _read(RESULTS_PAGE))

        for file_name in CENTRED_PAGES:
            self.assertRegex(_read(file_name), r"FindPage\(\s*self\.CONTENT_WIDTH,")

    def test_folders_of_someone_are_centred_too(self):

        source = _read("sdfolderpage.py")
        self.assertIn("self.widget = Clamp(card, OwnProfileView.WIDE_CONTENT_WIDTH + 2 * PAGE_MARGIN)", source)

    def test_clamp_centres_its_child(self):

        source = _read(os.path.join("widgets", "sdclamp.py"))
        self.assertIn("position.x = 0 if self.start else (width - child_width) // 2", source,
                      "Clamp no longer centres its child: Settings and the Help would stick to the menu")
