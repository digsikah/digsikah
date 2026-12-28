# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2024-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from collections import deque
from operator import itemgetter

from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import split_button
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import EntryDialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.infobar import InfoBar
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdnote import show_download_note
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.treeview import TreeView
from pynicotine.slskmessages import UserStatus
from pynicotine.sdsongs import is_song
from pynicotine.utils import human_size
from pynicotine.utils import humanize
from pynicotine.utils import open_folder_path
from pynicotine.utils import safe_path_join


class DownloadFolderButton:
    """Where the files go: a field with the whole path that opens a menu, so that what each command does can be read."""

    def __init__(self, application):

        self.application = application
        self.path = ""

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name="sd-folder-symbolic"))
        self.label = full_text_when_cut(Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.MIDDLE))
        content.append(self.label)
        arrow = Gtk.Image(icon_name="sd-chevron-down-symbolic")
        add_css_class(arrow, "sd-field-arrow")
        content.append(arrow)

        # As wide as the path, not as the dialog
        self.widget = Gtk.MenuButton(child=content, halign=Gtk.Align.START)
        add_css_class(self.widget, "sd-field-button")

        self.menu = PopupMenu(application)
        self.menu.add_items(
            ("#" + _("Choose another folder…"), self.on_choose_folder),
            ("#" + _("Use the usual folder"), self.on_default_folder),
            ("", None),
            ("#" + _("Open in File _Manager"), self.on_open_folder)
        )
        self.menu.update_model()
        self.menu.set_menu_button(self.widget)

    def destroy(self):
        self.menu.destroy()
        self.__dict__.clear()

    def get_path(self):
        return self.path

    def set_path(self, path):

        if not path:
            return

        self.path = path = os.path.normpath(os.path.expandvars(path))
        default_path = os.path.normpath(os.path.expandvars(core.downloads.get_default_download_folder()))

        self.label.set_label(path)
        self.menu.actions[_("Use the usual folder")].set_enabled(path != default_path)

    def on_folder_selected(self, selected, _data):
        self.set_path(next(iter(selected), None))

    def on_choose_folder(self, *_args):
        FolderChooser(
            application=self.application, callback=self.on_folder_selected, initial_folder=self.path).present()

    def on_default_folder(self, *_args):
        self.set_path(core.downloads.get_default_download_folder())

    def on_open_folder(self, *_args):
        open_folder_path(self.path, create_folder=True)


