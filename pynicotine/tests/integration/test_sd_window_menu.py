# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re

from pathlib import Path
from unittest import skipIf
from unittest import TestCase

GUI_PATH = Path(__file__).parents[2] / "gtkgui"


class WindowMenuTest(TestCase):

    def test_only_title_bars_have_the_menu_of_windows(self):
        """A bare Gtk.WindowHandle shows Restore, Move, Size… with the right button, over a cover or a dialog too."""

        for path in GUI_PATH.rglob("*"):
            if path.suffix not in {".py", ".ui"} or path.name == "sdwindowhandle.py":
                continue

            with self.subTest(path=path.name):
                self.assertIsNone(re.search(r"WindowHandle(\(|\.new|\")", path.read_text(encoding="utf-8")),
                                  "Use new_window_handle")

    @skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
            reason="Needs a display (e.g. xvfb-run)")
    def test_a_handle_only_moves_the_window(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        # pylint: disable-next=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdwindowhandle import new_window_handle

        handle = new_window_handle(Gtk.Box())
        phases = {type(controller): controller.get_propagation_phase()
                  for controller in tuple(handle.observe_controllers())}

        self.assertEqual(phases[Gtk.GestureClick], Gtk.PropagationPhase.NONE)
        self.assertNotEqual(phases[Gtk.GestureDrag], Gtk.PropagationPhase.NONE)
