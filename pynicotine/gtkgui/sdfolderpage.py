# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Someone's folders, from "Folders" anywhere, in a centred card. Who they are in the header, their folders on
the left and the files on the right. The list, the files and the path are the ones of userbrowse."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sddiscover import PersonHead
from pynicotine.gtkgui.sdlayout import PAGE_MARGIN
from pynicotine.gtkgui.sdprofile import OwnProfileView
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus


class FolderPage:
    """page: the UserBrowse whose folders it shows."""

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

    # The person #

    def refresh_head(self):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return

        profile = users_view.person_profile

        if self.page.sd_is_own:
            self.head.show_person(self.username, status=core.users.login_status, line=(_("What others see"), None),
                                  picture=None, buttons=self._build_buttons())
            return

        self.head.show_person(
            self.username, status=users_view._get_status(self.username),  # pylint: disable=protected-access
            line=profile.get_whole_line(self.username), picture=profile.get_picture(self.username),
            buttons=self._build_buttons())

    def _build_buttons(self):

        icon_and_label = self.window.sd_users._icon_and_label  # pylint: disable=protected-access
        row = Gtk.Box(spacing=8)

        # In the same order as under their name
        if not self.page.sd_is_own:
            message_button = Gtk.Button(child=icon_and_label("sd-chat-symbolic", _("Message")))
            message_button.connect("clicked", self.window.sd_users.on_message, self.username)
            row.append(message_button)

        profile_button = Gtk.Button(child=icon_and_label("sd-person-symbolic", _("Profile")))
        profile_button.connect("clicked", self.on_profile)
        row.append(profile_button)

        return row

    def on_profile(self, *_args):
        self.window.userbrowse.sd_open_person(self.username, "profile")

    def on_map(self, *_args):

        users_view = getattr(self.window, "sd_users", None)

        if (users_view is not None and not self.page.sd_is_own and self.username not in users_view.descriptions
                and core.users.login_status != UserStatus.OFFLINE):
            # Their picture and their upload slots, for the header
            users_view.person_profile.ask(self.username)

        self.refresh_head()
        self.page.sd_update_chips()

    def get_downloaded(self):
        """The folders of theirs that you downloaded something from."""

        database = get_database()
        return () if database is None or self.page.sd_is_own else {
            folder["folder"] for folder in database.get_downloaded_folders(self.username)}
