# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "Dialogs need a display")
class DialogsOnDialogsTest(TestCase):

    def test_shown_again_with_another_on_top(self):
        """Two dialogs, each on top of the other, hung the program."""

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.core import core
        core.init_components(enabled_components=set(), isolated_mode=True)
        self.addCleanup(core.quit)
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.dialogs import Dialog
        from pynicotine.gtkgui.widgets.window import Window

        window = Window(Gtk.Window(default_width=600, default_height=400))
        application = SimpleNamespace(window=window)
        self.addCleanup(window.widget.destroy)
        self.addCleanup(Window.active_dialogs.clear)
        below, above, other = (Dialog(application, content_box=Gtk.Box(), width=200, height=100) for _ in range(3))

        for dialog in (below, above, other, below, above):
            dialog.present()

            for each in (below, above, other):
                parents = []
                parent = each.widget.get_transient_for()

                while parent is not None and len(parents) < 10:
                    parents.append(parent)
                    parent = parent.get_transient_for()

                self.assertNotIn(each.widget, parents)
                self.assertLess(len(parents), 10)
