# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The results of History are told apart without their colour: by their icon."""

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class HistoryResultsTest(TestCase):

    def test_what_arrived_has_its_own_icon(self):

        # pylint: disable=import-outside-toplevel
        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdprofile import describe_result

        def get_icon(result, reason=None, locked=False):
            return describe_result({"result": result, "reason": reason, "locked": locked})[2]

        finished = {get_icon("done"), get_icon("done", locked=True)}
        others = {get_icon("denied"), get_icon("denied", "no_share"), get_icon("denied", "locked"),
                  get_icon("banned"), get_icon("cancelled"), get_icon("failed")}

        self.assertEqual(len(finished), 1)
        self.assertFalse(finished & others)
        # A refusal isn't an error
        self.assertNotEqual(get_icon("denied"), get_icon("failed"))
