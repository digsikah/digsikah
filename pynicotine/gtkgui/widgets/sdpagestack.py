# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A Gtk.Stack whose pages cost nothing while you aren't in them.

GTK keeps the styles of the hidden pages of a stack up to date. When the window is maximized, restored or minimized, the
style of every widget is worked out again before anything is painted: on your profile, 4,000 of them with only 165 on
screen, and meanwhile the window had the new size with the old content. A page that isn't visible at all is left out,
as IconNotebook does with its tabs."""

from gi.repository import Gtk


class PageStack(Gtk.Stack):

    __gtype_name__ = "DigsikahPageStack"

    def __init__(self, **kwargs):

        super().__init__(**kwargs)
        self.connect("notify::transition-running", self._rest_hidden)

    def add_named(self, child, name):

        page = super().add_named(child, name)
        self._rest_hidden()
        return page

    def set_visible_child(self, child):
        # GTK doesn't go to a page that isn't visible
        child.set_visible(True)
        super().set_visible_child(child)
        self._rest_hidden()

    def set_visible_child_name(self, name):

        child = self.get_child_by_name(name)

        if child is not None:
            child.set_visible(True)

        super().set_visible_child_name(name)
        self._rest_hidden()

    def _rest_hidden(self, *_args):

        if self.get_transition_running():
            # The one that's leaving is still on screen
            return

        shown = self.get_visible_child()

        if shown is None:
            return

        for page in self.get_pages():
            child = page.get_child()

            if child is not shown:
                child.set_visible(False)
