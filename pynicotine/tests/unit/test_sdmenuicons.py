# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The icons of the right-click menus exist, have their CSS, and belong to real menu items."""

import os
import re

from unittest import TestCase

import pynicotine

from pynicotine.gtkgui.widgets.sdmenuicons import FIELD_MENU_ICONS
from pynicotine.gtkgui.widgets.sdmenuicons import MENU_ICONS
from pynicotine.gtkgui.widgets.sdmenuicons import MENU_ICONS_BY_ID
from pynicotine.gtkgui.widgets.sdmenuicons import get_css_class

GTKGUI_PATH = os.path.join(os.path.dirname(pynicotine.__file__), "gtkgui")
ICONS_PATH = os.path.join(GTKGUI_PATH, "icons", "hicolor", "scalable", "actions")
CSS_PATH = os.path.join(GTKGUI_PATH, "css", "style_souldigger.css")


def _read_gtkgui_code():

    texts = []

    for folder, _folders, files in os.walk(GTKGUI_PATH):
        for file_name in files:
            if file_name.endswith(".py") and file_name != "sdmenuicons.py":
                with open(os.path.join(folder, file_name), encoding="utf-8") as file_handle:
                    texts.append(file_handle.read())

    return "\n".join(texts)


class MenuIconsTest(TestCase):

    def test_every_icon_exists_and_has_its_css(self):

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = file_handle.read()

        for icon_name in {*MENU_ICONS.values(), *MENU_ICONS_BY_ID.values(), *FIELD_MENU_ICONS.values()}:
            self.assertTrue(os.path.isfile(os.path.join(ICONS_PATH, icon_name + ".svg")), icon_name)
            self.assertIn(f'modelbutton.{get_css_class(icon_name)} {{ background-image: -gtk-icontheme("{icon_name}")',
                          css)

    def test_every_text_is_a_menu_item_of_the_code(self):
        """A text with a typo would never get its icon."""

        code = _read_gtkgui_code()

        for text in MENU_ICONS:
            self.assertIn(f'_("{text}")', code, text)

        for item_id in MENU_ICONS_BY_ID:
            self.assertTrue(re.search(r'"#" \+ "' + item_id + '"', code), item_id)

    def test_every_menu_of_your_pages_has_its_icons(self):
        """One without it left its menu halfway, and an error came out instead."""

        texts = re.findall(r'append_menu_item\(\s*\w+, _\("([^"]+)"\)', _read_gtkgui_code())

        self.assertIn("Shuffle", texts)

        for text in texts:
            self.assertIn(text, MENU_ICONS)

    def test_shared_folders_as_its_section(self):
        """What takes you to Shared folders has the icon of the section, in a menu and in a button."""

        self.assertEqual(MENU_ICONS["Show in Shared folders"], "sd-shared-folder-symbolic")
        self.assertRegex(_read_gtkgui_code(), r'_and_label\("sd-shared-folder-symbolic", _\("Folders"\)\),\s+'
                                              r'tooltip_text=_\("Show in Shared folders"\)')

    def test_one_icon_one_meaning(self):
        """The same icon for commands that do different things would confuse. The icons that are shared are listed
        here on purpose: they do the same thing in different places."""

        shared = {
            "sd-open-external-symbolic", "sd-folder-open-symbolic", "sd-retry-symbolic", "sd-search-symbolic",
            "sd-remove-symbolic", "sd-fl-document-copy-symbolic", "sd-chat-symbolic", "sd-person-symbolic",
            "sd-attach-symbolic", "sd-fl-gift-symbolic", "sd-clear-symbolic", "sd-arrow-download-symbolic",
            "sd-arrow-upload-symbolic", "sd-folder-arrow-down-symbolic",
            # Show in their folders opens their Folders, like Folders; Pin and Unpin are one command that toggles
            "sd-browse-symbolic", "sd-fl-pin-symbolic",
            # On request, and asking for it: as the button of what they have locked
            "sd-lock-symbolic",
            # The link in a chat message, and the slsk:// link of a file
            "sd-link-symbolic",
            # Leave a room, from the menu of the list and from the one of Nicotine+
            "sd-fl-sign-out-symbolic",
            # Who can download your locked files, from a user and from a folder
            "sd-key-symbolic",
            # Ban someone, and the list of the banned ones
            "sd-prohibited-symbolic",
            # Pause a download, and add downloads already paused
            "sd-pause-symbolic",
            # Hide a user's picture, a card of Statistics, and a file from everyone without access: all can be shown
            # again
            "sd-eye-off-symbolic",
            # Edit a wish or a rule, and the public note of a file
            "sd-edit-symbolic",
            # Where something is, in a list from many folders: in the history, and in other people's
            "sd-fl-folder-arrow-right-symbolic",
            # Check the FLACs, for the first time or again
            "sd-fl-checkmark-circle-symbolic",
            # Stop what is going on: a download, and checking the FLACs
            "sd-dismiss-symbolic",
            # What takes you to Shared folders, from your collection and from a search
            "sd-shared-folder-symbolic",
            # A new group, and a new list of songs
            "sd-add-symbolic",
            # Keep a list in a file: of songs, or of what is in Statistics
            "sd-fl-save-symbolic"
        }
        counts = {}

        for icon_name in list(MENU_ICONS.values()) + list(MENU_ICONS_BY_ID.values()):
            counts[icon_name] = counts.get(icon_name, 0) + 1

        for icon_name, count in counts.items():
            if count > 1:
                self.assertIn(icon_name, shared, icon_name)

        # A file and a folder are not the same download
        self.assertNotEqual(MENU_ICONS_BY_ID["download_files"], MENU_ICONS_BY_ID["download_folder"])
        self.assertNotEqual(MENU_ICONS_BY_ID["upload_files"], MENU_ICONS_BY_ID["upload_folder"])

    def test_a_button_has_the_icon_of_its_menu_item(self):
        """The same command, the same icon: people learn it once. A button without text depends on it."""

        def plain(text):
            return text.replace("_", "").rstrip("….").strip()

        menu_icons = {}

        for text, icon_name in MENU_ICONS.items():
            menu_icons.setdefault(plain(text), set()).add(icon_name)

        code = _read_gtkgui_code()
        name = r'_\("((?:[^"\\]|\\.)+)"\)'
        icon = r'"(sd-[a-z0-9-]+-symbolic)"'
        buttons = [(match[1], match[0]) for match in re.findall(
            r'Gtk\.Button\(\s*icon_name=' + icon + r',[^()]*?tooltip_text=' + name, code)]
        buttons += re.findall(
            r'with_icon\(\s*Gtk\.Button\((?:[^()]|\([^()]*\))*?label=' + name + r'(?:[^()]|\([^()]*\))*\),\s*' + icon,
            code)

        self.assertGreater(len(buttons), 20)

        # The trash of a menu takes rows out of a list; the × of a rule or a card takes away the element it is on
        elements = {("Remove", "sd-dismiss-symbolic"), ("Remove from list", "sd-dismiss-symbolic")}

        for text, icon_name in buttons:
            if plain(text) in menu_icons and (text, icon_name) not in elements:
                self.assertIn(icon_name, menu_icons[plain(text)], text)
