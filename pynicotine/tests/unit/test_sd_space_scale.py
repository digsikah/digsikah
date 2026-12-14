# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Scale of spaces (D-201, D-623): margins and paddings use the values of the scale, so the same job gets the
same space everywhere (the 16 px inside every card, D-524; the 12 px between blocks, D-375). A value off the
scale needs a reason: the inside of a control drawn as WinUI draws it, or the chat bubbles."""

import os
import re

from unittest import TestCase

CSS_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "gtkgui", "css", "style_souldigger.css")

# 1 only for hairlines; 20 is the air around every section (D-375)
SCALE = {0, 1, 2, 4, 8, 12, 16, 20, 24, 32, 48}

# The inside of a control, with the values of its WinUI twin (TextBox 10 px, slider thumb, toggle knob…) or
# the few px that center a thin separator or a small badge on its row
CONTROLS = {
    "entry, spinbutton", "scale", "scale > trough > slider", "scale:active > trough > slider",
    "scale:hover > trough > slider", "switch > slider", "treeview.view > header > button", "button.sd-pill",
    "button.sd-rowbtn", ".sd-chip", "box.sd-chip.sd-chip-removable", ".sd-search-home-chip > button",
    "label.sd-cell-tag", "label.sd-subtab-count", ".sd-segmented",
    ".sd-selector-bar > button.sd-view-tab, .sd-selector-bar > button.sd-view-tab:hover",
    ".sd-users-tabs button.sd-view-tab", ".sd-tab-sep", ".sd-tabsep", ".sd-toolbar-actions separator.sd-bar-sep",
    "separator.sd-tabrow-separator", ".sd-chat-arrow-count", ".sd-composer-field button.sd-composer-button",
    "button.sd-me-item .sd-me-status-dot", "notebook.sd-search-tabs > header > tabs > tab",
    "notebook.sd-search-tabs > header > tabs > tab button", "list.sd-chat-list button.sd-row-close",
    ".sd-profile-section button.sd-profile-add", "button.sd-users-me"
}

# The chat bubbles: their own measures, set with the bubbles (D-540)
BUBBLES = {
    ".sd-bubble", ".sd-bubble-away", ".sd-bubble-day", ".sd-bubble-quote", ".sd-bubble-time",
    ".sd-bubble-transfer", "label.sd-bubble-event"
}

# Still off the scale; take them out of here when they are put right (no new ones)
PENDING = {
    ".sd-room-tabs", ".sd-copied-toast > contents",
    "button.sd-activity-item", "button.sd-users-news-item", "button.sd-me-item", "button.sd-chat-intro-link",
    "popover.sd-teaching-tip > contents"
}


class SpaceScaleTest(TestCase):

    def test_spaces_come_from_the_scale(self):

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.S)

        loose = []

        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            selector = " ".join(match.group(1).split())

            if selector in CONTROLS | BUBBLES | PENDING:
                continue

            for prop, value in re.findall(r"((?:padding|margin)[a-z-]*)\s*:\s*([^;]+)", match.group(2)):
                if any(abs(int(number)) not in SCALE for number in re.findall(r"(-?\d+)px", value)):
                    loose.append(f"{selector} {{ {prop}: {value.strip()} }}")

        self.assertEqual(loose, [], "Use a space of the scale (4 · 8 · 12 · 16 · 24 · 32 · 48; D-201, D-623): "
                                    "the same job gets the same space everywhere")

    def test_lists_of_one_line_have_rows_of_36_px(self):
        """D-626 (Víctor's card): the rows of every list of one line are 36 px, as Windows 11's standard
        density; the tables of files keep their 24 px (D-200)."""

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.S)

        heights = {}

        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            selector = " ".join(match.group(1).split())

            for value in re.findall(r"(?<![a-z-])min-height\s*:\s*(\d+)px", match.group(2)):
                heights[selector] = int(value)  # the last rule wins, as in CSS

        for selector in ("list.sd-chat-list > row", "listview.sd-folder-tree > row",
                         "columnview.sd-browse-tree > listview > row", "list.sd-settings-sidebar > row",
                         "list.sd-users-list > row", "list.sd-order-list > row", "list.sd-browse-home-list > row",
                         "list.sd-nav > row"):
            with self.subTest(selector=selector):
                self.assertEqual(heights.get(selector), 36, "a list of one line has rows of 36 px (D-626)")
