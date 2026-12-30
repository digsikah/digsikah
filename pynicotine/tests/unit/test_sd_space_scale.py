# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Scale of spaces: margins and paddings use the values of the scale, so the same job gets the same space everywhere
(the 16 px inside every card, the 12 px between blocks). A value off the scale needs a reason: the inside of a
control drawn as WinUI draws it."""

import os
import re

from unittest import TestCase

CSS_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "gtkgui", "css", "style_souldigger.css")

# 1 only for hairlines; 20 is the space around every section
SCALE = {0, 1, 2, 4, 8, 12, 16, 20, 24, 32, 48}

# The inside of a control, with the values of its WinUI twin (TextBox 10 px, slider thumb, toggle knob…) or
# the few px that center a thin separator or a small badge on its row
CONTROLS = {
    # "Move" in the menu of a card: its text in the column of the other items, 12 + 16 of the icon + 12
    "popover.menu box.sd-board-move",
    "entry, spinbutton", "button.sd-text-preview", "scale", "scale > trough > slider", "scale:active > trough > slider",
    "scale:hover > trough > slider", "switch > slider", "treeview.view > header > button", "button.sd-pill",
    "button.sd-rowbtn", ".sd-chip", "box.sd-chip.sd-chip-removable",
    "label.sd-cell-tag", "label.sd-subtab-count", ".sd-segmented",
    ".sd-selector-bar > button.sd-view-tab, .sd-selector-bar > button.sd-view-tab:hover",
    ".sd-users-tabs button.sd-view-tab", ".sd-tab-sep", ".sd-tabsep", ".sd-toolbar-actions separator.sd-bar-sep",
    "separator.sd-tabrow-separator", ".sd-chat-arrow-count",
    "dropdown > button",
    "button.sd-me-item .sd-me-status-dot", "notebook.sd-search-tabs > header > tabs > tab",
    "notebook.sd-search-tabs > header > tabs > tab button", "list.sd-chat-list button.sd-row-close",
    "button.sd-users-me",
    "window.sd-content-dialog button.sd-dialog-close",  # Its 32 px centred on a title of 20
    "button.sd-board-group-button",  # Its 32 px centred on the letters of a title of 18
    # A menu item with its icon column, like WinUI's MenuFlyoutItem: 12 + icon 16 + 12
    "popover.menu modelbutton.sd-mi-pad", "popover.menu modelbutton.sd-mi-ind > box",
    "popover.menu modelbutton.sd-mi-dot > box",
    # Where the picture of your profile goes over its band, and the texts beside it: 16 + the picture of 112 + 16
    ".sd-profile-ring", ".sd-profile-names",
    "menubutton.sd-visibility-tag",  # its letters of 12 on the line of a title of 14
    ".sd-profile-like.sd-with-picture",  # as a PersonPicture in a token: 4 around the picture
    # The capitals of an initial of 48 in the middle of its circle: not a space
    ".sd-artist-circle.sd-artist-circle-large label.sd-cover-initial",
    ".sd-artist-circle.sd-artist-circle-chosen label.sd-cover-initial"
}

# Still off the scale; take them out of here when they are put right (no new ones)
PENDING = set()


class SpaceScaleTest(TestCase):

    def test_spaces_come_from_the_scale(self):

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.S)

        loose = []

        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            selector = " ".join(match.group(1).split())

            if selector in CONTROLS | PENDING:
                continue

            for prop, value in re.findall(r"((?:padding|margin)[a-z-]*)\s*:\s*([^;]+)", match.group(2)):
                if any(abs(int(number)) not in SCALE for number in re.findall(r"(-?\d+)px", value)):
                    loose.append(f"{selector} {{ {prop}: {value.strip()} }}")

        self.assertEqual(loose, [], "Use a space of the scale (4 · 8 · 12 · 16 · 24 · 32 · 48): "
                                    "the same job gets the same space everywhere")

    def test_lists_of_one_line_have_rows_of_36_px(self):
        """The rows of every one-line list are 36 px, Windows 11's standard density, and those of the folder trees
        28 px, as its TreeView; the tables of files keep their 24 px."""

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.S)

        heights = {}

        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            selector = " ".join(match.group(1).split())

            for value in re.findall(r"(?<![a-z-])min-height\s*:\s*(\d+)px", match.group(2)):
                heights[selector] = int(value)  # the last rule wins, as in CSS

        for selector in ("listview.sd-folder-tree > row", "columnview.sd-browse-tree > listview > row",
                         "button.sd-tree-line"):
            with self.subTest(selector=selector):
                self.assertEqual(heights.get(selector), 28, "folder trees have WinUI's TreeViewItemMinHeight")

        for selector in ("list.sd-chat-list > row", "list.sd-settings-sidebar > row",
                         "list.sd-users-list > row", "list.sd-order-list > row", "list.sd-browse-home-list > row",
                         "list.sd-nav > row"):
            with self.subTest(selector=selector):
                self.assertEqual(heights.get(selector), 36, "a list of one line has rows of 36 px")

    def test_the_pill_is_as_far_as_in_windows(self):
        """What a chosen row starts with goes 12 px after the start of its 3 px pill, so 9 px of air, as the items of
        WinUI's NavigationView. In a table the pill is 4 px in and it all starts at 16, its title too."""

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.DOTALL)

        starts = {}
        pills = {}

        for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            for selector in " ".join(match.group(1).split()).split(", "):
                for value in re.findall(r"(?<![a-z-])padding\s*:\s*([^;]+)", match.group(2)):
                    sides = value.split()
                    starts[selector] = sides[3] if len(sides) == 4 else sides[1] if len(sides) > 1 else sides[0]

                for value in re.findall(r"padding-left\s*:\s*([^;]+)", match.group(2)):
                    starts[selector] = value.strip()

                for value in re.findall(r"background-position\s*:\s*([^;]+)", match.group(2)):
                    pills[selector] = value.strip()

        for selector in ("list.sd-chat-list > row", "list.sd-social-nav > row", "list.sd-inbox-list > row",
                         "list.sd-discover-people > row",
                         "list.sd-users-list > row", "list.sd-nav > row", "listview.sd-folder-tree > row",
                         "button.sd-tree-line", ".sd-wizard-step", "dropdown popover listview > row",
                         "columnview.sd-browse-tree > listview > row > cell:first-child"):
            with self.subTest(selector=selector):
                self.assertEqual(starts.get(selector), "12px")

        self.assertEqual(pills.get("columnview > listview > row:selected"), "4px center")

        for selector in ("columnview > listview > row > cell:first-child", "columnview > header > button:first-child"):
            with self.subTest(selector=selector):
                self.assertEqual(starts.get(selector), "16px")
