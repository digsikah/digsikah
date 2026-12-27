# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Someone's folders, from "Folders" anywhere: only that, across the whole window. Who they are in the header, their
folders on the left, the files in the middle and, on the right, what the chosen folder or files have, as in Shared
folders. The list, the files and the path are the ones of userbrowse."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdcollectionpage import format_duration
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sddiscover import PersonHead
from pynicotine.gtkgui.sddiscover import RecordRows
from pynicotine.gtkgui.sddiscover import artist_and_album
from pynicotine.gtkgui.sdlayout import PAGE_MARGIN
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdnote import confirm_on_button
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sddates import format_time_ago
from pynicotine.sdowned import OWNED
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.shares import LOCKED_FOLDER_SUFFIX
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_length
from pynicotine.utils import human_size
from pynicotine.utils import humanize

DETAILS_WIDTH = 360
# With the tree (360) and the files, whose names would be cut to a few letters with less
MAIN_MIN_WIDTH = 1080
# In a folder with more files (everything they share), what has to be looked at in each one isn't said
MAX_LOOKED_FILES = 3000


class FolderPage:
    """page: the UserBrowse whose folders it shows."""

    def __init__(self, page):

        self.page = page
        self.window = page.window
        self.username = page.username
        self._downloaded = {}  # folder path: when you last downloaded something from it
        self._shown = None
        self._refresh_id = None

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True,
                              margin_start=PAGE_MARGIN, margin_end=PAGE_MARGIN, margin_bottom=PAGE_MARGIN)
        add_css_class(self.widget, "sd-card")
        self.head = PersonHead(self.on_profile, has_full_button=False)
        self.head.widget.set_visible(True)
        self.widget.append(self.head.widget)

        body = Gtk.Box(hexpand=True, vexpand=True)
        self.holder = Gtk.Box(hexpand=True, vexpand=True)
        add_css_class(self.holder, "sd-chat-person-folders")
        body.append(self.holder)
        self.details_holder = sdlayout.side_column(
            self._build_details(), MAIN_MIN_WIDTH, on_change=self._on_details_fit, fixed_width=True)
        body.append(self.details_holder)
        self.widget.append(body)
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
        profile_button = Gtk.Button(child=icon_and_label("sd-person-symbolic", _("Profile")))
        profile_button.connect("clicked", self.on_profile)
        row.append(profile_button)

        if not self.page.sd_is_own:
            message_button = Gtk.Button(child=icon_and_label("sd-chat-symbolic", _("Message")))
            message_button.connect("clicked", self.window.sd_users.on_message, self.username)
            row.append(message_button)

        return row

    def on_profile(self, *_args):
        self.window.userbrowse.sd_open_person(self.username, "profile")

    def on_map(self, *_args):

        self.page.sd_return_folders()
        users_view = getattr(self.window, "sd_users", None)

        if (users_view is not None and not self.page.sd_is_own and self.username not in users_view.descriptions
                and core.users.login_status != UserStatus.OFFLINE):
            # Their picture and their upload slots, for the header
            users_view.person_profile.ask(self.username)

        self.refresh_head()
        self.page.sd_update_chips()
        self.refresh(is_forced=True)

    # What the chosen folder or files have #

    def _build_details(self):

        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        pane.set_size_request(DETAILS_WIDTH, -1)
        add_css_class(pane, "sd-folder-details")
        header, self.title = sdlayout.card_header(pane, _("Folder"))
        # As tall as the header of the files, with its 32 px buttons
        header.set_valign(Gtk.Align.START)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=16, margin_end=16,
                               margin_top=16, margin_bottom=16)
        pane.append(Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        return pane

    def _on_details_fit(self, *_args):
        """With no room for the details, their button goes over the files."""

        if "username" in self.page.__dict__:
            # Not closed meanwhile
            self.page.sd_update_download_button()
            self.refresh()

    def has_details(self):
        """Whether the details are on screen, with their button."""
        return not self.details_holder.sd_hidden_by_width

    def queue_refresh(self, *_args):
        """What's chosen changes several times while a folder opens."""

        if self._refresh_id is None:
            self._refresh_id = idle_add(self._refresh_idle)

    def _refresh_idle(self):

        self._refresh_id = None

        if "username" in self.page.__dict__:
            self.refresh()

        return False

    def refresh(self, is_forced=False):

        page = self.page

        if not self.has_details() or not self.widget.get_mapped():
            return

        folder_path = page.active_folder_path
        folders, files = page.sd_get_selection()

        if not folders and not files and folder_path:
            folders = [folder_path]

        shown = (tuple(folders), tuple(file_data.path for file_data, _is_locked in files), folder_path)

        if shown == self._shown and not is_forced:
            return

        self._shown = shown
        clear_box(self.content)

        if len(folders) == 1 and not files:
            self.title.set_text(_("Folder"))
            self._show_folder(folders[0])

        elif files and not folders:
            self.title.set_text(_("File") if len(files) == 1 else _("Files"))
            self._show_files(folder_path, files)

        elif folders:
            self.title.set_text(_("Folders"))
            self._show_several(folders, files)

        else:
            self.title.set_text(_("Folder"))

    def update_downloaded(self):
        """When you downloaded from each folder of theirs."""

        database = get_database()
        self._downloaded = {} if database is None or self.page.sd_is_own else {
            folder["folder"]: folder["finished_at"] for folder in database.get_downloaded_folders(self.username)}
        self._shown = None  # their list is another one
        return self._downloaded

    def _add_names(self, name, line):

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        texts.append(new_label(name, css_classes=("sd-user-card-name",), wrap=True))

        if line:
            texts.append(sdlayout.full_text_when_cut(new_label(line, css_classes=("sd-t2",))))

        self.content.append(texts)

    def _add_button(self, text, callback, icon_name="sd-folder-arrow-down-symbolic", is_main=True):

        button = sdlayout.with_icon(Gtk.Button(label=text, halign=Gtk.Align.START), icon_name)

        if is_main:
            add_css_class(button, "suggested-action")

        button.connect("clicked", callback)
        self.content.append(button)

    def _add_facts(self, files, num_files=None, size=None, length=None, formats="", when=None):
        """files: [(file, is locked)], or None when there are too many to look at each one."""

        rows = []

        if files is not None:
            songs = [file_data for file_data, _is_locked in files if is_song(file_data.path)]
            num_files, size = len(files), sum(file_data.size for file_data, _is_locked in files)
            length = sum(getattr(file_data.attributes, "length", None) or 0 for file_data in songs)

            if songs:
                formats = format_album_quality(get_album_quality(
                    [(file_data.path, file_data.attributes) for file_data in songs]))
        else:
            songs = None

        if num_files > 1:
            rows.append((_("Songs"), humanize(len(songs))) if songs else (_("Files"), humanize(num_files)))

        if length:
            rows.append((_("Duration"), human_length(length) if num_files == 1 else format_duration(length)))

        if formats:
            rows.append((_("Quality"), formats))

        rows.append((_("Size"), human_size(size, config.sections["ui"]["file_size_unit"])))

        if songs and not self.page.sd_is_own and core.ownedfiles is not None:
            num_owned = sum(self._is_owned(file_data) for file_data in songs)

            if num_owned:
                rows.append((_("You already have"), _("Yes") if len(songs) == 1 else _("%(num)s of %(total)s") % {
                    "num": humanize(num_owned), "total": humanize(len(songs))}))

        if when:
            rows.append((_("Downloaded on"), format_time_ago(when)))

        self.content.append(Gtk.Separator())
        grid = Gtk.Grid(column_spacing=16, row_spacing=8)
        add_css_class(grid, "sd-profile-facts")

        for index, (name, value) in enumerate(rows):
            grid.attach(new_label(name, css_classes=("sd-t2",), ellipsize=False), 0, index, 1, 1)
            grid.attach(sdlayout.full_text_when_cut(
                new_label(value, css_classes=("sd-profile-value",), xalign=1, hexpand=True)), 1, index, 1, 1)

        self.content.append(grid)

    @staticmethod
    def _is_owned(file_data):
        return core.ownedfiles is not None and core.ownedfiles.check(
            file_data.path, file_data.size, file_data.attributes) == OWNED

    @staticmethod
    def _get_name(folder_path):

        name = folder_path.rpartition("\\")[2] or folder_path
        return name[:-len(LOCKED_FOLDER_SUFFIX)] if name.endswith(LOCKED_FOLDER_SUFFIX) else name

    def _show_folder(self, folder_path):

        page = self.page
        num_files, size, length, formats, _is_locked = page.sd_folder_info.get(folder_path, (0, 0, 0, {}, False))
        num_folders = len(page.sd_folder_children.get(folder_path, ()))
        name = self._get_name(folder_path)
        is_inside = "\\" in folder_path.strip("\\")
        artist = artist_and_album(folder_path)[0] if is_inside else None

        if num_folders:
            line = ngettext("%(num)s folder", "%(num)s folders", num_folders) % {"num": humanize(num_folders)}
        else:
            line = artist if artist != name else None

        self._add_names(name, line)

        if not num_files:
            return

        files = page.sd_get_files_inside(folder_path) if num_files <= MAX_LOOKED_FILES else None

        if is_inside and not page.sd_is_own:
            # Not at the top of the list: it would download everything they share
            self._add_folder_button(folder_path, files, has_folders=bool(num_folders))

        self._add_facts(files, num_files=num_files, size=size, length=length, formats=" · ".join(
            name for name, _count in formats.most_common(2)) if formats else "",
            when=self._downloaded.get(folder_path))

    def _add_folder_button(self, folder_path, files, has_folders):

        is_locked = files is not None and all(is_locked for _file_data, is_locked in files)

        if is_locked and not has_folders:
            item = {"folder": folder_path, "files": [file_data for file_data, _is_locked in files], "locked": True}
            self._add_button(
                _("Request access"), lambda button: RecordRows.on_download_folder(button, self.username, item),
                icon_name="sd-lock-symbolic")
            return

        songs = [file_data for file_data, _is_locked in files or () if is_song(file_data.path)]
        is_owned = bool(songs) and all(self._is_owned(file_data) for file_data in songs)
        self._add_button(_("Download it again") if is_owned else _("Download the folder"),
                         lambda button: self.page.sd_download_folder(folder_path) and confirm_on_button(
                             button, _("Added")), is_main=not is_owned)

    def _show_files(self, folder_path, files):

        if len(files) == 1:
            self._add_names(files[0][0].path, self._get_name(folder_path))
        else:
            self._add_names(ngettext("%(num)s file selected", "%(num)s files selected", len(files)) % {
                "num": humanize(len(files))}, self._get_name(folder_path))

        if not self.page.sd_is_own:
            is_locked = all(is_locked for _file_data, is_locked in files)
            is_owned = not is_locked and all(self._is_owned(file_data) for file_data, _is_locked in files)
            self._add_button(
                _("Request access") if is_locked else _("Download it again") if is_owned else _("Download"),
                lambda *_args: self.page.sd_download_selection(),
                icon_name="sd-lock-symbolic" if is_locked else "sd-arrow-download-symbolic", is_main=not is_owned)

        self._add_facts(files)

    def _show_several(self, folders, files):
        """Several folders, or folders and files, chosen among the files."""

        self._add_names(_("%(num)s selected") % {"num": humanize(len(folders) + len(files))}, None)

        if not self.page.sd_is_own:
            self._add_button(_("Download"), lambda *_args: self.page.sd_download_selection(),
                             icon_name="sd-arrow-download-symbolic")

        infos = [self.page.sd_folder_info.get(folder_path, (0, 0, 0, {}, False)) for folder_path in folders]
        self._add_facts(None, num_files=sum(info[0] for info in infos) + len(files),
                        size=sum(info[1] for info in infos) + sum(file_data.size for file_data, _is_locked in files),
                        length=sum(info[2] for info in infos))
