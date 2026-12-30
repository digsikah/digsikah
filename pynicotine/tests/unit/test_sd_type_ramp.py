# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Type ramp: text sizes come from the --sd-fs-* variables, so the size picked in Settings › Appearance moves all the
text at once and the hierarchy stays the same; weights are 400 and 600, as in the Windows 11 type ramp (no 700)."""

import os
import re

from unittest import TestCase

from pynicotine.gtkgui.widgets import sdtheme

GUI_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "gtkgui")
CSS_PATH = os.path.join(GUI_PATH, "css", "style_souldigger.css")

# Letters inside a shape of fixed size (the initial in an avatar, the empty photo, a star used as an icon):
# they follow the shape, not the text
GLYPHS = {
    ".sd-avatar.large", ".sd-avatar.sd-avatar-card", "label.sd-profile-picture-empty",
    "box.sd-chat-profile-picture label.sd-profile-picture-empty",
    "label.sd-star-on, image.sd-star-on", "label.sd-star-off, image.sd-star-off",
    "label.sd-profile-initial.sd-profile-initial-large", ".sd-person-avatar",
    ".sd-artist-circle.sd-artist-circle-small label.sd-cover-initial",
    ".sd-artist-circle.sd-artist-circle-large label.sd-cover-initial",
    ".sd-artist-circle.sd-artist-circle-chosen label.sd-cover-initial",
    "label.sd-artist-initial",
    ".sd-person-avatar.sd-person-avatar-small", ".sd-person-avatar.sd-person-avatar-large"
}

# The conversations use the ramp too
PENDING = set()


def _rules():

    with open(CSS_PATH, encoding="utf-8") as file_handle:
        css = re.sub(r"/\*.*?\*/", "", file_handle.read(), flags=re.S)

    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        yield " ".join(match.group(1).split()), match.group(2)


class TypeRampTest(TestCase):

    def test_sizes_come_from_the_ramp(self):

        loose = []

        for selector, body in _rules():
            for value in re.findall(r"font-size:\s*([^;]+)", body):
                if value.strip().startswith("var(--sd-fs-") or selector in GLYPHS or selector in PENDING:
                    continue

                loose.append(f"{selector} {{ font-size: {value} }}")

        self.assertEqual(loose, [], "Use a class of the type ramp (.sd-caption, .sd-body-strong…) or "
                                    "var(--sd-fs-…), not a size in px (style_souldigger.css, section 2)")

    def test_no_bold(self):

        bold = [selector for selector, body in _rules()
                if re.search(r"font-weight:\s*(bold|bolder|[7-9]00)\b", body)]

        self.assertEqual(bold, [], "Windows 11 uses semibold (600), never bold (700)")

    def test_no_bold_in_the_texts(self):
        """<b> is 700 whatever the CSS says: <span weight='600'> is the semibold of the rest."""

        bold = []

        for folder_path, _folders, files in os.walk(GUI_PATH):
            for name in files:
                if not name.endswith(".py") or name == "theme.py":  # the fonts someone chooses, by name
                    continue

                with open(os.path.join(folder_path, name), encoding="utf-8") as file_handle:
                    for number, line in enumerate(file_handle, 1):
                        if re.search(r"<b>|weight=['\"]?(bold|[7-9]00)|Weight\.(BOLD|HEAVY|ULTRABOLD)", line):
                            bold.append(f"{name}:{number}")

        self.assertEqual(bold, [])

    def test_what_goes_with_the_name_of_an_album_is_lighter(self):
        """The first cell of an album row is semibold (sd-group-row): only the name has to look so."""

        for name in ("search.py", "transfers.py"):
            with open(os.path.join(GUI_PATH, name), encoding="utf-8") as file_handle:
                self.assertNotIn("<span alpha='70%'>", file_handle.read(), name)

    def test_every_text_size_has_every_step(self):

        for name, sizes in sdtheme.FONT_SIZES.items():
            self.assertEqual(len(sizes), 7, name)
            small, list_size, body, large, subtitle, title, _tab = sizes
            # The hierarchy is the same with every text size
            self.assertTrue(small <= list_size < body < large < subtitle < title, name)

        css = sdtheme.get_css()

        for step in ("small", "list", "body", "large", "subtitle", "title", "tab"):
            self.assertIn(f"--sd-fs-{step}:", css)