class Download(Dialog):

    WIDTH = 480
    LIST_HEIGHT = 320
    MIN_LIST_HEIGHT = 144

    def __init__(self, application):

        self.application = application
        self.download_callback = None
        self.file_properties = None
        self.parent_iterators = {}
        self.initial_selected_iterators = set()
        self.folder_names = {}
        self.pending_folders = {}
        self.failed_usernames = set()
        self.partial_folders = set()  # username + folder of which we only know the files that Search found
        self.num_files = {}
        self.num_selected_files = {}
        self.is_in_progress = False
        self.is_updating_check = False
        self.has_partial_files = False
        self.total_selected_size = 0

        # Main button, with adding the files paused in its arrow
        self.download_button = Gtk.Button(label=_("Download"))
        add_css_class(self.download_button, "suggested-action")
        self.download_button.connect("clicked", self.on_download)
        self.download_menu_button = Gtk.MenuButton(
            icon_name="sd-chevron-down-symbolic", tooltip_text=_("More ways to download"))
        add_css_class(self.download_menu_button, "suggested-action")
        self.download_menu = PopupMenu(application)
        self.download_menu.add_items(("#" + _("Add them paused"), self.on_download_paused))
        self.download_menu.update_model()
        self.download_menu.set_menu_button(self.download_menu_button)

        download_split_button = split_button(self.download_button, self.download_menu_button)

        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", self.on_cancel)

        content = sd_content_dialog_box(
            _("Download the folder"), self._create_body(), (download_split_button, cancel_button), even_buttons=False)
        # The list has its own scrolling and takes the height that is left (_sd_fit_body)
        content.sd_body_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
        self.title_label = content.get_first_child()

        super().__init__(
            application=application,
            content_box=content,
            default_button=self.download_button,
            close_callback=self.on_close,
            title=_("Download the folder"),
            width=self.WIDTH,
            resizable=False
        )
        sd_content_dialog_finish(self)

        self.tree_view = TreeView(
            application.window, parent=self.list_container, has_tree=True, multi_select=True,
            activate_row_callback=self.on_row_activated,
            select_row_callback=self.on_row_selected,
            group_sort_callback=self._get_sort_group,
            columns={
                # Visible columns
                "name": {
                    "column_type": "text",
                    "title": _("Name"),
                    "width": 150,
                    "expand_column": True,
                    "default_sort_type": "ascending"
                },
                "incomplete": {
                    "column_type": "icon",
                    "title": _("Incomplete"),
                    "width": 25,
                    "hide_header": True,
                    "tooltip_callback": self.on_incomplete_tooltip
                },
                "size": {
                    "column_type": "number",
                    "title": _("Size"),
                    "width": 100,
                    "sort_column": "size_data"
                },
                "selected": {
                    "column_type": "toggle",
                    "title": _("Selected"),
                    "width": 0,
                    "toggle_callback": self.on_toggle_file,
                    "inconsistent_column": "inconsistent_data",
                    "hide_header": True
                },

                # Hidden data columns
                "user_data": {"data_type": GObject.TYPE_STRING},
                "folder_path_data": {"data_type": GObject.TYPE_STRING},
                "size_data": {"data_type": GObject.TYPE_UINT64},
                "file_attributes_data": {"data_type": GObject.TYPE_PYOBJECT},
                "inconsistent_data": {"data_type": GObject.TYPE_BOOLEAN},
                "id_data": {
                    "data_type": GObject.TYPE_STRING,
                    "iterator_key": True
                }
            }
        )
        self._arrange_columns()

        self.popup_menu = PopupMenu(application, self.tree_view.widget, self.on_popup_menu)
        self.popup_menu.add_items(
            ("#" + _("_Select"), self.on_select_files),
            ("#" + _("_Deselect"), self.on_unselect_files),
            ("", None),
            ("#" + _("_Rename…"), self.on_rename),
            ("#" + _("Properties"), self.on_file_properties)
        )

        Accelerator("<Alt>Return", self.tree_view.widget, self.on_file_properties_accelerator)

        for event_name, callback in (
            ("folder-contents-response", self.folder_contents_response),
            ("folder-contents-failed", self.folder_contents_failed)
        ):
            events.connect(event_name, callback)

    def _create_body(self):

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # Which folder, and whose
        source_box = Gtk.Box(spacing=12)
        self.avatar = PersonAvatar("", size="small")
        source_box.append(self.avatar.widget)
        names_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.folder_label = full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(self.folder_label, "heading")
        self.user_label = full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(self.user_label, "sd-t2")
        add_css_class(self.user_label, "sd-small")
        names_box.append(self.folder_label)
        names_box.append(self.user_label)
        source_box.append(names_box)
        body.append(source_box)

        # Where to
        destination_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.download_folder_button = DownloadFolderButton(self.application)
        destination_label = Gtk.Label(label=_("Save location"), xalign=0,
                                      mnemonic_widget=self.download_folder_button.widget)
        add_css_class(destination_label, "sd-dialog-label")
        destination_box.append(destination_label)
        destination_box.append(self.download_folder_button.widget)
        body.append(destination_box)

        # What
        self.list_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.list_card, "sd-card")
        add_css_class(self.list_card, "sd-download-files")
        self.list_container = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list_card.append(self.list_container)
        header, self.count_label = card_header(self.list_card)

        self.select_all_check = Gtk.CheckButton(tooltip_text=_("Select All"), valign=Gtk.Align.CENTER)
        add_css_class(self.select_all_check, "sd-row-check")
        self.select_all_check.connect("toggled", self.on_toggle_all)
        header.prepend(self.select_all_check)

        self.spinner = Spinner(visible=False, valign=Gtk.Align.CENTER)
        self.progress_label = Gtk.Label(visible=False, ellipsize=Pango.EllipsizeMode.END,
                                        label=_("Asking for the whole list…"))
        add_css_class(self.progress_label, "sd-t2")
        add_css_class(self.progress_label, "sd-small")
        header.append(self.spinner)
        header.append(self.progress_label)

        self.more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"), has_frame=False,
                                          valign=Gtk.Align.CENTER)
        self.more_menu = PopupMenu(self.application)
        self.more_menu.add_items(
            ("#" + _("Rename Folder…"), self.on_rename),
            ("=" + _("Select only the ones from Search"), self.on_reset_selection),
            ("", None),
            ("=" + _("Expand All"), self.on_expand_all),
            ("=" + _("Collapse All"), self.on_collapse_all)
        )
        self.more_menu.update_model()
        self.more_menu.set_menu_button(self.more_button)
        header.append(self.more_button)

        retry_button = Gtk.Button(label=_("Retry"), valign=Gtk.Align.CENTER)
        retry_button.connect("clicked", self.on_retry)
        info_bar_container = Gtk.Box()
        self.info_bar = InfoBar(parent=info_bar_container, button=retry_button)
        self.info_bar.widget.set_hexpand(True)
        self.list_card.insert_child_after(info_bar_container, self.list_container.get_prev_sibling())

        body.append(self.list_card)
        return body

    def _arrange_columns(self):
        """The check boxes go first, under the one that selects everything, as in the lists of Windows."""

        columns = {column.id: column for column in self.tree_view.widget.get_columns()}
        self.tree_view.widget.move_column_after(columns["selected"], None)
        self.tree_view.widget.set_expander_column(columns["name"])
        columns["selected"].get_cells()[0].set_property("xpad", round(16 * get_ui_scale()) - 2)
        # In the middle: what tells subfolders apart is at the end of their names
        columns["name"].get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.MIDDLE)
        add_css_class(columns["incomplete"].get_button(), "sd-icon-column")
        columns["incomplete"].set_fixed_width(round(28 * get_ui_scale()))
        add_css_class(columns["size"].get_button(), "sd-col-line")

        for column in columns.values():
            column.set_reorderable(False)
            column.set_resizable(False)

    def _sd_fit_body(self):
        """The list is as tall as LIST_HEIGHT, or as what is left in a short window."""

        if self.parent is None or self.parent.get_height() <= 0:
            return

        scale = get_ui_scale()
        height = round(self.LIST_HEIGHT * scale)
        self.list_card.set_size_request(-1, height)

        total_height = (self.widget.get_child().measure(Gtk.Orientation.VERTICAL, self.default_width)[1]
                        + self.widget.get_titlebar().measure(Gtk.Orientation.VERTICAL, -1)[1])
        excess_height = max(total_height + 30 - self.parent.get_height(), 0)

        self.list_card.set_size_request(-1, max(height - excess_height, round(self.MIN_LIST_HEIGHT * scale)))

    def destroy(self):

        self.clear()

        for menu in (self.popup_menu, self.more_menu, self.download_menu):
            menu.destroy()

        self.download_folder_button.destroy()
        self.info_bar.destroy()
        self.tree_view.destroy()
        super().destroy()

    def clear(self):

        self.folder_names.clear()
        self.parent_iterators.clear()
        self.initial_selected_iterators.clear()
        self.pending_folders.clear()
        self.failed_usernames.clear()
        self.partial_folders.clear()
        self.num_files.clear()
        self.num_selected_files.clear()
        self.tree_view.clear()

        self.download_callback = None
        self.total_selected_size = 0

        self.set_finished()

    def update_files(self, data, partial_files=True, download_callback=None):

        self.tree_view.freeze()
        self.has_partial_files = partial_files
        self.download_folder_button.set_path(
            self.application.previous_download_folder or core.downloads.get_default_download_folder()
        )
        self.download_callback = download_callback

        if partial_files and core.users.login_status != UserStatus.OFFLINE:
            self.set_in_progress()

        for username, file_path, size, file_attributes, selected, root_folder_path in sorted(
            data, key=lambda x: len(x[0]), reverse=True
        ):
            if username + file_path in self.tree_view.iterators:
                continue

            folder_path, _separator, basename = file_path.rpartition("\\")
            folder_path_parent, _separator, folder_name = folder_path.rpartition("\\")
            parent_iterator_data = self.parent_iterators.get(username + folder_path)

            if root_folder_path is not None:
                common_path, separator, _unused = root_folder_path.rpartition("\\")
                folder_name = folder_path[len(common_path) + len(separator):]

            elif folder_path_parent in self.folder_names:
                common_path, separator, _unused = folder_path_parent.rpartition("\\")
                folder_name = folder_path[len(common_path) + len(separator):]

            elif len(folder_name) < 12:
                folder_name = os.path.join(*folder_path.split("\\")[-2:])

            folder_name = folder_name.replace("\\", os.sep)
            self.folder_names[folder_path] = folder_name
            expand_parent = False

            if parent_iterator_data is None:
                if username not in self.num_files:
                    self.num_files[username] = {}
                    self.num_selected_files[username] = {}

                self.num_files[username][folder_path] = 0
                self.num_selected_files[username][folder_path] = 0

                parent_iterator = self.tree_view.add_row(
                    [
                        folder_name,
                        "",
                        "",
                        False,
                        username,
                        folder_path,
                        0,
                        {},
                        False,
                        username + folder_path
                    ],
                    select_row=False
                )
                expand_parent = True

                self.parent_iterators[username + folder_path] = (parent_iterator, deque())

                if partial_files:
                    self.partial_folders.add(username + folder_path)

                    if username not in self.pending_folders:
                        self.pending_folders[username] = set()

                    self.pending_folders[username].add(folder_path)
                    core.downloads.request_folder(username, folder_path)

            parent_iterator, child_iterators = self.parent_iterators[username + folder_path]
            iterator = self.tree_view.add_row(
                [
                    basename,
                    "",
                    human_size(size),
                    True,
                    username,
                    folder_path,
                    size,
                    file_attributes,
                    False,
                    username + file_path
                ],
                select_row=False, parent_iterator=parent_iterator
            )
            child_iterators.appendleft(iterator)
            self.num_files[username][folder_path] += 1

            if selected:
                self.initial_selected_iterators.add(iterator)

                if parent_iterator not in self.initial_selected_iterators:
                    self.tree_view.set_row_value(parent_iterator, "selected", True)
                    self.initial_selected_iterators.add(parent_iterator)

            self.total_selected_size += size
            self.num_selected_files[username][folder_path] += 1

            if expand_parent:
                self.tree_view.expand_row(parent_iterator)

        self.update_source()
        self.update_count()
        self.update_menu()
        self.tree_view.unfreeze()

    def update_source(self):
        """The folder and its user at the top; with several folders, how many."""

        usernames = list(self.num_files)
        folder_paths = [folder_path for folders in self.num_files.values() for folder_path in folders]
        num_folders = len(folder_paths)

        if not folder_paths:
            return

        if num_folders == 1:
            title = _("Download the folder")
            name = self.folder_names[folder_paths[0]]
        else:
            title = _("Download %s folders") % humanize(num_folders)
            # Subfolders carry the name of the folder they come from
            name = ", ".join(sorted({self.folder_names[path].split(os.sep)[0] for path in folder_paths}))

        self.set_title(title)
        self.title_label.set_label(title)
        self.folder_label.set_label(name)
        self.user_label.set_label(", ".join(usernames))

        # A picture stands for one person: with several users, their names are enough
        self.avatar.widget.set_visible(len(usernames) == 1)
        self.avatar.set_username(usernames[0])
        self.avatar.set_status(core.users.statuses.get(usernames[0]))

    def get_num_files(self):

        return (
            sum(count for folders in self.num_selected_files.values() for count in folders.values()),
            sum(count for folders in self.num_files.values() for count in folders.values())
        )

    def update_count(self):

        num_selected_files, num_files = self.get_num_files()

        if not num_selected_files:
            text = _("No file selected")

        elif num_selected_files == num_files:
            text = ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}
            text = f"{text} · {human_size(self.total_selected_size)}"

        else:
            text = ngettext("%(selected)s of %(num)s file", "%(selected)s of %(num)s files", num_files) % {
                "selected": humanize(num_selected_files), "num": humanize(num_files)}
            text = f"{text} · {human_size(self.total_selected_size)}"

        self.count_label.set_label(text)

        self.is_updating_check = True
        self.select_all_check.set_active(num_selected_files == num_files > 0)
        self.select_all_check.set_inconsistent(0 < num_selected_files < num_files)
        self.select_all_check.set_tooltip_text(
            _("Deselect All") if num_selected_files == num_files > 0 else _("Select All"))
        self.is_updating_check = False

        self.download_button.set_sensitive(num_selected_files > 0)
        self.download_menu_button.set_sensitive(num_selected_files > 0)

    def get_rename_iterator(self):
        """The folder of the selected row. With only one folder, that one."""

        iterator = next(iter(self.tree_view.get_selected_rows()), None)

        if iterator is not None:
            username = self.tree_view.get_row_value(iterator, "user_data")
            folder_path = self.tree_view.get_row_value(iterator, "folder_path_data")
            return self.parent_iterators[username + folder_path][0]

        if len(self.parent_iterators) == 1:
            parent_iterator, _child_iterators = next(iter(self.parent_iterators.values()))
            return parent_iterator

        return None

    def update_menu(self):

        has_folders = len(self.parent_iterators) > 1

        for label, is_enabled in (
            (_("Rename Folder…"), self.get_rename_iterator() is not None),
            (_("Select only the ones from Search"), self.has_partial_files),
            (_("Expand All"), has_folders),
            (_("Collapse All"), has_folders)
        ):
            self.more_menu.actions[label].set_enabled(is_enabled)

    def _get_num_folder_songs(self, username, folder_path):
        """The songs of a folder if you download them all, or 0: also while we only know those that Search found."""

        if username + folder_path in self.partial_folders:
            return 0

        _parent_iterator, child_iterators = self.parent_iterators[username + folder_path]
        songs = [
            iterator for iterator in child_iterators if is_song(self.tree_view.get_row_value(iterator, "name"))
        ] or child_iterators  # a folder without songs counts its files
        is_whole = all(self.tree_view.get_row_value(iterator, "selected") for iterator in songs)
        return len(songs) if is_whole else 0

    def download(self, paused=False):

        files = []
        num_folder_songs = {}

        for iterator in self.tree_view.iterators.values():
            selected = self.tree_view.get_row_value(iterator, "selected")

            if not selected:
                continue

            row_id = self.tree_view.get_row_value(iterator, "id_data")

            if row_id in self.parent_iterators:
                continue

            username = self.tree_view.get_row_value(iterator, "user_data")
            folder_path = self.tree_view.get_row_value(iterator, "folder_path_data")
            basename = self.tree_view.get_row_value(iterator, "name")
            file_path = "\\".join([folder_path, basename])
            size = self.tree_view.get_row_value(iterator, "size_data")
            file_attributes = self.tree_view.get_row_value(iterator, "file_attributes_data")

            download_folder_path = self.download_folder_button.get_path()

            if download_folder_path == core.downloads.get_default_download_folder():
                download_folder_path = core.downloads.get_default_download_folder(username)

            destination_folder_name = self.folder_names[folder_path]
            destination_folder_path = safe_path_join(download_folder_path, *destination_folder_name.split(os.sep))

            files.append((username, file_path, destination_folder_path, size, file_attributes))

            if username + folder_path not in num_folder_songs:
                num_folder_songs[username + folder_path] = self._get_num_folder_songs(username, folder_path)

        files.sort(key=itemgetter(1))
        num_listed_files = len(self.tree_view.iterators) - len(self.parent_iterators)

        results = [
            core.downloads.enqueue_download(
                username, file_path, folder_path=destination_folder_path, size=size,
                file_attributes=file_attributes, paused=paused,
                num_folder_songs=num_folder_songs[username + file_path.rpartition("\\")[0]],
                from_folder=(len(files) > 1 or num_listed_files == 1))
            for username, file_path, destination_folder_path, size, file_attributes in files
        ]

        if self.download_callback is not None:
            self.download_callback(files)

        self.application.previous_download_folder = self.download_folder_button.get_path()
        self.close()
        show_download_note(results)

    def set_in_progress(self):

        self.is_in_progress = True
        self.info_bar.set_visible(False)
        self._update_progress()

    def set_finished(self):

        self.is_in_progress = False
        self.info_bar.set_visible(False)
        self._update_progress()

    def _update_progress(self):

        self.spinner.set_visible(self.is_in_progress)
        self.spinner.set_spinning(self.is_in_progress)
        self.progress_label.set_visible(self.is_in_progress)

    def set_failed(self, username, folder_path, is_offline=False):

        self.failed_usernames.add(username)

        num_failed_users = len(self.failed_usernames)
        num_pending_users = len(self.pending_folders)
        icon_name = "network-offline-symbolic" if is_offline else "dialog-warning-symbolic"

        parent_iterator, _child_iterators = self.parent_iterators[username + folder_path]
        self.tree_view.set_row_value(parent_iterator, "incomplete", icon_name)

        if num_pending_users == num_failed_users:
            self.set_finished()

        if num_failed_users > 1:
            message = ngettext(
                "Unable to request folder contents from %(num)s user",
                "Unable to request folder contents from %(num)s users",
                num_failed_users
            ) % {"num": num_failed_users}

        elif core.users.login_status == UserStatus.OFFLINE:
            message = _("You're not connected. These are only the files you had already found.")

        elif is_offline:
            message = _("%s isn't connected. These are only the files you had already found.") % username

        else:
            message = _("%s hasn't sent the whole list. These are only the files you had already found.") % username

        self.info_bar.show_warning_message(message)
        self.info_bar.set_visible(True)

    def reset_selected_count(self):

        self.total_selected_size = 0

        for folders in self.num_selected_files.values():
            for folder_path in folders:
                folders[folder_path] = 0

    def _get_sort_group(self, iterator):
        """The songs of a folder first and its covers and other files at the end, whatever you sort by."""

        is_folder = self.tree_view.model.iter_depth(iterator) == 0
        return 0 if is_folder or is_song(self.tree_view.get_row_value(iterator, "name")) else 1

    def folder_contents_response(self, msg):

        username = msg.username

        if username not in self.pending_folders:
            return

        if msg.folder_path not in self.pending_folders[username]:
            return

        self.tree_view.freeze()

        for folder_path, files in msg.folders:
            if folder_path != msg.folder_path:
                continue

            # You may have left out the whole folder while its list was on its way
            selected = self.num_selected_files[username][folder_path] > 0
            parent_iterator, child_iterators = self.parent_iterators[username + folder_path]
            unselected_parent = False

            for file_data in reversed(files):
                basename = file_data.path
                file_path = "\\".join([folder_path, basename])
                size = file_data.size

                if username + file_path in self.tree_view.iterators:
                    continue

                iterator = self.tree_view.add_row(
                    [
                        basename,
                        "",
                        human_size(size),
                        selected,
                        username,
                        folder_path,
                        size,
                        file_data.attributes,
                        False,
                        username + file_path
                    ],
                    select_row=False, parent_iterator=parent_iterator
                )
                child_iterators.appendleft(iterator)
                self.num_files[username][folder_path] += 1

                if selected:
                    self.total_selected_size += size
                    self.num_selected_files[username][folder_path] += 1

                if not unselected_parent:
                    self.initial_selected_iterators.discard(parent_iterator)
                    unselected_parent = True

            if files:
                self.partial_folders.discard(username + folder_path)
            else:
                self.set_failed(username, folder_path)

            self.pending_folders[username].remove(folder_path)
            self.failed_usernames.discard(username)
            self.tree_view.set_row_value(parent_iterator, "incomplete", "")

            if not self.pending_folders[username]:
                del self.pending_folders[username]

        self.update_count()

        if not self.pending_folders:
            self.set_finished()

        elif not msg.folders:
            self.set_failed(username, msg.folder_path)

        self.tree_view.unfreeze()

    def folder_contents_failed(self, username, folder_path, is_offline=False):

        if username not in self.pending_folders:
            return

        if folder_path not in self.pending_folders[username]:
            return

        self.set_failed(username, folder_path, is_offline)

    def on_incomplete_tooltip(self, treeview, iterator):

        username = treeview.get_row_value(iterator, "user_data")
        icon_name = treeview.get_row_value(iterator, "incomplete")

        if icon_name == "network-offline-symbolic":
            return _("User Offline (%(user)s)") % {"user": username}

        return _("Incomplete Folder Contents (%(user)s)") % {"user": username}

    def on_popup_menu(self, menu, _widget):

        is_selectable = False
        is_unselectable = False

        for iterator in self.tree_view.get_selected_rows():
            is_selected = self.tree_view.get_row_value(iterator, "selected")

            if is_selected:
                is_unselectable = True
            else:
                is_selectable = True

            if is_selectable and is_unselectable:
                break

        menu.actions[_("_Select")].set_enabled(is_selectable)
        menu.actions[_("_Deselect")].set_enabled(is_unselectable)
        menu.actions[_("_Rename…")].set_enabled(self.get_rename_iterator() is not None)

    def on_retry(self, *_args):

        self.set_in_progress()

        failed_usernames = self.failed_usernames.copy()
        self.failed_usernames.clear()

        for username, folders in self.pending_folders.items():
            if username not in failed_usernames:
                continue

            for folder_path in folders:
                core.downloads.request_folder(username, folder_path)

    def on_rename_response(self, dialog, _response_id, iterator):

        folder_name = dialog.get_entry_value().strip()

        if not folder_name:
            return

        folder_path = self.tree_view.get_row_value(iterator, "folder_path_data")
        self.folder_names[folder_path] = folder_name

        self.tree_view.set_row_value(iterator, "name", folder_name)
        self.update_source()

    def on_rename(self, *_args):

        iterator = self.get_rename_iterator()

        if iterator is None:
            return

        folder_name = self.folder_names[self.tree_view.get_row_value(iterator, "folder_path_data")]

        EntryDialog(
            application=self.application,
            title=_("Rename Folder"),
            message=_("Enter new folder name for '%s':") % folder_name,
            default=folder_name,
            action_button_label=_("_Rename"),
            callback=self.on_rename_response,
            callback_data=iterator
        ).present()

    def on_file_properties(self, *_args):

        data = []
        selected_size = 0
        processed_row_ids = set()

        for iterator in self.tree_view.get_selected_rows():
            row_id = self.tree_view.get_row_value(iterator, "id_data")

            if row_id in processed_row_ids:
                continue

            processed_row_ids.add(row_id)

            username = self.tree_view.get_row_value(iterator, "user_data")
            folder_path = self.tree_view.get_row_value(iterator, "folder_path_data")

            if row_id in self.parent_iterators:
                _parent_iterator, child_iterators = self.parent_iterators[row_id]

                for i_iterator in child_iterators:
                    i_basename = self.tree_view.get_row_value(i_iterator, "name")
                    i_file_path = "\\".join([folder_path, i_basename])
                    i_row_id = username + i_file_path

                    if i_row_id in processed_row_ids:
                        continue

                    processed_row_ids.add(i_row_id)

                    i_file_size = self.tree_view.get_row_value(i_iterator, "size_data")
                    i_file_attributes = self.tree_view.get_row_value(i_iterator, "file_attributes_data")
                    selected_size += i_file_size

                    data.append({
                        "user": username,
                        "file_path": i_file_path,
                        "basename": i_basename,
                        "virtual_folder_path": folder_path,
                        "size": i_file_size,
                        "file_attributes": i_file_attributes
                    })

                continue

            basename = self.tree_view.get_row_value(iterator, "name")
            file_path = "\\".join([folder_path, basename])
            file_size = self.tree_view.get_row_value(iterator, "size_data")
            file_attributes = self.tree_view.get_row_value(iterator, "file_attributes_data")
            selected_size += file_size

            data.append({
                "user": username,
                "file_path": file_path,
                "basename": basename,
                "virtual_folder_path": folder_path,
                "size": file_size,
                "file_attributes": file_attributes
            })

        if data:
            if self.file_properties is None:
                self.file_properties = FileProperties(self.application)

            self.file_properties.update_properties(data, selected_size)
            self.file_properties.present()

    def on_toggle_all(self, *_args):

        if self.is_updating_check:
            return

        num_selected_files, num_files = self.get_num_files()

        # With only some of them selected, a click selects the rest, as in Windows
        if num_selected_files < num_files:
            self.on_select_all()
        else:
            self.on_unselect_all()

    def on_select_all(self, *_args):

        self.reset_selected_count()

        for iterator in self.tree_view.iterators.values():
            row_id = self.tree_view.get_row_value(iterator, "id_data")
            self.tree_view.set_row_value(iterator, "selected", True)

            if row_id in self.parent_iterators:
                self.tree_view.set_row_value(iterator, "inconsistent_data", False)
                continue

            username = self.tree_view.get_row_value(iterator, "user_data")
            folder_path = self.tree_view.get_row_value(iterator, "folder_path_data")

            self.total_selected_size += self.tree_view.get_row_value(iterator, "size_data")
            self.num_selected_files[username][folder_path] += 1

        self.update_count()

    def on_unselect_all(self, *_args):

        self.reset_selected_count()

        for iterator in self.tree_view.iterators.values():
            self.tree_view.set_row_value(iterator, "selected", False)
            self.tree_view.set_row_value(iterator, "inconsistent_data", False)

        self.update_count()

    def on_reset_selection(self, *_args):

        self.reset_selected_count()

        for iterator in self.tree_view.iterators.values():
            selected = iterator in self.initial_selected_iterators
            self.tree_view.set_row_value(iterator, "selected", selected)

            if not selected:
                continue

            username = self.tree_view.get_row_value(iterator, "user_data")
            folder_path = self.tree_view.get_row_value(iterator, "folder_path_data")
            row_id = self.tree_view.get_row_value(iterator, "id_data")

            if row_id in self.parent_iterators:
                self.tree_view.set_row_value(iterator, "inconsistent_data", True)
                continue

            self.total_selected_size += self.tree_view.get_row_value(iterator, "size_data")
            self.num_selected_files[username][folder_path] += 1
            parent_iterator, _child_iterators = self.parent_iterators[username + folder_path]

            self.tree_view.set_row_value(
                parent_iterator, "inconsistent_data",
                self.num_selected_files[username][folder_path] != self.num_files[username][folder_path]
            )
            self.tree_view.set_row_value(parent_iterator, "selected", True)

        self.update_count()

    def on_expand_all(self, *_args):
        self.tree_view.expand_all_rows()

    def on_collapse_all(self, *_args):
        self.tree_view.collapse_all_rows()

    def on_toggle_file(self, tree_view, iterator, selected=None):

        if selected is None:
            selected = not tree_view.get_row_value(iterator, "selected")

        username = tree_view.get_row_value(iterator, "user_data")
        folder_path = tree_view.get_row_value(iterator, "folder_path_data")
        row_id = tree_view.get_row_value(iterator, "id_data")

        tree_view.set_row_value(iterator, "selected", selected)
        tree_view.set_row_value(iterator, "inconsistent_data", False)

        if row_id in self.parent_iterators:
            _parent_iterator, child_iterators = self.parent_iterators[row_id]

            for i_iterator in child_iterators:
                i_selected = tree_view.get_row_value(i_iterator, "selected")

                if selected and not i_selected:
                    self.total_selected_size += self.tree_view.get_row_value(i_iterator, "size_data")
                    self.num_selected_files[username][folder_path] += 1

                elif not selected and i_selected:
                    self.total_selected_size -= self.tree_view.get_row_value(i_iterator, "size_data")
                    self.num_selected_files[username][folder_path] -= 1

                tree_view.set_row_value(i_iterator, "selected", selected)
        else:
            parent_iterator, _child_iterators = self.parent_iterators[username + folder_path]

            if selected:
                self.total_selected_size += tree_view.get_row_value(iterator, "size_data")
                self.num_selected_files[username][folder_path] += 1

                tree_view.set_row_value(parent_iterator, "selected", True)
                tree_view.set_row_value(
                    parent_iterator, "inconsistent_data",
                    self.num_selected_files[username][folder_path] != self.num_files[username][folder_path]
                )
            else:
                self.total_selected_size -= tree_view.get_row_value(iterator, "size_data")
                self.num_selected_files[username][folder_path] -= 1
                has_selected_files = self.num_selected_files[username][folder_path] > 0

                tree_view.set_row_value(parent_iterator, "selected", has_selected_files)
                tree_view.set_row_value(parent_iterator, "inconsistent_data", has_selected_files)

        self.update_count()

    def on_select_files(self, *_args):

        for iterator in self.tree_view.get_selected_rows():
            if not self.tree_view.get_row_value(iterator, "selected"):
                self.on_toggle_file(self.tree_view, iterator, selected=True)

    def on_unselect_files(self, *_args):

        for iterator in self.tree_view.get_selected_rows():
            if self.tree_view.get_row_value(iterator, "selected"):
                self.on_toggle_file(self.tree_view, iterator, selected=False)

    def on_row_activated(self, tree_view, iterator, column_id):

        if column_id == "selected":
            return

        is_file = tree_view.get_row_value(iterator, "id_data") not in self.parent_iterators

        if is_file:
            self.on_toggle_file(tree_view, iterator)
            return

        if tree_view.is_row_expanded(iterator):
            tree_view.collapse_row(iterator)
        else:
            tree_view.expand_row(iterator)

    def on_row_selected(self, _tree_view, _iterator):
        self.update_menu()

    def on_file_properties_accelerator(self, *_args):
        """Alt+Return - show file properties dialog."""

        self.on_file_properties()
        return True

    def on_cancel(self, *_args):
        self.close()

    def on_download(self, *_args):
        self.download()

    def on_download_paused(self, *_args):
        self.download(paused=True)

    def on_close(self, *_args):
        self.clear()
