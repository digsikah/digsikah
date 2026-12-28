# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The profile needs a display")
class OneProfileTest(TestCase):
    """There's one profile view for the whole program: the page you're looking at keeps it."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib
        from gi.repository import Gtk
        from pynicotine.gtkgui.sdchatperson import PersonViews

        self.context = GLib.MainContext.default()
        self.profile = Mock(username=None, sd_borrowed_by=None, widget=Gtk.Label(label="anna"))
        self.profile.show = lambda username: setattr(self.profile, "username", username)
        window = Mock()
        window.sd_users.person_profile = self.profile
        self.stack = Gtk.Stack()
        self.pages = {}

        for name in ("chat", "users"):
            card = Gtk.Box()
            self.pages[name] = views = PersonViews(window, Mock(widget=card))
            card.append(views.profile_holder)
            self.stack.add_named(card, name)

        self.window = Gtk.Window(child=self.stack)
        self.window.present()
        self.wait_for("chat")

    def tearDown(self):
        self.window.destroy()

    def wait_for(self, name):

        self.stack.set_visible_child_name(name)

        while not self.pages[name].owner.widget.get_mapped():
            self.context.iteration(True)

    def test_hidden_page_leaves_it(self):

        self.pages["chat"].take_profile("anna")
        # A long list of someone in Users has just come
        self.pages["users"].take_profile("boris")

        self.assertIs(self.profile.widget.get_parent(), self.pages["chat"].profile_holder)
        self.assertEqual(self.profile.username, "anna")

        self.wait_for("users")
        self.pages["users"].take_profile("boris")

        self.assertIs(self.profile.widget.get_parent(), self.pages["users"].profile_holder)
        self.assertEqual(self.profile.username, "boris")
