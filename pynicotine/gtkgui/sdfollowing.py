# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The people you follow: the list with who has something new first and, beside it, the chosen one with their albums
(the new ones, what you downloaded from them, the artists you also have and the rest) and the songs of the one you pick.
The same layout as Discover."""

import time
from collections import Counter
from types import SimpleNamespace

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sddiscover import AUDIO_EXTENSIONS
from pynicotine.gtkgui.sddiscover import MAX_FOLDERS
from pynicotine.gtkgui.sddiscover import PeopleRecords
from pynicotine.gtkgui.sddiscover import _normalize
from pynicotine.gtkgui.sddiscover import add_person_card
from pynicotine.gtkgui.sddiscover import are_audio_files_lossless
from pynicotine.gtkgui.sddiscover import artist_and_album
from pynicotine.gtkgui.sddiscover import has_lossless_songs
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdlistdetail import ListCard
from pynicotine.gtkgui.sdlistdetail import group_header
from pynicotine.gtkgui.sdlistdetail import picture_row_box
from pynicotine.gtkgui.sdpersoncard import music_header
from pynicotine.gtkgui.sdrecordsongs import RecordSongs
from pynicotine.gtkgui.sdstatus import describe_empty_list
from pynicotine.gtkgui.sdstatus import show_unreachable
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.i18n import elide_before_name
from pynicotine.sddates import format_time_ago
from pynicotine.sdfind import fold
from pynicotine.sdquality import unpack_quality
from pynicotine.sdsongs import get_album_quality
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize

NEWS_DAYS = 30
# The groups of someone's albums
NEW, DOWNLOADED, KNOWN_ARTISTS, OTHERS = range(4)


def get_news(database):
    """{username: [(folder path, files, first seen)]} of the people you follow, newest first."""

    news = {}

    if database is None or core.follownews is None or not core.follownews.is_enabled():
        return news

    since = int(time.time()) - NEWS_DAYS * 24 * 60 * 60

    for row in database.get_followed_news(since, limit=MAX_FOLDERS * 5):
        news.setdefault(row["username"], []).append((row["folder_path"], row["num_files"], row["first_seen"]))

    return news


def get_person_line(users_view, username, num_news=0):
    """The line of someone you follow: their new albums or how much they share. Empty when we don't know it: the dot
    on their picture and the title over them already say that they're offline."""

    if num_news:
        return ngettext("%(num)s new album", "%(num)s new albums", num_news) % {"num": humanize(num_news)}

    num_files = (users_view._get_num_files(username)  # pylint: disable=protected-access
                 or users_view.get_saved_num_files(username))

    if num_files:
        return ngettext("They share %(num)s file", "They share %(num)s files", num_files) % {
            "num": humanize(num_files)}

    return ""


