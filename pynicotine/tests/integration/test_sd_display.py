# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch

from pynicotine.tests import check_display


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "Widgets need a display")
class DisplayTest(TestCase):

    def test_a_display_that_does_not_answer(self):
        """The tests say it, instead of closing with a segmentation fault."""

        with patch.dict(os.environ, {"DISPLAY": ":59999"}), self.assertRaisesRegex(RuntimeError, "doesn't answer"):
            check_display()
