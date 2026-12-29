# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The marks need a display")
class FlacMarksTest(TestCase):
    """A FLAC that was checked never looks like one that wasn't."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui import sdflaccheck
        self.sdflaccheck = sdflaccheck

    def test_mark_of_a_song_and_of_an_album(self):

        for results, icon_name in (
            (["ok"], "sd-checkmark-symbolic"),
            (["unclear"], "sd-question-symbolic"),
            (["ok", "ok"], "sd-checkmark-symbolic"),
            (["ok", "unclear"], "sd-question-symbolic"),
            ([], None),
            ([None], None),
            (["not_checked"], None),
            (["unclear", None], None),
            # A problem has its own mark
            (["suspect"], None),
            (["ok", "unclear", "suspect"], None)
        ):
            with self.subTest(results=results):
                mark = self.sdflaccheck.get_checked_mark(results)
                self.assertEqual(mark[0] if mark else None, icon_name)

        # The album says how many
        self.assertIn(_("%(num)s without a clear answer") % {"num": 1},
                      self.sdflaccheck.get_checked_mark(["ok", "unclear"])[2])

    def test_details_pane(self):

        results = {"a.flac": "ok", "b.flac": "unclear", "c.flac": None}
        checker = SimpleNamespace(is_waiting=lambda _path: False, get_file_result=results.get)

        with patch.object(self.sdflaccheck.core, "filechecker", checker):
            for paths, icon_name, text in (
                (["a.flac"], "sd-checkmark-symbolic", _("Checked")),
                (["b.flac"], "sd-question-symbolic", _("Checked, without a clear answer")),
                (["a.flac", "b.flac", "cover.jpg"], "sd-question-symbolic",
                 _("%(num)s of %(total)s without a clear answer") % {"num": 1, "total": 2})
            ):
                line = self.sdflaccheck.CheckLine(paths)
                self.assertTrue(line.get_visible())
                self.assertEqual((line.icon.get_icon_name(), line.label.get_text()), (icon_name, text))

            self.assertFalse(self.sdflaccheck.CheckLine(["c.flac"]).get_visible())
