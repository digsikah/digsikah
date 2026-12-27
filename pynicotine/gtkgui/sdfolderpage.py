# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What others see of your folders, in a centred card: you in the header, the folders on the left and the files on the
right. The list, the files and the path are the ones of userbrowse. Those of other people are in Users, beside who they
are."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sddiscover import PersonHead
from pynicotine.gtkgui.sdlayout import PAGE_MARGIN
from pynicotine.gtkgui.sdprofile import OwnProfileView
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.theme import add_css_class


class FolderPage:
    """page: the UserBrowse of your own list."""

    def __init__(self, page):

        self.page = page
        self.window = page.window
        self.username = page.username

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True,
                       margin_start=PAGE_MARGIN, margin_end=PAGE_MARGIN, margin_bottom=PAGE_MARGIN)
        add_css_class(card, "sd-card")
        self.head = PersonHead(self.on_profile)
        self.head.widget.set_visible(True)
        card.append(self.head.widget)
        self.holder = Gtk.Box(hexpand=True, vexpand=True)
        add_css_class(self.holder, "sd-chat-person-folders")
        card.append(self.holder)
        # Across a big screen the names ended up far from their sizes and a message was lost in the middle
        self.widget = Clamp(card, OwnProfileView.WIDE_CONTENT_WIDTH + 2 * PAGE_MARGIN)
        self.widget.connect("map", self.on_map)

    def refresh_head(self):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return

        profile_button = Gtk.Button(
            child=users_view._icon_and_label("sd-person-symbolic", _("Profile")))  # pylint: disable=protected-access
        profile_button.connect("clicked", self.on_profile)
        self.head.show_person(self.username, status=core.users.login_status, line=(_("What others see"), None),
                              picture=None, buttons=profile_button)

    def on_profile(self, *_args):
        self.window.userbrowse.sd_open_person(self.username, "profile")

    def on_map(self, *_args):
        self.refresh_head()
        self.page.sd_update_chips()