class FollowingPage(PeopleRecords):

    def __init__(self, users_view):

        super().__init__()
        self.users = users_view
        self.window = users_view.window
        self.view = "only"
        self.visitor = None              # someone you don't follow, opened from elsewhere: first in the list
        self._rows = {}                  # username: list row
        self._order = {}                 # username: their place in the list
        self._groups = {}                # username: (the title over their row, how many there are)
        self._filling = False
        self._drawn_folders = None       # what the rows of the folders say, to build them again only when it changes
        self._drawn_library = None       # the list they come from, kept so that its id() isn't given to another one

        self.container = Gtk.Box(hexpand=True, vexpand=True)
        add_css_class(self.container, "sd-discover")
        self.list_card = ListCard(_("Following"), trailing=users_view.more_button)
        self.similar_button = with_icon(Gtk.Button(
            label=_("Users like you"), tooltip_text=_("Find users with your tastes"), valign=Gtk.Align.CENTER),
            "sd-fl-people-search-symbolic")
        self.similar_button.connect("clicked", lambda *_args: users_view.show_discover())
        self.list_card.header.insert_child_after(self.similar_button, self.list_card.title)
        self.people_card = self.list_card.widget
        self.people_list = self.list_card.list
        self.people_list.set_sort_func(lambda row, other_row: (
            self._order.get(row.sd_username, 0) - self._order.get(other_row.sd_username, 0)))
        self.people_list.set_header_func(self._set_group_title)
        self.people_list.connect("row-selected", self.on_person_selected)
        # As in Discover: a click picks someone; double click or Enter writes to them
        self.people_list.connect("row-activated", self.on_person_activated)
        self.container.append(self.people_card)

        self.record_songs = RecordSongs(self.on_download_folder)
        right = add_person_card(self, self.container, beside=self.record_songs.widget)
        self.albums_header, title = music_header(_("Albums"))
        title.set_hexpand(False)
        self.num_albums_label = Gtk.Label()
        add_css_class(self.num_albums_label, "sd-t2")
        self.num_albums_label.set_hexpand(True)
        self.num_albums_label.set_xalign(0)
        self.albums_header.append(self.num_albums_label)
        self._add_lossless_chip(self.albums_header)
        right.append(self.albums_header)
        self._add_folder_list(right)

        events.connect("user-status", self.on_user_status)
        self.container.connect("map", self.on_map)
        self._show_person(None)

    # The list of people #

    @staticmethod
    def _is_online(username):

        return (core.users.login_status != UserStatus.OFFLINE
                and core.users.statuses.get(username) in {UserStatus.ONLINE, UserStatus.AWAY})

    def get_line(self, username):
        return get_person_line(self.users, username, len(self.users.get_news().get(username, ())))

    def refresh(self):
        """Their news, the list and what's on screen of the chosen one."""

        self.refresh_list()

        if self.selected_username is not None:
            self._fill_folders()

    def refresh_list(self):

        following = self.users.get_following()
        news = self.users.get_news()
        query = fold(self.users.get_query())[0]
        is_connected = core.users.login_status != UserStatus.OFFLINE

        if self.visitor in following:
            self.visitor = None

        shown = [username for username in following if not query or query in fold(username)[0]]
        shown.sort(key=lambda username: (
            not self._is_online(username), -(news[username][0][2] if username in news else 0), username.lower()))
        self._groups = {}

        if is_connected:
            # Without a connection, everyone would be offline
            online = [username for username in shown if self._is_online(username)]
            offline = [username for username in shown if not self._is_online(username)]
            self._groups.update(dict.fromkeys(online, (_("Users online"), len(online))))
            self._groups.update(dict.fromkeys(offline, (_("Users offline"), len(offline))))

        if self.visitor is not None and not query:
            shown.insert(0, self.visitor)

        self._order = {username: index for index, username in enumerate(shown)}
        self._filling = True

        for username in [username for username in self._rows if username not in self._order]:
            self.people_list.remove(self._rows.pop(username))

        for username in shown:
            if username not in self._rows:
                self._rows[username] = self._create_person_row(username)
                self.people_list.append(self._rows[username])

            self._update_person_row(self._rows[username], news.get(username, ()))

        self.people_list.invalidate_sort()
        self.people_list.invalidate_headers()
        selected = self._rows.get(self.selected_username)

        if selected is not None:
            self.people_list.select_row(selected)
        else:
            self.people_list.unselect_all()

        self._filling = False
        self._update_empty(shown, following, query)

        if self.selected_username is not None and not query and self.selected_username not in self._order:
            # You've just stopped following them: they stay until you open someone else
            self.visitor = self.selected_username
            self.refresh_list()

        self._select_first_if_none()

    def _update_empty(self, shown, following, query):

        self.list_card.show_state(not shown)
        # With nobody in the list, that button is the big one under the text
        self.similar_button.set_visible(bool(following))

        if shown:
            return

        if query and following:
            self.list_card.state.show_empty(
                _("Nobody matches “%s”") % self.users.get_query(), _("Press Enter to open their profile."),
                icon_name="sd-search-symbolic")
        else:
            self.list_card.state.show_empty(
                _("You don't follow anyone yet"),
                _("You can start with users who have tastes like yours."),
                icon_name="sd-users-symbolic", button_label=_("Users like you"), callback=self.users.show_discover,
                primary=True)

    def _set_group_title(self, row, before):

        group = self._groups.get(row.sd_username)

        if group is None or (before is not None and self._groups.get(before.sd_username) == group):
            row.set_header(None)
            return

        row.set_header(group_header(*group))

    def _create_person_row(self, username):

        row = Gtk.ListBoxRow()
        row.sd_username = username
        add_person_menu(row, self.window.application, lambda: username, tab_name="userlist")
        row.sd_avatar = PersonAvatar(username, size="small")
        content, texts, top = picture_row_box(row.sd_avatar.widget)
        row.set_child(content)
        name = row.sd_name_label = sdlayout.full_text_when_cut(
            Gtk.Label(label=username, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(name, "sd-person-name")
        top.append(name)
        row.sd_logo = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"), visible=False)
        top.append(row.sd_logo)
        # When their last new folder came
        row.sd_time_label = Gtk.Label()
        add_css_class(row.sd_time_label, "sd-t2")
        top.append(row.sd_time_label)
        row.sd_line_label = sdlayout.full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(row.sd_line_label, "sd-t2")
        add_css_class(row.sd_line_label, "sd-person-line")
        texts.append(row.sd_line_label)
        return row

    def _update_person_row(self, row, news):

        from pynicotine.gtkgui.sdchat import _conversation_time  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import update_banned_name  # pylint: disable=import-outside-toplevel

        username = row.sd_username
        row.sd_logo.set_visible(core.souldigger is not None and core.souldigger.uses_souldigger(username))
        row.sd_avatar.set_status(self.users._get_status(username))  # pylint: disable=protected-access
        row.sd_avatar.refresh_ban()
        is_banned = update_banned_name(row.sd_name_label, username)
        line = _("Banned by you") if is_banned else get_person_line(self.users, username, len(news))
        # Without a line, the name stays centred on the picture
        row.sd_line_label.set_text(line)
        row.sd_line_label.set_visible(bool(line))
        row.sd_time_label.set_text(_conversation_time(news[0][2]) if news and not is_banned else "")
        (add_css_class if news and not is_banned else remove_css_class)(row, "sd-has-news")
        (add_css_class if is_banned else remove_css_class)(row.sd_line_label, "sd-banned-line")

    def on_person_selected(self, _list_box, row):

        if row is None or self._filling:
            return

        if self.visitor is not None and row.sd_username != self.visitor:
            self.visitor = None
            idle_add(self.refresh_list)

        self._show_person(row.sd_username)

    def on_person_activated(self, _list_box, row):

        if not self.person_column.get_visible():
            # In a narrow window, the one you clicked takes the place of the list
            self.window.sd_chrome.chat_sidebar.narrow.show_detail()
            return

        core.privatechat.show_user(row.sd_username)

    def show_person(self, username):
        """Someone opened from anywhere, also if you don't follow them."""

        if username is None:
            return

        self.visitor = None if username in self.users.get_following() else username
        self._show_person(username)
        self.refresh_list()

    def on_map(self, *_args):
        """The profile view is one for the whole program: take it back, a chat may have borrowed it."""

        # What you share may have changed since the last time
        self.own_library = None

        if self.selected_username is None:
            self.users.refresh_list()
        else:
            # It comes back as you left it, and what may have changed is looked at after the first frame: before it,
            # the piece of the selector had to wait for it to move
            self.person_views.take_profile(self.selected_username)
            after_first_frame(self.container, self._refresh_after_map)

        after_first_frame(self.container, self.users.person_profile.return_focus)

    def _refresh_after_map(self):

        if not self.container.get_mapped():
            # You've already left, and coming back asks for it again
            return

        if self.selected_username is not None:
            self._ask_for_list(self.selected_username)

        self.users.refresh_list()

    def _select_first_if_none(self):
        """The first one opens by itself, so the right side is never empty."""

        row = self.people_list.get_row_at_index(0)

        if self.selected_username is None and row is not None and self.container.get_mapped():
            self.people_list.select_row(row)

    def on_user_status(self, msg):

        if msg.username in self._rows:
            self.users.queue_refresh()

        if (msg.username == self.selected_username and msg.status != UserStatus.OFFLINE
                and self._failed_offline.get(msg.username) and self.libraries.get(msg.username, ()) is None
                and self.container.get_mapped()):
            # They've just connected: their list can come now
            self._retry_person(msg.username)

    # The chosen one #

    def _show_person(self, username):

        if username != self.selected_username:
            self._selected_folder = None
            self._open_copies.clear()

        self.selected_username = username
        has_person = username is not None
        self.show_person_card()
        self.albums_header.set_visible(has_person)

        if has_person:
            self.person_views.take_profile(username)
            self._ask_for_list(username)

        self._fill_folders()

    def _ask_for_list(self, username):
        """Their list, if we don't have it: the one you browsed or Discover asked for, a new one, or, if they can't be
        reached, the copy from the last time."""

        browsed_user = core.userbrowse.users.get(username)

        if browsed_user is not None and browsed_user.num_files:
            if self.libraries.get(username) is None:
                self._keep_list(username, browsed_user.public_folders.items(),
                                browsed_user.private_folders.items(), self._on_known_list_kept)
            return

        library = self.users.get_library(username) if self.libraries.get(username) is None else None

        if library is not None:
            self._keep_list(username, library["public"], library["private"], self._on_known_list_kept)
            return

        super()._ask_for_list(username)

    def _on_known_list_kept(self, username):
        """The list we already had. With a long one, their folders were shown without it."""

        if username == self.selected_username:
            self._fill_folders()

    def on_shared_file_list(self, msg):

        if msg.username == self.selected_username:
            # Also one you asked for in their folders
            self.requested.add(msg.username)

        super().on_shared_file_list(msg)

    def _on_list_failed(self, username, is_offline):

        self.requested.add(username)

        if core.userbrowse.load_saved_list(username):
            return

        self.requested.discard(username)
        super()._on_list_failed(username, is_offline)

    # Their albums #

    @staticmethod
    def _item(folder_path, files, num_files, quality=None, size=0, is_locked=False):

        artist, album = artist_and_album(folder_path)
        audio_files = [file_data for file_data in files
                       if file_data.path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]

        if not files and size:
            files = [SimpleNamespace(path="", size=size, attributes=None)]

        return {"folder": folder_path, "artist": artist, "album": album or folder_path.rpartition("\\")[2],
                "locked": is_locked, "audio_files": audio_files, "files": files, "num_files": num_files,
                "quality": quality or None, "reason": None, "copies_key": folder_path,
                "is_lossless": are_audio_files_lossless(audio_files)}

    @staticmethod
    def _get_downloaded_quality(folder):
        """The text of its quality, or None, and whether it's lossless."""

        files = [(path, unpack_quality(text)) for path, text in folder["qualities"]]
        quality = get_album_quality(files)
        songs = [(path, getattr(attributes, "bitrate", None)) for path, attributes in files
                 if path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]
        return format_album_quality(quality) if quality.num_known else None, has_lossless_songs(songs)

    def _get_groups(self, username):
        """{group: [[the copies of a record], …]}, {folder path: (grey line, whether there's something to download)}."""

        library = self.libraries.get(username)
        comparison = self.comparisons.get(username) if library else None
        items = {}
        owned = set()
        files = {}
        facts = {}
        no_songs = (_("Its songs aren't here yet"),
                    elide_before_name(_("They come with the list of %s.") % username, username))

        if comparison is not None:
            items = {item["folder"]: item for item in comparison["only"] + comparison["common"]}
            owned = {item["folder"] for item in comparison["common"]}
            files = {folder_path: (folder_files, is_locked)
                     for key, is_locked in (("private", True), ("public", False))
                     for folder_path, folder_files in library[key]}

        database = get_database()
        downloaded = database.get_downloaded_folders(username) if database is not None else []
        num_downloaded = {folder["folder"]: folder["num_files"] for folder in downloaded}
        groups = {NEW: [], DOWNLOADED: [], KNOWN_ARTISTS: [], OTHERS: []}

        for folder_path, num_files, first_seen in self.users.get_news().get(username, ()):
            if num_downloaded.get(folder_path, 0) >= num_files:
                # You already have it: with the ones you downloaded
                continue

            if folder_path not in files and comparison is not None:
                # They no longer share it
                continue

            folder_files, is_locked = files.get(folder_path, ((), False))
            item = items.pop(folder_path, None) or self._item(folder_path, list(folder_files), num_files,
                                                              is_locked=is_locked)
            groups[NEW].append([item if folder_path in files else {**item, "no_songs": no_songs}])
            facts[folder_path] = (format_time_ago(first_seen), bool(item["files"]) and folder_path not in owned)

        for folder in downloaded:
            folder_path = folder["folder"]

            if folder_path in facts:
                continue

            item = items.pop(folder_path, None)

            if item is None:
                quality, is_lossless = self._get_downloaded_quality(folder)
                item = self._item(folder_path, [], folder["num_files"], quality=quality, size=folder["size"])
                item["is_lossless"] = is_lossless

            if folder_path not in files:
                item["no_songs"] = no_songs if comparison is None else (_("They no longer share this folder"),)

            groups[DOWNLOADED].append([item])
            facts[folder_path] = (format_time_ago(folder["finished_at"]), False)

        for group, group_items in (
            (KNOWN_ARTISTS, [item for item in items.values() if item["folder"] not in owned and item["order"] < 2]),
            (OTHERS, [item for item in items.values() if item["folder"] in owned or item["order"] == 2])
        ):
            group_items.sort(key=lambda item: self._get_record_name(item).casefold())
            groups[group] = self._get_records([{**item, "order": group} for item in group_items])

        facts.update({folder_path: (None, False) for folder_path in owned if folder_path not in facts})
        return groups, facts

    def _fill_folders(self):

        self._filling_folders = True
        has_records = self._fill_folder_rows()
        self._filling_folders = False
        row = self.folder_list.get_selected_row()

        if row is None:
            self.record_songs.show_record(None, has_records=has_records)
        else:
            self.on_record_selected(self.folder_list, row)

    def _clear_folder_rows(self):

        while (row := self.folder_list.get_row_at_index(0)) is not None:
            self.folder_list.remove(row)

    def _get_folders_to_draw(self, username, groups, facts):
        """Everything the rows show or depend on. Building 200 rows takes long enough to stop what's moving, and
        nearly always they would be the same."""

        library = self.libraries.get(username, ())

        return (
            username, self._two_line_rows, self.lossless_chip.get_active(),
            frozenset(self._collapsed_groups), frozenset(self._open_copies),
            id(library), self._failed_offline.get(username, False),
            describe_empty_list(username) if library else None,
            [(group, [[(item["folder"], item["artist"], item["album"], item["locked"], item.get("quality"),
                        item.get("num_files"), item.get("no_songs"), facts.get(item["folder"])) for item in copies]
                      for copies in records])
             for group, records in groups.items()])

    def _enable_download_buttons(self):
        """A click turns one off until the next refresh, as what you asked for may not have come."""

        for row in self._get_rows():
            button = row.get_child().get_last_child() if hasattr(row, "sd_item") else None

            if isinstance(button, Gtk.Button):
                # The one of a record you have only keeps its place
                button.set_sensitive(button.get_can_target())

    def _fill_folder_rows(self):

        username = self.selected_username
        self.folders_state.widget.set_visible(username is not None)

        if username is None:
            # The list says why it's empty
            self._clear_folder_rows()
            self._drawn_folders = None
            self.num_albums_label.set_text("")
            self._update_lossless_chip(False)
            return False

        groups, facts = self._get_groups(username)
        num_records = sum(len(records) for records in groups.values())
        groups = {group: self._filter_records(records) for group, records in groups.items()}
        records = [copies for group in groups.values() for copies in group]
        folders = {item["folder"] for copies in records for item in copies}
        self._update_lossless_chip(bool(num_records))

        if not num_records:
            self.num_albums_label.set_text("")
        elif len(records) == num_records:
            self.num_albums_label.set_text(humanize(num_records))
        else:
            self.num_albums_label.set_text(_("%(num)s of %(total)s") % {
                "num": humanize(len(records)), "total": humanize(num_records)})

        if records and self._selected_folder not in folders:
            # The first one opens by itself, so its songs are already there. One you had folded stays folded
            first = next((copies for group, copies_list in groups.items() for copies in copies_list
                          if group not in self._collapsed_groups), None)

            if first is not None:
                self._selected_folder = first[0]["folder"]

                if len(first) > 1:
                    self._open_copies.add(first[0]["copies_key"])

        to_draw = self._get_folders_to_draw(username, groups, facts)

        if to_draw == self._drawn_folders:
            self._enable_download_buttons()
            return bool(records)

        self._clear_folder_rows()
        self._drawn_folders = to_draw
        self._drawn_library = self.libraries.get(username)
        names = [_normalize(item["album"] if len(copies) > 1 else self._get_record_name(item))
                 for copies in records for item in copies]
        self._repeated_names = {name for name, count in Counter(names).items() if count > 1}
        num_left = MAX_FOLDERS

        for group, title in ((NEW, _("New records")), (DOWNLOADED, _("Downloaded from them")),
                             (KNOWN_ARTISTS, _("By artists you also have")), (OTHERS, _("The rest"))):
            if not groups[group]:
                continue

            self.folder_list.append(self._create_group_row(group, title, len(groups[group])))

            if group not in self._collapsed_groups:
                self._append_records(username, groups[group], num_left, facts)
                num_left = max(0, num_left - len(groups[group]))

        if num_records and not records and self.libraries.get(username):
            self._show_no_lossless(num_records)
        else:
            self._add_list_state(username, bool(records))

        if len(records) > MAX_FOLDERS:
            self._append_more_row(username)

        return bool(records)

    def _add_list_state(self, username, has_records):
        """That their list is on its way or can't come, under what we know without it."""

        library = self.libraries.get(username, ())

        if library and (has_records or library["public"] or library["private"]):
            if not has_records:
                self.folders_state.show_empty(_("There's no music in their folders"), icon_name="sd-folder-symbolic")
            return

        state = self.folders_state

        if has_records:
            state = StateView("sd-folder-symbolic")
            self.folder_list.append(Gtk.ListBoxRow(child=state.widget, activatable=False, selectable=False))

        if library is None:
            show_unreachable(state, username, self._failed_offline.get(username, False),
                             lambda: self._retry_person(username))
        elif library:
            title, text = describe_empty_list(username)
            state.show_empty(title, text, icon_name="sd-folder-symbolic", button_label=_("Try again"),
                             callback=lambda: self._retry_person(username))
        else:
            state.show_waiting(_("Asking for %s's list…") % username, _("A long list can take a minute."),
                               skeleton=not has_records)

    def _append_more_row(self, username):

        button = Gtk.Button(label=_("See all their folders"), halign=Gtk.Align.START, margin_start=12, margin_top=8,
                            margin_bottom=8)
        button.connect("clicked", lambda *_args: core.userbrowse.browse_user(username))
        self.folder_list.append(Gtk.ListBoxRow(child=button, activatable=False, selectable=False, focusable=False))
