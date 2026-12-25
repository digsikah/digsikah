# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Banned users, from ··· in the first row of Social: the same layout as Discover and Rooms, with the users in the
360 px list box and, on the right, the chosen one, why they're banned and the way to remove the ban."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui import sdlistdetail
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sddiscover import add_person_card
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdfind import fold


class BannedPage:

    def __init__(self, users_view):

        self.users = users_view
        self.window = users_view.window
        self.selected_username = None
        self.rows = {}                   # username: list row
        self._filling = False

        self.container = Gtk.Box(spacing=12, hexpand=True, vexpand=True)

        back_button = self.back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic",
                                                    tooltip_text=_("Back to your users"))
        add_css_class(back_button, "sd-back-arrow")  # The arrow narrows while pressed
        back_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Back to your users")])
        add_css_class(back_button, "flat")
        add_css_class(back_button, "sd-icon-button")
        back_button.connect("clicked", lambda *_args: self.users.leave_banned())

        self.list_card = sdlistdetail.ListCard(_("Banned users"), trailing=back_button)
        # ← goes before the title, as in Shared folders and in the title bar, not at the end
        self.list_card.header.reorder_child_after(back_button, None)
        self.list_card.list.connect("row-selected", self.on_row_selected)
        # A click picks someone; double click or Enter opens them at full width, as a room is entered
        self.list_card.list.connect("row-activated", self.on_row_activated)
        self.container.append(self.list_card.widget)

        content, _card = add_person_card(self, self.container)
        self.ban_state = StateView("sd-prohibited-symbolic")
        content.append(self.ban_state.widget)
        self.container.connect("map", self.on_map)

    def _person_row(self, username, line):

        tags = []

        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            tags.append(Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah")))

        row, _title, _line = sdlistdetail.two_line_row("sd-users-symbolic", username, line, tags=tags)
        box = row.get_child()
        box.remove(box.get_first_child())
        # The chat's avatar, with their status, in place of the round icon
        avatar = PersonAvatar(username, size="small", status=core.users.statuses.get(username)).widget
        avatar.set_valign(Gtk.Align.CENTER)
        box.prepend(avatar)
        row.sd_username = username
        add_person_menu(row, self.window.application, lambda username=username: username, tab_name="userlist")
        return row

    def refresh(self):

        database = get_database()
        query = fold(self.users.get_query())[0]
        banned = [row["username"] for row in database.get_bans()] if database is not None else []
        lst = self.list_card.list
        self._filling = True

        while (row := lst.get_row_at_index(0)) is not None:
            lst.remove(row)

        self.rows = {}

        for username in banned:
            if query and query not in fold(username)[0]:
                continue

            core.users.watch_user(username, context="sdusers")
            row = self.rows[username] = self._person_row(username, self.users.get_ban_text(username))
            lst.append(row)

            if username == self.selected_username:
                lst.select_row(row)

        self._filling = False
        self.list_card.show_state(not self.rows)

        if not self.rows and query and banned:
            self.list_card.state.show_empty(
                _("Nobody matches “%s”") % self.users.get_query(), _("Press Enter to open their profile."),
                icon_name="sd-search-symbolic")

        elif not self.rows:
            self.list_card.state.show_empty(
                _("You haven't banned anyone"),
                _("Someone you ban can't download from you or browse your folders. You can ban "
                  "someone from their profile or from the right-click menu."), icon_name="sd-prohibited-symbolic")

        # While you search, the one you were looking at stays beside the list, as with your users
        if self.selected_username not in banned:
            self._show_person(None)
            self._select_first_if_none()
        else:
            self._show_ban()

    def on_row_selected(self, _list_box, row):

        if row is not None and not self._filling:
            self._show_person(row.sd_username)

    def on_row_activated(self, _list_box, row):

        username = getattr(row, "sd_username", None)

        if username is None:
            return

        if not self.person_column.get_visible():
            # In a narrow window, the one you clicked takes the place of the list
            self.window.sd_chrome.chat_sidebar.narrow.show_detail()
            return

        self.window.userbrowse.sd_open_person(username)

    def show_columns(self, shows_list, shows_detail):
        """The list and the chosen person, side by side or one at a time (sdchatnarrow)."""

        self.list_card.widget.set_visible(shows_list)
        self.list_card.widget.set_hexpand(not shows_detail)
        self.list_card.list.set_activate_on_single_click(not shows_detail)
        self.person_column.set_visible(shows_detail)

    def on_map(self, *_args):
        """The profile view is one for the whole program: take it back, a chat may have borrowed it."""

        if self.selected_username is not None:
            self.person_views.take_profile(self.selected_username)

        GLib.idle_add(self._select_first_if_none)

    def _select_first_if_none(self):
        """The first one opens by itself, so the right side is never empty."""

        lst = self.list_card.list

        if self.selected_username is None and self.container.get_mapped():
            row = lst.get_row_at_index(0)

            if row is not None:
                lst.select_row(row)

        return False

    def _show_person(self, username):

        self.selected_username = username
        has_person = username is not None
        self.person_head.widget.set_visible(has_person)
        self.profile_holder.set_visible(has_person)
        self.ban_state.widget.set_visible(has_person)

        if not has_person:
            # The list says why it's empty; the box beside it says nothing
            return

        self.person_views.take_profile(username)
        self._show_ban()

    def _show_ban(self):

        username = self.selected_username
        self.ban_state.show_empty(_("You banned %s") % username, self.users.get_ban_text(username),
                                  icon_name="sd-prohibited-symbolic", button_label=_("Remove ban"),
                                  callback=lambda: self.users.on_remove_ban(None, username))

    def on_open_full(self, *_args):

        if self.selected_username:
            self.window.userbrowse.sd_open_person(self.selected_username, is_full=True)
