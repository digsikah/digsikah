# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import itertools
import os
import re

from unittest import TestCase

from pynicotine.gtkgui.widgets import sdflyouttint
from pynicotine.gtkgui.widgets.sdflyouttint import DARK_BASE, DARK_DIALOG, DARK_DIALOG_FOOTER, DARK_MAX_SHIFT
from pynicotine.gtkgui.widgets.sdflyouttint import LIGHT_BASE, LIGHT_DIALOG, LIGHT_DIALOG_FOOTER
from pynicotine.gtkgui.widgets.sdflyouttint import get_flyout_colour

CSS_PATH = os.path.join(os.path.dirname(sdflyouttint.__file__), "..", "css", "style_souldigger.css")
DARK_TEXTS = ((236,) * 3, (171,) * 3, (149,) * 3)
LIGHT_TEXTS = ((27,) * 3, (85,) * 3, (102,) * 3)


def get_luminance(colour):

    channels = [value / 255 for value in colour]
    red, green, blue = (value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def get_contrast(first, second):
    darker, lighter = sorted((get_luminance(first), get_luminance(second)))
    return (lighter + 0.05) / (darker + 0.05)


class FlyoutTintTest(TestCase):
    """Menus and flyouts with the hue of the wallpaper."""

    def test_text_reads_as_well_as_on_the_grey(self):

        for is_dark, base, texts in (
            (True, (DARK_BASE,) * 3, DARK_TEXTS),
            (True, DARK_DIALOG, DARK_TEXTS),
            (True, DARK_DIALOG_FOOTER, DARK_TEXTS),
            (False, (LIGHT_BASE,) * 3, LIGHT_TEXTS),
            (False, LIGHT_DIALOG, LIGHT_TEXTS),
            (False, LIGHT_DIALOG_FOOTER, LIGHT_TEXTS)
        ):
            for wallpaper in itertools.product(range(0, 256, 51), repeat=3):
                colour = get_flyout_colour(wallpaper, is_dark, base)

                for text in texts:
                    self.assertGreaterEqual(get_contrast(text, colour), get_contrast(text, base) - 0.001,
                                            (wallpaper, colour, text))

    def test_a_grey_wallpaper_leaves_the_grey(self):
        for value in (0, 90, 255):
            self.assertEqual(get_flyout_colour((value,) * 3, True), (DARK_BASE,) * 3)
            self.assertEqual(get_flyout_colour((value,) * 3, False), (LIGHT_BASE,) * 3)

    def test_dialogs_start_from_their_own_colours(self):
        """The numbers here are those of style_souldigger.css, which can't be read from the tint."""

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = file_handle.read()

        for name, light, dark in (
            ("card", LIGHT_DIALOG, DARK_DIALOG),
            ("win", LIGHT_DIALOG_FOOTER, DARK_DIALOG_FOOTER)
        ):
            colours = re.findall(rf"^ +--sd-{name}: (#[0-9a-f]{{6}});", css, re.MULTILINE)[:2]
            self.assertEqual(colours, ["#%02x%02x%02x" % light, "#%02x%02x%02x" % dark])

    def test_boxes_of_a_dialog_can_be_told_from_it(self):
        """The body of a dialog has the colour of the cards, so a box in it needs another one."""

        with open(CSS_PATH, encoding="utf-8") as file_handle:
            css = file_handle.read()

        for box in ("sd-card", "sd-wizard-note"):
            rules = re.findall(rf"window\.sd-content-dialog \.{box}[^{{}}]*\{{([^}}]*)\}}", css)
            backgrounds = [re.search(r"background-color: ([^;]+);", rule).group(1) for rule in rules]
            self.assertEqual(backgrounds, ["var(--sd-win)"])

        for wallpaper in itertools.product(range(0, 256, 51), repeat=3):
            for is_dark, *bases in (
                (True, DARK_DIALOG, DARK_DIALOG_FOOTER), (False, LIGHT_DIALOG, LIGHT_DIALOG_FOOTER)
            ):
                body, box = (get_flyout_colour(wallpaper, is_dark, base) for base in bases)
                self.assertGreaterEqual(get_contrast(body, box), 1.1, wallpaper)

    def test_hue_of_the_wallpaper(self):

        red, green, blue = get_flyout_colour((10, 60, 120), True)
        self.assertTrue(red < green < blue)
        self.assertLessEqual(blue - DARK_BASE, DARK_MAX_SHIFT)
