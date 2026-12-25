# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ScheduleTimelineTest(TestCase):

    def test_hours_fall_on_their_point(self):
        """At any width: boxes gave the leftover pixels to the first slots, so 9:00 was drawn at 9:20."""

        from pynicotine.gtkgui.widgets.sdtimeline import get_position  # pylint: disable=import-outside-toplevel

        for width in (300, 866, 886, 1000):
            with self.subTest(width=width):
                self.assertEqual(get_position(0, width), 0)
                self.assertAlmostEqual(get_position(9 * 60, width), width * 9 / 24, delta=0.5)
                self.assertAlmostEqual(get_position(18 * 60, width), width * 18 / 24, delta=0.5)
                self.assertEqual(get_position(24 * 60, width), width)

    def test_ranges(self):

        from pynicotine.gtkgui.widgets.sdtimeline import get_lit_ranges  # pylint: disable=import-outside-toplevel

        self.assertEqual(get_lit_ranges(540, 1080), [(540, 1080)])
        self.assertEqual(get_lit_ranges(1320, 420), [(0, 420), (1320, 1440)])
        self.assertEqual(get_lit_ranges(1080, 0), [(1080, 1440)])
        self.assertEqual(get_lit_ranges(540, 540), [])
        self.assertEqual(get_lit_ranges(None, 540), [])
