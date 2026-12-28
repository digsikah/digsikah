# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Type ramp: text sizes come from the --sd-fs-* variables, so the size picked in Settings › Appearance moves all the
text at once and the hierarchy stays the same; weights are 400 and 600, as in the Windows 11 type ramp (no 700)."""

import os
import re

from unittest import TestCase

from pynicotine.gtkgui.widgets import sdtheme

CSS_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "gtkgui", "css", "style_souldigger.css")

# Letters inside a shape of fixed size (the initial in an avatar, the empty photo, a star used as an icon):
# they follow the shape, not the text
GLYPHS = {
    ".sd-avatar.large", ".sd-avatar.sd-avatar-card", "label.sd-profile-picture-empty",
    "box.sd-chat-profile-picture label.sd-profile-picture-empty",
    "label.sd-star-on, image.sd-star-on", "label.sd-star-off, image.sd-star-off",
    "label.sd-profile-initial.sd-profile-initial-large", ".sd-person-avatar",
    ".sd-artist-circle.sd-artist-circle-small label.sd-cover-initial",
    ".sd-artist-circle.sd-artist-circle-large label.sd-cover-initial",
    "label.sd-artist-initial",
    ".sd-person-avatar.sd-person-avatar-small", ".sd-person-avatar.sd-person-avatar-large",
    "box.sd-room-picture > label"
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

    def test_every_text_size_has_every_step(self):

        for name, sizes in sdtheme.FONT_SIZES.items():
            self.assertEqual(len(sizes), 6, name)
            small, list_size, body, subtitle, title, _tab = sizes
            # The hierarchy is the same with every text size
            self.assertTrue(small <= list_size < body < subtitle < title, name)

        css = sdtheme.get_css()

        for step in ("small", "list", "body", "subtitle", "title", "tab"):
            self.assertIn(f"--sd-fs-{step}:", css)
