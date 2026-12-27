# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The text needs a display")
class ChatColoursTest(TestCase):

    def test_a_new_accent_with_a_chat_open(self):
        """Every tag of the text is asked for its colour, also the ones without one: it closed the program."""

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.core import core
        core.init_components(enabled_components=set(), isolated_mode=True)
        self.addCleanup(core.quit)
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.textview import ChatView

        scrolled = Gtk.ScrolledWindow()
        box = Gtk.Box()
        box.append(scrolled)
        window = Gtk.Window(child=box)
        self.addCleanup(window.destroy)
        view = ChatView(scrolled)
        missing = []

        view.textbuffer.get_tag_table().foreach(
            lambda tag: missing.append(tag) if not hasattr(tag, "color_id") else None)
        self.assertEqual(missing, [])
        view.update_tags()
