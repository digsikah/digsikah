# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2018 Mutnick <mutnick@techie.com>
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2008-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2009 hedonist <ak@sensi.org>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re
import time

from html import escape as escape_markup

from dataclasses import dataclass
from itertools import islice

from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui import sdflaccheck
from pynicotine.gtkgui import sdtagsdialog
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui import sdopen
from pynicotine.gtkgui.sdcommon import is_banned
from pynicotine.gtkgui.sdcommon import show_ban_moment
from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets import ui
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.columnview import explain_missing_quality
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import FilePopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.sdcountdown import CountdownLine
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_file_type_icon_name
from pynicotine.gtkgui.widgets.theme import get_souldigger_semantic_color
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.columnview import ColumnTreeView
from pynicotine.gtkgui.widgets.columnview import explain_album_quality
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.columnview import get_list_view_class
from pynicotine.gtkgui.widgets.treeview import create_grouping_menu
from pynicotine.sdcheck import is_flac
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.sdtitles import DISC_FOLDER_PATTERN
from pynicotine.sdtitles import join_album_title
from pynicotine.sdtitles import split_album_folder
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import TransferRejectReason
from pynicotine.transfers import Transfer
from pynicotine.transfers import TransferStatus
from pynicotine.utils import UINT64_LIMIT
from pynicotine.utils import encode_path
from pynicotine.utils import human_length
from pynicotine.utils import human_size
from pynicotine.utils import natural_sort_key
from pynicotine.utils import human_speed
from pynicotine.utils import humanize
from pynicotine.i18n import elide_before_name
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_clock
from pynicotine.sddates import format_time_ago
from pynicotine.sdfind import fold
from pynicotine.utils import human_percent


_NO_OWN_QUALITY = set()  # files of yours without a quality (pictures…), so they're only looked up once


def _own_file_attributes(transfer):
    """An upload is one of your files, so its quality comes from your shares, as the other client sends it in a
    download ("FLAC 24-bit · 44.1 kHz"); an upload request carries no quality. Found once and kept on the
    transfer."""

    attributes = transfer.file_attributes

    if attributes is not None and (attributes.bitrate or attributes.sample_rate):
        return attributes

    if transfer.virtual_path in _NO_OWN_QUALITY or core.shares is None:
        return attributes

    _NO_OWN_QUALITY.add(transfer.virtual_path)  # taken out again below if found

    try:
        real_path = core.shares.virtual2real(transfer.virtual_path)

        for destination in ("public_files", "buddy_files", "trusted_files"):
            shared_files = core.shares.share_dbs.get(destination)

            if shared_files is None or real_path not in shared_files:
                continue

            _virtual_path, _size, quality, duration = shared_files[real_path][:4]

            if quality:
                bitrate, is_vbr, sample_rate, bit_depth = quality
                transfer.file_attributes = attributes = FileAttributes(
                    bitrate=bitrate, length=duration, vbr=is_vbr, sample_rate=sample_rate, bit_depth=bit_depth)
                _NO_OWN_QUALITY.discard(transfer.virtual_path)
            break

    except Exception:  # pylint: disable=broad-except
        pass

    return attributes


# "01 ", "01. ", "01 - ", "A1 " at the start of a song's name
TRACK_NUMBER_PATTERN = re.compile(r"^\s*([a-d]?[0-9]{1,3})\s*[.\-_)]*\s+")

# After the name of an album, in grey: whose it is and how many files. 70 % rather than 60 %, to keep 5:1 contrast on
# the row of the album in both light and dark
DETAILS_SPAN = "<span weight='normal' alpha='70%'>"


@dataclass(slots=True, eq=False)
class TransferParent:
    username: str
    folder_path: str | None = None
    status: str | None = None
    current_byte_offset: int | None = None
    size: int = 0
    speed: float = 0
    time_elapsed: float = 0


