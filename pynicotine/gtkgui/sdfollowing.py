# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The people you follow: the list with who has something new first and, beside it, the chosen one with their albums
(what you're downloading, the new ones, what you downloaded from them, the artists you also have and the rest) and the
songs of the one you pick, or all their folders. The same layout as Discover."""

import time
from itertools import compress
from types import SimpleNamespace

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sddiscover import AUDIO_EXTENSIONS
from pynicotine.gtkgui.sddiscover import PeopleRecords
from pynicotine.gtkgui.sddiscover import add_person_card
from pynicotine.gtkgui.sddiscover import are_audio_files_lossless
from pynicotine.gtkgui.sddiscover import artist_and_album
from pynicotine.gtkgui.sddiscover import has_lossless_songs
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlistdetail import ListCard
from pynicotine.gtkgui.sdlistdetail import group_header
from pynicotine.gtkgui.sdlistdetail import picture_row_box
from pynicotine.gtkgui.sdpersoncard import music_header
from pynicotine.gtkgui.sdrecordlist import WidgetEntry
from pynicotine.gtkgui.sdrecordsongs import RecordSongs
from pynicotine.gtkgui.sdstatus import describe_empty_list
from pynicotine.gtkgui.sdstatus import describe_unreachable
from pynicotine.gtkgui.sdstatus import show_unreachable
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdpagestack import PageStack
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.i18n import elide_before_name
from pynicotine.sddates import format_time_ago
from pynicotine.sdfind import fold_text
from pynicotine.sdquality import unpack_quality
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.shares import LOCKED_FOLDER_SUFFIX
from pynicotine.slskmessages import UserStatus
from pynicotine.transfers import TransferStatus
from pynicotine.utils import humanize

NEWS_DAYS = 30
# The groups of someone's albums
DOWNLOADING, NEW, DOWNLOADED, KNOWN_ARTISTS, OTHERS = range(5)
MAX_NEWS = 1000
SEARCH_WIDTH = 240  # px at 100 %
SEARCH_MIN_WIDTH = 200  # in a row narrower than this one
SEARCH_ROW_WIDTH = 520


def get_news(database):
    """{username: [(folder path, files, first seen)]} of the people you follow, newest first."""

    news = {}

    if database is None or core.follownews is None or not core.follownews.is_enabled():
        return news

    since = int(time.time()) - NEWS_DAYS * 24 * 60 * 60

    for row in database.get_followed_news(since, limit=MAX_NEWS):
        news.setdefault(row["username"], []).append((row["folder_path"], row["num_files"], row["first_seen"]))

    return news


def get_person_line(users_view, username, num_news=0, has_music=True):
    """The line of someone you follow: their new albums (folders, if they don't share any music) or how much they
    share. Empty when we don't know it: the dot on their picture and the title over them already say that they're
    offline."""

    if num_news and not has_music:
        return ngettext("%(num)s new folder", "%(num)s new folders", num_news) % {"num": humanize(num_news)}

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
        self._rows = {}                  # username: list row
        self._order = {}                 # username: their place in the list
        self._groups = {}                # username: (the title over their row, how many there are)
        self._filling = False
        self._drawn_folders = None       # what the rows of the folders say, to build them again only when it changes
        self._drawn_library = None       # the list they come from, kept so that its id() isn't given to another one
        self._filled_from = None         # what they were worked out from (_get_sources), and what's in them
        self.query = ""                  # what you look for among their albums
        self._find_texts = {}            # folder path: its text to look in, of the chosen one
        self._wanted_folder = None       # the folder they were opened at, until their list says what it is
        self._folders_place = None       # the album their folders were last opened at
        self._has_music = True           # the chosen one: without any song, their albums are called folders
        self._downloading = None         # {folder path: (songs you have, songs in all)} on screen

        self.container = Gtk.Box(hexpand=True, vexpand=True)
        add_css_class(self.container, "sd-discover")
        self.list_card = ListCard(_("Following"), trailing=users_view.more_button)
        # First your people and then where to find more
        self.similar_row = self.list_card.add_footer(
            "sd-fl-people-search-symbolic", _("Users like you"), _("Find users with your tastes"),
            users_view.show_discover)
        self.people_card = self.list_card.widget
        self.people_list = self.list_card.list
        self.people_list.set_sort_func(lambda row, other_row: (
            self._order.get(row.sd_username, 0) - self._order.get(other_row.sd_username, 0)))
        self.people_list.set_header_func(self._set_group_title)
        self.people_list.connect("row-selected", self.on_person_selected)
        # As in Discover: a click picks someone; double click or Enter writes to them
        self.people_list.connect("row-activated", self.on_person_activated)
        self.container.append(self.people_card)

        self.record_songs = RecordSongs(
            self.on_download_folder, lambda: self.album_columns.open_songs(False), self.choose_download_folder,
            lambda file_path: self.window.sd_users.show_in_collection(file_path))
        right = add_person_card(self, self.container, beside=self.record_songs.widget, wrap=self._add_folders_view)
        self.albums_header, title = music_header("")
        title.set_visible(False)
        right.append(self.albums_header)
        tools = Gtk.Box(spacing=8)
        self.search_row = AdaptiveWidth(tools, SEARCH_MIN_WIDTH, self.on_search_row_width)
        add_css_class(self.search_row, "sd-template-field")
        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Search their albums"), width_request=SEARCH_WIDTH,
                                            max_width_chars=1, width_chars=1)
        add_css_class(self.search_entry, "sd-panel-search")
        set_name(self.search_entry, _("Search their albums"))
        self.search_entry.connect("search-changed", self.on_search)
        self.search_entry.connect("stop-search", lambda entry: entry.set_text(""))
        tools.append(self.search_entry)
        self._add_lossless_chip(tools)
        # Only what they keep locked. Not kept, unlike the other one: it's a question about who you're looking at
        self.locked_chip = Gtk.ToggleButton(valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.locked_chip, "sd-quiet-toggle")
        self.locked_chip.connect("toggled", self.on_locked_only)
        tools.append(self.locked_chip)
        # How many are left, right after what leaves them out
        self._num_albums_texts = ("",)
        self.num_albums_label = Gtk.Label(margin_start=4, xalign=0)
        add_css_class(self.num_albums_label, "sd-t2")
        tools.append(self.num_albums_label)
        right.append(self.search_row)
        self._add_folder_list(right)

        for event_name in ("update-download", "abort-download", "clear-download"):
            events.connect(event_name, self.on_download)

        for event_name in ("abort-downloads", "clear-downloads"):
            events.connect(event_name, self.on_downloads)

        events.connect("user-status", self.on_user_status)
        self.container.connect("map", self.on_map)
        self._show_person(None)

    def on_search_row_width(self, width):

        is_narrow = width < round(SEARCH_ROW_WIDTH * get_ui_scale())
        self.search_entry.set_size_request(SEARCH_MIN_WIDTH if is_narrow else SEARCH_WIDTH, -1)
        self._fit_num_albums()
        return GLib.SOURCE_REMOVE

    # Whether they share music #

    def has_music(self, username):
        """False if there isn't a single song in what they share: comics, books or programs aren't albums. Before their
        list comes, or while it's being compared with yours, what the last one said; if nobody knows, True."""

        library = self.libraries.get(username)
        comparison = self.comparisons.get(username)

        if comparison is not None and library and (library["public"] or library["private"]):
            return bool(comparison["items"])

        database = get_database()
        return database is None or database.has_followed_music(username) is not False

    def _update_has_music(self, username, groups):

        # Songs you downloaded from them count too, although they don't share them anymore
        self._has_music = self.has_music(username) or any(
            item["audio_files"] or item.get("quality")
            for group in (DOWNLOADING, DOWNLOADED) for copies in groups[group] for item in copies)
        text = _("Search their albums") if self._has_music else _("Search their folders")

        if self.search_entry.get_placeholder_text() != text:
            self.search_entry.set_placeholder_text(text)
            set_name(self.search_entry, text)

        row = self._rows.get(username)

        if row is not None:
            # Their list may have just said it
            self._update_person_row(row, self.users.get_news().get(username, ()))

    def _count_records(self, count):

        if self._has_music:
            return super()._count_records(count)

        return ngettext("%(num)s folder", "%(num)s folders", count) % {"num": humanize(count)}

    def _show_num_albums(self, num_shown, num_records):

        if not num_records:
            self._num_albums_texts = ("",)
        elif num_shown == num_records:
            self._num_albums_texts = (self._count_records(num_records), humanize(num_records))
        else:
            numbers = {"num": humanize(num_shown), "total": humanize(num_records)}
            text = (
                ngettext("%(num)s of %(total)s album", "%(num)s of %(total)s albums", num_records)
                if self._has_music else
                ngettext("%(num)s of %(total)s folder", "%(num)s of %(total)s folders", num_records))
            self._num_albums_texts = (
                text % numbers,
                _("%(num)s of %(total)s") % numbers)

        self._fit_num_albums()

    def _fit_num_albums(self):
        """The longest text that fits whole beside the field and the chip."""

        label = self.num_albums_label

        for text in self._num_albums_texts:
            label.set_text(text)

            if not self.search_row.width or (
                    label.get_parent().measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= self.search_row.width):
                return

        label.set_text("")

    # Albums | Folders #

    def _add_folders_view(self, albums):
        """Their albums or all their folders, in the same place, with the selector over both: it stays where it is."""

        self.music_stack = PageStack(hhomogeneous=False, vhomogeneous=False, hexpand=True, vexpand=True)
        self.music_stack.add_named(albums, "albums")
        self.folders_holder = Gtk.Box(hexpand=True, vexpand=True)
        add_css_class(self.folders_holder, "sd-chat-person-folders")
        self.music_stack.add_named(self.folders_holder, "folders")
        self.music_selector, self.music_buttons = sdlayout.selector_bar(
            (("albums", _("Albums")), ("folders", _("Folders"))), self.on_music_clicked)
        self.music_selector.set_valign(Gtk.Align.START)
        self.music_selector.set_halign(Gtk.Align.START)
        self.music_selector.set_margin_start(16)
        self.music_selector.set_margin_top(8)
        self.music_buttons["albums"].set_active(True)
        overlay = Gtk.Overlay(child=self.music_stack, hexpand=True, vexpand=True)
        overlay.add_overlay(self.music_selector)
        return overlay

    @property
    def music_view(self):
        """"albums" or "folders"."""
        return self.music_stack.get_visible_child_name()

    def on_music_clicked(self, _button, music_view):

        for name, button in self.music_buttons.items():
            button.set_active(name == music_view)

        if music_view == self.music_view:
            return

        if music_view == "albums":
            self.show_music("albums")
            return

        page = self.window.userbrowse.pages.get(self.selected_username)

        if page is not None and self.folders_holder.get_first_child() is page.sd_folders_widget:
            # Already built: they show in the same frame as the piece sets off
            self.open_folders()
        else:
            self.music_selector.call_when_there(self.open_folders)

    def show_music(self, music_view):

        for name, button in self.music_buttons.items():
            button.set_active(name == music_view)

        if music_view != self.music_view and (chrome := getattr(self.window, "sd_chrome", None)) is not None:
            chrome.turn_part(self.music_stack, music_view == "folders", under=self.music_selector)

        self.music_stack.set_visible_child_name(music_view)
        self._update_music_selector()

    def _update_music_selector(self):
        self.music_selector.set_visible(self.selected_username is not None and not (
            self.music_view == "albums" and self.album_columns.shows_only_songs))

    def on_album_columns_changed(self):

        super().on_album_columns_changed()
        self._update_music_selector()

    def open_folders(self, path=None):
        """All their folders, at the album whose songs you're looking at. If you come back to them, where you were."""

        username = self.selected_username

        if username is None:
            return

        library = self.libraries.get(username)
        folder_path = self.get_open_folder()

        if not library and self._selected_folder in (self._downloading or {}):
            # Their list isn't here yet, but it's where you're downloading it from
            folder_path = self._selected_folder

        if path is None and folder_path not in {None, self._folders_place}:
            self._folders_place = folder_path
            path = folder_path + "\\"

        if library:
            # Not asked for again
            core.userbrowse.keep_list(username, library["public"], library["private"], self.list_dates.get(username))

        core.userbrowse.browse_user(username, path=path)

    def show_folders(self, page):
        """page: the UserBrowse with them."""

        if self.folders_holder.get_first_child() is not page.sd_folders_widget:
            self.take_folders_away()
            self.folders_holder.append(page.sd_folders_widget)

        self.show_music("folders")

    def take_folders_away(self):

        child = self.folders_holder.get_first_child()

        if child is not None:
            self.folders_holder.remove(child)

    def forget_folders(self, page):
        """Closed."""

        if self.folders_holder.get_first_child() is page.sd_folders_widget:
            self.show_music("albums")
            self.take_folders_away()

        release_page(page.sd_folders_widget)
        release_page(page.container)

    def leave_songs(self):
        """Back to the albums, where they take turns with the songs. False if there's nothing to leave."""

        if self.music_view != "albums" or not self.album_columns.shows_only_songs or not self.container.get_mapped():
            return False

        self.album_columns.open_songs(False)
        return True

    # What you're downloading from them #

    def _get_downloading(self, username):
        """{folder path: ([(name, transfer)], the songs you already have, whether they're all paused)}."""

        folders = {}

        for transfer in core.downloads.transfers.values():
            if transfer.username == username and transfer.status != TransferStatus.FILTERED:
                folder_path, _separator, name = transfer.virtual_path.rpartition("\\")
                folders.setdefault(folder_path, []).append((name, transfer))

        downloading = {}

        for folder_path, files in folders.items():
            left = [transfer for _name, transfer in files if transfer.status != TransferStatus.FINISHED]

            if left:
                downloading[folder_path] = (
                    files,
                    sum(is_song(name) and transfer.status == TransferStatus.FINISHED for name, transfer in files),
                    all(transfer.status == TransferStatus.PAUSED for transfer in left))

        return downloading

    def on_download(self, transfer, *_args):

        if transfer.username != self.selected_username or not self.container.get_mapped():
            return

        folder_path = transfer.virtual_path.rpartition("\\")[0]

        if transfer.status == TransferStatus.TRANSFERRING and folder_path in (self._downloading or {}):
            # Only how much of it there is
            return

        self.on_downloads()

    def on_downloads(self, *_args):

        if self.container.get_mapped() and self.selected_username is not None:
            self.users.queue_refresh()

    def on_search(self, entry):

        self.query = fold_text(entry.get_text().strip())
        self.record_list.scroll_to_top()
        self._fill_folders()

    def on_locked_only(self, *_args):

        if not self._filling_folders:
            self._fill_folders()
            self.record_list.scroll_to_top()

    def _forget_locked_only(self):
        """Without filling the rows: whoever calls it is about to."""

        self._filling_folders, was_filling = True, self._filling_folders
        self.locked_chip.set_active(False)
        self._filling_folders = was_filling

    def _update_locked_chip(self, num_locked):
        """How many of their albums have a lock. Without any there's no chip."""

        self.locked_chip.set_label(_("Locked · %s") % humanize(num_locked))
        self.locked_chip.set_visible(bool(num_locked))

        if not num_locked:
            self.locked_chip.set_active(False)

    def _filter_records(self, records):

        if self.locked_chip.get_active():
            locked = ([item for item in copies if item["locked"]] for copies in records)
            records = [copies for copies in locked if copies]

        if self._has_music:
            records = super()._filter_records(records)

        if not self.query:
            return records

        def matches(item):

            text = self._find_texts.get(item["folder"])

            if text is None:
                text = self._find_texts[item["folder"]] = " ".join(
                    (fold_text(self._get_record_name(item)), fold_text(item["folder"])))

            return self.query in text

        return [copies for copies in records if any(matches(item) for item in copies)]

    # The list of people #

    @staticmethod
    def _is_online(username):

        return (core.users.login_status != UserStatus.OFFLINE
                and core.users.statuses.get(username) in {UserStatus.ONLINE, UserStatus.AWAY})

    def get_line(self, username):
        num_news = len(self.users.get_news().get(username, ()))
        return get_person_line(self.users, username, num_news, not num_news or self.has_music(username))

    def refresh(self):
        """Their news, the list and what's on screen of the chosen one."""

        self.refresh_list()

        if self.selected_username is not None:
            self._fill_folders()

    def refresh_list(self):

        following = self.users.get_following()
        news = self.users.get_news()
        query = fold_text(self.users.get_query())
        is_connected = core.users.login_status != UserStatus.OFFLINE

        shown = [username for username in following if not query or query in fold_text(username)]
        shown.sort(key=lambda username: (
            not self._is_online(username), -(news[username][0][2] if username in news else 0), username.lower()))
        self._groups = {}

        if is_connected:
            # Without a connection, everyone would be offline
            online = [username for username in shown if self._is_online(username)]
            offline = [username for username in shown if not self._is_online(username)]
            self._groups.update(dict.fromkeys(online, (_("Users online"), len(online))))
            self._groups.update(dict.fromkeys(offline, (_("Users offline"), len(offline))))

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

        # Someone you don't follow is only on the right: this list is of the ones you do
        if selected is not None:
            self.people_list.select_row(selected)
        else:
            self.people_list.unselect_all()

        self._filling = False
        self._update_empty(shown, following, query)

        self._select_first_if_none()

    def _update_empty(self, shown, following, query):

        self.list_card.show_state(not shown)
        # When you follow nobody, it's the big button under the text
        self.similar_row.set_visible(bool(shown or following))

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
        row.sd_logo = Gtk.Image(
            icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"), visible=False, margin_top=2)
        top.append(row.sd_logo)
        # When their last new folder came
        row.sd_time_label = Gtk.Label()
        add_css_class(row.sd_time_label, "sd-t2")
        top.append(row.sd_time_label)
        sdlayout.stand_on_line(top)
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
        line = _("Banned by you") if is_banned else get_person_line(
            self.users, username, len(news), not news or self.has_music(username))
        # Without a line, the name stays centred on the picture
        row.sd_line_label.set_text(line)
        row.sd_line_label.set_visible(bool(line))
        row.sd_time_label.set_text(_conversation_time(news[0][2]) if news and not is_banned else "")
        (add_css_class if news and not is_banned else remove_css_class)(row, "sd-has-news")
        (add_css_class if is_banned else remove_css_class)(row.sd_line_label, "sd-banned-line")

    def on_person_selected(self, _list_box, row):

        if row is None or self._filling:
            return

        self._show_person(row.sd_username)

    def on_person_activated(self, _list_box, row):

        if not self.person_column.get_visible():
            # In a narrow window, the one you clicked takes the place of the list
            self.window.sd_chrome.chat_sidebar.narrow.show_detail()
            return

        core.privatechat.show_user(row.sd_username)

    def show_person(self, username, folder_path=None):
        """Someone opened from anywhere, also if you don't follow them. folder_path: with this album of theirs or, if it
        isn't one, with that folder."""

        if username is None:
            return

        self.show_music("albums")

        if folder_path:
            self.search_entry.set_text("")
            self.query = ""
            self._forget_locked_only()

        self._show_person(username, folder_path)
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

        if (msg.username == self.selected_username and self._failed_offline.get(msg.username)
                and self.libraries.get(msg.username, ()) is None and self.container.get_mapped()):
            if msg.status != UserStatus.OFFLINE:
                # They've just connected: their list can come now
                self._retry_person(msg.username)
            else:
                # You have, and now it's known that they haven't
                self._fill_folders()

    # The chosen one #

    def _show_person(self, username, folder_path=None):

        if username != self.selected_username:
            self._selected_folder = self._folders_place = None
            self._open_copies.clear()
            self._find_texts.clear()
            self.query = ""
            self.search_entry.set_text("")
            self._forget_locked_only()
            self.album_columns.open_songs(False)
            self.show_music("albums")
            self.take_folders_away()
            self.record_list.scroll_to_top()

        self._wanted_folder = folder_path

        if folder_path:
            self._selected_folder = folder_path

        self.selected_username = username
        has_person = username is not None
        self.show_person_card()
        self.albums_header.set_visible(has_person)
        self.search_row.set_visible(has_person)
        self._update_music_selector()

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
                self.list_dates[username] = browsed_user.saved_time
                self._keep_list(username, browsed_user.public_folders.items(),
                                browsed_user.private_folders.items(), self._on_known_list_kept)
            return

        library = self.users.get_library(username) if self.libraries.get(username) is None else None

        if library is not None:
            self.list_dates[username] = self.users.get_list_date(username)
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

    @classmethod
    def _get_downloading_item(cls, folder_path, files, item):
        """The album as they share it or, without their list, with what you asked for."""

        songs = [name for name, _transfer in files if is_song(name)]

        if item is None:
            item = cls._item(folder_path, [
                SimpleNamespace(path=name, size=transfer.size, attributes=transfer.file_attributes)
                for name, transfer in files], len(files))

        return {**item, "is_downloading": len(songs) >= len(item["audio_files"])}

    @staticmethod
    def _item(folder_path, files, num_files, quality=None, size=0, is_locked=False):

        artist, album = artist_and_album(folder_path.removesuffix(LOCKED_FOLDER_SUFFIX))
        audio_files = [file_data for file_data in files
                       if file_data.path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]

        if not files and size:
            files = [SimpleNamespace(path="", size=size, attributes=None)]

        return {"folder": folder_path, "artist": artist, "album": album or folder_path.rpartition("\\")[2],
                "locked": is_locked, "audio_files": audio_files, "files": files, "num_files": num_files,
                "quality": quality or None, "copies_key": folder_path,
                "is_lossless": are_audio_files_lossless(audio_files)}

    @staticmethod
    def _get_downloaded_quality(folder):
        """The text of its quality, or None, and whether it's lossless."""

        files = [(path, unpack_quality(text)) for path, text in folder["qualities"]]
        quality = get_album_quality(files)
        songs = [(path, getattr(attributes, "bitrate", None)) for path, attributes in files
                 if path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]
        return format_album_quality(quality) if quality.num_known else None, has_lossless_songs(songs)

    def _compare(self, library, owned_titles):
        """With the groups of a long list ready: they take seconds, and this may run in a thread."""

        comparison = super()._compare(library, owned_titles)
        items = comparison["only"] + comparison["common"]
        items.sort(key=lambda item: item["name"].casefold())
        is_known = [not item.get("is_owned") and item["order"] < 2 for item in items]
        comparison["items"] = {item["folder"]: item for item in items}
        comparison["files"] = {folder_path: (folder_files, is_locked)
                               for key, is_locked in (("private", True), ("public", False))
                               for folder_path, folder_files in library[key]}
        comparison["groups"] = {
            KNOWN_ARTISTS: self._get_records(compress(items, is_known), is_one_group=True),
            OTHERS: self._get_records(compress(items, (not known for known in is_known)), is_one_group=True)}
        return comparison

    @staticmethod
    def _leave_out(records, folders):
        """Without the ones that are in another group. The rest stay as the same lists."""

        if not folders:
            return records

        left = []

        for copies in records:
            if len(copies) > 1:
                kept = [item for item in copies if item["folder"] not in folders]
                copies = kept if len(kept) < len(copies) else copies

            elif copies[0]["folder"] in folders:
                continue

            if copies:
                left.append(copies)

        return left

    def _get_groups(self, username):
        """{group: [[the copies of a record], …]}, {folder path: (grey line, whether there's something to download)}."""

        library = self.libraries.get(username)
        comparison = self.comparisons.get(username) if library else None
        items = comparison["items"] if comparison is not None else {}
        files = comparison["files"] if comparison is not None else {}
        taken = set()  # the ones of the first groups
        facts = {}
        has_music = self.has_music(username)
        # When the list isn't coming, the box on the left already says why
        no_songs = (
            _("Its songs aren't here yet") if has_music else _("Its files aren't here yet"),
            elide_before_name(_("They come with the list of %s.") % username, username)
            if self._describe_failure(username) is None else "",
            None if has_music else "sd-document-symbolic")

        def take(folder_path):

            item = items.get(folder_path)

            if item is not None:
                taken.add(folder_path)

            return item

        database = get_database()
        downloaded = database.get_downloaded_folders(username) if database is not None else []
        num_downloaded = {folder["folder"]: folder["num_files"] for folder in downloaded}
        groups = {DOWNLOADING: [], NEW: [], DOWNLOADED: [], KNOWN_ARTISTS: [], OTHERS: []}
        self._downloading = self._get_downloading(username)

        for folder_path, (transfers, num_done, is_paused) in self._downloading.items():
            item = self._get_downloading_item(folder_path, transfers, take(folder_path))
            num_songs = sum(is_song(name) for name, _transfer in transfers)
            line = " · ".join(text for text in (
                ngettext("%(num)s of %(total)s song", "%(num)s of %(total)s songs", num_songs) % {
                    "num": humanize(num_done), "total": humanize(num_songs)} if num_songs else "",
                _("Paused") if is_paused else "") if text)
            groups[DOWNLOADING].append([{**item, "num_downloaded": num_done}])
            facts[folder_path] = (line, not item["is_downloading"])

        for folder_path, num_files, first_seen in self.users.get_news().get(username, ()):
            if folder_path in facts or num_downloaded.get(folder_path, 0) >= num_files:
                # You already have it: with the ones you downloaded
                continue

            if folder_path not in files and comparison is not None:
                # They no longer share it
                continue

            folder_files, is_locked = files.get(folder_path, ((), False))
            item = take(folder_path) or self._item(folder_path, list(folder_files), num_files,
                                                   is_locked=is_locked)
            groups[NEW].append([item if folder_path in files else {**item, "no_songs": no_songs}])
            facts[folder_path] = (format_time_ago(first_seen), bool(item["files"]) and not item.get("is_owned"))

        for folder in downloaded:
            folder_path = folder["folder"]

            if folder_path in facts:
                continue

            item = take(folder_path)

            if item is None:
                quality, is_lossless = self._get_downloaded_quality(folder)
                # A folder without music isn't among their records, but its files are in their list
                folder_files, is_locked = files.get(folder_path, ((), False))
                item = self._item(folder_path, list(folder_files), len(folder_files) or folder["num_files"],
                                  quality=quality, size=folder["size"], is_locked=is_locked)
                item["is_lossless"] = is_lossless

            if folder_path not in files:
                item["no_songs"] = no_songs if comparison is None else (_("They no longer share this folder"),)

            groups[DOWNLOADED].append([item])
            facts[folder_path] = (format_time_ago(folder["finished_at"]), False)

        if comparison is not None:
            for group, records in comparison["groups"].items():
                groups[group] = self._leave_out(records, taken)

        return groups, facts

    def _fill_folders(self):

        self._filling_folders = True
        has_records = self._fill_folder_rows()
        self._filling_folders = False
        entry = self.record_list.get_selected()

        if entry is None:
            self.record_songs.show_record(None, has_records=has_records, has_music=self._has_music)
        else:
            self.on_record_selected(entry)

    def _describe_failure(self, username):
        """Why their list didn't come, if it didn't: it may be you who isn't connected."""

        if self.libraries.get(username, ()) is not None:
            return None

        return describe_unreachable(username, self._failed_offline.get(username, False))

    def _get_sources(self, username):
        """All that the rows are worked out from. With a long list, sorting its albums only to find that nothing has
        changed stopped the program for almost half a second each time the window came back from the tray."""

        library = self.libraries.get(username)
        database = get_database()
        downloaded = database.get_downloaded_folders(username) if database is not None else []

        return (
            username, self.query, self.lossless_chip.get_active(),
            frozenset(self._collapsed_groups), frozenset(self._open_copies),
            self._describe_failure(username), describe_empty_list(username) if library else None,
            username in self.libraries, self._get_downloading(username),
            [(news, format_time_ago(news[2])) for news in self.users.get_news().get(username, ())],
            [(folder, format_time_ago(folder["finished_at"])) for folder in downloaded],
            self.locked_chip.get_active(), self.has_music(username))

    def _is_filled_from(self, username, sources):

        if self._filled_from is None or self._drawn_folders is None or self._wanted_folder is not None:
            return False

        filled_sources, library, comparison, folders = self._filled_from

        return (library is self.libraries.get(username) and comparison is self.comparisons.get(username)
                and (not folders or self._selected_folder in folders) and filled_sources == sources)

    def _get_folders_to_draw(self, username, groups, facts):
        """Everything the rows show or depend on. Building 200 rows takes long enough to stop what's moving, and
        nearly always they would be the same."""

        library = self.libraries.get(username, ())

        return (
            username, self.query, self.lossless_chip.get_active(), self.locked_chip.get_active(), self._has_music,
            frozenset(self._collapsed_groups), frozenset(self._open_copies),
            id(library), self._describe_failure(username),
            describe_empty_list(username) if library else None,
            [(group, records if group in {KNOWN_ARTISTS, OTHERS} else [
                [(item["folder"], item["artist"], item["album"], item["locked"], item.get("quality"),
                  item.get("num_files"), item.get("no_songs"), item.get("num_downloaded"),
                  facts.get(item["folder"])) for item in copies]
                for copies in records])
             for group, records in groups.items()])

    def _fill_folder_rows(self):

        username = self.selected_username
        self.folders_state.widget.set_visible(username is not None)

        if username is None:
            # The list says why it's empty
            self.record_list.show([])
            self._drawn_folders = None
            self._show_num_albums(0, 0)
            self._update_lossless_chip(False)
            self._update_locked_chip(0)
            return False

        sources = self._get_sources(username)

        if self._is_filled_from(username, sources):
            self.record_list.allow_asking()
            return bool(self._filled_from[-1])

        self._filled_from = None
        groups, facts = self._get_groups(username)
        self._update_has_music(username, groups)
        num_records = sum(len(records) for records in groups.values())
        num_locked = sum(
            any(item["locked"] for item in copies) for records in groups.values() for copies in records)
        self._update_locked_chip(num_locked)
        groups = {group: self._filter_records(records) for group, records in groups.items()}
        records = [copies for group in groups.values() for copies in group]
        folders = {item["folder"] for copies in records for item in copies}
        self._update_lossless_chip(bool(num_records) and self._has_music)
        self._show_num_albums(len(records), num_records)

        is_wanted_there = self._find_wanted_folder(username, folders)

        if records and self._selected_folder not in folders and self._wanted_folder is None:
            # The first one opens by itself, so its songs are already there. One you had folded stays folded
            first = next((copies for group, copies_list in groups.items() for copies in copies_list
                          if group not in self._collapsed_groups), None)

            if first is not None:
                self._selected_folder = first[0]["folder"]

                if len(first) > 1:
                    self._open_copies.add(first[0]["copies_key"])

        to_draw = self._get_folders_to_draw(username, groups, facts)
        # The first one, opened by itself, may have unfolded its copies
        sources = (*sources[:4], frozenset(self._open_copies), *sources[5:])
        self._filled_from = (sources, self.libraries.get(username), self.comparisons.get(username), folders)

        if to_draw == self._drawn_folders:
            self.record_list.allow_asking()
            return bool(records)

        self._drawn_folders = to_draw
        self._drawn_library = self.libraries.get(username)
        self._find_repeated_names(records)
        entries = []

        for group, title in ((DOWNLOADING, _("You're downloading it")),
                             (NEW, _("New records") if self._has_music else _("New ones")),
                             (DOWNLOADED, _("Downloaded from them")), (KNOWN_ARTISTS, _("By artists you also have")),
                             (OTHERS, _("The rest"))):
            if not groups[group]:
                continue

            self._add_group(entries, group, title, len(groups[group]))

            if group not in self._collapsed_groups:
                self._add_records(entries, username, groups[group],
                                  None if group in {KNOWN_ARTISTS, OTHERS} else facts)

        if num_records and not records and self.query:
            title, text = (
                (_("No album matches “%s”"), _("In Folders you can also search for songs.")) if self._has_music else
                (_("No folder matches “%s”"), _("In Folders you can also search for files.")))
            self.folders_state.show_empty(title % self.search_entry.get_text().strip(), text,
                                          icon_name="sd-search-symbolic")
        elif num_records and not records and self.libraries.get(username):
            self._show_no_lossless(num_locked if self.locked_chip.get_active() else num_records)
        else:
            self._add_list_state(entries, username, bool(records))

        self.record_list.show(entries, self._selected_folder, username)
        self.record_list.allow_asking()

        if is_wanted_there:
            self.record_list.scroll_to(self._selected_folder)

        return bool(records)

    def _find_wanted_folder(self, username, folders):
        """The folder they were opened at: whether it's one of their albums. If their list is here and it isn't, it's
        shown among all their folders."""

        folder_path = self._wanted_folder

        if folder_path is None:
            return False

        if folder_path in folders:
            self._wanted_folder = None
            return True

        if username in self.libraries:
            self._wanted_folder = None

            if self.libraries[username]:
                idle_add(self._open_wanted_folder, username, folder_path)

        return False

    def _open_wanted_folder(self, username, folder_path):

        if username == self.selected_username and self.music_view == "albums":
            self.open_folders(folder_path + "\\")

    def _add_list_state(self, entries, username, has_records):
        """That their list is on its way or can't come, under what we know without it."""

        library = self.libraries.get(username, ())

        if library and (has_records or library["public"] or library["private"]):
            if not has_records:
                self.folders_state.show_empty(_("There's no music in their folders"), icon_name="sd-folder-symbolic")
            return

        state = self.folders_state

        if has_records:
            state = StateView("sd-folder-symbolic", is_large=True)
            entries.append(WidgetEntry("state", ("state", username, id(state)), lambda: state.widget))

        if library is None:
            show_unreachable(state, username, self._failed_offline.get(username, False),
                             lambda: self._retry_person(username))
        elif library:
            title, text = describe_empty_list(username)
            state.show_empty(title, text, icon_name="sd-folder-symbolic", button_label=_("Try again"),
                             callback=lambda: self._retry_person(username))
        else:
            state.show_waiting(elide_before_name(_("Asking for %s's list…") % username, username),
                               _("A long list can take a minute."),
                               skeleton=not has_records)
