# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The colour of a cover behind the pane of Shared folders never makes its grey text hard to read."""

from unittest import TestCase

try:
    from pynicotine.gtkgui.sddetails import _get_luminance
    from pynicotine.gtkgui.sddetails import get_ambient_colour
except (ImportError, ValueError):
    get_ambient_colour = None  # no GTK here

# The pane (with a bit of margin, for Mica) and the grey text on it (--sd-t2)
THEMES = {True: ((0.17, 0.18, 0.2), (0.67, 0.67, 0.67)), False: ((0.92, 0.94, 0.95), (0.282, 0.282, 0.282))}


class AmbientTest(TestCase):

    def test_grey_text_can_be_read(self):

        if get_ambient_colour is None:
            self.skipTest("GTK not available")

        for is_dark, (ground, text) in THEMES.items():
            for hue in range(24):
                for saturation in (0, 0.5, 1):
                    *colour, alpha = get_ambient_colour(hue / 24, saturation, is_dark)
                    luminance = _get_luminance(
                        [below * (1 - alpha) + value * alpha for below, value in zip(ground, colour)])
                    lighter, darker = sorted((luminance, _get_luminance(text)), reverse=True)
                    self.assertGreaterEqual((lighter + 0.05) / (darker + 0.05), 4.5, (is_dark, hue, saturation))
