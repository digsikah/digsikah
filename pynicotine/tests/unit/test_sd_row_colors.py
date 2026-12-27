# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The selected row of a list keeps its colour under the mouse, a bit stronger."""

import os
import re

from unittest import TestCase

import pynicotine

CSS_PATH = os.path.join(os.path.dirname(pynicotine.__file__), "gtkgui", "css", "style_souldigger.css")
COLORED_LISTS = ("columnview > listview", "listview.sd-rows", "list.sd-rows", "listview.sd-folder-tree",
                 "list.sd-wishes-list", "list.sd-request-list")


def get_weight(selector):
    """What GTK compares when two rules fit: classes and states first, then the names of the pieces."""

    return len(re.findall(r"[.:][\w-]+", selector)), len(re.findall(r"(?:^|[\s>])([a-z]+)", selector))


class RowColorsTest(TestCase):

    def test_the_grey_for_any_list_never_covers_the_accent(self):

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.DOTALL)

        rules = {}

        for selectors, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css):
            if "background-color" in body:
                for selector in selectors.split(","):
                    rules[" ".join(selector.split())] = body

        # Those for a row of any list, with nothing before it
        general = [selector for selector in rules if re.fullmatch(r"row\S*:(selected|hover)\S*", selector)]
        self.assertIn("row:selected:hover", general)

        for name in COLORED_LISTS:
            selector = f"{name} > row:selected:hover"
            self.assertIn("--sd-row-chosen-hover", rules[selector])

            for other in general:
                with self.subTest(selector=selector, other=other):
                    self.assertGreater(get_weight(selector), get_weight(other))
