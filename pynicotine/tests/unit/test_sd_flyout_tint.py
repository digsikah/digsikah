# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import itertools

from unittest import TestCase

from pynicotine.gtkgui.widgets.sdflyouttint import DARK_BASE, DARK_MAX_SHIFT, LIGHT_BASE
from pynicotine.gtkgui.widgets.sdflyouttint import get_flyout_colour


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
            (True, DARK_BASE, ((236,) * 3, (171,) * 3, (149,) * 3)),
            (False, LIGHT_BASE, ((27,) * 3, (85,) * 3, (102,) * 3))
        ):
            for wallpaper in itertools.product(range(0, 256, 51), repeat=3):
                colour = get_flyout_colour(wallpaper, is_dark)

                for text in texts:
                    self.assertGreaterEqual(get_contrast(text, colour), get_contrast(text, (base,) * 3) - 0.001,
                                            (wallpaper, colour, text))

    def test_a_grey_wallpaper_leaves_the_grey(self):
        for value in (0, 90, 255):
            self.assertEqual(get_flyout_colour((value,) * 3, True), (DARK_BASE,) * 3)
            self.assertEqual(get_flyout_colour((value,) * 3, False), (LIGHT_BASE,) * 3)

    def test_hue_of_the_wallpaper(self):

        red, green, blue = get_flyout_colour((10, 60, 120), True)
        self.assertTrue(red < green < blue)
        self.assertLessEqual(blue - DARK_BASE, DARK_MAX_SHIFT)