class Transfers:

    STATUSES = {
        TransferStatus.QUEUED: _("Queued"),
        TransferStatus.QUEUED_PRIORITIZED: _("Queued (prioritized)"),
        TransferStatus.QUEUED_PRIVILEGED: _("Queued (privileged)"),
        TransferStatus.GETTING_STATUS: _("Getting status"),
        TransferStatus.TRANSFERRING: _("Transferring"),
        TransferStatus.CONNECTION_CLOSED: _("Connection closed"),
        TransferStatus.CONNECTION_TIMEOUT: _("Connection timeout"),
        TransferStatus.USER_LOGGED_OFF: _("User logged off"),
        TransferStatus.PAUSED: _("Paused"),
        TransferStatus.CANCELLED: _("Cancelled"),
        TransferStatus.FINISHED: _("Finished"),
        TransferStatus.FILTERED: _("Filtered"),
        TransferStatus.DOWNLOAD_FOLDER_ERROR: _("Download folder error"),
        TransferStatus.LOCAL_FILE_ERROR: _("Local file error"),
        TransferStatus.NOT_ENOUGH_SHARED_FILES: _("Paused: not enough shared files"),
        TransferRejectReason.BANNED: _("Banned"),
        TransferRejectReason.FILE_NOT_SHARED: _("File not shared"),
        TransferRejectReason.PENDING_SHUTDOWN: _("Pending shutdown"),
        TransferRejectReason.FILE_READ_ERROR: _("File read error"),
        TransferRejectReason.TOO_MANY_FILES: _("Their queue is full"),
        TransferRejectReason.TOO_MANY_MEGABYTES: _("Their queue is full"),
        TransferRejectReason.DISALLOWED_EXTENSION: _("Type of file not allowed")
    }
    STATUS_PRIORITIES = {
        TransferStatus.FILTERED: 0,
        TransferStatus.FINISHED: 1,
        TransferStatus.PAUSED: 2,
        TransferStatus.NOT_ENOUGH_SHARED_FILES: 3,
        TransferStatus.CANCELLED: 3,
        TransferStatus.QUEUED: 4,
        TransferStatus.QUEUED_PRIORITIZED: 4,
        TransferStatus.QUEUED_PRIVILEGED: 4,
        TransferStatus.USER_LOGGED_OFF: 5,
        TransferStatus.CONNECTION_CLOSED: 6,
        TransferStatus.CONNECTION_TIMEOUT: 7,
        TransferRejectReason.FILE_NOT_SHARED: 8,
        TransferRejectReason.PENDING_SHUTDOWN: 9,
        TransferRejectReason.FILE_READ_ERROR: 10,
        TransferStatus.LOCAL_FILE_ERROR: 11,
        TransferStatus.DOWNLOAD_FOLDER_ERROR: 12,
        TransferRejectReason.BANNED: 13,
        TransferRejectReason.TOO_MANY_FILES: 14,
        TransferRejectReason.TOO_MANY_MEGABYTES: 14,
        TransferRejectReason.DISALLOWED_EXTENSION: 15,
        TransferStatus.GETTING_STATUS: 9998,
        TransferStatus.TRANSFERRING: 9999
    }
    PENDING_ITERATOR_REBUILD = 0
    PENDING_ITERATOR_ADD = 1
    PENDING_ITERATORS = {PENDING_ITERATOR_REBUILD, PENDING_ITERATOR_ADD}
    UNKNOWN_STATUS_PRIORITY = 1000

    retry_label = abort_label = None
    transfer_page = user_counter = file_counter = expand_button = expand_icon = grouping_button = status_label = None

    def __init__(self, window, transfer_type):

        (
            self.clear_all_button,
            self.clear_all_label,
            self.container,
            self.tree_container
        ) = ui.load(scope=self, path=f"{transfer_type}s.ui")

        self.window = window
        self.type = transfer_type

        if GTK_API_VERSION >= 4:
            inner_button = next(iter(self.clear_all_button))
            self.clear_all_button.set_has_frame(False)
            self.clear_all_label.set_mnemonic_widget(inner_button)

        self.transfer_list = {}
        self.users = {}
        self.paths = {}
        self.pending_folder_rows = set()
        self.sd_changed_transfers = set()  # while you were on another page
        self.pending_user_rows = set()
        self.grouping_mode = None
        self.row_id = 0
        self.file_properties = None
        self.initialized = False

        # Use dict instead of list for faster membership checks
        self.selected_users = {}
        self.selected_transfers = {}
        self.sd_waiting_checks = set()  # downloads chosen in the menu whose FLAC is still to check

        list_view_class = get_list_view_class()

        # One row per album (folder), with the user in it
        self.sd_albums = list_view_class is ColumnTreeView

        self.tree_view = list_view_class(
            window, parent=self.tree_container, name=transfer_type,
            multi_select=True, persistent_sort=True, activate_row_callback=self.on_row_activated,
            delete_accelerator_callback=self.on_remove_transfers_accelerator,
            **({"column_overrides": self.get_album_column_overrides(),
                "group_sort_callback": self._get_sort_group} if self.sd_albums else {}),
            columns={
                # Visible columns
                "user": {
                    "column_type": "text",
                    "title": _("User"),
                    "width": 200,
                    "tooltip_callback": self.on_username_tooltip,
                    "sensitive_column": "is_sensitive_data",
                    "text_underline_column": "username_underline_data"
                },
                "path": {
                    "column_type": "text",
                    "title": _("Folder"),
                    "width": 200,
                    "expand_column": True,
                    "sensitive_column": "is_sensitive_data"
                },
                "file_type": {
                    "column_type": "icon",
                    "title": _("File Type"),
                    "width": 40,
                    "hide_header": True,
                    "sensitive_column": "is_sensitive_data"
                },
                "filename": {
                    "column_type": "text",
                    "title": _("Filename"),
                    "width": 200,
                    "expand_column": True,
                    "sensitive_column": "is_sensitive_data"
                },
                "quality": {
                    "column_type": "text",
                    "title": _("Quality"),
                    "width": 150,
                    "sensitive_column": "is_sensitive_data"
                },
                "status": {
                    "column_type": "text",
                    "title": _("Status"),
                    "width": 140,
                    "sensitive_column": "is_sensitive_data"
                },
                "queue_position": {
                    "column_type": "number",
                    "title": _("Queue"),
                    "width": 90,
                    "sort_column": "queue_position_data"
                },
                "percent": {
                    "column_type": "progress",
                    "title": _("Percent"),
                    "width": 90,
                    "sensitive_column": "is_sensitive_data"
                },
                "size": {
                    "column_type": "number",
                    "title": _("Size"),
                    "width": 180,
                    "sort_column": "size_data",
                    "sensitive_column": "is_sensitive_data"
                },
                "speed": {
                    "column_type": "number",
                    "title": _("Speed"),
                    "width": 100,
                    "sort_column": "speed_data",
                    "sensitive_column": "is_sensitive_data"
                },
                "time_elapsed": {
                    "column_type": "number",
                    "title": _("Time Elapsed"),
                    "width": 140,
                    "sort_column": "time_elapsed_data",
                    "sensitive_column": "is_sensitive_data"
                },
                "time_left": {
                    "column_type": "number",
                    "title": _("Time Left"),
                    "width": 140,
                    "sort_column": "time_left_data",
                    "sensitive_column": "is_sensitive_data"
                },

                # Hidden data columns
                "size_data": {"data_type": GObject.TYPE_UINT64},
                "current_bytes_data": {"data_type": GObject.TYPE_UINT64},
                "speed_data": {"data_type": GObject.TYPE_UINT64},
                "queue_position_data": {"data_type": GObject.TYPE_UINT},
                "time_elapsed_data": {"data_type": GObject.TYPE_INT},
                "time_left_data": {"data_type": GObject.TYPE_UINT64},
                "is_sensitive_data": {"data_type": GObject.TYPE_BOOLEAN},
                "username_underline_data": {"data_type": Pango.Underline},
                "transfer_data": {"data_type": GObject.TYPE_PYOBJECT},
                "id_data": {
                    "data_type": GObject.TYPE_INT,
                    "default_sort_type": "ascending",
                    "iterator_key": True
                }
            }
        )

        self.sd_selection_buttons = []
        self.sd_search_overlay = None
        self.sd_show_bar = self.sd_toolbar_actions = None
        self.sd_history_separator = self.sd_history_label = self.sd_history_button = None
        self.sd_bar_timer_id = None
        self.sd_show = "all"
        self.sd_show_chips = {}
        self.sd_search_entry = None
        self.sd_pending_clear = None
        self.sd_clear_button = None
        self.sd_undo_revealer = None
        self.sd_undo_label = None
        self.sd_undo_line = None
        self.sd_undo_timer_id = None
        self.sd_incomplete = frozenset()
        self.sd_num_albums = 0
        self.sd_find_missing_visible = None
        self._finished_cache = None
        self._finished_cache_time = 0
        self._ago_refreshed_at = 0
        self.sd_collapsed_albums = set()

        if self.sd_albums:
            self.tree_view.group_row_class = "sd-group-row"

            if transfer_type == "upload":
                # Not in Downloads: what you are still getting from them is yours to follow
                self.tree_view.banned_row_callback = self.is_banned_row
            # A folder with only one song can be one row, the song, instead of an album with one file; only if you turn
            # it on (Settings › Downloads). By default the folder and its song, as in Soulseek
            self.tree_view.flatten_single_child_groups = config.sections["souldigger"]["transfers_single_file_row"]
            self.tree_view.default_sort_key_callback = self._get_sort_key
            self.tree_view.follows_end = True

        if SOULDIGGER_THEME_ENABLED:
            # Ctrl+T is a new search everywhere, as in Search and Help, and Ctrl+S ("Save" in Windows) doesn't retry.
            # Pause and resume: right click and the command palette
            Accelerator("<Primary>t", self.container, self.on_sd_new_search_accelerator)
        else:
            Accelerator("<Primary>t", self.tree_view.widget, self.on_abort_transfers_accelerator)
            Accelerator("<Primary>s", self.tree_view.widget, self.on_retry_transfers_accelerator)
        Accelerator("<Alt>Return", self.tree_view.widget, self.on_file_properties_accelerator)

        self.expanding = False
        self.expand_mode = config.sections["transfers"][f"expand_{transfer_type}s"]
        self.expand_button.set_active(self.expand_mode != "none")
        self.expand_button.connect("toggled", self.on_toggle_expand_all)
        self.update_expand_state()

        menu = create_grouping_menu(
            window, config.sections["transfers"][f"group{transfer_type}s"], self.on_toggle_grouping)
        self.grouping_button.set_menu_model(menu)

        if GTK_API_VERSION >= 4:
            inner_button = next(iter(self.grouping_button))
            add_css_class(widget=inner_button, css_class="image-button")

            # Workaround for GTK bug where clicks stop working after clicking inside popover once
            if os.environ.get("GDK_BACKEND") == "broadway":
                popover = list(self.grouping_button)[-1]
                popover.set_has_arrow(False)

        self.popup_menu_users = UserPopupMenu(window.application, tab_name="transfers")
        self.popup_menu_clear = PopupMenu(window.application)
        self.popup_menu_clear.set_menu_button(self.clear_all_button)

        self.popup_menu_copy_search = PopupMenu(window.application)
        self.popup_menu_copy_search.add_items(
            ("#" + _("Copy File Path"), self.on_copy_file_path),
            ("#" + _("Copy File URL"), self.on_copy_file_url),
            ("#" + _("Copy Folder URL"), self.on_copy_folder_url),
            ("", None),
            ("#" + _("Search for Folder Name"), self.on_search_folder_name),
            ("#" + _("Search for File Name"), self.on_search_filename)
        )

        self.popup_menu = FilePopupMenu(
            window.application, parent=self.tree_view.widget, callback=self.on_popup_menu
        )
        if SOULDIGGER_THEME_ENABLED:
            self._sd_add_popup_items()

        elif not self.window.application.isolated_mode:
            self.popup_menu.add_items(
                ("#" + "open_file", self.on_open_file),
                ("#" + _("Open in File _Manager"), self.on_open_file_manager)
            )
        if not SOULDIGGER_THEME_ENABLED:
            self._add_nicotine_popup_items()

    def _sd_add_popup_items(self):
        """The file menu."""

        is_downloads = (type(self).__name__ == "Downloads")

        if not self.window.application.isolated_mode:
            self.popup_menu.add_items(
                ("#" + "open_file", self.on_open_file),
                # The small player: hidden while it's off in Settings
                *((("=" + _("Play"), self._on_sd_play),) if type(self).__name__ == "Downloads" else ()),
                # With the FLAC Detective add-on
                *((("=" + _("View spectrogram"), self._on_sd_spectrogram),
                   ("=" + _("Check the FLACs"), self._on_sd_check_flacs),
                   ("=" + _("Clean the tags…"), self._on_sd_clean_tags),
                   ("=" + _("Put the tags back"), self._on_sd_restore_tags))
                  if type(self).__name__ == "Downloads" else ()),
                ("#" + _("Open folder"), self.on_open_file_manager),
            )

        # Hidden for what isn't in a shared folder, such as most downloads
        self.popup_menu.add_items(("=" + _("Go to album"), self._on_sd_go_to_album),
                                  ("=" + _("Show in Shared folders"), self._on_sd_show_in_shares))
        self.popup_menu.add_expand_item(self.tree_view)
        self.popup_menu.add_items(("", None))

        # Pause, Try Again, Find Another Source, Remove | Copy slsk:// link, the person ›
        if is_downloads:
            # The cause in plain words, and the way out in the same place
            self.popup_menu.add_items(("=" + _("Why isn't it downloading?"), self._on_sd_why_not_downloading),
                                      ("", None))

        self.popup_menu.add_items(
            ("#" + (_("Pause") if is_downloads else _("Abort")), self.on_abort_transfer),
            ("#" + (_("Try again") if is_downloads else _("Retry")), self.on_retry_transfer)
        )

        if is_downloads:
            # The second one only for what is locked, with the same words as in Search
            self.popup_menu.add_items(("#" + _("Find another source"), self._on_sd_find_another_source),
                                      ("=" + _("Tell me when it's unlocked"), self._on_sd_wish_unlocked))

        # The other ways to clear the list are under the arrow beside "Clear finished" (a split button, as in Windows
        # 11). A right click on the empty space under the rows shows nothing
        self.sd_popup_menu_more_clear = PopupMenu(self.window.application)
        self.sd_popup_menu_more_clear.add_items(
            ("#" + _("Clear failed"), self._on_sd_clear_failed),
            *((("#" + _("Clear paused"), self.on_clear_paused),) if is_downloads else ()),
            ("", None),
            ("#" + _("Clear everything…"), self.on_try_clear_all)  # pylint: disable=no-member
        )
        self.sd_popup_menu_more_clear.update_model()

        self.popup_menu.add_items(
            ("#" + _("Remove from list"), self.on_remove_transfer),
            ("", None),
            ("#" + _("Copy slsk:// link"), self.on_copy_file_url),
            # No "Clear ›" here: a right click acts on what you click; clearing is in the button. The person's menu, the
            # same everywhere, in "name ›" (see populate_popup_menu_users)
            ("@", self.popup_menu_users),
            ("", None),
            # Last, as in Windows
            ("#" + _("Properties"), self.on_file_properties)
        )
        self.popup_menu.update_model()
        self.popup_menu.set_accel_label(_("Properties"), "<Alt>Return")
        self.popup_menu.set_accel_label(_("Remove from list"), "Delete")

        if is_downloads and not self.window.application.isolated_mode:
            self.popup_menu.set_accel_label(_("Play"), "<Primary>space")

    def _on_sd_clear_failed(self, *_args):
        """What says so in red, and what the other end stopped. A download that goes on by itself (the user isn't
        connected, or doesn't answer) hasn't failed; an upload in that state isn't tried again."""

        self.clear_with_undo(transfers=[
            transfer for transfer in self._get_core_transfers().values() if self._is_clearable_as_failed(transfer)])

    def _is_clearable_as_failed(self, transfer):

        statuses = {TransferStatus.CANCELLED}

        if self.type == "upload":
            statuses |= {TransferStatus.USER_LOGGED_OFF, TransferStatus.CONNECTION_CLOSED,
                         TransferStatus.CONNECTION_TIMEOUT}

        return transfer.status in statuses or self._is_failed_transfer(transfer)

    def _has_to_clear(self, is_clearable):
        """Something in the list, without what is already hidden while "Undo" is there."""

        pending = self.sd_pending_clear or ()
        return any(isinstance(transfer, Transfer) and transfer not in pending and is_clearable(transfer)
                   for transfer in self._get_core_transfers().values())

    def update_clear_button(self):
        """"Clear finished" is off when there is nothing finished, like the other buttons of the bar."""

        if self.sd_clear_button is None:
            return

        self.sd_clear_button.set_sensitive(
            self._has_to_clear(lambda transfer: transfer.status in self.CLEAR_FINISHED_STATUSES))

    def _on_sd_clear_menu_opened(self, menu_button, *_args):
        """The same for the options under its arrow, worked out when the menu opens."""

        if not menu_button.get_active():
            return

        for label, is_clearable in (
            (_("Clear failed"), self._is_clearable_as_failed),
            (_("Clear paused"), lambda transfer: transfer.status == TransferStatus.PAUSED),
            (_("Clear everything…"), lambda transfer: True)
        ):
            action = self.sd_popup_menu_more_clear.actions.get(label)

            if action is not None:
                action.set_enabled(self._has_to_clear(is_clearable))

    def _get_sd_unexplained_transfer(self):
        """The first selected download that isn't downloading or finished, with its explanation."""

        from pynicotine.gtkgui.sdstatus import explain_download  # pylint: disable=import-outside-toplevel

        for transfer in self.selected_transfers:
            explanation = explain_download(transfer)

            if explanation is not None:
                return transfer, explanation

        return None, None

    def _on_sd_why_not_downloading(self, *_args):

        from pynicotine.gtkgui.widgets.dialogs import MessageDialog  # pylint: disable=import-outside-toplevel

        transfer, explanation = self._get_sd_unexplained_transfer()

        if transfer is None:
            return

        title, text, can_find_another_source, can_try_again = explanation
        buttons = []

        if can_find_another_source:
            buttons.append(("find", _("Find another source")))

        if can_try_again:
            buttons.append(("retry", _("Try again")))

        if transfer.status == TransferRejectReason.FILE_NOT_SHARED:
            # The text says "ask them in a message": the button that does it
            buttons.append(("message", _("Write to them")))

        if self._is_refused_by_lock(transfer):
            buttons.append(("wish", _("Save as wish")))

        buttons.append(("cancel", _("Close")))
        transfers = [transfer_i for transfer_i in self.selected_transfers
                     if transfer_i.status not in {TransferStatus.TRANSFERRING, TransferStatus.FINISHED}]

        def on_response(_dialog, response_id, _data):
            if response_id == "find":
                self.switch_source([transfer])

            elif response_id == "retry":
                core.downloads.retry_downloads(dict.fromkeys(transfers))

            elif response_id == "message":
                core.privatechat.show_user(transfer.username)

            elif response_id == "wish":
                self._sd_wish_for([transfer])

        MessageDialog(application=self.window.application, title=title, message=text, buttons=buttons,
                      button_icons={"wish": "sd-star-symbolic"}, callback=on_response).present()

    def _get_sd_status_tooltip(self, view, row):
        """Over the status of a download: why it isn't downloading, in a few words."""

        from pynicotine.gtkgui.sdstatus import explain_download  # pylint: disable=import-outside-toplevel

        transfer = view.get_row_value(row, "transfer_data")

        if not isinstance(transfer, Transfer):
            return None

        explanation = explain_download(transfer)

        if explanation is None:
            return None

        text = explanation[1].replace("\n\n", " ")
        return f"{explanation[0]}. {text}"

    def _on_sd_find_another_source(self, *_args):

        transfers = list(self.selected_transfers)

        if transfers:
            self.switch_source(transfers)

    def _get_sd_locked_transfers(self):
        """The selected downloads, if a lock stopped them all and they're from the same folder."""

        transfers = list(self.selected_transfers)

        if (not transfers or not all(self._is_refused_by_lock(transfer) for transfer in transfers)
                or len({transfer.virtual_path.rpartition("\\")[0] for transfer in transfers}) > 1):
            return []

        return transfers

    def _on_sd_wish_unlocked(self, *_args):

        transfers = self._get_sd_locked_transfers()

        if transfers:
            self._sd_wish_for(transfers)

    def _sd_wish_for(self, transfers):
        """A wish that comes true when someone has it unlocked: the song, or the album of several files."""

        from pynicotine import sdwishes  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel

        virtual_path = transfers[0].virtual_path

        if len(transfers) == 1:
            kind = sdwishes.KIND_TRACK
            artist, title = sdwishes.guess_track(virtual_path)
        else:
            kind = sdwishes.KIND_ALBUM
            artist, title = sdwishes.guess_record(virtual_path.rpartition("\\")[0])

        if sdwishes.is_not_music(transfer.virtual_path for transfer in transfers):
            kind = sdwishes.KIND_OTHER

        min_quality = sdwishes.best_quality(
            (transfer.virtual_path, transfer.file_attributes) for transfer in transfers)
        WishDialog(self.window, kind=kind, artist=artist, title=title, unlocked_only=True,
                   min_quality=min_quality).present()

    def _add_nicotine_popup_items(self):

        self.popup_menu.add_items(
            ("#" + _("Properties"), self.on_file_properties),
            ("", None),
            ("#" + self.retry_label, self.on_retry_transfer),
            ("#" + self.abort_label, self.on_abort_transfer),
            ("#" + _("Remove"), self.on_remove_transfer),
            ("", None),
            ("#" + _("View User _Profile"), self.on_user_profile),
            ("#" + _("_Browse Folder"), self.on_browse_folder),
            ("", None),
            (">" + _("_Copy & Search"), self.popup_menu_copy_search),
            (">" + _("Clear All"), self.popup_menu_clear),
            (">" + _("User Actions"), self.popup_menu_users)
        )

    def get_quality_markup(self, view, row):
        """Quality column, with "24 bits" in the accent colour."""

        transfer = view.get_row_value(row, "transfer_data")

        if not isinstance(transfer, Transfer):
            album_transfers = self.get_album_transfers(row) if self.sd_albums else []

            if album_transfers:
                # The album row says the quality of its songs, "24 bits" in accent too
                return self._get_album_quality_text(album_transfers, markup=True)

            return escape_markup(view.get_row_value(row, "quality") or "", quote=False)

        # Every row says its quality, also when it's the same as its album's: an empty cell next to a song on its own
        # looks like missing data
        return format_quality(transfer.virtual_path.rpartition("\\")[2], self._get_attributes(transfer), markup=True)

    def _get_album_quality_text(self, transfers, markup=False):
        """As a folder in Search: the format with most songs first, then the others ("MP3 320 kbps · FLAC")."""

        return format_album_quality(self._get_album_quality(transfers), markup=markup)

    def _get_album_quality(self, transfers):
        return get_album_quality([
            (transfer.virtual_path.rpartition("\\")[2], self._get_attributes(transfer)) for transfer in transfers])

    def _get_quality_tooltip(self, view, row):
        """What the ✓ or the ? means, and what it doesn't. Without them, only when a song doesn't say its quality,
        why, or how many of an album do."""

        checked_mark = self._get_checked_mark(view, row)

        if checked_mark is not None:
            _icon_name, _label, tooltip = checked_mark
            return tooltip

        transfer = view.get_row_value(row, "transfer_data")

        if isinstance(transfer, Transfer):
            transfers = [transfer]
        else:
            transfers = self.get_album_transfers(row) if self.sd_albums else []

        if not transfers:
            return None

        quality = self._get_album_quality(transfers)
        name = quality.name
        explanation = explain_album_quality(quality)

        if explanation is not None:
            return explanation

        if self.type == "upload":
            return explain_missing_quality(name, quality.known_attributes)

        transfer = next(transfer_i for transfer_i in transfers
                        if transfer_i.virtual_path.rpartition("\\")[2] == name)
        file_path, is_missing = self._get_real_path(transfer)
        return explain_missing_quality(
            name, self._get_attributes(transfer), username=None if file_path and not is_missing else transfer.username,
            is_saved=file_path is not None, is_missing=is_missing)

    def _get_attributes(self, transfer):
        return _own_file_attributes(transfer) if self.type == "upload" else transfer.file_attributes

    @staticmethod
    def _get_progress_class(view, row):
        """The bar stays on a finished download or album, in a soft green."""

        transfer = view.get_row_value(row, "transfer_data")
        status = getattr(transfer, "status", None)

        if status == TransferStatus.FINISHED:
            return "sd-done"

        if status == TransferStatus.PAUSED:
            return "sd-paused"

        return None

    # Statuses that are not a failure: waiting, moving, paused, done, cancelled by you, filtered, and the connection
    # ones, which are retried by themselves. Any other (File not shared, Banned, Too many files, folder or file errors,
    # the reasons the other person's program gives…) is a failure
    CLEAR_FINISHED_STATUSES = {TransferStatus.FINISHED}
    NOT_FAILED_STATUSES = {
        TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED,
        TransferStatus.GETTING_STATUS, TransferStatus.TRANSFERRING, TransferStatus.PAUSED,
        TransferStatus.CANCELLED, TransferStatus.FILTERED, TransferStatus.FINISHED,
        TransferStatus.USER_LOGGED_OFF, TransferStatus.CONNECTION_CLOSED, TransferStatus.CONNECTION_TIMEOUT
    }

    @classmethod
    def _is_failed_transfer(cls, transfer):
        status = getattr(transfer, "status", None) if isinstance(transfer, Transfer) else None
        return bool(status) and status not in cls.NOT_FAILED_STATUSES and not cls._is_refused_by_lock(transfer)

    @staticmethod
    def _is_refused_by_lock(transfer):
        """A download that a lock stopped: what its owner chose, not a failure."""

        from pynicotine.gtkgui.sdstatus import is_refused_by_lock  # pylint: disable=import-outside-toplevel
        return isinstance(transfer, Transfer) and is_refused_by_lock(transfer)

    def _get_status_icon(self, view, row):
        """A failure says so in red with the error icon, as Windows marks an error (InfoBar "Error"). Only the
        status: not the whole row, nor the name. Yellow stays for warnings."""

        transfer = view.get_row_value(row, "transfer_data")

        if self._is_failed_transfer(transfer):
            return "sd-error-circle-symbolic", "sd-red"

        if self._is_refused_by_lock(transfer):
            return "sd-lock-symbolic", None

        problem, _num_files = self._get_check_problem(view, row)

        if problem is not None and not self._get_checking_text(view, row):
            return ("dialog-warning-symbolic", "sd-warn") if problem == "suspect" else (
                "sd-error-circle-symbolic", "sd-red")

        return None, None

    def _get_speed_text(self, view, row):
        """Only what is moving has a speed. When a finished one finished is said in Status."""

        transfer = view.get_row_value(row, "transfer_data")

        if getattr(transfer, "status", None) == TransferStatus.FINISHED:
            return ""

        return view.get_row_value(row, "speed") or ""

    def _get_finished_ago(self, view, row):
        """When a finished file or album finished ("5 min ago"), or "" if we don't know."""

        transfer = view.get_row_value(row, "transfer_data")

        if getattr(transfer, "status", None) != TransferStatus.FINISHED:
            return ""

        if isinstance(transfer, Transfer):
            finished_at = self._get_finished_at(transfer)
        else:
            finished_at = max((self._get_finished_at(child) or 0 for child in self.get_album_transfers(row)),
                              default=0)

        return as_line_start(format_time_ago(finished_at)) if finished_at else ""

    def _get_finished_at(self, transfer):
        """When a file finished: this session's own count, or the history kept in the database."""

        if transfer.start_time and transfer.time_elapsed and transfer.status == TransferStatus.FINISHED:
            # start_time counts on the monotonic clock (seconds since the computer started), not the wall clock, so it
            # has to be turned into a date first
            finished_monotonic = transfer.start_time + transfer.time_elapsed
            return time.time() - max(time.monotonic() - finished_monotonic, 0)

        now = time.monotonic()

        if self._finished_cache is None or now - self._finished_cache_time > 30:
            self._finished_cache = {}
            self._finished_cache_time = now
            database = self.get_database()

            if database is not None:
                for history_row in database.get_transfers(direction=self.type[:-4], limit=5000):
                    if history_row["result"] == "done":
                        key = (history_row["username"], history_row["virtual_path"])
                        self._finished_cache.setdefault(key, history_row["finished_at"])

        return self._finished_cache.get((transfer.username, transfer.virtual_path))

    def _get_sort_group(self, row):
        """Inside an album the songs go first and the covers and other files at the end, whatever you sort by."""

        if row.parent is None or self.grouping_mode != "folder_grouping":
            return 0

        transfer = row.values[self.tree_view.column_index["transfer_data"]]
        return int(isinstance(transfer, Transfer) and not is_song(transfer.virtual_path))

    def _get_sort_key(self, row):
        """The files of an album by name, as in the folder (they arrive in the order they were sent). The folders of a
        person keep their order, and the albums go by when they finished, oldest first and newest at the bottom, where
        new ones arrive; those not finished yet after them, in their order. By the order they were added, an album asked
        for two days ago and finished yesterday would show "1 day ago" among those of "2 days ago"."""

        transfer = row.values[self.tree_view.column_index["transfer_data"]]

        if row.parent is not None:
            return natural_sort_key(transfer.virtual_path.rpartition("\\")[2]) if isinstance(transfer, Transfer) else ()

        if getattr(transfer, "status", None) != TransferStatus.FINISHED:
            return (1, 0)

        if isinstance(transfer, Transfer):
            return (0, self._get_finished_at(transfer) or 0)

        return (0, max((self._get_finished_at(child) or 0 for child in self.get_album_transfers(row)), default=0))

    def _get_filename_text(self, view, row):
        """The name. In a row that is off, "from someone" is as grey as the rest: an opacity of its own would replace
        that of the grey, and be the brightest text in the row."""

        text = view.get_row_value(row, "filename") or ""

        if self.type == "upload" and self.is_banned_row(view, row):
            # All in one grey (sd-banned-row): what tells the title from the rest is its weight
            return text.replace(DETAILS_SPAN, "<span weight='normal'>")

        return text if view.get_row_value(row, "is_sensitive_data") else text.replace(
            DETAILS_SPAN, "<span weight='normal'>")

    def get_album_column_overrides(self):
        """Columns, in order: File, Size, Quality, Status, Progress, Speed. In a narrow window (half a screen),
        Quality and Speed step aside so the names can be read: Status and Progress say how it goes."""

        hidden = {"default_visible": False}
        return {
            "filename": {"title": _("File"), "expander_column": True, "use_markup": True, "position": 0,
                         "narrow_width": 240, "text_callback": self._get_filename_text},
            "size": {"position": 1, "width": 100},
            # As wide as in Search, with room for the ✓
            "quality": {"position": 2, "width": 170, "hide_when_narrow": True, "use_markup": True,
                        "text_callback": self.get_quality_markup,
                        "tooltip_callback": self._get_quality_tooltip,
                        **({"end_icon_callback": self._get_checked_icon} if self.type == "download" else {})},
            "status": {"position": 3, "width": 170, "use_markup": True, "text_callback": self.get_status_markup,
                       "sort_value_callback": self._get_status_sort_value,
                       "start_icon_callback": self._get_status_icon, "start_icon_classes": ("sd-red", "sd-warn"),
                       **({"tooltip_callback": self._get_sd_status_tooltip} if self.type == "download" else {})},
            # The "···" at the right edge, shown when the pointer is over the row
            "sd_more": {"virtual": True, "column_type": "button", "title": "", "hide_header": True,
                        "position": 8, "width": 40, "pinned": True, "label_callback": self._get_sd_more_button,
                        "click_callback": self._on_sd_more_clicked, "pass_widget": True,
                        "css_classes": ("sd-row-more",), "button_tooltip": _("More")},
            "percent": {"title": _("Progress"), "position": 5, "width": 100, "narrow_width": 80,
                        "progress_class_callback": self._get_progress_class},
            # A finished one says when it finished in Status; here only the speed of what is moving
            "speed": {"position": 6, "width": 100, "hide_when_narrow": True, "figure_sample": "99,9 MB/s",
                      "text_callback": self._get_speed_text},
            # Uploads has the same last column (empty), so Size, Progress and Speed are in the same place in both tabs
            # and nothing jumps when you switch
            "find_missing": {"virtual": True, "column_type": "button", "title": "", "hide_header": True,
                             "position": 7, "width": 170, "pinned": True,
                             "label_callback": self.get_find_missing_button,
                             "click_callback": self.on_find_missing_clicked,
                             "css_classes": ("sd-row-neutral",)},
            "user": hidden,
            "path": hidden,
            "file_type": hidden,
            "queue_position": hidden,
            "time_elapsed": hidden,
            "time_left": hidden
        }

    @staticmethod
    def _get_status_sort_value(view, row, _is_descending):
        """The finished ones by when they finished, as the column says: all of them have the same status."""

        status = natural_sort_key(view.get_row_value(row, "status") or "")
        return (status, view.get_default_sort_key(row)) if row.parent is None else (status,)

    def create_album_toolbar(self):
        """The toolbar: the counts ("3 albums · 1.2 MB/s") and the actions at the top, instead of the counters at the
        top and the actions at the bottom."""

        if not self.sd_albums:
            return

        # No Users / Files counters: the list already says it
        for counter in (self.user_counter, self.file_counter):
            counter.get_parent().get_parent().set_visible(False)

        # Expand and grouping buttons: albums are opened and closed one by one
        self.expand_button.get_parent().set_visible(False)

        actions = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        add_css_class(actions, "sd-toolbar-actions")
        self.sd_state_buttons = []
        # No Resume, Pause and Try again in the bar, where they look like the controls of the small player below. They
        # stay in the right-click menu
        buttons = []

        if not self.window.application.isolated_mode:
            buttons.append(("sd-folder-open-symbolic", _("_Open folder"), self.on_sd_open_folder))

        buttons += [
            None,
            ("sd-remove-symbolic", _("_Remove"), self.on_remove_transfer),
            ("sd-clear-symbolic", _("Clear _finished"), self.on_clear_finished)  # pylint: disable=no-member
        ]

        # One button to fold or open all the albums at once. Its tooltip says what it will do: "Collapse all" while an
        # album is open, "Expand all" when they're all folded. An icon like the others of the bar, just before "Clear
        # finished"
        self.sd_fold_button = Gtk.Button(icon_name="sd-collapse-all-symbolic")
        add_css_class(self.sd_fold_button, "flat")
        add_css_class(self.sd_fold_button, "sd-toolbar-button")
        add_css_class(self.sd_fold_button, "sd-fold-all")
        self.sd_fold_button.connect("clicked", self.on_sd_fold_all)

        for button_data in buttons:
            if button_data is None:
                separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
                add_css_class(separator, "sd-bar-sep")
                actions.append(separator)
                self.sd_selection_buttons.append(separator)
                continue

            # As in File Explorer's command bar: the actions on the selection are icons with a tooltip, greyed out until
            # something is selected; "Clear Finished" keeps its text because it doesn't need a selection
            icon_name, label, callback = button_data
            is_bulk = callback == self.on_clear_finished  # pylint: disable=comparison-with-callable,no-member
            content = Gtk.Box(spacing=8)
            content.append(Gtk.Image(icon_name=icon_name))

            if is_bulk:
                content.append(Gtk.Label(label=label, use_underline=True))

            # The tooltip teaches the key, as in Windows ("Remove (Del)")
            shortcut = {self.on_remove_transfer: _("Del")}.get(callback)
            button = Gtk.Button(child=content, tooltip_text=None if is_bulk else sdlayout.with_shortcut(
                label.replace("_", ""), shortcut))
            if not is_bulk:
                # The standard Windows 11 button (soft fill and thin border), a step below the accent one and unlike the
                # selectors
                add_css_class(button, "flat")

            add_css_class(button, "sd-toolbar-button")
            button.connect("clicked", callback)

            if is_bulk:
                actions.append(self.sd_fold_button)

            if is_bulk and getattr(self, "sd_popup_menu_more_clear", None) is not None:
                more_button = Gtk.MenuButton(icon_name="sd-chevron-down-symbolic", tooltip_text=_("More ways to clear"))
                add_css_class(more_button, "sd-toolbar-button")
                self.sd_popup_menu_more_clear.set_menu_button(more_button)
                more_button.connect("notify::active", self._on_sd_clear_menu_opened)
                self.sd_clear_button = button
                actions.append(sdlayout.split_button(button, more_button))
            else:
                actions.append(button)

            if not is_bulk:
                self.sd_selection_buttons.append(button)

            if callback in (self.on_retry_transfer, self.on_abort_transfer):
                self.sd_state_buttons.append((button, callback))

        self.update_sd_fold_button()

        # The tooltips of this bar show above the buttons, not over the column titles
        for widget in (self.sd_fold_button, *self.sd_selection_buttons):
            if isinstance(widget, Gtk.Button):
                sdlayout.tooltip_above(widget)

        if getattr(self, "sd_popup_menu_more_clear", None) is not None:
            menu_button = self.sd_popup_menu_more_clear.menu_button if hasattr(
                self.sd_popup_menu_more_clear, "menu_button") else None

            if menu_button is not None:
                sdlayout.tooltip_above(menu_button)

        self.toolbar_end_content.append(actions)  # pylint: disable=no-member
        self.sd_toolbar_actions = actions
        self._create_history_button()
        # The icons that act on a selection are greyed out until something is selected
        self.sd_contextual = sdlayout.ContextualCommands(self.sd_selection_buttons)
        self.tree_view.selection.connect("selection-changed", self._on_sd_selection_changed)
        self._on_sd_selection_changed()

        # The old action bar at the bottom of the list
        self.container.get_last_child().set_visible(False)

        if self.type == "download":
            self.create_show_bar()

        self.create_undo_bar()

        self._ago_refreshed_at = time.monotonic()
        self.update_album_bar()
        self.sd_bar_timer_id = GLib.timeout_add_seconds(1, self.update_album_bar)

    # Clear and remove with Undo for about 6 seconds, and Ctrl+Z #

    UNDO_SECONDS = 6

    def create_undo_bar(self):

        # The line goes over the lower edge of the box, whose round corners cut it
        undo_box = Gtk.Overlay(overflow=Gtk.Overflow.HIDDEN)
        add_css_class(undo_box, "sd-undo-bar")

        content = Gtk.Box(spacing=12, margin_start=12, margin_end=6)
        self.sd_undo_label = Gtk.Label(hexpand=True, xalign=0, valign=Gtk.Align.CENTER)
        content.append(self.sd_undo_label)

        undo_button = Gtk.Button(label=_("_Undo"), use_underline=True, valign=Gtk.Align.CENTER)
        add_css_class(undo_button, "flat")
        add_css_class(undo_button, "sd-undo-button")
        undo_button.connect("clicked", self.on_undo_clear)
        content.append(undo_button)
        undo_box.set_child(content)

        self.sd_undo_line = CountdownLine()
        undo_box.add_overlay(self.sd_undo_line)

        # The 12 px below go on the bar, not on the revealer: on the revealer they'd stay when it's closed, and the list
        # would end 24 px above the status bar instead of 12 as in the other sections
        undo_box.set_margin_bottom(12)
        self.sd_undo_revealer = Gtk.Revealer(
            child=undo_box, reveal_child=False, margin_start=12, margin_end=12,
            transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        self.container.append(self.sd_undo_revealer)

        Accelerator("<Primary>z", self.container, self.on_undo_clear_accelerator)

        # Delete takes away the rows you see selected, also when the focus is elsewhere: on a chip you have just
        # clicked, or nowhere
        for accelerator in ("Delete", "KP_Delete"):
            Accelerator(accelerator, self.window.widget, self.on_window_delete_accelerator)

    def _get_core_transfers(self):
        return core.downloads.transfers if self.type == "download" else core.uploads.transfers

    def _commit_clear(self, transfers):
        """Really clear them, once "Undo" is no longer possible."""

        core_transfers = self._get_core_transfers()
        transfers = [transfer for transfer in transfers
                     if core_transfers.get(transfer.username + transfer.virtual_path) is transfer]

        if not transfers:
            return

        if self.type == "download":
            core.downloads.clear_downloads(downloads=transfers)
        else:
            core.uploads.clear_uploads(uploads=transfers)

    def clear_with_undo(self, transfers=None, statuses=None):
        """Clear transfers (all, of some statuses, or the given ones). They disappear
        from the list at once, and stay in Digsikah for a few seconds, for "Undo"."""

        if transfers is None:
            transfers = self._get_core_transfers().values()

        transfers = [transfer for transfer in transfers
                     if isinstance(transfer, Transfer) and (not statuses or transfer.status in statuses)]

        if not self.sd_albums or self.sd_undo_revealer is None:
            self._commit_clear(transfers)
            return

        # Only one Undo at a time: what was waiting is cleared now
        self.finish_pending_clear()

        if not transfers:
            return

        pending = set(transfers)
        hidden_rows = {transfer.iterator for transfer in transfers if transfer.iterator is not None}

        for album_iterator, album_transfers in self.paths.values():
            if album_transfers and all(transfer in pending for transfer in album_transfers):
                hidden_rows.add(album_iterator)

        self.sd_pending_clear = {transfer: transfer.status for transfer in transfers}

        if self.type == "download":
            core.downloads.downloads_being_cleared = pending

        self.tree_view.set_hidden_rows(hidden_rows)

        num_files = len(transfers)
        self.sd_undo_label.set_text(
            _("1 file removed") if num_files == 1 else _("%(num)s files removed") % {"num": humanize(num_files)})
        self.sd_undo_line.start(self.UNDO_SECONDS)
        self.sd_undo_revealer.set_reveal_child(True)
        self.sd_undo_timer_id = GLib.timeout_add(self.UNDO_SECONDS * 1000, self._on_undo_over)
        self.update_clear_button()

    def _on_undo_over(self):

        self.sd_undo_timer_id = None
        self.finish_pending_clear()
        return False

    def _stop_undo_timer(self):

        if self.sd_undo_timer_id is not None:
            GLib.source_remove(self.sd_undo_timer_id)
            self.sd_undo_timer_id = None

        if self.sd_undo_revealer is not None:
            self.sd_undo_line.stop()
            self.sd_undo_revealer.set_reveal_child(False)

    def _take_pending_clear(self):

        transfers = self.sd_pending_clear
        self.sd_pending_clear = None

        if self.type == "download":
            core.downloads.downloads_being_cleared = frozenset()

        return transfers

    def finish_pending_clear(self):

        self._stop_undo_timer()
        transfers = self._take_pending_clear()

        if transfers:
            self._commit_clear(transfers)
            self.tree_view.set_hidden_rows(())

    WAITING_OR_MOVING_STATUSES = {
        TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED,
        TransferStatus.GETTING_STATUS, TransferStatus.TRANSFERRING
    }

    def _keep_requested_again(self, transfer):
        """Someone asks again for a file that was over when you took it off the list, while "Undo" is still there: it's
        a new upload, so it comes back and isn't cleared (that would stop it)."""

        if (self.type != "upload" or not self.sd_pending_clear or transfer not in self.sd_pending_clear
                or transfer.status not in self.WAITING_OR_MOVING_STATUSES
                or self.sd_pending_clear[transfer] in self.WAITING_OR_MOVING_STATUSES):
            return

        del self.sd_pending_clear[transfer]
        self._show_hidden_row(transfer)

    def _show_hidden_row(self, transfer):
        """A row hidden while "Undo" is there, and its album's, are seen again."""

        rows = {transfer.iterator}
        album = self.paths.get(transfer.username + self.get_transfer_folder_path(transfer))

        if album is not None:
            rows.add(album[0])

        if not self.tree_view.hidden_rows.isdisjoint(rows):
            self.tree_view.set_hidden_rows(self.tree_view.hidden_rows - rows)

    def on_undo_clear(self, *_args):

        if self.sd_pending_clear is None:
            return False

        self._stop_undo_timer()
        self._take_pending_clear()
        self.tree_view.set_hidden_rows(())
        self.update_clear_button()
        return True

    def on_undo_clear_accelerator(self, *_args):
        """Ctrl+Z: bring back what was just cleared."""
        return self.on_undo_clear()

    # "Show: All / Incomplete Albums" and the search field #

    def create_show_bar(self):

        # The filters go in the top bar, after "Downloads | Uploads", and the search field before the buttons: one line
        # less
        show_bar = Gtk.Box(spacing=8, margin_start=12, valign=Gtk.Align.CENTER)
        add_css_class(show_bar, "sd-show-bar")
        separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        add_css_class(separator, "sd-bar-sep")
        show_bar.append(separator)

        group = None

        for show_id in ("all", "incomplete"):
            chip = Gtk.ToggleButton(valign=Gtk.Align.CENTER, active=(show_id == "all"))
            add_css_class(chip, "sd-chip")
            add_css_class(chip, "sd-view-chip")  # picks a view, so neutral, not accent

            if group is None:
                group = chip
            else:
                chip.set_group(group)

            chip.connect("toggled", self.on_show_chip_toggled, show_id)
            show_bar.append(chip)
            self.sd_show_chips[show_id] = chip

        self.sd_search_entry = Gtk.SearchEntry(
            placeholder_text=_("Search downloads"), width_chars=22, valign=Gtk.Align.CENTER)
        add_css_class(self.sd_search_entry, "sd-show-search")
        self.sd_search_entry.connect("search-changed", self.on_show_search_changed)
        self.sd_search_entry.connect("stop-search", self.on_show_search_escape)
        focus_controller = Gtk.EventControllerFocus()
        focus_controller.connect("leave", self.on_show_search_left)
        self.sd_search_entry.add_controller(focus_controller)

        search_overlay = Gtk.Overlay(child=self.sd_search_entry, valign=Gtk.Align.CENTER, margin_end=8)
        # No tooltip: it would only say the placeholder again. Ctrl+F is in Help
        sdkeyboard.set_name(self.sd_search_entry, _("Search downloads"))
        Accelerator("<Primary>f", self.container, self.on_show_search_accelerator)

        self.sd_show_bar = show_bar
        # Only while you search: Ctrl+F brings it
        self.sd_is_searching = False
        self.sd_search_overlay = search_overlay
        self._create_no_match_state()
        self.toolbar_start_content.append(show_bar)  # pylint: disable=no-member
        self.toolbar_end_content.prepend(search_overlay)  # pylint: disable=no-member
        self.update_show_chips()

    def _create_no_match_state(self):
        """Over the empty list, when nothing in it matches what you search."""

        self.sd_no_match_state = StateView(is_large=True)
        self.sd_no_match_state.widget.set_visible(False)
        parent = self.tree_container.get_parent()
        parent.remove(self.tree_container)
        overlay = Gtk.Overlay(child=self.tree_container, hexpand=True, vexpand=True)
        overlay.add_overlay(self.sd_no_match_state.widget)
        parent.append(overlay)

    def update_no_match_state(self):

        search_text = self.sd_search_entry.get_text().strip()
        is_visible = bool(search_text and self.paths) and not any(
            self.is_album_shown(iterator) for iterator, _children in self.paths.values())

        if is_visible:
            self.sd_no_match_state.show_empty(_("Nothing in Downloads matches “%s”") % search_text)

        self.sd_no_match_state.widget.set_visible(is_visible)

    @staticmethod
    def get_database():

        souldigger = getattr(core, "souldigger", None)

        if souldigger is not None and souldigger.db is not None and souldigger.db.is_open:
            return souldigger.db

        return None

    def get_album_transfers(self, row):
        """The file transfers of an album row."""

        transfer = self.tree_view.get_row_value(row, "transfer_data")

        if isinstance(transfer, Transfer) or transfer is None:
            return []

        album = self.paths.get(transfer.username + transfer.folder_path)
        return album[1] if album else []

    @staticmethod
    def is_album_incomplete(transfers):
        return Transfers._count_missing(transfers) > 0

    @staticmethod
    def _count_missing(transfers):
        """Files that won't arrive by themselves: they failed, or the other user
        doesn't share them any more. Files that are paused, queued or waiting for
        the user to come back are still on their way, and the ones your filters skip aren't
        missed."""

        on_their_way = {
            TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED,
            TransferStatus.GETTING_STATUS, TransferStatus.TRANSFERRING, TransferStatus.PAUSED,
            TransferStatus.USER_LOGGED_OFF, TransferStatus.FINISHED, TransferStatus.FILTERED
        }
        return sum(1 for transfer in transfers if transfer.status not in on_their_way)

    def is_album_shown(self, row):

        transfers = self.get_album_transfers(row)

        if not transfers:
            # Rows that aren't albums (e.g. while switching modes)
            return True

        if self.sd_show == "incomplete" and not self.is_album_incomplete(transfers):
            return False

        # Without case or accents, as every search of the program
        search_text = fold(self.sd_search_entry.get_text().strip())[0] if self.sd_search_entry else ""

        if search_text:
            transfer = self.tree_view.get_row_value(row, "transfer_data")
            haystack = fold(" ".join(
                [transfer.username, transfer.folder_path]
                + [file_transfer.virtual_path.rpartition("\\")[2] for file_transfer in transfers]))[0]

            if not all(word in haystack for word in search_text.split()):
                return False

        return True

    def _update_find_missing_column(self, visible):
        """The "Find Missing" column takes 170 px: only while some album has files missing, so the album titles have
        room the rest of the time. Uploads, where it's always empty, follows Downloads: the other columns are in the
        same place in both."""

        if self.type == "upload":
            visible = bool(self.window.downloads.sd_find_missing_visible)

        elif getattr(self.window, "uploads", None) is not None:
            self.window.uploads._update_find_missing_column(visible)  # pylint: disable=protected-access

        columns = self.tree_view.widget.get_columns()

        for index in range(columns.get_n_items()):
            column = columns.get_item(index)

            if column.get_id() == "find_missing":
                column.set_visible(visible)
                return

    def _get_album_rows(self):
        """The albums of the list, without the ones you have just taken off it."""
        return [iterator for iterator, _children in self.paths.values() if iterator not in self.tree_view.hidden_rows]

    def update_show_chips(self):

        if not self.sd_show_chips:
            return

        albums = [self.get_album_transfers(iterator) for iterator in self._get_album_rows()]
        incomplete = frozenset(id(transfers) for transfers in albums if self.is_album_incomplete(transfers))

        if incomplete != self.sd_incomplete and self.sd_show == "incomplete":
            # Albums come and go from this view as their files finish or fail
            self.tree_view.refilter()

        if self.sd_show != "all" and len(albums) != self.sd_num_albums:
            # A new album: is it one to show?
            self.tree_view.refilter()

        if bool(incomplete) != self.sd_find_missing_visible:
            self.sd_find_missing_visible = bool(incomplete)
            self._update_find_missing_column(bool(incomplete))

        self.sd_incomplete = incomplete
        self.sd_num_albums = len(albums)
        self.update_no_match_state()
        counts = {
            "all": len(albums),
            "incomplete": len(incomplete)
        }
        labels = {"all": _("All"), "incomplete": _("Incomplete albums")}

        for show_id, chip in self.sd_show_chips.items():
            text = f"{labels[show_id]}  {humanize(counts[show_id])}"

            if chip.get_label() != text:
                chip.set_label(text)

            if show_id == "incomplete":
                # No "Incomplete albums 0"; it stays while it's the view you chose
                chip.set_visible(bool(counts[show_id]) or chip.get_active())

        # "All" alone, without "Incomplete albums" beside it, picks nothing: the row of filters only shows when there
        # are two to choose from
        self.sd_show_bar.set_visible(self.sd_show_chips["incomplete"].get_visible())

    def on_show_chip_toggled(self, chip, show_id):

        if not chip.get_active():
            return

        self.sd_show = show_id
        self._update_root_filter()
        self.update_no_match_state()

    def _update_root_filter(self):

        search_text = self.sd_search_entry.get_text().strip() if self.sd_search_entry else ""
        self.tree_view.set_root_filter(self.is_album_shown if search_text or self.sd_show != "all" else None)

    def on_show_search_changed(self, *_args):
        self._update_root_filter()
        self.update_no_match_state()

    def on_show_search_accelerator(self, *_args):
        """Ctrl+F: search the downloads."""

        if not self.paths:
            # There's nothing to search
            return False

        self.sd_is_searching = True
        self.update_toolbar_visibility()
        self.sd_search_entry.grab_focus()
        return True

    def on_show_search_escape(self, *_args):
        """Esc empties the field and, once it's empty, puts it away."""

        if not sdkeyboard.clear_text(self.sd_search_entry):
            self.tree_view.grab_focus()
            self._close_show_search()

    def on_show_search_left(self, *_args):
        """An empty field goes away on its own; with something written it stays, as it says why the list is shorter."""

        if self.sd_is_searching and not self.sd_search_entry.get_text():
            GLib.idle_add(self._close_show_search)

    def _close_show_search(self):

        if not self.sd_search_entry.get_text():
            self.sd_is_searching = False
            self.update_toolbar_visibility()

    def get_find_missing_button(self, _view, row):
        """Album rows with missing files: "Find Missing". Only downloads (in Uploads the column stays empty)."""

        if self.type != "download":
            return "", None

        transfers = self.get_album_transfers(row)

        if not transfers:
            return "", None

        if self._count_missing(transfers):
            # Neutral button with a magnifier
            return _("Find missing"), "sd-row-neutral", "sd-search-symbolic"

        return "", None

    def _get_sd_more_button(self, _view, row):
        """The ··· at the end of each album row."""

        if not self.get_album_transfers(row):
            return "", None

        return "", "sd-row-more", "sd-more-symbolic"

    def _on_sd_more_clicked(self, view, row, button):

        view.unselect_all_rows()
        view.select_row(row, expand_rows=False, should_scroll=False)

        self.popup_menu.popup_from_button(button)

    def find_missing(self, transfers):
        """Find Missing: who else has the album, as "Find another source". Only downloads have it."""

        if transfers:
            self.switch_source(transfers)

    def search_album(self, folder_path, transfers):
        """Downloads search the album again; uploads don't."""

    def switch_source(self, transfers):
        """Find another source: downloads open "Switch source"; uploads don't."""

    def on_find_missing_clicked(self, _view, row):

        transfers = self.get_album_transfers(row)

        if self._count_missing(transfers):
            self.find_missing(transfers)

    def _is_any_album_open(self):
        return any(self.tree_view.is_row_expanded(iterator) for iterator, _children in self.paths.values())

    def update_sd_fold_button(self):

        button = getattr(self, "sd_fold_button", None)

        if button is None:
            return

        # Nothing to fold while the list is empty (searching, no results): greyed out, in its place
        has_rows = self.tree_view.root_store.get_n_items() > 0

        if button.get_sensitive() != has_rows:
            button.set_sensitive(has_rows)

        is_open = self._is_any_album_open()
        icon_name = "sd-collapse-all-symbolic" if is_open else "sd-expand-all-symbolic"
        label = _("Collapse all") if is_open else _("Expand all")

        if button.get_icon_name() != icon_name:
            button.set_icon_name(icon_name)

        if button.get_tooltip_text() != label:
            button.set_tooltip_text(label)

    def on_sd_fold_all(self, *_args):

        if self._is_any_album_open():
            self.tree_view.collapse_all_rows()
        else:
            self.tree_view.expand_all_rows()

        self.update_sd_fold_button()

    def _on_sd_selection_changed(self, *_args):

        num_selected = self.tree_view.get_num_selected_rows()
        self.sd_contextual.update(num_selected)

        if not num_selected or not getattr(self, "sd_state_buttons", None):
            return

        # Resume, Pause and Try again are greyed out when they would do nothing, for example on a finished file, as in
        # the menu
        self.select_transfers()
        statuses = {transfer.status for transfer in self.selected_transfers}
        finished = {TransferStatus.FINISHED, TransferStatus.FILTERED}
        running = {TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED,
                   TransferStatus.GETTING_STATUS, TransferStatus.TRANSFERRING}

        for button, callback in self.sd_state_buttons:
            if callback == self.on_abort_transfer:  # pylint: disable=comparison-with-callable
                button.set_sensitive(bool(statuses & running))
            else:
                button.set_sensitive(bool(statuses - running - finished))

    def _create_history_button(self):
        """"History", always in sight at the right end of the bar, as "Wishes" in Search: what isn't in the list any
        more is there. It isn't an action on the list, so a line sets it apart from them, and it stays when the list is
        empty."""

        self.sd_history_separator = Gtk.Separator(
            orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, margin_start=2, visible=False)
        add_css_class(self.sd_history_separator, "sd-bar-sep")

        self.sd_history_label = Gtk.Label(label=_("History"))
        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name="sd-history-symbolic"))
        content.append(self.sd_history_label)
        self.sd_history_button = Gtk.Button(child=content, valign=Gtk.Align.CENTER)
        add_css_class(self.sd_history_button, "sd-toolbar-button")
        sdkeyboard.set_name(self.sd_history_button, _("History"))
        self.sd_history_button.connect("clicked", self._on_sd_show_history)
        sdlayout.tooltip_above(self.sd_history_button)

        # In a box of its own: the window takes the edge off the buttons that are straight in a bar
        box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        box.append(self.sd_history_separator)
        box.append(self.sd_history_button)
        self.toolbar_end_content.append(box)  # pylint: disable=no-member
        sdlayout.connect_compact(self._update_history_text)
        self._update_history_text(sdlayout.is_compact())

    def _update_history_text(self, is_compact):
        """In a narrow window only the icon, with its name in the tooltip, as the tabs at the top."""

        self.sd_history_label.set_visible(not is_compact)
        self.sd_history_button.set_tooltip_text(_("History") if is_compact else None)

    def _on_sd_show_history(self, *_args):
        self.window.sd_users.show_transfer_history("down" if self.type == "download" else "up")

    def update_toolbar_visibility(self):
        """An empty list has no actions and no search field, only its card and the way to History."""

        has_albums = bool(self.paths)

        if self.sd_toolbar_actions is not None:
            self.sd_toolbar_actions.set_visible(has_albums)

        if self.sd_history_separator is not None:
            self.sd_history_separator.set_visible(has_albums)

        if self.sd_search_overlay is not None:
            self.sd_search_overlay.set_visible(has_albums and self.sd_is_searching)

    def update_album_bar(self):

        if self.sd_toolbar_actions is None:
            return False

        # Also while the page isn't shown: otherwise what doesn't belong there is seen for a moment when it opens
        self.update_toolbar_visibility()

        if self.window.current_page_id != self.transfer_page.id:
            return True

        self.update_sd_fold_button()
        self.update_clear_button()
        self.update_show_chips()
        self._refresh_finished_ago()
        return True

    def _refresh_finished_ago(self):
        """The text "Finished · 5 minutes ago" is worked out when a row is drawn, and a row is only drawn again when
        it changes, so an album row could say "just now" while its file, drawn later, said "22 minutes ago". Every
        30 seconds the rows on screen are drawn again."""

        now = time.monotonic()

        if now - self._ago_refreshed_at < 30:
            return

        self._ago_refreshed_at = now

        for row in list(self.tree_view.iterators.values()):
            cells = getattr(row, "cells", None)

            if not cells:
                continue

            if getattr(self.tree_view.get_row_value(row, "transfer_data"), "status", None) != TransferStatus.FINISHED:
                continue

            for cell in list(cells):
                if getattr(cell, "column_id", None) == "status":
                    cell.update()

    def destroy(self):

        # What Undo was still keeping is cleared for real
        self.finish_pending_clear()

        if self.sd_bar_timer_id is not None:
            GLib.source_remove(self.sd_bar_timer_id)
            self.sd_bar_timer_id = None

        self.clear_model()
        self.tree_view.destroy()
        self.popup_menu.destroy()
        self.popup_menu_users.destroy()
        self.popup_menu_clear.destroy()
        self.popup_menu_copy_search.destroy()

        self.__dict__.clear()

    def on_focus(self, *_args):

        self._update_changed_transfers()
        self.window.notebook.remove_tab_changed(self.transfer_page)

        if self.container.get_parent().get_visible():
            self.tree_view.grab_focus()
            return True

        return False

    def init_transfers(self, transfer_list):

        self.transfer_list = transfer_list

        for transfer in transfer_list:
            # Tab highlights are only used when transfers are appended, but we
            # won't create a transfer row until the tab is active. To prevent
            # spurious highlights when a previously added transfer changes, but
            # the tab wasn't activated yet (iterator is None), mark the iterator
            # as pending.
            transfer.iterator = self.PENDING_ITERATOR_REBUILD

        self.container.get_parent().set_visible(bool(transfer_list))

    def select_transfers(self):

        self.selected_transfers.clear()
        self.selected_users.clear()

        for iterator in self.tree_view.get_selected_rows():
            transfer = self.tree_view.get_row_value(iterator, "transfer_data")
            self.select_transfer(transfer, select_user=True)

    def select_child_transfers(self, transfer):

        if not isinstance(transfer, TransferParent):
            return

        username = transfer.username
        folder_path = self.get_transfer_folder_path(transfer)

        if folder_path is not None:
            user_folder_path = username + folder_path
            row_data = self.paths[user_folder_path]
        else:
            row_data = self.users[username]

        _row_iter, child_transfers = row_data

        for i_transfer in child_transfers:
            self.select_transfer(i_transfer)

    def select_transfer(self, transfer, select_user=False):

        if isinstance(transfer, Transfer) and transfer not in self.selected_transfers:
            self.selected_transfers[transfer] = None

        if select_user and transfer.username not in self.selected_users:
            self.selected_users[transfer.username] = None

        self.select_child_transfers(transfer)

    def on_search_filename(self, *_args):

        transfer = next(iter(self.selected_transfers), None)

        if not transfer:
            return

        _folder_path, _separator, basename = transfer.virtual_path.rpartition("\\")
        basename_no_extension, _extension = os.path.splitext(basename)

        self.window.search.search_combobox.set_text(basename_no_extension)
        self.window.change_main_page(self.window.search_page)

    def on_search_folder_name(self, *_args):

        transfer = next(iter(self.selected_transfers), None)

        if not transfer:
            return

        folder_path, _separator, _basename = transfer.virtual_path.rpartition("\\")
        folder_name = folder_path.rpartition("\\")[-1]

        self.window.search.search_combobox.set_text(folder_name)
        self.window.change_main_page(self.window.search_page)

    def get_status_text(self, transfer, status):

        if self.type == "download" and status == TransferStatus.QUEUED:
            # Rejected because their queue is full: back to the queue by itself
            username = transfer.username

            if transfer.virtual_path in core.downloads.failed_users.get(username, {}):
                retry_time = core.downloads.get_queue_full_retry_time(username)

                if retry_time is not None:
                    return _("Queue full · back at %s") % format_clock(retry_time)

        if self.type == "download" and status == TransferStatus.FINISHED and core.filechecker is not None:
            # Result of checking the file
            result = core.filechecker.get_result(transfer.username, transfer.virtual_path)

            # Only a problem is said here, in words. What is fine has a ✓ beside its quality
            if result == "suspect":
                return _("Suspicious FLAC")

            if result == "broken":
                return _("Broken file")

        if self._is_refused_by_lock(transfer):
            return _("Locked")

        if self.type == "upload" and status in {TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED}:
            return self.translate_status(TransferStatus.QUEUED) + " · " + self.get_upload_priority_text(transfer)

        return self.translate_status(status)

    @staticmethod
    def get_upload_priority_text(transfer):
        """Why someone goes ahead in your queue, said inside Status (no column of its own, so it isn't said twice):
        "Soulseek privileges" or "group vinyl friends"."""

        if transfer.status == TransferStatus.QUEUED_PRIVILEGED or transfer.username in core.users.privileged:
            return _("Soulseek privileges")

        database = core.souldigger.db if core.souldigger is not None else None
        group_names = []

        if database is not None and database.is_open:
            group_ids = set(database.get_user_groups(transfer.username))
            group_names = [row["name"] for row in database.get_groups() if row["id"] in group_ids]

        if not group_names:
            return _("ahead in the queue")

        if len(group_names) == 1:
            return _("group %s") % group_names[0]

        return _("groups %s") % ", ".join(group_names)

    def get_status_markup(self, view, row):
        """Status in colour when the check found something. Then it says only that: when it finished matters less."""

        text = escape_markup(view.get_row_value(row, "status") or "", quote=False)
        transfer = view.get_row_value(row, "transfer_data")

        check_text = self._get_checking_text(view, row)

        if check_text:
            return escape_markup(check_text, quote=False)

        problem, num_files = self._get_check_problem(view, row)

        if problem is not None:
            if not isinstance(transfer, Transfer) and len(self.get_album_transfers(row)) > 1:
                text = sdflaccheck.get_problem_text(problem, num_files)
            else:
                text = _("Suspicious FLAC") if problem == "suspect" else _("Broken file")

            color = get_souldigger_semantic_color("warn" if problem == "suspect" else "red")
            return f"<span foreground='{color}'>{escape_markup(text, quote=False)}</span>"

        if self.sd_albums:
            # "Finished · 9 hours ago" here, not under the Speed title
            finished_ago = self._get_finished_ago(view, row)

            if finished_ago:
                text = f"{text} · {escape_markup(finished_ago, quote=False)}"

        if self._is_failed_transfer(transfer):
            return f"<span foreground='{get_souldigger_semantic_color('red')}'>{text}</span>"

        return text

    def _get_checking_text(self, view, row):
        """While the FLACs chosen in the menu are checked: "5 of 12 checked" on the album, and "Checking…" on the song
        it's at."""

        if not self.sd_waiting_checks:
            return ""

        transfer = view.get_row_value(row, "transfer_data")

        if isinstance(transfer, Transfer):
            is_current = core.filechecker.get_current_download() == transfer.username + transfer.virtual_path
            return _("Checking…") if is_current else ""

        flacs = [transfer_i.username + transfer_i.virtual_path for transfer_i in self.get_album_transfers(row)
                 if transfer_i.status == TransferStatus.FINISHED and is_flac(transfer_i.virtual_path)]
        num_waiting = sum(download in self.sd_waiting_checks for download in flacs)

        if not num_waiting:
            return ""

        if len(flacs) == 1:
            return _("Checking…")

        return _("%(finished)s of %(total)s checked") % {
            "finished": humanize(len(flacs) - num_waiting), "total": humanize(len(flacs))}

    def _get_check_results(self, view, row):
        """What the check said of a finished download, or of every FLAC and every problem of a finished album:
        [(is it a FLAC?, result)]."""

        transfer = view.get_row_value(row, "transfer_data")

        if self.type != "download" or core.filechecker is None or (
                getattr(transfer, "status", None) != TransferStatus.FINISHED):
            return []

        transfers = [transfer] if isinstance(transfer, Transfer) else self.get_album_transfers(row)
        return [
            (is_flac(transfer_i.virtual_path),
             core.filechecker.get_result(transfer_i.username, transfer_i.virtual_path))
            for transfer_i in transfers if transfer_i.status == TransferStatus.FINISHED
        ]

    def _get_check_problem(self, view, row):
        """("broken" or "suspect", how many files), the worst first, or (None, 0)."""

        results = [result for _is_flac_file, result in self._get_check_results(view, row)]

        for problem in ("broken", "suspect"):
            if problem in results:
                return problem, results.count(problem)

        return None, 0

    def _get_checked_mark(self, view, row):
        return sdflaccheck.get_checked_mark([
            result for is_flac_file, result in self._get_check_results(view, row) if is_flac_file])

    def _get_checked_icon(self, view, row):
        """Beside the quality, a ✓ when the check found nothing wrong, or a ? without a clear answer. On an album, when
        all its FLACs have been checked."""

        checked_mark = self._get_checked_mark(view, row)

        if checked_mark is None:
            return None, None, None

        icon_name, label, _tooltip = checked_mark
        return icon_name, "sd-cell-checked", label

    def update_checked_rows(self, transfer):
        """The ✓ or ? of a song and of its album, which aren't a value of the row."""

        if self.tree_view is None or not self.transfer_list:
            return

        album = self.paths.get(transfer.username + self.get_transfer_folder_path(transfer))

        for iterator in (transfer.iterator, album[0] if album else None):
            if iterator is not None and iterator not in self.PENDING_ITERATORS:
                self.tree_view.update_row_cells(iterator)

    def translate_status(self, status):

        translated_status = self.STATUSES.get(status)

        if translated_status:
            return translated_status

        from pynicotine.gtkgui.sdstatus import describe_refusal  # pylint: disable=import-outside-toplevel
        return describe_refusal(status) or status

    def update_limits(self):
        """Underline status bar bandwidth labels when alternative speed limits
        are active."""

        if config.sections["transfers"][f"use_{self.type}_speed_limit"] == "alternative":
            add_css_class(self.status_label, "underline")
            return

        remove_css_class(self.status_label, "underline")

    STATUS_SPEED_WIDTH_CHARS = 8

    def _set_status_active(self, is_active):
        """The speed in the status bar stands out while something is moving.

        It then has room for the longest speed ("1023 kB/s"), so that the arrow stays where it is when the number
        changes. At rest, only as wide as its text. In both cases it ends at the right margin."""

        content = self.status_label.get_parent()
        self.status_label.set_width_chars(self.STATUS_SPEED_WIDTH_CHARS if is_active else -1)
        self.status_label.set_xalign(1)

        if is_active:
            add_css_class(content, "sd-moving")
        else:
            remove_css_class(content, "sd-moving")

    def update_num_users_files(self):
        self.user_counter.set_text(humanize(len(self.users)))
        self.file_counter.set_text(humanize(len(self.transfer_list)))

    def update_model(self, transfer=None, update_parent=True):

        if transfer is not None and self.sd_pending_clear:
            self._keep_requested_again(transfer)

        if self.window.current_page_id != self.transfer_page.id:
            if transfer is not None and transfer.iterator is None:
                self.window.notebook.request_tab_changed(self.transfer_page)
                transfer.iterator = self.PENDING_ITERATOR_ADD

            # No need to do unnecessary work if transfers are not visible
            self.sd_changed_transfers.update(self.transfer_list if transfer is None else (transfer,))
            return

        has_disabled_sorting = False
        has_selected_parent = False
        update_counters = False
        is_following_end = self.sd_albums and self.tree_view.is_following_end()
        use_reverse_file_path = config.sections["ui"]["reverse_file_paths"]

        if transfer is not None:
            update_counters = self.update_specific(transfer, use_reverse_file_path=use_reverse_file_path)

        elif self.transfer_list:
            self._expect_new_rows()

            for transfer_i in self.transfer_list:
                select_parent = not has_selected_parent and self._is_asked_for_by_you(transfer_i)
                row_added = self.update_specific(transfer_i, select_parent, use_reverse_file_path)

                if select_parent:
                    has_selected_parent = True

                if not row_added:
                    continue

                update_counters = True

                if not has_disabled_sorting and not self.initialized:
                    # Optimization: disable sorting while adding rows
                    self.tree_view.freeze()
                    has_disabled_sorting = True

        if update_parent:
            self.update_parent_rows(transfer)

        if update_counters:
            self.update_num_users_files()

        if has_disabled_sorting:
            self.tree_view.unfreeze()

        if has_selected_parent and is_following_end:
            self.tree_view.scroll_to_end()

        if not self.initialized:
            self.update_expand_state()
            self.initialized = True

        if transfer is None:
            # The page has just opened: its bar goes with its list, without waiting for the timer
            self.update_album_bar()

        self.tree_view.redraw()

    def _is_asked_for_by_you(self, transfer):
        """A download added from another page is shown and selected when you open Downloads. An upload isn't: someone
        else asked for it, and the list would move from where you left it."""

        return self.type == "download" and transfer.iterator == self.PENDING_ITERATOR_ADD

    def _expect_new_rows(self):
        self.tree_view.expect_new_rows(sum(
            1 for transfer in self.transfer_list
            if transfer.iterator is None or transfer.iterator in self.PENDING_ITERATORS))

    def _update_changed_transfers(self):
        """The page is on screen again: only the rows of what changed in the meantime."""

        changed_transfers, self.sd_changed_transfers = self.sd_changed_transfers, set()

        if not self.initialized:
            self.update_model()
            return

        is_following_end = self.sd_albums and self.tree_view.is_following_end()
        self._expect_new_rows()
        has_selected_parent = False

        for transfer in self.transfer_list:
            is_new = not transfer.iterator or transfer.iterator in self.PENDING_ITERATORS

            if not is_new and transfer not in changed_transfers:
                continue

            select_parent = not has_selected_parent and self._is_asked_for_by_you(transfer)
            has_selected_parent = has_selected_parent or select_parent
            self.update_specific(transfer, select_parent, config.sections["ui"]["reverse_file_paths"])
            self.update_parent_rows(transfer)

        self._update_pending_parent_rows()
        self.update_num_users_files()
        self.update_album_bar()

        if has_selected_parent and is_following_end:
            self.tree_view.scroll_to_end()

    def _update_pending_parent_rows(self):

        for user_folder_path in self.pending_folder_rows:
            if user_folder_path not in self.paths:
                continue

            user_folder_path_iter, user_folder_path_child_transfers = self.paths[user_folder_path]
            self.update_parent_row(
                user_folder_path_iter, user_folder_path_child_transfers, user_folder_path=user_folder_path)

        for username in self.pending_user_rows:
            if username not in self.users:
                continue

            user_iter, user_child_transfers = self.users[username]

            if user_iter is None:
                # Album rows: there is no user row to update
                if not user_child_transfers and self.sd_albums:
                    del self.users[username]
                continue

            self.update_parent_row(user_iter, user_child_transfers, username=username)

        self.pending_folder_rows.clear()
        self.pending_user_rows.clear()

    def update_parent_rows(self, transfer=None):

        if self.grouping_mode == "ungrouped":
            return

        if transfer is not None:
            username = transfer.username

            if self.paths:
                user_folder_path = username + self.get_transfer_folder_path(transfer)
                self.pending_folder_rows.add(user_folder_path)

            self.pending_user_rows.add(username)
            return

        if self.paths:
            for user_folder_path, (user_folder_path_iter, child_transfers) in self.paths.copy().items():
                self.update_parent_row(user_folder_path_iter, child_transfers, user_folder_path=user_folder_path)

        for username, (user_iter, child_transfers) in self.users.copy().items():
            if user_iter is None:
                # Album rows: there is no user row to update
                if not child_transfers and self.sd_albums:
                    del self.users[username]
                continue

            self.update_parent_row(user_iter, child_transfers, username=username)

    def get_quality_text(self, transfer):

        if not isinstance(transfer, Transfer):
            return ""

        return format_quality(transfer.virtual_path.rpartition("\\")[2], self._get_attributes(transfer))

    @staticmethod
    def get_album_markup(username, folder_path, quality, num_files=None, single_file_path=None):
        """Album row: the title ("Artist — Album") in normal weight, then in grey the user, the number of files (a
        folded album says how many it has) and the quality."""

        from pynicotine.gtkgui.sdprofile import is_artist_name  # pylint: disable=import-outside-toplevel

        artist, album, disc = split_album_folder(folder_path)
        title = join_album_title(artist, album, disc)

        if single_file_path and not artist and not disc and is_artist_name(album):
            # One song taken from the top of an artist's folder, not from an album: the row says the song, "Artist —
            # Title", from its name
            song = os.path.splitext(single_file_path.rpartition("\\")[2])[0]
            song = TRACK_NUMBER_PATTERN.sub("", song).strip() or song

            if " - " in song:
                song_artist, _separator, song_title = song.partition(" - ")
                title = f"{song_artist.strip()} — {song_title.strip()}"
            else:
                title = f"{title} — {song}"

        num_files_text = (ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}
                          if num_files else None)
        details = "   ·   ".join(part for part in (username, num_files_text, quality) if part)
        return (f"{escape_markup(title, quote=False)}"
                f"    {DETAILS_SPAN}{escape_markup(details, quote=False)}</span>")

    @staticmethod
    def get_single_file_markup(username_text, folder_path, file_transfer):
        """A folder with one song: the song's name, then the user and the folder it comes from in grey."""

        basename = file_transfer.virtual_path.rpartition("\\")[-1]
        folder_parts = [part for part in folder_path.split("\\") if part]
        folder_name = folder_parts[-1] if folder_parts else ""

        if len(folder_parts) >= 2 and DISC_FOLDER_PATTERN.match(folder_name):
            # "from the folder The Wall\CD2", not "CD2" alone
            folder_name = "\\".join(folder_parts[-2:])
        details = "   ·   ".join(part for part in (
            username_text, _("from the folder %s") % folder_name if folder_name else None) if part)
        return (f"{escape_markup(basename, quote=False)}"
                f"    {DETAILS_SPAN}{escape_markup(details, quote=False)}</span>")

    def get_album_status(self, child_transfers, speed, total_size, current_byte_offset):
        """Album row status, as "2 of 18 · 19 % · about 9 min left"."""

        # What your filters skip isn't part of the album
        child_transfers = [transfer for transfer in child_transfers
                           if transfer.status != TransferStatus.FILTERED]

        if not child_transfers:
            return self.translate_status(TransferStatus.FILTERED)

        num_files = len(child_transfers)
        num_finished = sum(1 for transfer in child_transfers if transfer.status == TransferStatus.FINISHED)
        num_missing = self._count_missing(child_transfers) if self.type == "download" else 0

        if num_finished == num_files:
            # "1 of 1 · 100 %" would repeat "Finished"
            return self.translate_status(TransferStatus.FINISHED)

        if all(transfer.status == TransferStatus.FINISHED or self._is_refused_by_lock(transfer)
               for transfer in child_transfers):
            return _("%(finished)s of %(total)s · locked") % {"finished": num_finished, "total": num_files}

        if num_missing:
            # "9 of 11 · 2 missing" and the "Find Missing" button
            return _("%(finished)s of %(total)s · %(missing)s missing") % {
                "finished": num_finished, "total": num_files, "missing": num_missing}

        left_statuses = {transfer.status for transfer in child_transfers} - {TransferStatus.FINISHED}

        if left_statuses == {TransferStatus.PAUSED}:
            # A folded album also says why it isn't moving
            return _("%(finished)s of %(total)s · paused") % {"finished": num_finished, "total": num_files}

        if self.type == "upload" and left_statuses.isdisjoint(self.WAITING_OR_MOVING_STATUSES):
            return _("%(finished)s of %(total)s · stopped") % {"finished": num_finished, "total": num_files}

        if left_statuses == {TransferStatus.USER_LOGGED_OFF}:
            return _("%(finished)s of %(total)s · offline") % {"finished": num_finished, "total": num_files}

        text = _("%(finished)s of %(total)s · %(percent)s") % {
            "finished": num_finished,
            "total": num_files,
            "percent": human_percent(self.get_percent(current_byte_offset, total_size))
        }

        if speed > 0 and total_size > current_byte_offset:
            left = (total_size - current_byte_offset) / speed
            # "2 of 5 · 46 % · 9 min", short so the time left isn't the part the column cuts off
            text += " · " + self.get_short_time_left(left)

        elif self.type == "upload":
            # A waiting album also says why it goes ahead in your queue
            ahead = next((transfer for transfer in child_transfers if transfer.status in {
                TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED}), None)

            if ahead is not None:
                text += " · " + self.get_upload_priority_text(ahead)

        return text

    @staticmethod
    def get_short_time_left(seconds):
        """The time an album still needs ("9 min", "1 h 5 min"), rounded up to the minute."""

        minutes = max(1, -(-int(seconds) // 60))

        if minutes < 60:
            return _("%s min") % minutes

        hours, minutes = divmod(minutes, 60)

        if not minutes:
            return _("%s h") % hours

        return _("%(hours)s h %(minutes)s min") % {"hours": hours, "minutes": minutes}

    @staticmethod
    def get_hqueue_position(queue_position):
        return humanize(queue_position) if queue_position > 0 else ""

    @staticmethod
    def get_hsize(current_byte_offset, size):

        if current_byte_offset >= size:
            return human_size(size)

        return f"{human_size(current_byte_offset)} / {human_size(size)}"

    def get_size_text(self, current_byte_offset, size):
        # Only the size of the file; the progress is in its own column
        return human_size(size) if self.sd_albums else self.get_hsize(current_byte_offset, size)

    @staticmethod
    def get_hspeed(speed):
        return human_speed(speed) if speed > 0 else ""

    @staticmethod
    def get_helapsed(elapsed):
        return human_length(elapsed) if elapsed > 0 else ""

    @staticmethod
    def get_hleft(left):
        return human_length(left) if left >= 1 else ""

    @staticmethod
    def get_percent(current_byte_offset, size):

        if current_byte_offset > size or size <= 0:
            return 100

        # Multiply first to avoid decimals
        return (100 * current_byte_offset) // size

    def get_username_text(self, username):
        """"for jooooove23", and that you banned them, as in the other lists."""

        text = elide_before_name((_("for %s") if self.type == "upload" else _("from %s")) % username, username)

        if is_banned(username):
            text += "   ·   " + _("Banned by you")

        return text

    @staticmethod
    def is_banned_row(view, row):
        return is_banned(view.get_row_value(row, "user"))

    def update_ban(self, *_args):

        self.update_model()

        if self.sd_albums:
            # The rows whose values stay the same go grey too, or back
            show_ban_moment(self.tree_view.widget)
            self.tree_view.update_cells()

    def update_parent_row(self, iterator, child_transfers, username=None, user_folder_path=None):

        speed = 0.0
        total_size = current_byte_offset = 0
        elapsed = 0
        parent_status = TransferStatus.FINISHED

        if not child_transfers:
            # Remove parent row if no children are present anymore
            if user_folder_path:
                transfer = self.tree_view.get_row_value(iterator, "transfer_data")
                _user_iter, user_child_transfers = self.users[transfer.username]
                user_child_transfers.remove(transfer)
                del self.paths[user_folder_path]
            else:
                del self.users[username]

            self.tree_view.remove_row(iterator)

            if not self.tree_view.iterators:
                self._show_empty_state()

            self.update_num_users_files()
            return

        for transfer in child_transfers:
            status = transfer.status

            if status == TransferStatus.TRANSFERRING:
                # "Transferring" status always has the highest priority
                parent_status = status
                speed += transfer.speed

            elif parent_status in self.STATUS_PRIORITIES:
                parent_status_priority = self.STATUS_PRIORITIES[parent_status]
                status_priority = self.STATUS_PRIORITIES.get(status, self.UNKNOWN_STATUS_PRIORITY)

                if status_priority > parent_status_priority:
                    parent_status = status

            if status == TransferStatus.FILTERED and isinstance(transfer, Transfer):
                # We don't want to count filtered files when calculating the progress
                continue

            elapsed += transfer.time_elapsed
            total_size += transfer.size
            current_byte_offset += transfer.current_byte_offset or 0

        transfer = self.tree_view.get_row_value(iterator, "transfer_data")

        if total_size > UINT64_LIMIT:  # pylint: disable=consider-using-min-builtin
            total_size = UINT64_LIMIT

        if current_byte_offset > UINT64_LIMIT:  # pylint: disable=consider-using-min-builtin
            current_byte_offset = UINT64_LIMIT

        should_update_size = False
        column_ids = []
        column_values = []

        if self.sd_albums:
            album_status = self.get_album_status(child_transfers, speed, total_size, current_byte_offset)

            if self.tree_view.get_row_value(iterator, "status") != album_status:
                column_ids.append("status")
                column_values.append(album_status)

            album_quality = self._get_album_quality_text(child_transfers)

            if self.tree_view.get_row_value(iterator, "quality") != album_quality:
                column_ids.append("quality")
                column_values.append(album_quality)

        if self.sd_albums:
            # An album row is greyed out only when everyone in it is offline
            is_sensitive = any(child.status != TransferStatus.USER_LOGGED_OFF for child in child_transfers)

            if self.tree_view.get_row_value(iterator, "is_sensitive_data") != is_sensitive:
                column_ids.append("is_sensitive_data")
                column_values.append(is_sensitive)

            transfer.status = parent_status

        if transfer.status != parent_status:
            column_ids.append("status")
            column_values.append(self.translate_status(parent_status))

            if parent_status == TransferStatus.USER_LOGGED_OFF:
                column_ids.append("is_sensitive_data")
                column_values.append(False)

            elif transfer.status == TransferStatus.USER_LOGGED_OFF:
                column_ids.append("is_sensitive_data")
                column_values.append(True)

            transfer.status = parent_status

        if transfer.speed != speed:
            column_ids.extend(("speed", "speed_data"))
            column_values.extend((self.get_hspeed(speed), speed))

            transfer.speed = speed

        if transfer.time_elapsed != elapsed:
            left = (total_size - current_byte_offset) / speed if speed and total_size > current_byte_offset else 0
            column_ids.extend(("time_elapsed", "time_left", "time_elapsed_data", "time_left_data"))
            column_values.extend((self.get_helapsed(elapsed), self.get_hleft(left), elapsed, left))

            transfer.time_elapsed = elapsed

        if transfer.current_byte_offset != current_byte_offset:
            column_ids.append("current_bytes_data")
            column_values.append(current_byte_offset)

            transfer.current_byte_offset = current_byte_offset
            should_update_size = True

        if transfer.size != total_size:
            column_ids.append("size_data")
            column_values.append(total_size)

            transfer.size = total_size
            should_update_size = True

        if should_update_size:
            column_ids.extend(("percent", "size"))
            column_values.extend((
                self.get_percent(current_byte_offset, total_size),
                # The album row says its total size
                human_size(total_size) if self.sd_albums
                else self.get_hsize(current_byte_offset, total_size)
            ))

        if self.sd_albums and user_folder_path:
            # "from Profete" in Downloads as "for jooooove23" in Uploads
            username_text = self.get_username_text(transfer.username)

            if len(child_transfers) == 1 and self.tree_view.flatten_single_child_groups:
                # One song alone is shown as the song, with the user and its folder in grey. If it was an open album
                # that lost its other files, it closes, so the song isn't shown twice
                self.tree_view.collapse_row(iterator)
                album_title = self.get_single_file_markup(username_text, transfer.folder_path, child_transfers[0])
            else:
                # A folded album says how many files it has: "for X · 7 files"
                album_title = self.get_album_markup(
                    username_text, transfer.folder_path, None, len(child_transfers),
                    single_file_path=child_transfers[0].virtual_path if len(child_transfers) == 1 else None)

            if self.tree_view.get_row_value(iterator, "filename") != album_title:
                column_ids.append("filename")
                column_values.append(album_title)

        if column_ids:
            self.tree_view.set_row_values(iterator, column_ids, column_values)

        if (self.sd_albums and self.type == "upload" and user_folder_path
                and parent_status == TransferStatus.FINISHED and user_folder_path not in self.sd_collapsed_albums):
            # A finished album folds itself once; you can open it again
            self.sd_collapsed_albums.add(user_folder_path)
            self.tree_view.collapse_row(iterator)

    def update_specific(self, transfer, select_parent=False, use_reverse_file_path=True):

        current_byte_offset = transfer.current_byte_offset or 0
        queue_position = transfer.queue_position
        status = transfer.status or ""
        translated_status = self.get_status_text(transfer, status)
        size = transfer.size
        # Only a file that is moving has a speed: a finished one keeps its last speed in core
        speed = transfer.speed if transfer.status == TransferStatus.TRANSFERRING else 0
        elapsed = transfer.time_elapsed
        left = transfer.time_left
        iterator = transfer.iterator

        # Modify old transfer
        if iterator and iterator not in self.PENDING_ITERATORS:
            should_update_size = False
            old_translated_status = self.tree_view.get_row_value(iterator, "status")
            column_ids = []
            column_values = []

            if old_translated_status != translated_status:
                column_ids.append("status")
                column_values.append(translated_status)

                if transfer.status == TransferStatus.USER_LOGGED_OFF:
                    column_ids.append("is_sensitive_data")
                    column_values.append(False)

                elif old_translated_status == _("User logged off"):
                    column_ids.append("is_sensitive_data")
                    column_values.append(True)

            if self.tree_view.get_row_value(iterator, "speed_data") != speed:
                column_ids.extend(("speed", "speed_data"))
                column_values.extend((self.get_hspeed(speed), speed))

            if self.tree_view.get_row_value(iterator, "time_elapsed_data") != elapsed:
                column_ids.extend(("time_elapsed", "time_left", "time_elapsed_data", "time_left_data"))
                column_values.extend((self.get_helapsed(elapsed), self.get_hleft(left), elapsed, left))

            if self.tree_view.get_row_value(iterator, "current_bytes_data") != current_byte_offset:
                column_ids.append("current_bytes_data")
                column_values.append(current_byte_offset)
                should_update_size = True

            if self.tree_view.get_row_value(iterator, "size_data") != size:
                column_ids.append("size_data")
                column_values.append(size)
                should_update_size = True

            if self.tree_view.get_row_value(iterator, "queue_position_data") != queue_position:
                column_ids.extend(("queue_position", "queue_position_data"))
                column_values.extend((self.get_hqueue_position(queue_position), queue_position))

            if should_update_size:
                column_ids.extend(("percent", "size"))
                column_values.extend((
                    self.get_percent(current_byte_offset, size),
                    self.get_size_text(current_byte_offset, size)
                ))

            quality = self.get_quality_text(transfer)

            if self.tree_view.get_row_value(iterator, "quality") != quality:
                # Read from the file when it finished, if the other client didn't send it
                column_ids.append("quality")
                column_values.append(quality)

            if column_ids:
                self.tree_view.set_row_values(iterator, column_ids, column_values)

            return False

        expand_allowed = self.initialized
        expand_user = False
        expand_folder = False
        user_iterator = None
        user_folder_path_iterator = None
        parent_iterator = None
        select_iterator = None

        username = transfer.username
        folder_path, _separator, basename = transfer.virtual_path.rpartition("\\")
        original_folder_path = folder_path = self.get_transfer_folder_path(transfer)
        is_sensitive = (status != TransferStatus.USER_LOGGED_OFF)
        username_underline_data = Pango.Underline.SINGLE if username in core.buddies.users else Pango.Underline.NONE

        if use_reverse_file_path:
            parts = folder_path.split("\\")
            parts.reverse()
            folder_path = "\\".join(parts)

        if not self.tree_view.iterators:
            # Hide tab description
            self.container.get_parent().set_visible(True)

        if self.grouping_mode != "ungrouped":
            # Group by folder or user

            empty_int = 0
            empty_str = ""

            if username not in self.users and self.sd_albums:
                # Album rows: no user row, the user is shown in the album row
                self.users[username] = (None, [])

            elif username not in self.users:
                # Create parent if it doesn't exist
                iterator = self.tree_view.add_row(
                    [
                        username,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_str,
                        translated_status,
                        empty_str,
                        empty_int,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_int,
                        empty_int,
                        empty_int,
                        empty_int,
                        empty_int,
                        empty_int,
                        is_sensitive,
                        username_underline_data,
                        TransferParent(username, status=status),
                        self.row_id
                    ], select_row=False
                )

                if expand_allowed:
                    expand_user = self.grouping_mode == "folder_grouping" or self.expand_mode != "none"

                self.row_id += 1
                self.users[username] = (iterator, [])

            user_iterator, user_child_transfers = self.users[username]
            parent_iterator = user_iterator

            if select_parent:
                select_iterator = parent_iterator

            if self.grouping_mode == "folder_grouping":
                # Group by folder

                # Make sure we don't add files to the wrong user in the TreeView
                user_folder_path = username + original_folder_path

                if user_folder_path not in self.paths:
                    path_transfer = TransferParent(
                        username, folder_path=original_folder_path, status=status
                    )
                    album_title = album_quality = empty_str

                    if self.sd_albums:
                        album_quality = self.get_quality_text(transfer)
                        album_title = self.get_album_markup(
                            # In Uploads the user is the one who downloads it from you
                            self.get_username_text(username),
                            # The quality goes in its own column, not in grey after the name
                            original_folder_path, None)

                    iterator = self.tree_view.add_row(
                        [
                            username,
                            folder_path,
                            empty_str,
                            album_title,
                            album_quality,
                            translated_status,
                            empty_str,
                            empty_int,
                            empty_str,
                            empty_str,
                            empty_str,
                            empty_str,
                            empty_int,
                            empty_int,
                            empty_int,
                            empty_int,
                            empty_int,
                            empty_int,
                            is_sensitive,
                            username_underline_data,
                            path_transfer,
                            self.row_id
                        ], select_row=False, parent_iterator=user_iterator
                    )
                    user_child_transfers.append(path_transfer)

                    if self.sd_albums:
                        # An upload that has already finished doesn't open its album
                        expand_folder = (expand_allowed and self.expand_mode != "none"
                                         and not (self.type == "upload" and status == TransferStatus.FINISHED))
                    else:
                        expand_folder = expand_allowed and self.expand_mode == "all"
                    self.row_id += 1
                    self.paths[user_folder_path] = (iterator, [])

                user_folder_path_iterator, user_folder_path_child_transfers = self.paths[user_folder_path]
                parent_iterator = user_folder_path_iterator
                user_folder_path_child_transfers.append(transfer)

                if (self.sd_albums and self.tree_view.flatten_single_child_groups
                        and len(user_folder_path_child_transfers) == 2):
                    # A single song couldn't open; with its second file it becomes an album, which opens as a new one
                    # would
                    expand_folder = (expand_allowed and self.expand_mode != "none"
                                     and not (self.type == "upload" and status == TransferStatus.FINISHED)
                                     and user_folder_path not in self.sd_collapsed_albums)

                if select_parent and (user_iterator is None or expand_user
                                      or self.tree_view.is_row_expanded(user_iterator)):
                    select_iterator = parent_iterator

                # Group by folder, path not visible in file rows
                folder_path = ""
            else:
                user_child_transfers.append(transfer)
        else:
            # No grouping
            if username not in self.users:
                self.users[username] = (None, [])

            user_iterator, user_child_transfers = self.users[username]
            user_child_transfers.append(transfer)

        # Add a new transfer
        transfer.iterator = self.tree_view.add_row([
            username,
            folder_path,
            get_file_type_icon_name(basename),
            escape_markup(basename, quote=False) if self.sd_albums else basename,
            self.get_quality_text(transfer),
            translated_status,
            self.get_hqueue_position(queue_position),
            self.get_percent(current_byte_offset, size),
            self.get_size_text(current_byte_offset, size),
            self.get_hspeed(speed),
            self.get_helapsed(elapsed),
            self.get_hleft(left),
            size,
            current_byte_offset,
            speed,
            queue_position,
            elapsed,
            left,
            is_sensitive,
            username_underline_data,
            transfer,
            self.row_id
        ], select_row=False, parent_iterator=parent_iterator)
        self.row_id += 1

        if self.sd_pending_clear:
            # A new file of an album you have just taken off the list
            self._show_hidden_row(transfer)

        if expand_user and user_iterator is not None:
            self.tree_view.expand_row(user_iterator)

        if expand_folder and user_folder_path_iterator is not None:
            self.tree_view.expand_row(user_folder_path_iterator)

        if select_iterator and (not self.tree_view.is_row_selected(select_iterator)
                                or self.tree_view.get_num_selected_rows() != 1):
            # Select parent row of newly added transfer, and scroll to it.
            # Unselect any other rows to prevent accidental actions on previously
            # selected transfers.
            self.tree_view.unselect_all_rows()
            self.tree_view.select_row(select_iterator, expand_rows=False)

        return True

    def clear_model(self):

        self.initialized = False
        self.users.clear()
        self.paths.clear()
        self.pending_folder_rows.clear()
        self.pending_user_rows.clear()
        self.selected_transfers.clear()
        self.selected_users.clear()
        self.tree_view.clear()
        self.row_id = 0

        for transfer in self.transfer_list:
            transfer.iterator = self.PENDING_ITERATOR_REBUILD

    def get_transfer_folder_path(self, transfer):

        if isinstance(transfer, Transfer):
            folder_path, _separator, _basename = transfer.virtual_path.rpartition("\\")
            return folder_path

        return transfer.folder_path

    def retry_selected_transfers(self):
        # Implemented in subclasses
        raise NotImplementedError

    def abort_selected_transfers(self):
        # Implemented in subclasses
        raise NotImplementedError

    def remove_selected_transfers(self):
        # Implemented in subclasses
        raise NotImplementedError

    def abort_transfer(self, transfer, status_message=None, update_parent=True):
        if status_message is not None and status_message != TransferStatus.QUEUED:
            self.update_model(transfer, update_parent=update_parent)

    def abort_transfers(self, _transfers, _status_message=None):
        self.update_parent_rows()

    def clear_transfer(self, transfer, update_parent=True):

        iterator = transfer.iterator
        transfer.iterator = None
        self.sd_changed_transfers.discard(transfer)

        if not iterator or iterator in self.PENDING_ITERATORS:
            return

        username = transfer.username

        if self.grouping_mode == "folder_grouping":
            user_folder_path = username + self.get_transfer_folder_path(transfer)
            _user_folder_path_iter, user_folder_path_child_transfers = self.paths[user_folder_path]
            user_folder_path_child_transfers.remove(transfer)
        else:
            _user_iter, user_child_transfers = self.users[username]
            user_child_transfers.remove(transfer)

            if self.grouping_mode == "ungrouped" and not user_child_transfers:
                del self.users[username]

        self.tree_view.remove_row(iterator)

        if update_parent:
            self.update_parent_rows(transfer)
            self.update_num_users_files()

        if not self.tree_view.iterators:
            self._show_empty_state()

    def _show_empty_state(self):

        sd_chrome = getattr(self.window, "sd_chrome", None)

        if sd_chrome is not None:
            # "You haven't downloaded anything yet" isn't true any more after clearing the list
            sd_chrome.update_empty_texts()

        self.container.get_parent().set_visible(False)

    def clear_transfers(self, *_args):
        self.update_parent_rows()

    def update_buddy(self, username, user_data=None):

        if username not in self.users:
            return

        column_key = "username_underline_data"
        underline_data = Pango.Underline.SINGLE if user_data is not None else Pango.Underline.NONE
        user_iterator, user_child_transfers = self.users[username]

        if user_iterator is not None:
            self.tree_view.set_row_value(user_iterator, column_key, underline_data)

        for transfer in user_child_transfers:
            if isinstance(transfer, Transfer):
                self.tree_view.set_row_value(transfer.iterator, column_key, underline_data)
                continue

            user_folder_path = transfer.username + self.get_transfer_folder_path(transfer)
            user_folder_path_data = self.paths.get(user_folder_path)

            if not user_folder_path_data:
                continue

            user_folder_path_iter, user_folder_path_child_transfers = user_folder_path_data
            self.tree_view.set_row_value(user_folder_path_iter, column_key, underline_data)

            for i_transfer in user_folder_path_child_transfers:
                self.tree_view.set_row_value(i_transfer.iterator, column_key, underline_data)

    def add_popup_menu_user(self, popup, user):

        popup.add_items(
            ("", None),
            ("#" + _("Select User's Transfers"), self.on_select_user_transfers, user)
        )
        popup.update_model()
        popup.toggle_user_items()

    def populate_popup_menu_users(self):

        self.popup_menu_users.clear()

        if not self.selected_users:
            return

        # Multiple users, create submenus for some of them. In Digsikah, one person too: the file's actions above, and
        # the person's in "name ›"
        if len(self.selected_users) > 1 or SOULDIGGER_THEME_ENABLED:
            for username in islice(self.selected_users, 20):
                popup = UserPopupMenu(self.window.application, username=username, tab_name="transfers")

                if self.type == "download":
                    # Folders opens where you're downloading from
                    popup.sd_folder_path = next(
                        (transfer.virtual_path.rpartition("\\")[0] for transfer in self.selected_transfers
                         if transfer.username == username), None)

                if SOULDIGGER_THEME_ENABLED:
                    # Only the person's menu, the same everywhere
                    popup.update_model()
                    popup.toggle_user_items()
                else:
                    self.add_popup_menu_user(popup, username)

                self.popup_menu_users.add_items((">" + username.replace("_", "__"), popup))
                self.popup_menu_users.update_model()
            return

        # Single user, add items directly to "User Actions" submenu
        username = next(iter(self.selected_users), None)
        self.popup_menu_users.setup_user_menu(username)
        self.add_popup_menu_user(self.popup_menu_users, username)

    def update_expand_state(self):

        if not self.expand_button.get_visible():
            return

        self.expanding = True

        if self.expand_mode == "all":
            icon_name = "view-restore-symbolic"
            tooltip_text = _("Collapse All")

            self.expand_button.set_active(True)
            self.tree_view.expand_all_rows()

        elif self.expand_mode == "partial" and self.grouping_mode == "folder_grouping":
            icon_name = "view-fullscreen-symbolic"
            tooltip_text = _("Expand All")

            self.expand_button.set_active(True)
            self.tree_view.collapse_all_rows()
            self.tree_view.expand_root_rows()

        else:
            icon_name = "view-fullscreen-symbolic"
            tooltip_text = _("Expand All")

            self.expand_button.set_active(False)
            self.tree_view.collapse_all_rows()

        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member
        self.expand_icon.set_from_icon_name(icon_name, *icon_args)
        self.expand_button.set_tooltip_text(tooltip_text)

        if self.sd_albums and self.type == "upload":
            # The finished albums stay folded
            for user_folder_path, (iterator, child_transfers) in self.paths.items():
                if child_transfers and all(child.status == TransferStatus.FINISHED for child in child_transfers):
                    self.sd_collapsed_albums.add(user_folder_path)
                    self.tree_view.collapse_row(iterator)

        self.expanding = False

    def on_toggle_expand_all(self, *_args):

        if self.expanding or not self.expand_button.get_visible():
            return

        if self.expand_mode == "none":
            self.expand_mode = "all" if self.grouping_mode == "user_grouping" else "partial"

        elif self.expand_mode == "partial":
            self.expand_mode = "all"

        elif self.expand_mode == "all":
            self.expand_mode = "none"

        self.update_expand_state()

        config.sections["transfers"][f"expand_{self.type}s"] = self.expand_mode
        config.write_configuration()

    def on_toggle_grouping(self, action, state):

        mode = state.get_string()

        if self.sd_albums:
            # Digsikah always groups by album; the grouping menu is hidden
            mode = "folder_grouping"
            self.grouping_button.set_visible(False)

        active = mode != "ungrouped"
        popover = self.grouping_button.get_popover()

        if popover is not None:
            popover.set_visible(False)

        if GTK_API_VERSION >= 4:
            # Ensure buttons are flat in libadwaita
            css_class_function = add_css_class if active else remove_css_class
            css_class_function(widget=self.grouping_button.get_parent(), css_class="linked")

        if not self.sd_albums:
            config.sections["transfers"][f"group{self.type}s"] = mode

        self.tree_view.set_show_expanders(active)
        self.expand_button.set_visible(active)

        self.grouping_mode = mode

        self.clear_model()
        self.tree_view.has_tree = active
        self.tree_view.create_model()

        if self.transfer_list:
            self.update_model()

        action.set_state(state)

    def on_popup_menu(self, menu, _widget):

        self.select_transfers()

        num_files = len(self.selected_transfers)
        menu.set_num_selected_files(num_files)

        if not self.window.application.isolated_mode:
            menu.update_item_label("open_file", _("_Open File") if num_files == 1 else _("_Open Files"))

        self.populate_popup_menu_users()

        if SOULDIGGER_THEME_ENABLED:
            self._sd_update_popup_sensitivity(menu)
            self._sd_update_check_item(menu)
            self._sd_update_tag_items(menu)
            menu.update_expand_item(self.tree_view)
            self._sd_update_enter_label(menu)

    def _sd_update_popup_sensitivity(self, menu):
        """As in Windows 11 menus, what would do nothing is greyed out."""

        from pynicotine.gtkgui.sdstatus import resumes_by_itself  # pylint: disable=import-outside-toplevel

        is_downloads = (type(self).__name__ == "Downloads")
        statuses = {transfer.status for transfer in self.selected_transfers}
        finished = {TransferStatus.FINISHED, TransferStatus.FILTERED}
        running = self.WAITING_OR_MOVING_STATUSES
        # A skipped file is downloaded anyway when it's the only one selected (Downloads.retry_downloads)
        is_skipped_file = is_downloads and statuses == {TransferStatus.FILTERED} and len(self.selected_transfers) == 1

        for label, enabled in (
            # Also what would start again by itself, such as when its user comes back
            (_("Pause") if is_downloads else _("Abort"),
             any(resumes_by_itself(transfer) for transfer in self.selected_transfers) if is_downloads
             else bool(statuses & running)),
            (_("Try again") if is_downloads else _("Retry"),
             is_skipped_file or bool(statuses - running - finished)),
            (_("Find another source"), bool(statuses - finished)),
            (_("Tell me when it's unlocked"), is_downloads and bool(self._get_sd_locked_transfers())),
            (_("Why isn't it downloading?"), is_downloads and self._get_sd_unexplained_transfer()[0] is not None),
            # Only finished downloads can be opened; an album header opens its folder instead
            ("open_file", not is_downloads or TransferStatus.FINISHED in statuses),
            (_("Play"), is_downloads and self._has_sd_playable_file()),
            (_("View spectrogram"), is_downloads and self._get_sd_spectrogram_file() is not None),
            (_("Go to album"), self._get_sd_own_album() is not None),
            (_("Show in Shared folders"), self._get_sd_shared_path() is not None)
        ):
            action = menu.actions.get(label)

            if action is not None:
                action.set_enabled(enabled)

    def on_username_tooltip(self, treeview, iterator):

        username = treeview.get_row_value(iterator, "user")
        username_underline = treeview.get_row_value(iterator, "username_underline_data")

        if username_underline != Pango.Underline.NONE:
            return _("%(username)s (%(status)s)") % {"username": username, "status": _("Buddy")}

        return username

    def _sd_opens_file(self):
        """A song you have opens with a double click or Enter, as in Windows (the first time it asks with which
        program): what you upload and what has finished downloading. Nicotine+'s "open its folder" stays for the
        rest. Settings has no option for it."""

        if not SOULDIGGER_THEME_ENABLED or not self.selected_transfers:
            return False

        return self.type == "upload" or all(
            transfer.status == TransferStatus.FINISHED for transfer in self.selected_transfers)

    def _sd_update_enter_label(self, menu):
        """"Enter", beside what Enter does with this row. On an album it unfolds it: there it's beside nothing."""

        if self.window.application.isolated_mode:
            return

        is_file = self.tree_view.get_selected_groups_action() is None
        opens_file = is_file and self._sd_opens_file()
        opens_folder = (is_file and not opens_file
                        and config.sections["transfers"][f"{self.type}_doubleclick"] == 2)
        menu.set_accel_label("open_file", "Return" if opens_file else None)
        menu.set_accel_label(_("Open folder"), "Return" if opens_folder else None)

    def on_row_activated(self, _treeview, iterator, _column_id):

        if self.tree_view.collapse_row(iterator):
            return

        if self.tree_view.expand_row(iterator):
            return

        self.select_transfers()
        action = config.sections["transfers"][f"{self.type}_doubleclick"]

        if self._sd_opens_file():
            action = 1

        if self.window.application.isolated_mode and action in {1, 2}:
            # External applications not available in isolated_mode mode
            return

        if action == 1:    # Open File
            if not sdopen.pause_playing(self.window, self.get_selected_paths()):
                self.on_open_file()

        elif action == 2:  # Open in File Manager
            self.on_open_file_manager()

        elif action == 3:  # Search
            self.on_search_filename()

        elif action == 4:  # Pause / Abort
            self.abort_selected_transfers()

        elif action == 5:  # Remove
            self.remove_selected_transfers()

        elif action == 6:  # Resume / Retry
            self.retry_selected_transfers()

        elif action == 7:  # Browse Folder
            self.on_browse_folder()

    def on_select_user_transfers(self, _action, _parameter, selected_user):

        if not self.selected_users:
            return

        _user_iterator, user_child_transfers = self.users[selected_user]

        self.tree_view.unselect_all_rows()

        for transfer in user_child_transfers:
            if isinstance(transfer, Transfer):
                self.tree_view.select_row(transfer.iterator, should_scroll=False)
                continue

            user_folder_path = transfer.username + self.get_transfer_folder_path(transfer)
            user_folder_path_data = self.paths.get(user_folder_path)

            if not user_folder_path_data:
                continue

            _user_folder_path_iter, user_folder_path_child_transfers = user_folder_path_data

            for i_transfer in user_folder_path_child_transfers:
                self.tree_view.select_row(i_transfer.iterator, should_scroll=False)

    def on_sd_new_search_accelerator(self, *_args):
        """Ctrl+T: Search, with a new search."""

        self.window.change_main_page(self.window.search_page)
        return self.window.search.on_new_search_tab()

    def on_abort_transfers_accelerator(self, *_args):
        """T - abort transfer."""

        self.select_transfers()
        self.abort_selected_transfers()
        return True

    def on_retry_transfers_accelerator(self, *_args):
        """R - retry transfers."""

        self.select_transfers()
        self.retry_selected_transfers()
        return True

    def on_remove_transfers_accelerator(self, *_args):
        """Delete - remove transfers."""

        self.select_transfers()
        self.remove_selected_transfers()
        return True

    def on_window_delete_accelerator(self, *_args):
        """Delete, wherever the focus is in this page, except in a field or a menu."""

        if self.window.current_page_id != self.transfer_page.id or not self.tree_view.widget.get_mapped():
            return False

        focus_widget = self.window.widget.get_focus()

        if focus_widget is not None and (
                isinstance(focus_widget, (Gtk.Editable, Gtk.TextView))
                or focus_widget.get_ancestor(Gtk.Popover) is not None):
            return False

        if next(iter(self.tree_view.get_selected_rows()), None) is None:
            return False

        return self.on_remove_transfers_accelerator()

    def on_file_properties_accelerator(self, *_args):
        """Alt+Return - show file properties dialog."""

        self.select_transfers()
        self.on_file_properties()
        return True

    def on_user_profile(self, *_args):

        username = next(iter(self.selected_users), None)

        if username:
            core.userinfo.show_user(username)

    def _get_real_path(self, transfer):
        """Where the file is on this computer and whether it's missing there. No path for one that hasn't arrived."""

        basename = transfer.virtual_path.rpartition("\\")[2]

        if self.type == "upload":
            file_path = os.path.join(transfer.folder_path, basename) if transfer.folder_path else None

        elif transfer.status == TransferStatus.FINISHED:
            file_path = core.downloads.get_current_download_file_path(transfer)

        else:
            file_path = None

        if file_path is None:
            return None, False

        is_missing = not os.path.isfile(encode_path(file_path))

        if self.type == "download" and not is_missing:
            core.downloads.read_missing_quality(transfer, file_path)

        return file_path, is_missing

    def on_file_properties(self, *_args):

        data = []
        selected_size = 0
        selected_length = 0

        for transfer in self.selected_transfers:
            username = transfer.username
            watched_user = core.users.watched.get(username)
            speed = 0
            file_path = transfer.virtual_path
            file_size = transfer.size
            real_path, is_missing = self._get_real_path(transfer)
            file_attributes = self._get_attributes(transfer)
            selected_size += file_size

            if file_attributes.length:
                selected_length += file_attributes.length

            folder_path, _separator, basename = file_path.rpartition("\\")

            if watched_user is not None:
                speed = watched_user.stats.upload_speed or 0

            data.append({
                "user": transfer.username,
                "file_path": file_path,
                "basename": basename,
                "virtual_folder_path": folder_path,
                "real_folder_path": os.path.dirname(real_path) if real_path else transfer.folder_path,
                "real_path": real_path,
                "is_missing": is_missing,
                "is_own": self.type == "upload",
                "is_upload": self.type == "upload",
                "is_finished": transfer.status == TransferStatus.FINISHED,
                "is_saved": self.type == "upload" or transfer.status == TransferStatus.FINISHED,
                "queue_position": transfer.queue_position,
                "speed": speed,
                "size": file_size,
                "file_attributes": file_attributes,
                "country_code": core.users.countries.get(username)
            })

        if data:
            if self.file_properties is None:
                self.file_properties = FileProperties(self.window.application)

            self.file_properties.update_properties(data, selected_size, selected_length)
            self.file_properties.present()

    def on_copy_file_url(self, *_args):
        # Implemented in subclasses
        raise NotImplementedError

    def on_copy_folder_url(self, *_args):
        # Implemented in subclasses
        raise NotImplementedError

    def on_copy_file_path(self, *_args):

        transfer = next(iter(self.selected_transfers), None)

        if transfer:
            clipboard.copy_text(transfer.virtual_path)

    def _has_sd_playable_file(self):
        from pynicotine.gtkgui import sdplayer  # pylint: disable=import-outside-toplevel
        return sdplayer.get_playable_download(self.selected_transfers) is not None

    def _get_sd_flac_downloads(self):
        """The chosen FLACs that have finished, and what the check said of each one."""

        transfers = [transfer for transfer in self.selected_transfers
                     if transfer.status == TransferStatus.FINISHED and is_flac(transfer.virtual_path)]
        return transfers, [core.filechecker.get_result(transfer.username, transfer.virtual_path)
                           for transfer in transfers]

    def _sd_update_check_item(self, menu):

        action = menu.actions.get(_("Check the FLACs"))

        if action is None:
            return

        transfers, results = self._get_sd_flac_downloads()
        is_waiting = any(transfer.username + transfer.virtual_path in self.sd_waiting_checks for transfer in transfers)
        label = sdflaccheck.get_menu_label(results, is_waiting)
        action.set_enabled(label is not None)

        if label is not None:
            menu.update_item_label(_("Check the FLACs"), label)

    def _on_sd_check_flacs(self, *_args):

        transfers, results = self._get_sd_flac_downloads()
        downloads = {transfer.username + transfer.virtual_path for transfer in transfers}

        if downloads & self.sd_waiting_checks:
            core.filechecker.stop_checking(downloads=downloads)
            return

        files = []

        for transfer in sdflaccheck.choose_files(transfers, results):
            file_path, is_missing = self._get_real_path(transfer)

            if file_path is not None and not is_missing:
                files.append((file_path, transfer.username, transfer.virtual_path))

        if not files:
            show_note(_("File not found: moved, renamed or deleted"), INFO_ICON)
            return

        core.filechecker.check_files(files)

    def _get_sd_songs(self):
        """Where the chosen songs that have finished are."""

        return [file_path for file_path, is_missing in (
            self._get_real_path(transfer) for transfer in self.selected_transfers
            if transfer.status == TransferStatus.FINISHED and is_song(transfer.virtual_path)
        ) if file_path is not None and not is_missing]

    def _sd_update_tag_items(self, menu):

        clean_action = menu.actions.get(_("Clean the tags…"))

        if clean_action is None:
            return

        file_paths = self._get_sd_songs() if core.tags is not None else []
        clean_action.set_enabled(sdtagsdialog.can_clean(file_paths))
        menu.actions[_("Put the tags back")].set_enabled(bool(file_paths and core.tags.get_restorable(file_paths)))

    def _on_sd_clean_tags(self, *_args):
        sdtagsdialog.clean_tags(self.window.application, self._get_sd_songs())

    def _on_sd_restore_tags(self, *_args):
        sdtagsdialog.restore_tags(core.tags.get_restorable(self._get_sd_songs()))

    def _get_sd_spectrogram_file(self):
        from pynicotine.gtkgui import sdspectrogramview  # pylint: disable=import-outside-toplevel
        return sdspectrogramview.get_finished_download(self.selected_transfers)

    def _on_sd_spectrogram(self, *_args):

        file_path = self._get_sd_spectrogram_file()

        if file_path:
            self.window.application.lookup_action("sd-spectrogram").activate(GLib.Variant("s", file_path))

    def _on_sd_play(self, *_args):

        from pynicotine.gtkgui import sdplayer  # pylint: disable=import-outside-toplevel
        file_path = sdplayer.get_playable_download(self.selected_transfers)

        if file_path and getattr(self.window, "sd_player", None) is not None:
            self.window.sd_player.play_file(file_path)

    def _get_sd_shared_path(self):
        """What "Show in Shared folders" shows: the first selected file that is there, or its folder on the row of an
        album. None if there isn't any."""

        from pynicotine.gtkgui.sdprofile import is_in_shares  # pylint: disable=import-outside-toplevel

        for transfer, file_path in zip(self.selected_transfers, self.get_selected_paths()):
            if self.type == "download" and transfer.status != TransferStatus.FINISHED:
                continue

            if is_in_shares(file_path):
                is_album = self.tree_view.get_selected_groups_action() is not None
                return os.path.dirname(file_path) if is_album else file_path

        return None

    def _get_sd_own_album(self):
        """What "Go to album" shows: the one in your collection with one of these files, once it's there."""

        return sdopen.get_own_album(self.window, [
            file_path for transfer, file_path in zip(self.selected_transfers, self.get_selected_paths())
            if self.type == "upload" or transfer.status == TransferStatus.FINISHED])

    def _on_sd_go_to_album(self, *_args):

        album = self._get_sd_own_album()

        if album is not None:
            sdopen.show_own_album(self.window, album)

    def _on_sd_show_in_shares(self, *_args):

        path = self._get_sd_shared_path()

        if path is not None:
            sdopen.show_in_shares(self.window, path)

    def get_selected_paths(self):
        # Implemented in subclasses
        raise NotImplementedError

    def on_open_file(self, *_args):
        # Implemented in subclasses
        raise NotImplementedError

    def on_open_file_manager(self, *_args):
        # Implemented in subclasses
        raise NotImplementedError

    def on_sd_open_folder(self, *_args):
        """The bar's "Open folder": on what is selected now, not on what the last right-click menu took (with nothing
        right-clicked it would do nothing)."""

        self.select_transfers()
        self.on_open_file_manager()

    def on_browse_folder(self, *_args):
        # Implemented in subclasses
        raise NotImplementedError

    def on_retry_transfer(self, *_args):
        self.select_transfers()
        self.retry_selected_transfers()

    def on_abort_transfer(self, *_args):
        self.select_transfers()
        self.abort_selected_transfers()

    def on_remove_transfer(self, *_args):
        self.select_transfers()
        self.remove_selected_transfers()
