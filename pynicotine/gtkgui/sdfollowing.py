# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-781: Social › Following with the template of Discover and Rooms (D-776, D-777): the people you follow in the
list box of 360 px, with the chips All · With news · Suggested, and the chosen person on the right, with the short
head of their profile and, under it, their new folders and what you downloaded from them. Banned people use the
same page."""

import time
from types import SimpleNamespace

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine import sdbrowsecache
from pynicotine.core import core
from pynicotine.gtkgui import sdlistdetail
from pynicotine.gtkgui.sdbell import time_ago
from pynicotine.gtkgui.sddiscover import MAX_FOLDERS
from pynicotine.gtkgui.sddiscover import RecordRows
from pynicotine.gtkgui.sddiscover import _artist_and_album
from pynicotine.gtkgui.sddiscover import _normalize
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize
from pynicotine.i18n import elide_before_name

NEWS_DAYS = 30
WEEK = 7 * 24 * 60 * 60


class _PersonBlock:
    """What the profile view needs from the card it's shown in (as sddiscover._PersonBlock): its widget, and
    «short» for the head of the profile alone (D-776)."""

    sd_short = True
    first_moment = None

    def __init__(self, page, widget):
        self.page = page
        self.widget = widget

    def show_mode(self, _mode, path=None):
        """A folder of theirs: at full width, in Social."""

        if self.page.selected_username:
            core.userbrowse.browse_user(self.page.selected_username, path=path)


class FollowingPage(RecordRows):

    def __init__(self, users_view):

        self.users = users_view
        self.window = users_view.window
        self.mode = "following"          # or «banned»
        self.view = "news"               # the tab on the right: «news» or «downloaded»
        self.selected_username = None
        self.rows = {}                   # username: list row
        self.suggested = set()
        self._news = {}                  # username: [(folder path, files, first seen)] of the last 30 days
        self._filling = False
        self._collapsed_groups = set()
        self._repeated_names = set()

        self.container = Gtk.Box(spacing=12, hexpand=True, vexpand=True)

        # Left: the people, as the rooms of Rooms (D-777)
        back_button = self.back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", visible=False,
                                                    tooltip_text=_("Back to the users you follow"))
        add_css_class(back_button, "sd-back-arrow")  # D-825: the arrow narrows while pressed
        back_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Back to the users you follow")])
        add_css_class(back_button, "flat")
        add_css_class(back_button, "sd-icon-button")
        back_button.connect("clicked", lambda *_args: self.users.view_buttons["following"].set_active(True))

        self.list_card = sdlistdetail.ListCard(
            _("Following"), trailing=back_button,
            chips=[("all", _("All people"), None),
                   ("news", _("With news"), _("They added folders in the last 30 days")),
                   ("suggested", _("Suggested"), _("Users you downloaded music from and don't follow yet"))],
            on_chip=self.on_chip)
        # Repàs b3942a4 (D-751): ← goes before the title, as in Shared folders and in the title bar, not at the end
        self.list_card.header.reorder_child_after(back_button, None)
        self.chips_row = next(iter(self.list_card.chips.values())).get_parent()
        self.list_card.list.connect("row-selected", self.on_row_selected)
        # A click picks someone; double click or Enter opens them at full width, as a room is entered (D-777)
        self.list_card.list.connect("row-activated", self.on_row_activated)
        self.container.append(self.list_card.widget)

        # Right: the chosen person, as in Discover (D-776)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(right, "sd-card")
        add_css_class(right, "sd-discover-person")
        # The card asks for its minimum width only, so Social's list keeps 360 px (D-776)
        self.container.append(Gtk.ScrolledWindow(child=right, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 vscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 propagate_natural_width=False, hexpand=True, vexpand=True))
        self.person_card = right

        from pynicotine.gtkgui.sdchatperson import PersonViews  # pylint: disable=import-outside-toplevel
        self.person_block = _PersonBlock(self, right)
        self.person_views = PersonViews(self.window, self.person_block)
        self.profile_holder = self.person_views.profile_holder
        self.profile_holder.set_vexpand(False)
        self.profile_holder.set_visible(False)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        content.append(self.profile_holder)

        open_button = Gtk.Button(icon_name="sd-full-screen-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.START,
                                 margin_top=12, margin_end=12, tooltip_text=_("Open at full width"), visible=False)
        open_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Open at full width")])
        add_css_class(open_button, "flat")
        add_css_class(open_button, "sd-chat-person-open")
        open_button.connect("clicked", self.on_open_full)
        self.open_button = open_button

        overlay = Gtk.Overlay(child=content, hexpand=True, vexpand=True)
        overlay.add_overlay(open_button)
        right.append(overlay)

        # «New folders · Downloaded from them», where Discover has «Records you don't have · You both have it»
        tabs = self.view_tabs = Gtk.Box(margin_start=16, margin_end=16, margin_top=12, halign=Gtk.Align.START,
                                        visible=False)
        add_css_class(tabs, "sd-subtabs")
        add_css_class(tabs, "sd-selector-bar")
        self.view_buttons = {}
        group = None

        for view in ("news", "downloaded"):
            box = Gtk.Box(spacing=4)
            label = Gtk.Label(label=_("New folders") if view == "news" else _("Downloaded from them"))
            count = Gtk.Label(valign=Gtk.Align.CENTER)
            add_css_class(count, "sd-subtab-count")
            box.append(label)
            box.append(count)
            button = Gtk.ToggleButton(child=box, group=group)
            add_css_class(button, "sd-view-tab")
            button.connect("toggled", self.on_view_toggled, view)
            tabs.append(button)
            self.view_buttons[view] = (button, label, count)
            group = group or button

        content.append(tabs)

        self.folder_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.folder_list, "sd-discover-folders")
        self.folders_state = StateView("sd-folder-symbolic")
        self.folder_list.set_placeholder(self.folders_state.widget)
        self.folders_scrolled = Gtk.ScrolledWindow(child=self.folder_list, vexpand=True,
                                                   hscrollbar_policy=Gtk.PolicyType.NEVER, margin_top=8)
        content.append(self._watch_folder_width(self.folders_scrolled))

        self.view_buttons["news"][0].set_active(True)
        self.container.connect("map", self.on_map)

    # The list #

    def set_mode(self, mode):

        self.mode = mode
        is_banned = mode == "banned"
        self.list_card.title.set_text(_("Banned users") if is_banned else _("Following"))
        self.back_button.set_visible(is_banned)
        self.list_card.set_chips_allowed(not is_banned)
        self.selected_username = None

    def on_chip(self, _key):
        self.selected_username = None
        self.refresh()

    def _get_news(self, database):

        news = {}

        if database is None or core.follownews is None or not core.follownews.is_enabled():
            return news

        since = int(time.time()) - NEWS_DAYS * 24 * 60 * 60

        for row in database.get_followed_news(since, limit=MAX_FOLDERS * 5):
            news.setdefault(row["username"], []).append((row["folder_path"], row["num_files"], row["first_seen"]))

        return news

    def _people(self, database, following, query):
        """[(username, grey line)] of the list, as the chip says."""

        matches = (lambda username: query in username.lower()) if query else (lambda _username: True)

        if self.mode == "banned":
            return [(username, self.users._relationship_text(username, database)[0])  # pylint: disable=protected-access
                    for username in self.users._get_banned() if matches(username)]  # pylint: disable=protected-access

        chip = self.list_card.current_chip

        if chip == "suggested":
            people = []

            for username, num_folders, num_files, last_at in self.users.get_suggestions(following, database):
                if not matches(username):
                    continue

                if num_folders > 1 or num_files == 1:
                    line = ngettext("You downloaded %(num)s folder from them",
                                    "You downloaded %(num)s folders from them", num_folders) % {
                        "num": humanize(num_folders)}
                else:
                    line = ngettext("You downloaded %(num)s file from them",
                                    "You downloaded %(num)s files from them", num_files) % {"num": humanize(num_files)}

                if last_at:
                    line = f"{line} · {time_ago(last_at)}"

                people.append((username, line))

            return people

        usernames = [username for username in following if matches(username)]

        if chip == "news":
            # The newest first
            usernames = sorted((username for username in usernames if self._news.get(username)),
                               key=lambda username: -self._news[username][0][2])

        return [(username, self._line(username)) for username in usernames]

    def _line(self, username):
        """Why they're worth a look: their new folders, or how much they share, or that they're away."""

        news = self._news.get(username)

        if news:
            return ngettext("%(num)s new folder · %(when)s", "%(num)s new folders · %(when)s", len(news)) % {
                "num": humanize(len(news)), "when": time_ago(news[0][2])}

        status = self.users._get_status(username)  # pylint: disable=protected-access

        if status == UserStatus.OFFLINE and username in self.users.stats_received:
            return _("Offline")

        num_files = (self.users._get_num_files(username)  # pylint: disable=protected-access
                     or sdbrowsecache.get_saved_num_files(username))

        if num_files:
            return ngettext("They share %(num)s file", "They share %(num)s files", num_files) % {
                "num": humanize(num_files)}

        return _("Offline") if status == UserStatus.OFFLINE else ""

    def _person_row(self, username, line):

        tags = []

        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            tags.append(Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah")))

        from pynicotine.gtkgui.sdusers import is_alerting  # pylint: disable=import-outside-toplevel

        if is_alerting(username):
            tags.append(Gtk.Image(icon_name="sd-activity-symbolic", tooltip_text=_("Alert when they come online")))

        row, title, _line = sdlistdetail.two_line_row("sd-users-symbolic", username, line, tags=tags)

        if self.mode != "banned":
            # D-792: a red ⊘ right after the name of someone you banned, as in the conversations (in «Banned
            # users» they all are)
            # pylint: disable-next=import-outside-toplevel
            from pynicotine.gtkgui.sdusers import banned_mark, update_banned_mark
            update_banned_mark(banned_mark(title), username)

        box = row.get_child()
        box.remove(box.get_first_child())
        # The avatar of the chat, with their status (D-550), in the place of the round icon
        avatar = PersonAvatar(username, size="small", status=core.users.statuses.get(username)).widget
        avatar.set_valign(Gtk.Align.CENTER)
        box.prepend(avatar)
        row.sd_username = username
        add_person_menu(row, self.window.application, lambda username=username: username, tab_name="userlist")
        return row

    def refresh(self):

        from pynicotine.gtkgui.sdusers import _get_database  # pylint: disable=import-outside-toplevel

        database = _get_database()
        following = self.users.get_following()
        query = self.users.get_query().lower()
        self._news = self._get_news(database)
        suggestions = self.users.get_suggestions(following, database)
        self.suggested = {source[0] for source in suggestions}

        for username in list(following) + list(self.suggested):
            core.users.watch_user(username, context="sdusers")

        if self.mode == "following":
            self.list_card.set_chip_count("all", len(following))
            self.list_card.set_chip_count("news", sum(1 for username in following if self._news.get(username)))
            self.list_card.set_chip_count("suggested", len(suggestions))

        people = self._people(database, following, query)
        lst = self.list_card.list
        self._filling = True

        while (row := lst.get_row_at_index(0)) is not None:
            lst.remove(row)

        self.rows = {}

        for username, line in people:
            row = self._person_row(username, line)
            lst.append(row)
            self.rows[username] = row

            if username == self.selected_username:
                lst.select_row(row)

        self._filling = False
        self._update_list_state(bool(following), query)

        if self.selected_username not in self.rows:
            self._show_person(None)

        # As Discover (D-550): the first one opens by itself, so the right side is never empty
        if self.selected_username is None and people and self.container.get_mapped():
            lst.select_row(lst.get_row_at_index(0))

        elif self.selected_username is not None:
            self._fill_folders()

    def _update_list_state(self, has_following, query):

        state = self.list_card.state
        has_rows = bool(self.rows)
        self.list_card.show_state(not has_rows)

        if has_rows:
            return

        chip = self.list_card.current_chip

        if query and (has_following or self.mode == "banned"):
            state.show_empty(_("Nobody matches “%s”") % self.users.get_query(),
                             _("Press Enter to open their profile."), icon_name="sd-search-symbolic")

        elif self.mode == "banned":
            state.show_empty(_("You haven't banned anyone"),
                             _("Someone you ban can't download from you or browse your folders. You can ban "
                               "someone from their profile or from the right-click menu."),
                             icon_name="sd-prohibited-symbolic")

        elif chip == "suggested":
            state.show_empty(_("Nobody yet"),
                             _("When you download music from someone you don't follow, you'll see them here."),
                             icon_name="sd-users-symbolic")

        elif chip == "news" and has_following:
            state.show_empty(_("Nothing new"),
                             _("Once a day, while they're online, we check the list of each person you follow and "
                               "show the folders they add here."), icon_name="sd-folder-symbolic")
        else:
            # W-Buides: nobody followed yet (D-751: no «chat» since Social)
            state.show_empty(_("You don't follow anyone yet"),
                             _("You can follow someone from a conversation, from search results or from their "
                               "profile. Discover shows users with tastes like yours, and who downloads a lot from "
                               "you."), icon_name="sd-users-symbolic", button_label=_("Discover"),
                             callback=self.users.show_discover, primary=True)  # D-360: the only thing to do here

    def on_row_selected(self, _list_box, row):

        if row is None or self._filling:
            return

        self._show_person(row.sd_username)

    def on_row_activated(self, _list_box, row):

        username = getattr(row, "sd_username", None)

        if username is not None:
            self.window.userbrowse.sd_open_person(username, subpage="profile")

    def on_map(self, *_args):
        """The profile view is one for the whole program: take it back, a chat may have borrowed it."""

        if self.selected_username is not None:
            self.person_views.take_profile(self.selected_username)

        GLib.idle_add(self._select_first_if_none)

    def _select_first_if_none(self):

        lst = self.list_card.list

        if self.selected_username is None and self.container.get_mapped():
            row = lst.get_row_at_index(0)

            if row is not None:
                lst.select_row(row)

        return False

    # The chosen person #

    def _show_person(self, username):

        self.selected_username = username
        has_person = username is not None
        self.open_button.set_visible(has_person)
        self.profile_holder.set_visible(has_person)
        self.folders_scrolled.set_visible(has_person)
        self.view_tabs.set_visible(False)

        if not has_person:
            # The list says why it's empty; the box beside it says nothing (D-777)
            return

        self.person_views.take_profile(username)

        if username in self.suggested and self.mode == "following" and username not in self.users.get_following():
            # Someone you don't follow has no news here, only what you downloaded from them
            self.view_buttons["downloaded"][0].set_active(True)

        self._fill_folders()

    def on_open_full(self, *_args):

        if self.selected_username:
            self.window.userbrowse.sd_open_person(self.selected_username, subpage="profile")

    def on_view_toggled(self, button, view):

        if not button.get_active():
            return

        self.view = view

        if self.selected_username is not None:
            self._fill_folders()

    def _their_files(self, username, folder_path):
        """The files of a folder of theirs, when their list is here (browsed, or asked by Discover)."""

        browsed_user = core.userbrowse.users.get(username) if core.userbrowse is not None else None

        if browsed_user is None:
            return []

        for shared_folders in (browsed_user.public_folders, browsed_user.private_folders):
            files = shared_folders.get(folder_path)

            if files:
                return list(files)

        return []

    @staticmethod
    def _item(folder_path, files, num_files, quality=None, size=0):

        artist, album = _artist_and_album(folder_path)
        audio_files = [file_data for file_data in files
                       if file_data.path.rpartition(".")[2].lower() in ("flac", "mp3", "ogg", "opus", "m4a", "wav",
                                                                        "aiff", "aif", "ape", "wv", "alac", "aac")]

        if not files and size:
            files = [SimpleNamespace(path="", size=size, attributes=None)]

        return {"folder": folder_path, "artist": artist, "album": album or folder_path.rpartition("\\")[2],
                "locked": False, "audio_files": audio_files, "files": files, "num_files": num_files,
                "quality": quality or None, "reason": None}

    def _fill_folders(self):

        while (row := self.folder_list.get_row_at_index(0)) is not None:
            self.folder_list.remove(row)

        username = self.selected_username

        if username is None:
            return

        if self.mode == "banned":
            from pynicotine.gtkgui.sdusers import _get_database  # pylint: disable=import-outside-toplevel

            coverage = self.users._relationship_text(username, _get_database())[0]  # pylint: disable=protected-access
            self.folders_state.show_empty(_("You banned %s") % username, coverage,
                                          icon_name="sd-prohibited-symbolic", button_label=_("Remove ban"),
                                          callback=lambda: self.users.on_remove_ban(None, username))
            return

        from pynicotine.gtkgui.sdusers import _get_database  # pylint: disable=import-outside-toplevel

        database = _get_database()
        is_following = username in self.users.get_following()
        news = self._news.get(username, []) if is_following else []
        downloaded = database.get_downloaded_folders(username) if database is not None else []

        self.view_tabs.set_visible(True)
        self.view_buttons["news"][0].set_visible(is_following)

        for view, (_button, _label, count) in self.view_buttons.items():
            count.set_text(humanize(len(news) if view == "news" else len(downloaded)))

        if self.view == "news":
            self._fill_news(username, news)
        else:
            self._fill_downloaded(username, downloaded)

    def _fill_news(self, username, news):

        if not news:
            self.folders_state.show_empty(
                elide_before_name(_("Nothing new from %s") % username, username),
                _("Once a day, while they're on Soulseek, we check their list and show the folders they add here."))
            return

        items = [(self._item(folder_path, self._their_files(username, folder_path), num_files), first_seen)
                 for folder_path, num_files, first_seen in news[:MAX_FOLDERS]]
        names = [_normalize(self._get_record_name(item)) for item, _first_seen in items]
        self._repeated_names = {name for name in names if names.count(name) > 1}
        week_ago = time.time() - WEEK

        # Grouped by when they came, with the headers of Discover you can fold
        for order, title, group in ((0, _("This week"), [entry for entry in items if entry[1] >= week_ago]),
                                    (1, _("This month"), [entry for entry in items if entry[1] < week_ago])):
            if not group:
                continue

            self.folder_list.append(self._create_group_row(order, title, len(group)))

            if order in self._collapsed_groups:
                continue

            for item, first_seen in group:
                self.folder_list.append(self._create_folder_row(username, item, line=time_ago(first_seen)))

    def _fill_downloaded(self, username, downloaded):

        if not downloaded:
            self.folders_state.show_empty(_("You haven't downloaded anything from them yet"),
                                          _("When you download from them, you'll see it here."))
            return

        items = [self._item(folder["folder"], [], folder["num_files"], quality=folder["quality"],
                            size=folder["size"]) for folder in downloaded[:MAX_FOLDERS]]
        names = [_normalize(self._get_record_name(item)) for item in items]
        self._repeated_names = {name for name in names if names.count(name) > 1}

        for item, folder in zip(items, downloaded):
            # You have it: no «Download»
            self.folder_list.append(self._create_folder_row(username, item, line=time_ago(folder["finished_at"]),
                                                            can_download=False))
