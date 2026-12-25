# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What someone shares, under their profile in the card beside a conversation: their new folders, what you downloaded
from them and everything they have. The first two are the rows of records of Discover; the third, their folders."""

import time
from types import SimpleNamespace

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.sddates import format_time_ago
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sddiscover import MAX_FOLDERS
from pynicotine.gtkgui.sddiscover import RecordRows
from pynicotine.gtkgui.sddiscover import _artist_and_album
from pynicotine.gtkgui.sddiscover import _normalize
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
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
    chosen, and on_leave_all when it no longer is."""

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

        # The title of the group, as "Between you two" above it, and what to see of them at the right
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        self.header = Gtk.Box(spacing=16, margin_start=16, margin_end=16, margin_top=16)
        add_css_class(self.header, "sd-person-folders-header")
        self.header.append(new_label(_("Folders"), css_classes=("sd-box-title",), hexpand=True, ellipsize=False))
        self.header.append(shrinkable(tabs))
        self.widget.append(self.header)

        self.folder_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.folder_list, "sd-discover-folders")
        self.folders_state = StateView("sd-folder-symbolic")
        self.folder_list.set_placeholder(self.folders_state.widget)
        # The rows don't set the card's minimum width: they take two lines when it's narrow
        self.folders_scrolled = Gtk.ScrolledWindow(child=self.folder_list, vexpand=True,
                                                   hscrollbar_policy=Gtk.PolicyType.EXTERNAL, margin_top=8)
        self.stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=False)
        self.stack.add_named(self._watch_folder_width(self.folders_scrolled), "records")
        all_widget.set_margin_top(12)
        self.stack.add_named(all_widget, "all")
        self.stack.set_visible_child_name("all")
        self.widget.append(self.stack)

    def on_view_clicked(self, _button, view):
        self._chosen_by_you = True
        self.show_view(view)

    def show_view(self, view):

        was_all = self.view == "all"
        self.view = view
        self.view_buttons[view][0].set_active(True)
        self.stack.set_visible_child_name("all" if view == "all" else "records")

        if view == "all":
            self._on_all()
            return

        if was_all:
            self._on_leave_all()

        self._shown = None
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

        # With nothing new nor downloaded there's nothing to choose
        self.view_tabs.set_visible(bool(self._news or self._downloaded) or self.view != "all")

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

        if self.view == "all" or shown == self._shown:
            return

        self._shown = shown

        while (row := self.folder_list.get_row_at_index(0)) is not None:
            self.folder_list.remove(row)

        if self.view == "news":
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

    @staticmethod
    def _quality_text(folder):

        quality = get_album_quality([(path, unpack_quality(text)) for path, text in folder["qualities"]])
        return format_album_quality(quality) if quality.num_known else None

    def _fill_news(self, username, news):

        if not news:
            self.folders_state.show_empty(
                elide_before_name(_("Nothing new from %s") % username, username),
                _("Once a day, while they're on Soulseek, we check their list and show the folders they add here."),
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
                                          _("When you download from them, you'll see it here."),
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
