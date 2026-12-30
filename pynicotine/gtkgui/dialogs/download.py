# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2024-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from itertools import accumulate
from operator import itemgetter

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import get_file_icon_name
from pynicotine.gtkgui.sdlayout import split_button
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import EntryDialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.infobar import InfoBar
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_actions
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_download_note
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.sdtitles import get_track_titles
from pynicotine.sdtitles import split_album_folder
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_length
from pynicotine.utils import human_size
from pynicotine.utils import humanize
from pynicotine.utils import natural_sort_key
from pynicotine.utils import open_folder_path
from pynicotine.utils import safe_path_join


class DownloadFolderButton:
    """Where the files go: a field with the folder they end up in, that opens a menu. Its tooltip has the whole path."""

    def __init__(self, application, on_rename):

        self.application = application
        self.path = ""
        self.folder_name = ""

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name="sd-folder-symbolic"))
        self.label = full_text_when_cut(Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.MIDDLE))
        content.append(self.label)
        arrow = Gtk.Image(icon_name="sd-chevron-down-symbolic")
        add_css_class(arrow, "sd-field-arrow")
        content.append(arrow)

        # As wide as its text, not as the dialog
        self.widget = Gtk.MenuButton(child=content, halign=Gtk.Align.START)
        add_css_class(self.widget, "sd-field-button")

        self.menu = PopupMenu(application)
        self.menu.add_items(
            ("#" + _("Choose another folder…"), self.on_choose_folder),
            ("#" + _("Use the usual folder"), self.on_default_folder),
            ("#" + _("Rename Folder…"), on_rename),
            ("", None),
            ("#" + _("Open in File Manager"), self.on_open_folder)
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

        self.menu.actions[_("Use the usual folder")].set_enabled(path != default_path)
        self._update_label()

    def set_folder_name(self, folder_name, can_rename):
        """The folder that is created inside, or "" if there are several."""

        self.folder_name = folder_name
        self.menu.actions[_("Rename Folder…")].set_enabled(can_rename)
        self._update_label()

    def _update_label(self):

        path = os.path.join(self.path, self.folder_name) if self.folder_name else self.path
        parent_name = os.path.basename(self.path) or self.path  # "D:\\" has no name
        self.label.set_label(os.path.join(parent_name, self.folder_name) if self.folder_name else parent_name)
        self.widget.set_tooltip_text(path)
        set_name(self.widget, f"{_('Save location')}: {path}")

    def on_folder_selected(self, selected, _data):
        self.set_path(next(iter(selected), None))

    def on_choose_folder(self, *_args):
        FolderChooser(
            application=self.application, callback=self.on_folder_selected, initial_folder=self.path).present()

    def on_default_folder(self, *_args):
        self.set_path(core.downloads.get_default_download_folder())

    def on_open_folder(self, *_args):
        open_folder_path(self.path, create_folder=True)


class ListFile(GObject.Object):
    """A file of the list."""

    __gtype_name__ = "DigsikahDownloadFile"

    def __init__(self, folder, name, size, attributes, is_selected, is_chosen=False):

        super().__init__()
        self.folder = folder
        self.name = name
        self.size = size
        self.attributes = attributes
        self.is_selected = is_selected
        self.is_chosen = is_chosen  # in Search, before this dialog opened
        self.is_song = is_song(name)
        self.number = ""
        self.title = name

    @property
    def path(self):
        return "\\".join([self.folder.path, self.name])

    @property
    def length(self):
        return (getattr(self.attributes, "length", None) or 0) if self.is_song else 0


class ListFolder(GObject.Object):
    """A folder of the list. name: the one it will have on this computer."""

    __gtype_name__ = "DigsikahDownloadFolder"

    def __init__(self, username, path, name):

        super().__init__()
        self.username = username
        self.path = path
        self.name = name
        self.files = []
        self.is_expanded = True
        self.is_partial = False  # we only know the files that Search found
        self.problem = ""

    @property
    def num_selected(self):
        return sum(file.is_selected for file in self.files)

    def sort(self):
        """The songs first and the covers and other files at the end. A song goes with its number and its title, as in
        the page of an album, and the rest with the name of the file, whose extension says what it is."""

        songs = [file for file in self.files if file.is_song]
        names = [file.name.rpartition(".")[0] for file in songs]
        artist, album, _disc = split_album_folder(self.path)

        if len(names) == 1:
            # What the whole folder agrees on is taken off, and the only one known so far agrees with itself
            names *= 2

        for file, (number, title) in zip(songs, get_track_titles(names, artist, album)):
            file.number = number
            file.title = title

        self.files.sort(key=lambda file: (not file.is_song, natural_sort_key(file.name)))


class ListGhost(GObject.Object):
    """The place of a file while the list of its folder is on its way."""

    __gtype_name__ = "DigsikahDownloadGhost"

    def __init__(self, index):
        super().__init__()
        self.index = index


class ListRow(Gtk.Box):
    """Shows any of the three. A click on a file ticks it; on a folder, only its box does, and the rest folds it."""

    __gtype_name__ = "DigsikahDownloadRow"

    GHOST_WIDTHS = (150, 96, 180, 120, 210)

    def __init__(self, dialog):

        super().__init__()
        self.dialog = dialog
        self.item = None
        self.is_updating = False

        self.content = Gtk.Box(spacing=12, hexpand=True)
        self.check = Gtk.CheckButton(valign=Gtk.Align.CENTER, focusable=False)
        add_css_class(self.check, "sd-row-check")
        self.check.connect("toggled", self.on_check_toggled)
        self.indent = Gtk.Box()  # under the arrow of its folder
        self.icon = Gtk.Image()
        self.number = Gtk.Label(xalign=1)
        self.title = full_text_when_cut(Gtk.Label(xalign=0, hexpand=True))
        self.problem = Gtk.Image(icon_name="dialog-warning-symbolic")
        self.detail = Gtk.Label(xalign=1)

        for widget in (self.indent, self.icon, self.number):
            widget.set_size_request(16, -1)

        for widget in (self.icon, self.number, self.detail, self.problem):
            add_css_class(widget, "sd-t2")

        for widget in (self.indent, self.check, self.icon, self.number, self.title, self.problem, self.detail):
            self.content.append(widget)

        self.ghost = Gtk.Box(spacing=12, hexpand=True)
        self.ghost.append(self._create_bar(16))
        self.ghost.append(self._create_bar(16))
        self.ghost_title = self._create_bar(150, hexpand=True, halign=Gtk.Align.START)
        self.ghost.append(self.ghost_title)
        self.ghost.append(self._create_bar(28))

        self.append(self.content)
        self.append(self.ghost)
        add_css_class(self, "sd-download-row")
        add_context_click(self, self.on_context_click)

    @staticmethod
    def _create_bar(width, **kwargs):

        grey_bar = Gtk.Box(valign=Gtk.Align.CENTER, **kwargs)
        grey_bar.set_size_request(width, -1)
        add_css_class(grey_bar, "sd-skeleton-bar")
        return grey_bar

    def _set_class(self, css_class, is_set):

        if is_set:
            self.add_css_class(css_class)
        else:
            self.remove_css_class(css_class)

    def bind(self, list_item):

        item = self.item = list_item.get_item()
        is_ghost = isinstance(item, ListGhost)
        is_folder = isinstance(item, ListFolder)

        self.content.set_visible(not is_ghost)
        self.ghost.set_visible(is_ghost)
        list_item.set_activatable(not is_ghost)
        list_item.set_focusable(not is_ghost)
        self._set_class("sd-download-folder", is_folder)
        self._set_class("sd-first", list_item.get_position() == 0)
        self.indent.set_visible(isinstance(item, ListFile) and len(self.dialog.folders) > 1)

        if is_ghost:
            self.ghost_title.set_size_request(self.GHOST_WIDTHS[item.index % len(self.GHOST_WIDTHS)], -1)
            self.set_tooltip_text(None)
            list_item.set_accessible_label("")
            return

        self.check.set_can_target(is_folder)
        # In the middle: what tells subfolders apart is at the end of their names
        self.title.set_ellipsize(Pango.EllipsizeMode.MIDDLE if is_folder else Pango.EllipsizeMode.END)
        self.update()
        list_item.set_accessible_label(f"{self.title.get_label()}, {self.detail.get_label()}")

    def unbind(self):
        self.item = None

    def update(self):
        """After any tick, or when a folder is folded or renamed."""

        item = self.item

        if isinstance(item, ListFolder):
            num_selected = item.num_selected
            is_active, is_mixed = num_selected == len(item.files), 0 < num_selected < len(item.files)
            title, tooltip = self.dialog.get_folder_title(item), None
            detail = self.dialog.get_count_text(item.files)
            icon_name = "sd-chevron-down-symbolic" if item.is_expanded else "sd-chevron-right-symbolic"
            number, problem = "", item.problem

        elif isinstance(item, ListFile):
            is_active, is_mixed = item.is_selected, False
            title, number, problem = item.title, item.number, ""
            # The real name, where the one you see is another
            tooltip = item.name if title != item.name else None
            detail = human_length(item.length) if item.length else human_size(item.size)
            icon_name = get_file_icon_name(item.name)

        else:
            return

        self.is_updating = True
        self.check.set_active(is_active)
        self.check.set_inconsistent(is_mixed)
        self.is_updating = False

        self.icon.set_from_icon_name(icon_name)
        self.icon.set_visible(not number)
        self.number.set_label(number)
        self.number.set_visible(bool(number))
        self.title.set_label(title)
        self.detail.set_label(detail)
        self.problem.set_visible(bool(problem))
        self.problem.set_tooltip_text(problem or None)
        self.set_tooltip_text(tooltip)
        self._set_class("sd-off", not is_active and not is_mixed)

    def on_check_toggled(self, *_args):

        if not self.is_updating:
            self.dialog.toggle(self.item)

    def on_context_click(self, pos_x, pos_y):
        return self.dialog.on_row_menu(self, pos_x, pos_y)


class Download(Dialog):

    WIDTH = 480
    # px at 100 %, those of the CSS
    ROW_HEIGHT = 28
    FOLDER_HEIGHT = 44
    FIRST_FOLDER_HEIGHT = 36
    LIST_PADDING = 4
    MAX_LIST_HEIGHT = 350
    MIN_LIST_HEIGHT = 96
    NUM_WAITING_ROWS = 11  # what most albums need, so that the buttons hardly move when the list comes

    def __init__(self, application):

        self.application = application
        self.download_callback = None
        self.file_properties = None
        self.folders = {}  # username + folder path: ListFolder
        self.pending_folders = {}
        self.failed_usernames = set()
        self.is_in_progress = False
        self.is_updating_check = False
        self.has_partial_files = False
        self.rows = set()
        self.list_store = self.list_view = None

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

        body = self._create_body()
        content = sd_content_dialog_box(
            _("Download the folder"), body, (download_split_button, cancel_button), even_buttons=False)
        body.set_margin_top(0)  # whose it is goes right under the title
        # The list has its own scrolling and takes the height that is left (_sd_fit_body)
        content.sd_body_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
        self.title_label = full_text_when_cut(content.sd_title_label)
        self.title_label.set_wrap(False)
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)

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

        for event_name, callback in (
            ("folder-contents-response", self.folder_contents_response),
            ("folder-contents-failed", self.folder_contents_failed)
        ):
            events.connect(event_name, callback)

    def _create_body(self):

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # Whose, and in which quality
        self.user_label = full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(self.user_label, "sd-t2")
        add_css_class(self.user_label, "sd-small")
        body.append(self.user_label)

        # What
        self.list_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.list_card, "sd-card")
        add_css_class(self.list_card, "sd-download-files")
        self.list_container = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list_container.set_child(self._create_list())
        self.list_card.append(self.list_container)
        header, self.count_label = card_header(self.list_card)
        header.set_spacing(12)
        header.set_margin_end(0)  # the dots, over the end of the durations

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
        self.info_bar_container = Gtk.Box()
        self.info_bar = InfoBar(parent=self.info_bar_container, button=retry_button)
        self.info_bar.widget.set_hexpand(True)
        self.list_card.insert_child_after(self.info_bar_container, self.list_container.get_prev_sibling())
        body.append(self.list_card)

        # Where to
        destination_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.download_folder_button = DownloadFolderButton(self.application, on_rename=self.on_rename)
        destination_label = Gtk.Label(label=_("Save location"), xalign=0,
                                      mnemonic_widget=self.download_folder_button.widget)
        add_css_class(destination_label, "sd-dialog-label")
        destination_box.append(destination_label)
        destination_box.append(self.download_folder_button.widget)
        body.append(destination_box)
        return body

    def _create_list(self):

        self.list_store = Gio.ListStore(item_type=GObject.Object)
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _factory, list_item: list_item.set_child(ListRow(self)))
        factory.connect("bind", self._on_bind_row)
        factory.connect("unbind", self._on_unbind_row)

        self.list_view = Gtk.ListView(model=Gtk.NoSelection(model=self.list_store), factory=factory,
                                      single_click_activate=True)
        add_css_class(self.list_view, "sd-download-list")
        set_name(self.list_view, _("Files"))
        self.list_view.connect("activate", self.on_row_activated)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_list_key_pressed)
        self.list_view.add_controller(keys)
        return self.list_view

    def _on_bind_row(self, _factory, list_item):
        row = list_item.get_child()
        self.rows.add(row)
        row.bind(list_item)

    def _on_unbind_row(self, _factory, list_item):
        row = list_item.get_child()
        self.rows.discard(row)
        row.unbind()

    def _update_list(self):
        """After files arrive or a folder is folded."""

        items = []

        for folder in self.folders.values():
            if len(self.folders) > 1:
                items.append(folder)

            if folder.is_expanded or len(self.folders) == 1:
                items += folder.files

        if self.is_in_progress:
            items += [ListGhost(index) for index in range(self.NUM_WAITING_ROWS - len(items))]

        self.list_store.splice(0, self.list_store.get_n_items(), items)

        for row in self.rows:
            # GTK leaves as they were those whose item was there already
            row.update()

        self._fit_dialog()

    def _update_rows(self):

        for row in self.rows:
            row.update()

        self.update_count()

    def _get_list_height(self, max_height):
        """As tall as its rows. If they don't fit, the last one is cut below its middle: there are more."""

        scale = get_ui_scale()
        heights = [round(self.LIST_PADDING * scale)]

        for position, item in enumerate(self.list_store):
            heights.append(round(scale * (
                self.ROW_HEIGHT if not isinstance(item, ListFolder)
                else self.FOLDER_HEIGHT if position else self.FIRST_FOLDER_HEIGHT)))

            if sum(heights) > max_height * 2:
                break

        ends = list(accumulate(heights))
        total_height = ends[-1] + heights[0]

        if total_height <= max_height:
            return total_height

        cuts = [start + round((end - start) * 0.65) for start, end in zip(ends, ends[1:])]
        return max((cut for cut in cuts if cut <= max_height), default=max_height)

    def _sd_fit_body(self):
        """The list is as tall as its rows, up to MAX_LIST_HEIGHT or what is left in a short window."""

        scale = get_ui_scale()
        height = self._get_list_height(round(self.MAX_LIST_HEIGHT * scale))
        self._set_list_height(height)

        if self.parent is None or self.parent.get_height() <= 0:
            return

        total_height = (self.widget.get_child().measure(Gtk.Orientation.VERTICAL, self.default_width)[1]
                        + self.widget.get_titlebar().measure(Gtk.Orientation.VERTICAL, -1)[1])
        excess_height = total_height + 30 - self.parent.get_height()

        if excess_height > 0:
            self._set_list_height(
                self._get_list_height(max(height - excess_height, round(self.MIN_LIST_HEIGHT * scale))))

    def _set_list_height(self, height):
        """In real pixels: set_size_request() is in those at 100 % (widgets/theme.py), which can't tell all of them."""

        self.list_container.set_max_content_height(-1)
        self.list_container.set_min_content_height(height)
        self.list_container.set_max_content_height(height)

    def _fit_dialog(self):
        """The same, when the list changes with the dialog already open."""

        if self.widget.get_visible():
            self._sd_fit_body()
            self.widget.set_default_size(self.default_width, -1)

    def destroy(self):

        self.clear()

        for menu in (self.more_menu, self.download_menu):
            menu.destroy()

        self.download_folder_button.destroy()
        self.info_bar.destroy()
        super().destroy()

    def clear(self):

        self.folders.clear()
        self.pending_folders.clear()
        self.failed_usernames.clear()
        self.download_callback = None
        self.set_finished()
        self.list_store.remove_all()

    def _get_folder_name(self, username, folder_path, root_folder_path):
        """The one it will have on this computer: with those it's inside of, from the one you chose to download."""

        parent_path, _separator, folder_name = folder_path.rpartition("\\")

        if root_folder_path is not None:
            common_path, separator, _unused = root_folder_path.rpartition("\\")
            folder_name = folder_path[len(common_path) + len(separator):]

        elif username + parent_path in self.folders:
            common_path, separator, _unused = parent_path.rpartition("\\")
            folder_name = folder_path[len(common_path) + len(separator):]

        elif len(folder_name) < 12:
            folder_name = "\\".join(folder_path.split("\\")[-2:])

        return folder_name.replace("\\", os.sep)

    def update_files(self, data, partial_files=True, download_callback=None):

        self.has_partial_files = partial_files
        self.download_folder_button.set_path(
            self.application.previous_download_folder or core.downloads.get_default_download_folder()
        )
        self.download_callback = download_callback
        known_paths = {folder.username + file.path for folder in self.folders.values() for file in folder.files}

        if partial_files and core.users.login_status != UserStatus.OFFLINE:
            self.set_in_progress()

        for username, file_path, size, file_attributes, selected, root_folder_path in data:
            if username + file_path in known_paths:
                continue

            known_paths.add(username + file_path)
            folder_path, _separator, basename = file_path.rpartition("\\")
            folder = self.folders.get(username + folder_path)

            if folder is None:
                folder = self.folders[username + folder_path] = ListFolder(
                    username, folder_path, self._get_folder_name(username, folder_path, root_folder_path))

                if partial_files:
                    folder.is_partial = True
                    self.pending_folders.setdefault(username, set()).add(folder_path)
                    core.downloads.request_folder(username, folder_path)

            folder.files.append(ListFile(folder, basename, size, file_attributes, True, is_chosen=bool(selected)))

        folders = sorted(self.folders.items(), key=lambda item: (item[1].username, natural_sort_key(item[1].path)))
        self.folders = dict(folders)

        for folder in self.folders.values():
            folder.sort()

        self._update_list()
        self.update_source()
        self.update_count()
        self.update_menu()

    def _get_root_name(self):
        """With several folders, the one all of them are inside of, or "": subfolders carry its name."""

        root_names = {folder.name.split(os.sep)[0] for folder in self.folders.values()}
        return root_names.pop() if len(root_names) == 1 else ""

    def get_folder_title(self, folder):
        """Without the folder all of them are inside of, which is said once, where they go."""

        root_name = self._get_root_name()
        return folder.name[len(root_name) + len(os.sep):] or folder.name if root_name else folder.name

    def update_source(self):
        """The folder at the top, and whose it is; with several folders, how many."""

        folders = list(self.folders.values())

        if not folders:
            return

        usernames = list(dict.fromkeys(folder.username for folder in folders))

        if len(folders) == 1:
            title = _("Download “%s”") % folders[0].name
            folder_name = folders[0].name
        else:
            title = _("Download %s folders") % humanize(len(folders))
            folder_name = self._get_root_name()

        self.set_title(title)
        self.title_label.set_label(title)
        self.download_folder_button.set_folder_name(folder_name, can_rename=len(folders) == 1)

        songs = [(file.name, file.attributes) for folder in folders for file in folder.files
                 if file.is_song and file.attributes is not None]
        quality = format_album_quality(get_album_quality(songs)) if songs else ""
        self.user_label.set_label(" · ".join(text for text in (", ".join(usernames), quality) if text))

    def get_files(self):
        return [file for folder in self.folders.values() for file in folder.files]

    def get_num_files(self):

        files = self.get_files()
        return sum(file.is_selected for file in files), len(files)

    @staticmethod
    def get_count_text(files):
        """"11 songs", "11 songs and 2 files", "4 files" or, with only some of them ticked, "3 of 11 songs"."""

        num_songs = sum(file.is_song for file in files)
        num_others = len(files) - num_songs
        num_selected = sum(file.is_selected for file in files)

        if 0 < num_selected < len(files):
            values = {"selected": humanize(num_selected), "num": humanize(len(files))}

            if num_others:
                return ngettext("%(selected)s of %(num)s file", "%(selected)s of %(num)s files", len(files)) % values

            return ngettext("%(selected)s of %(num)s song", "%(selected)s of %(num)s songs", len(files)) % values

        songs_text = ngettext("%s song", "%s songs", num_songs) % humanize(num_songs)
        others_text = ngettext("%(num)s file", "%(num)s files", num_others) % {"num": humanize(num_others)}

        if num_songs and num_others:
            return _("%(songs)s and %(files)s") % {"songs": songs_text, "files": others_text}

        return songs_text if num_songs else others_text

    def update_count(self):

        files = self.get_files()
        selected_files = [file for file in files if file.is_selected]
        is_all = len(selected_files) == len(files) > 0

        if not selected_files:
            text = _("No file selected")
        else:
            facts = [self.get_count_text(files)]

            if not self.is_in_progress:
                # Until the whole list is here, they'd be those of a part of the folder
                num_minutes = round(sum(file.length for file in selected_files) / 60)

                if num_minutes:
                    facts.append(_("%s min") % humanize(num_minutes))

                facts.append(human_size(sum(file.size for file in selected_files)))

            text = " · ".join(facts)

        self.count_label.set_label(text)

        self.is_updating_check = True
        self.select_all_check.set_active(is_all)
        self.select_all_check.set_inconsistent(0 < len(selected_files) < len(files))
        self.select_all_check.set_tooltip_text(_("Deselect All") if is_all else _("Select All"))
        self.is_updating_check = False

        self.download_button.set_sensitive(bool(selected_files))
        self.download_menu_button.set_sensitive(bool(selected_files))

    def update_menu(self):

        has_folders = len(self.folders) > 1
        self.more_button.set_visible(self.has_partial_files or has_folders)

        for label, is_enabled in (
            (_("Select only the ones from Search"), self.has_partial_files),
            (_("Expand All"), has_folders),
            (_("Collapse All"), has_folders)
        ):
            self.more_menu.actions[label].set_enabled(is_enabled)

    @staticmethod
    def _get_num_folder_songs(folder):
        """The songs of a folder if you download them all, or 0: also while we only know those that Search found."""

        if folder.is_partial:
            return 0

        # A folder without songs counts its files
        songs = [file for file in folder.files if file.is_song] or folder.files
        return len(songs) if all(file.is_selected for file in songs) else 0

    def download(self, paused=False):

        files = []
        num_folder_songs = {}
        download_folder_path = self.download_folder_button.get_path()
        is_default_folder = download_folder_path == core.downloads.get_default_download_folder()

        for folder in self.folders.values():
            folder_path = (core.downloads.get_default_download_folder(folder.username) if is_default_folder
                           else download_folder_path)
            destination_folder_path = safe_path_join(folder_path, *folder.name.split(os.sep))
            num_folder_songs[folder.username + folder.path] = self._get_num_folder_songs(folder)

            files += [(folder.username, file.path, destination_folder_path, file.size, file.attributes)
                      for file in folder.files if file.is_selected]

        files.sort(key=itemgetter(1))
        num_listed_files = len(self.get_files())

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
        self._update_list()
        self.update_count()

    def set_failed(self, username, folder_path, is_offline=False):

        self.failed_usernames.add(username)

        num_failed_users = len(self.failed_usernames)
        num_pending_users = len(self.pending_folders)
        self.folders[username + folder_path].problem = (
            _("User Offline (%(user)s)") if is_offline else _("Incomplete Folder Contents (%(user)s)")
        ) % {"user": username}

        if num_pending_users == num_failed_users:
            self.set_finished()

        if num_failed_users > 1:
            message = ngettext(
                "Unable to request folder contents from %(num)s user",
                "Unable to request folder contents from %(num)s users",
                num_failed_users
            ) % {"num": num_failed_users}

        elif core.users.login_status == UserStatus.OFFLINE:
            message = _("You're not connected. Search found these files, but some may be missing.")

        elif is_offline:
            message = _("%s isn't connected. Search found these files, but some may be missing.") % username

        else:
            message = _("%s hasn't sent the list. Search found these files, but some may be missing.") % username

        self.info_bar.show_warning_message(message)
        self.info_bar.set_visible(True)
        self._update_rows()
        self._fit_dialog()

    def folder_contents_response(self, msg):

        username = msg.username

        if username not in self.pending_folders:
            return

        if msg.folder_path not in self.pending_folders[username]:
            return

        for folder_path, files in msg.folders:
            if folder_path != msg.folder_path:
                continue

            folder = self.folders[username + folder_path]
            known_names = {file.name for file in folder.files}
            # You may have left out the whole folder while its list was on its way
            is_selected = folder.num_selected > 0
            folder.files += [ListFile(folder, file_data.path, file_data.size, file_data.attributes, is_selected)
                             for file_data in files if file_data.path not in known_names]
            folder.sort()

            if files:
                folder.is_partial = False
                folder.problem = ""
            else:
                self.set_failed(username, folder_path)

            self.pending_folders[username].remove(folder_path)
            self.failed_usernames.discard(username)

            if not self.pending_folders[username]:
                del self.pending_folders[username]

        if not self.pending_folders:
            self.set_finished()

        elif not msg.folders:
            self.set_failed(username, msg.folder_path)

        self._update_list()
        self.update_source()
        self.update_count()

    def folder_contents_failed(self, username, folder_path, is_offline=False):

        if username not in self.pending_folders:
            return

        if folder_path not in self.pending_folders[username]:
            return

        self.set_failed(username, folder_path, is_offline)

    def on_retry(self, *_args):

        self.set_in_progress()

        failed_usernames = self.failed_usernames.copy()
        self.failed_usernames.clear()

        for username, folders in self.pending_folders.items():
            if username not in failed_usernames:
                continue

            for folder_path in folders:
                self.folders[username + folder_path].problem = ""
                core.downloads.request_folder(username, folder_path)

        self._update_rows()

    def on_rename_response(self, dialog, _response_id, folder):

        folder_name = dialog.get_entry_value().strip()

        if not folder_name:
            return

        folder.name = folder_name
        self.update_source()
        self._update_rows()

    def on_rename(self, *_args):
        """In the menu of where they go, that of the only folder."""

        if len(self.folders) == 1:
            self.rename_folder(next(iter(self.folders.values())))

    def rename_folder(self, folder):

        EntryDialog(
            application=self.application,
            title=_("Rename Folder"),
            message=_("Enter new folder name for '%s':") % folder.name,
            default=folder.name,
            action_button_label=_("_Rename"),
            callback=self.on_rename_response,
            callback_data=folder
        ).present()

    def show_properties(self, item):

        files = item.files if isinstance(item, ListFolder) else [item]

        if self.file_properties is None:
            self.file_properties = FileProperties(self.application)

        self.file_properties.update_properties([{
            "user": file.folder.username,
            "file_path": file.path,
            "basename": file.name,
            "virtual_folder_path": file.folder.path,
            "size": file.size,
            "file_attributes": file.attributes
        } for file in files], sum(file.size for file in files))
        self.file_properties.present()

    def on_row_menu(self, row, pos_x, pos_y):

        item = row.item

        if item is None or isinstance(item, ListGhost):
            return False

        rename_items = []

        if isinstance(item, ListFolder):
            rename_items.append((_("Rename Folder…"), lambda: self.rename_folder(item), None, None))

        return popup_actions(row, (
            rename_items, [(_("Properties"), lambda: self.show_properties(item), None, None)]), pos_x, pos_y)

    def toggle(self, item):
        """A click on a folder with only some of its files ticked ticks the rest, as in Windows."""

        if isinstance(item, ListFolder):
            is_selected = item.num_selected < len(item.files)

            for file in item.files:
                file.is_selected = is_selected

        elif isinstance(item, ListFile):
            item.is_selected = not item.is_selected

        self._update_rows()

    def _select(self, is_selected):

        for file in self.get_files():
            file.is_selected = is_selected(file)

        self._update_rows()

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
        self._select(lambda _file: True)

    def on_unselect_all(self, *_args):
        self._select(lambda _file: False)

    def on_reset_selection(self, *_args):
        self._select(lambda file: file.is_chosen)

    def _expand(self, folders, is_expanded):

        for folder in folders:
            folder.is_expanded = is_expanded

        position = self.list_container.get_vadjustment().get_value()
        self._update_list()
        self.list_container.get_vadjustment().set_value(position)

    def on_expand_all(self, *_args):
        self._expand(self.folders.values(), True)

    def on_collapse_all(self, *_args):
        self._expand(self.folders.values(), False)

    def on_row_activated(self, _view, position):

        item = self.list_store.get_item(position)

        if isinstance(item, ListFolder):
            self._expand([item], not item.is_expanded)
            # The keyboard stays there
            self.list_view.scroll_to(position, Gtk.ListScrollFlags.FOCUS, None)
            self.list_view.grab_focus()
        else:
            self.toggle(item)

    def _get_focused_item(self):

        focus = self.widget.get_focus()
        row = focus.get_first_child() if focus is not None else None
        return row.item if isinstance(row, ListRow) else None

    def on_list_key_pressed(self, _controller, keyval, _keycode, state):
        """Space ticks a file or a folder; Alt+Enter shows its properties."""

        item = self._get_focused_item()

        if item is None:
            return False

        if keyval in {Gdk.KEY_space, Gdk.KEY_KP_Space}:
            self.toggle(item)
            return True

        if keyval in {Gdk.KEY_Return, Gdk.KEY_KP_Enter} and state & Gdk.ModifierType.ALT_MASK:
            self.show_properties(item)
            return True

        return False

    def on_cancel(self, *_args):
        self.close()

    def on_download(self, *_args):
        self.download()

    def on_download_paused(self, *_args):
        self.download(paused=True)

    def on_close(self, *_args):
        self.clear()
