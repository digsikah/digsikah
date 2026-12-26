# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What someone shares, beside who they are in the card of a person: their new folders, what you downloaded from them
and everything they have. The first two are the rows of records of Discover; the third, their folders."""

import time
from types import SimpleNamespace

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.sddates import format_time_ago
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sddiscover import MAX_FOLDERS
from pynicotine.gtkgui.sddiscover import RecordRows
from pynicotine.gtkgui.sddiscover import _artist_and_album
from pynicotine.gtkgui.sddiscover import _normalize
from pynicotine.gtkgui.sdlayout import FIELD_MAX_WIDTH
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdpersoncard import music_header
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdfind import fold
from pynicotine.sdquality import unpack_quality
from pynicotine.sdsongs import get_album_quality
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize
from pynicotine.i18n import elide_before_name

NEWS_DAYS = 30
WEEK = 7 * 24 * 60 * 60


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
    """The grey line of someone you have no messages with: their new folders, how much they share, or that they're
    away."""

    if num_news:
        return ngettext("%(num)s new folder", "%(num)s new folders", num_news) % {"num": humanize(num_news)}

    status = users_view._get_status(username)  # pylint: disable=protected-access

    if core.users.statuses.get(username) == UserStatus.OFFLINE:
        return _("Offline")

    num_files = (users_view._get_num_files(username)  # pylint: disable=protected-access
                 or users_view.get_saved_num_files(username))

    if num_files:
        return ngettext("They share %(num)s file", "They share %(num)s files", num_files) % {
            "num": humanize(num_files)}

    return _("Offline") if status == UserStatus.OFFLINE else ""


class PersonFolders(RecordRows):
    """New folders · Downloaded from them · All. all_widget is what the third one shows; on_all runs when it's
    chosen, and on_leave_all when it no longer is.

    Beside a chat there's one row of tools, its header: inside a folder, ← and its name in place of the title, and a
    search field that takes the whole row while you search."""

    VIEWS = ("news", "downloaded", "all")

    def __init__(self, username, users_view, all_widget, on_all, on_leave_all):

        self.username = username
        self.users = users_view
        self.view = "all"
        self._on_all = on_all
        self._on_leave_all = on_leave_all
        self._chosen_by_you = False
        self._collapsed_groups = set()
        self._repeated_names = set()
        self._news = []
        self._downloaded = []
        self._shown = None                # what the rows show, so they aren't built again for nothing
        self._page = None                 # their list (userbrowse), while it shows here without its own tools
        self._is_searching = False

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        tabs = self.view_tabs = SelectorBar(halign=Gtk.Align.END)
        add_css_class(tabs, "sd-subtabs")
        add_css_class(tabs, "sd-selector-bar")
        add_css_class(tabs, "sd-card-tabs")
        self.view_buttons = {}
        group = None

        for view, title in (("news", _("New folders")), ("downloaded", _("Downloaded from them")),
                            ("all", _("All folders"))):
            box = Gtk.Box(spacing=4)
            box.append(Gtk.Label(label=title))
            count = Gtk.Label(valign=Gtk.Align.CENTER, visible=False)
            add_css_class(count, "sd-subtab-count")
            box.append(count)
            button = Gtk.ToggleButton(child=box, group=group, active=view == self.view)
            add_css_class(button, "sd-view-tab")
            button.connect("clicked", self.on_view_clicked, view)
            tabs.append(button)
            self.view_buttons[view] = (button, count)
            group = group or button

        self.header, self.title = music_header(_("Folders"))
        full_text_when_cut(self.title)
        self.back_button = self._icon_button("sd-arrow-left-symbolic", _("Back"), self.on_back)
        add_css_class(self.back_button, "sd-back-arrow")  # the arrow narrows while pressed
        add_css_class(self.back_button, "sd-header-back")
        self.header.prepend(self.back_button)
        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Search in %s's list") % username, hexpand=True,
                                            width_chars=1)
        self.search_entry.update_property([Gtk.AccessibleProperty.LABEL], [_("Search in %s's list") % username])
        self.search_entry.connect("search-changed", self.on_search_changed)
        self.search_entry.connect("stop-search", self.stop_search)
        self.search_field = Clamp(self.search_entry, FIELD_MAX_WIDTH, start=True)
        self.search_field.set_valign(Gtk.Align.CENTER)
        self.search_field.set_visible(False)
        self.header.append(self.search_field)
        self.search_button = self._icon_button("sd-search-symbolic", _("Search their folders"), self.start_search)
        self.header.append(self.search_button)
        self.download_button = self._icon_button("sd-folder-arrow-down-symbolic", _("Download the folder"),
                                                 self.on_download_place)
        self.header.append(self.download_button)
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        tabs.set_valign(Gtk.Align.CENTER)
        self.header.append(shrinkable(tabs))
        self.widget.append(self.header)

        self.folder_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.folder_list, "sd-discover-folders")
        self.folder_list.connect("row-activated", self.on_row_activated)
        self.folders_state = StateView("sd-folder-symbolic")
        self.folder_list.set_placeholder(self.folders_state.widget)
        # The rows don't set the card's minimum width: they take two lines when it's narrow
        self.folders_scrolled = Gtk.ScrolledWindow(child=self.folder_list, vexpand=True,
                                                   hscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        self.stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=False)
        self.stack.add_named(self._watch_folder_width(self.folders_scrolled), "records")
        self.stack.add_named(all_widget, "all")
        self.stack.set_visible_child_name("all")
        self.widget.append(self.stack)
        self._update_header()

    @staticmethod
    def _icon_button(icon_name, tooltip, callback):

        button = Gtk.Button(icon_name=icon_name, tooltip_text=tooltip, valign=Gtk.Align.CENTER, visible=False)
        button.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
        add_css_class(button, "flat")
        add_css_class(button, "sd-icon-button")
        button.connect("clicked", callback)
        return button

    # Where you are in their folders, and the search #

    def set_place(self, page):
        """page: their list (userbrowse) when it shows without its own tools, None if it isn't here or has them."""

        self._page = page
        self._update_header()

    def _update_header(self):

        is_searching = self._is_searching
        has_list = self._page is not None and self.view == "all"
        place = self._page.sd_get_place() if has_list and not is_searching else None
        focus = self.header.get_root().get_focus() if self.header.get_root() is not None else None
        will_hide = focus in {self.back_button, self.download_button} and place is None and not is_searching

        if will_hide and self._page is not None:
            # GTK would give the focus to the first button of the window
            self._page.file_list_view.grab_focus()

        self.title.set_text(place or _("Folders"))
        self.title.set_visible(not is_searching)
        self.back_button.set_visible(place is not None or is_searching)
        self.search_field.set_visible(is_searching)
        self.search_button.set_visible(has_list and not is_searching)
        self.download_button.set_visible(place is not None and "\\" in (self._page.active_folder_path or ""))
        # Inside a folder its name has the row. With nothing new nor downloaded there's nothing to choose
        self.view_tabs.set_visible(place is None and not is_searching and (
            bool(self._news or self._downloaded) or self.view != "all"))

    def on_back(self, *_args):

        if self._is_searching:
            self.stop_search()
        elif self._page is not None:
            self._page.sd_leave_place()

    def on_download_place(self, button):

        from pynicotine.gtkgui.widgets.sdnote import confirm_on_button  # pylint: disable=import-outside-toplevel

        if self._page is not None and self._page.on_download_folder():
            confirm_on_button(button, None)

    def start_search(self, *_args):

        if self._page is None:
            return

        self._is_searching = True
        self._shown = None
        self._update_header()
        self.search_entry.grab_focus()
        self._fill_folders()

    def stop_search(self, *_args):

        if not self._is_searching:
            return

        if self._page is not None:
            self._page.file_list_view.grab_focus()

        self._is_searching = False
        self.search_entry.set_text("")
        self.stack.set_visible_child_name("all" if self.view == "all" else "records")
        self._update_header()

    def on_search_changed(self, *_args):

        if self._is_searching:
            self._fill_folders()

    def _fill_matches(self, query):
        """The folders with every word in their path or in the name of a file."""

        words = fold(query)[0].split()
        browsed_user = core.userbrowse.users.get(self.username)
        found = []

        if browsed_user is not None and words:
            for folders, is_locked in ((browsed_user.public_folders, False), (browsed_user.private_folders, True)):
                for folder_path, files in folders.items():
                    text = fold(" ".join([folder_path.partition("\\")[2] or folder_path,
                                          *(file_data.path for file_data in files)]))[0]

                    if files and all(word in text for word in words):
                        found.append((folder_path, list(files), is_locked))

                        if len(found) >= MAX_FOLDERS:
                            break

        if not found:
            self.folders_state.show_empty(_("Nothing matches “%s”") % query, icon_name="sd-search-symbolic")
            return

        items = [self._item(folder_path, files, len(files), is_locked=is_locked)
                 for folder_path, files, is_locked in found]
        names = [_normalize(self._get_record_name(item)) for item in items]
        self._repeated_names = {name for name in names if names.count(name) > 1}

        for item in items:
            row = Gtk.ListBoxRow(child=self._create_folder_row(self.username, item))
            row.sd_folder_path = item["folder"]
            self.folder_list.append(row)

    def on_row_activated(self, _list_box, row):
        """A folder you searched for opens in their list."""

        folder_path = getattr(row, "sd_folder_path", None)

        if folder_path is None or self._page is None:
            return

        page = self._page
        self.stop_search()
        page.sd_open_folder(folder_path)

    def on_view_clicked(self, _button, view):
        self._chosen_by_you = True
        self.show_view(view)

    def show_view(self, view):

        self.stop_search()
        was_all = self.view == "all"
        self.view = view
        self.view_buttons[view][0].set_active(True)
        self.stack.set_visible_child_name("all" if view == "all" else "records")

        if view == "all":
            self._on_all()
            self._update_header()
            return

        if was_all:
            self._on_leave_all()

        self._shown = None
        self._update_header()
        self._fill_folders()

    def refresh(self):
        """What there is for each view. Until you choose one, the first with something in it."""

        database = get_database()
        username = self.username
        is_following = username in self.users.get_following()
        self._news = self.users.get_news().get(username, []) if is_following else []
        self._downloaded = database.get_downloaded_folders(username) if database is not None else []

        for view, num in (("news", len(self._news)), ("downloaded", len(self._downloaded))):
            _button, count = self.view_buttons[view]
            count.set_text(humanize(num))
            count.set_visible(bool(num))

        self._update_header()

        # Someone you don't follow has no news
        self.view_buttons["news"][0].set_visible(is_following)

        if not self._chosen_by_you or (self.view == "news" and not is_following):
            view = "news" if self._news else "all"

            if view != self.view:
                self.show_view(view)
                return

        if self.view == "all":
            self._on_all()
        else:
            self._fill_folders()

    def _fill_folders(self):

        shown = (self.view, self._two_line_rows, tuple(self._collapsed_groups), tuple(self._news),
                 tuple((folder["folder"], folder["num_files"], folder["finished_at"]) for folder in self._downloaded))

        query = self.search_entry.get_text().strip() if self._is_searching else ""

        if self._is_searching:
            shown = (query, self._two_line_rows)
            # Until you write, their list stays
            self.stack.set_visible_child_name("records" if query else "all")

        if (self.view == "all" and not query) or shown == self._shown:
            return

        self._shown = shown

        while (row := self.folder_list.get_row_at_index(0)) is not None:
            self.folder_list.remove(row)

        if query:
            self._fill_matches(query)
        elif self.view == "news":
            self._fill_news(self.username, self._news)
        else:
            self._fill_downloaded(self.username, self._downloaded)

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
    def _item(folder_path, files, num_files, quality=None, size=0, is_locked=False):

        artist, album = _artist_and_album(folder_path)
        audio_files = [file_data for file_data in files
                       if file_data.path.rpartition(".")[2].lower() in ("flac", "mp3", "ogg", "opus", "m4a", "wav",
                                                                        "aiff", "aif", "ape", "wv", "alac", "aac")]

        if not files and size:
            files = [SimpleNamespace(path="", size=size, attributes=None)]

        return {"folder": folder_path, "artist": artist, "album": album or folder_path.rpartition("\\")[2],
                "locked": is_locked, "audio_files": audio_files, "files": files, "num_files": num_files,
                "quality": quality or None, "reason": None}

    @staticmethod
    def _quality_text(folder):

        quality = get_album_quality([(path, unpack_quality(text)) for path, text in folder["qualities"]])
        return format_album_quality(quality) if quality.num_known else None

    def _fill_news(self, username, news):

        if not news:
            self.folders_state.show_empty(
                elide_before_name(_("Nothing new from %s") % username, username),
                _("Once a day we check if they've added folders."),
                icon_name="sd-sparkle-symbolic")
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
                self.folder_list.append(self._create_folder_row(username, item, line=format_time_ago(first_seen)))

    def _fill_downloaded(self, username, downloaded):

        if not downloaded:
            self.folders_state.show_empty(_("You haven't downloaded anything from them yet"),
                                          icon_name="sd-arrow-download-symbolic")
            return

        items = [self._item(folder["folder"], [], folder["num_files"], quality=self._quality_text(folder),
                            size=folder["size"]) for folder in downloaded[:MAX_FOLDERS]]
        names = [_normalize(self._get_record_name(item)) for item in items]
        self._repeated_names = {name for name in names if names.count(name) > 1}

        for item, folder in zip(items, downloaded):
            # You have it: no "Download"
            self.folder_list.append(self._create_folder_row(username, item, line=format_time_ago(folder["finished_at"]),
                                                            can_download=False))
