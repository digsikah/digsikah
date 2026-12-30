# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re

from unittest import TestCase

BASE_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "gtkgui")
SCALABLE_PATH = os.path.join(BASE_PATH, "icons", "hicolor", "scalable")
ICONS_PATH = os.path.join(SCALABLE_PATH, "actions")

# The icons that GTK puts by itself inside the controls we use, by its own names. Without a file of ours with that name,
# GTK draws its own
GTK_CONTROL_ICONS = {
    "arrows of menus, lists and fields": (
        "pan-down", "pan-end", "pan-start", "pan-up", "go-next", "go-previous", "open-menu"),
    "number field": ("value-decrease", "value-increase"),
    "search and text fields": ("system-search", "edit-find", "edit-clear", "caps-lock", "view-reveal", "view-conceal"),
    "emoji chooser": (
        "emoji-recent", "emoji-people", "emoji-body", "emoji-nature", "emoji-food", "emoji-travel", "emoji-activities",
        "emoji-objects", "emoji-symbols", "emoji-flags"),
    "touch menu of a field": ("edit-cut", "edit-copy", "edit-paste"),
    "chosen item of a list": ("object-select",),
    "close button": ("window-close",)
}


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

    def test_every_other_name_is_ours_too(self):
        """An icon asked for by a general name (edit-find-symbolic) comes from GTK, or from the system, if we don't have
        it."""

        ours = {os.path.splitext(file_name)[0]
                for _folder_path, _folders, file_names in os.walk(SCALABLE_PATH) for file_name in file_names}
        missing = set()

        for folder_path, _folders, file_names in os.walk(BASE_PATH):
            for file_name in file_names:
                if file_name.endswith((".py", ".css", ".ui")):
                    with open(os.path.join(folder_path, file_name), encoding="utf-8") as file_handle:
                        names = re.findall(r"[\"'>]([a-z0-9_]+(?:-[a-z0-9_]+)*-symbolic)[\"'<]", file_handle.read())

                    missing.update((name, file_name) for name in names if name not in ours)

        self.assertEqual(missing, set())

    def test_icons_inside_the_controls_of_gtk_are_ours(self):

        for control, names in GTK_CONTROL_ICONS.items():
            for name in names:
                with self.subTest(control=control, icon=name):
                    self.assertTrue(os.path.isfile(os.path.join(ICONS_PATH, f"{name}-symbolic.svg")))

    def test_no_drawing_of_nicotine(self):
        """Every icon is drawn by us or comes from Fluent. The program is a fork, but it has its own look."""

        inherited = []

        for folder_path, _folders, file_names in os.walk(SCALABLE_PATH):
            for file_name in file_names:
                if not file_name.endswith(".svg"):
                    # Among others, what Python compiles from each __init__.py
                    continue

                with open(os.path.join(folder_path, file_name), encoding="utf-8") as file_handle:
                    if "Nicotine+ Contributors" in file_handle.read():
                        inherited.append(file_name)

        self.assertEqual(inherited, [])

    def test_lines_are_equally_thick(self):
        """Fluent draws its regular icons with a line of 1 px at 16 and 20, and of 1.5 at 24. At our 16 px, those of
        20 come out thinner than the ones beside them, so only the drawings of 16 and 24 are used. The marks
        of a check box are never beside another icon: they are the drawings of 12, the size of WinUI's. Nor
        are those of a cover that is missing: from 36 px up, the thin line is the one that doesn't look heavy."""

        for file_name in os.listdir(ICONS_PATH):
            if (file_name.startswith(("sd-tick-", "sd-cover-")) or not file_name.startswith("sd-")
                    or not file_name.endswith(".svg")):
                continue

            with open(os.path.join(ICONS_PATH, file_name), encoding="utf-8") as file_handle:
                self.assertRegex(file_handle.read(), r'viewBox="[01] [01] (16|24) \1"', file_name)
