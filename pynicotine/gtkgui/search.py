# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2018 Mutnick <mutnick@techie.com>
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2008-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

import operator
import os
import re

from html import escape as escape_markup

from collections import deque
from dataclasses import dataclass
from functools import partial
from itertools import islice
from time import monotonic

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.dialogs.download import Download
from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
from pynicotine.gtkgui.sdcommon import show_ban_moment
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdlayout import with_shortcut
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets import ui
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.columnview import describe_quality
from pynicotine.gtkgui.widgets.columnview import explain_missing_quality
from pynicotine.gtkgui.widgets.combobox import ComboBox
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.iconnotebook import IconNotebook
from pynicotine.gtkgui.widgets.infobar import InfoBar
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import FilePopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_actions
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.sdidle import on_new_width
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui import sdopen
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import PAGE_MARGIN
from pynicotine.gtkgui.widgets.sdclickaway import get_focused_field
from pynicotine.gtkgui.widgets.sdclickaway import leave_field
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_access_note
from pynicotine.gtkgui.widgets.sdnote import show_download_note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdnote import show_partial_folder_note
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.sdsearchtab import SearchTabLabel
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.sdteachingtip import TeachingTip
from pynicotine.gtkgui.widgets.sdteachingtip import mark_as_seen
from pynicotine.gtkgui.widgets.sdteachingtip import was_seen
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_file_type_icon_name
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled
from pynicotine.gtkgui.widgets.columnview import ColumnTreeView
from pynicotine.gtkgui.widgets.columnview import explain_album_quality
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine import sdsources
from pynicotine.sdfind import strip_accents
from pynicotine.sdowned import BETTER
from pynicotine.sdowned import OWNED
from pynicotine.sdowned import is_lossless
from pynicotine.gtkgui.widgets.columnview import get_list_view_class
from pynicotine.gtkgui.widgets.columnview import get_quality_sort_value
from pynicotine.gtkgui.widgets.treeview import create_grouping_menu
from pynicotine.gtkgui.widgets.treeview import remove_grouping_menu
from pynicotine.search import SearchMode
from pynicotine.sdsongs import count_folder_songs
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.sdsongs import note_song
from pynicotine.sdsongs import summarize_songs
from pynicotine.shares import FileTypes
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import factorize
from pynicotine.utils import humanize
from pynicotine.utils import natural_sort_key
from pynicotine.utils import human_size
from pynicotine.utils import human_speed


@dataclass(slots=True, eq=False)
class SearchResultFile:
    path: str
    attributes: FileAttributes | None = None
    is_downloading: bool = False


class SdAlbumGroup:
    """The row that groups the same album from several users. Its children are their folders."""

    __slots__ = ("key", "title", "num_tracks", "sources", "best_source", "best_quality", "path", "attributes",
                 "is_downloading")

    def __init__(self, key, title, num_tracks):
        self.key = key
        self.title = title
        self.num_tracks = num_tracks
        self.sources = {}         # user + folder: its row
        self.best_source = None
        self.best_quality = None  # (rank, AlbumQuality)
        self.path = ""            # the best source's folder: selecting the album row selects it
        self.attributes = None
        self.is_downloading = False


def _shows_locked_results():
    """Digsikah always shows locked results, with "Request access". Its settings have no option for it, so a value
    left in the config (False is Nicotine+'s default) mustn't hide them."""
    return SOULDIGGER_THEME_ENABLED or config.sections["searches"]["private_search_results"]


class Searches(IconNotebook):  # pylint: disable=too-many-public-methods

    # How much of a long search text fits in its tab: less when there are many
    TAB_MAX_CHARS = (SearchTabLabel.MAX_CHARS, 18, 14)

    def __init__(self, window):

        self.sd_tabs_end = None  # "+5" and "+", after the last tab. Only with Digsikah's own layout
        self.sd_tabs_state = None
        self.sd_tabs_end_place = (0, 0)
        self.sd_recent_pages = []

        if get_list_view_class() is ColumnTreeView:
            self.tab_label_class = SearchTabLabel

        super().__init__(
            window,
            parent=window.search_content,
            parent_page=window.search_page,
            switch_page_callback=self.on_switch_search_page
        )

        self.sd_search_home = None  # before the first search
        sdlayout.connect_compact(self.on_compact_changed)
        self.page = window.search_page
        self.page.id = "search"
        self.toolbar = window.search_toolbar
        self.toolbar_start_content = window.search_title
        self.toolbar_end_content = window.search_end
        self.toolbar_default_widget = window.search_entry

        # Search scope
        self.modes = {
            SearchMode.GLOBAL: _("_Everyone"),
            SearchMode.BUDDIES: _("_People I follow"),
            SearchMode.ROOMS: _("In a _room"),
            SearchMode.USER: _("A _user")
        }

        mode_menu = PopupMenu(window.application)
        mode_menu.add_items(
            ("O" + self.modes[SearchMode.GLOBAL], "win.search-mode", SearchMode.GLOBAL),
            ("O" + self.modes[SearchMode.BUDDIES], "win.search-mode", SearchMode.BUDDIES),
            # Searching in one room is in the menu of each room
            # With "…", as "Customize…" of the filters: it opens a field to write the name
            ("O" + _("A _user…"), "win.search-mode", SearchMode.USER)
        )
        mode_menu.update_model()
        mode_menu.set_menu_button(window.search_mode_button)
        window.search_mode_label.set_label(self.modes[SearchMode.GLOBAL])

        if GTK_API_VERSION >= 4:
            inner_button = next(iter(window.search_mode_button))
            add_css_class(inner_button, "arrow-button")

        self.room_search_combobox = ComboBox(
            container=self.window.search_title, has_entry=True,
            entry=self.window.room_search_entry, visible=False
        )

        self.user_search_combobox = ComboBox(
            container=self.window.search_title, has_entry=True,
            entry=self.window.user_search_entry, visible=False
        )

        self.search_combobox = ComboBox(
            container=self.window.search_title, has_entry=True,
            entry=self.window.search_entry, item_selected_callback=self.on_search_suggestion,
            enable_arrow_keys=False
        )

        self.download_dialog = None
        self.file_properties = None

        if get_list_view_class() is ColumnTreeView:
            # Searches as separate tabs, in the row of the field
            add_css_class(self.widget, "sd-search-tabs")

            # "Filters 2", before the quick filters: it only acts on the open search, so it's in the box of its results.
            # One button for all the searches, which moves to the one that opens
            filters_content = Gtk.Box(spacing=8)
            filters_content.append(Gtk.Image(icon_name="sd-filter-symbolic"))
            self.sd_filters_label = Gtk.Label(label=_("Filters"))
            filters_content.append(self.sd_filters_label)
            self.sd_filters_count = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
            # Grey, as the other counts: the accent is for what waits for you, and here for the filters that are on
            add_css_class(self.sd_filters_count, "sd-subtab-count")
            filters_content.append(self.sd_filters_count)
            self.sd_filters_button = Gtk.ToggleButton(child=filters_content, valign=Gtk.Align.CENTER,
                                                      visible=False)
            set_name(self.sd_filters_button, _("Filters"))
            add_css_class(self.sd_filters_button, "sd-chip")
            add_css_class(self.sd_filters_button, "sd-filters-proxy")
            self.sd_filters_button.connect("toggled", self._sd_on_filters_proxy_toggled)
            self.sd_filters_tab = None
            self.sd_filters_button.set_margin_end(2)  # 8 px to the first quick filter, with the 6 of the bar

            # The same flyout as Wishes and the bell: 8 px under the button, no arrow
            self.sd_filters_popover = Gtk.Popover(has_arrow=False, position=Gtk.PositionType.BOTTOM,
                                                  halign=Gtk.Align.START)
            set_flyout_gap(self.sd_filters_popover)
            add_css_class(self.sd_filters_popover, "sd-wishes-flyout")
            set_name(self.sd_filters_popover, _("Filters"))
            self.sd_filters_popover.set_parent(self.sd_filters_button)
            self.sd_filters_popover.connect("closed", lambda *_args: self.sd_filters_button.set_active(False))

            # The scope and the field share one height, 8 px apart
            self.window.search_title.set_spacing(8)
            self._sd_arrange_search_field()

        # The wishes' data and Import / Export, without a page of their own. Set only with Digsikah's own layout, so it
        # also tells that layout is on
        self.wishes_data = None

        if get_list_view_class() is ColumnTreeView:
            from pynicotine.gtkgui.wishes import WishesData
            self.wishes_data = WishesData(self)

            # Discover is in Social, next to the users you follow

            # The old "Wishlist" button: the "★ Wishes" flyout replaces it
            self.window.search_end.get_first_child().set_visible(False)

            # Without this, the empty box left 6 px more space at the right of "Search" than at the left of the tabs
            self.window.search_end.set_visible(False)
            self._sd_set_up_tab_row()

        self.sd_offline_tokens = set()
        self.sd_whole_folders = {}  # (user, folder): (number of files added, the locked ones) while its list arrives
        self.sd_marked_downloads = set()
        self.sd_marks_timer_id = None
        self.sd_responses = deque()
        self.sd_responses_source_id = None
        self.sd_responding_page = None
        self.sd_responses_added_at = 0
        self.sd_num_responses = 0  # that have arrived
        self.sd_is_adding_responses = False
        self.sd_pages_to_count = set()
        self.sd_count_timer_id = None

        for event_name, callback in (
            ("add-search", self.add_search),
            ("add-wish", self.add_wish),
            ("ban-user", self.update_ban),
            ("clear-download", self._sd_download_cleared),
            ("clear-wish-filters", self.update_wish_filters),
            ("file-search-response", self._sd_on_response),
            ("folder-contents-failed", self._sd_whole_folder_failed),
            ("folder-contents-response", self._sd_whole_folder_response),
            ("ignore-user", self.update_ban),
            ("quit", self.quit),
            ("remove-search", self.remove_search),
            ("remove-wish", self.remove_wish),
            ("repeat-search", self.repeat_search),
            ("rename-wish", self.rename_wish),
            ("search-failed", self.search_failed),
            ("server-disconnect", self._sd_keep_interrupted_searches),
            ("server-login", self._sd_send_offline_searches),
            ("show-search", self.show_search),
            ("unban-user", self.update_ban),
            ("unignore-user", self.update_ban),
            ("update-download", self._sd_download_updated),
            ("update-wish-filters", self.update_wish_filters)
        ):
            events.connect(event_name, callback)

        self.populate_search_history()

    def quit(self):

        self.sd_responses.clear()
        self.sd_responding_page = None
        self.freeze()

    def update_ban(self, username, *_args):
        """What they share goes grey, or back, in place: the results don't move under the pointer."""

        for page in self.pages.values():
            if page.sd_people.pop(username, None) is not None:
                show_ban_moment(page.tree_view.widget)
                page.tree_view.update_cells()

    # Whole folders, and what is marked as already asked for #

    MARKS_DELAY = 100  # ms

    def sd_download_whole_folder(self, username, folder_path, files, locked_paths=()):
        """"Download" on a folder: all of it, as in the dialog of a double click. The files that Search found go in at
        once, and the rest as soon as the user sends the list of the folder. files: [(path, size, attributes)]."""

        destination = core.downloads.get_folder_destination(username, folder_path)
        results = [
            core.downloads.enqueue_download(
                username, file_path, folder_path=destination, size=size, file_attributes=file_attributes,
                from_folder=True)
            for file_path, size, file_attributes in files
        ]
        show_download_note(results)

        self.sd_whole_folders[(username, folder_path)] = (results.count(True), frozenset(locked_paths))
        core.downloads.request_folder(username, folder_path)

    def _sd_add_whole_folder(self, username, folder_path, files, num_added):

        destination = core.downloads.get_folder_destination(username, folder_path)
        num_songs = count_folder_songs(file_data.path for file_data in files)
        num_new = [
            core.downloads.enqueue_download(
                username, "\\".join([folder_path, file_data.path]), folder_path=destination, size=file_data.size,
                file_attributes=file_data.attributes, num_folder_songs=num_songs, from_folder=True)
            for file_data in files
        ].count(True)
        self._sd_queue_marks()

        if num_new:
            # One figure for the whole click, not only for what came now
            show_download_note([True] * (num_added + num_new))

    def _sd_whole_folder_response(self, msg):

        num_added, locked_paths = self.sd_whole_folders.pop((msg.username, msg.folder_path), (None, None))

        if num_added is None:
            return

        files = [
            file_data for folder_path, folder_files in msg.folders if folder_path == msg.folder_path
            for file_data in folder_files if "\\".join([folder_path, file_data.path]) not in locked_paths
        ]

        if not files:
            show_partial_folder_note()
            return

        large_folder_files = config.sections["transfers"]["sd_large_folder_files"]

        if large_folder_files and len(files) >= large_folder_files:
            # Some people keep thousands of songs in one folder. The same question as in Browse
            events.emit(
                "download-large-folder", msg.username, msg.folder_path, len(files), self._sd_add_whole_folder,
                (msg.username, msg.folder_path, files, num_added))
            return

        self._sd_add_whole_folder(msg.username, msg.folder_path, files, num_added)

    def _sd_whole_folder_failed(self, username, folder_path, *_args, **_kwargs):
        if self.sd_whole_folders.pop((username, folder_path), None) is not None:
            show_partial_folder_note()

    def _sd_download_updated(self, transfer, *_args):

        key = transfer.username + transfer.virtual_path

        if key not in self.sd_marked_downloads:
            # Its progress changes nothing here
            self.sd_marked_downloads.add(key)
            self._sd_queue_marks()

    def _sd_download_cleared(self, transfer, *_args):
        self.sd_marked_downloads.discard(transfer.username + transfer.virtual_path)
        self._sd_queue_marks()

    def _sd_queue_marks(self):
        """The results on the screen say what you have asked for. Once for all the files of an album."""

        if self.sd_marks_timer_id is None:
            self.sd_marks_timer_id = GLib.timeout_add(self.MARKS_DELAY, self._sd_update_marks)

    def _sd_update_marks(self):

        self.sd_marks_timer_id = None

        for page in self.pages.values():
            if page.sd_albums:
                page.tree_view.update_cells()

        return False

    def destroy(self):

        if self.sd_marks_timer_id is not None:
            GLib.source_remove(self.sd_marks_timer_id)
            self.sd_marks_timer_id = None

        self.room_search_combobox.destroy()
        self.user_search_combobox.destroy()
        self.search_combobox.destroy()

        if self.download_dialog is not None:
            self.download_dialog.destroy()

        if self.file_properties is not None:
            self.file_properties.destroy()

        # No start page any more after the last search
        self.wishes_data = None
        super().destroy()

    def on_focus(self, *_args):

        if self.window.current_page_id == self.window.search_page.id:
            self.window.search_entry.grab_focus()

        return True

    def on_restore_removed_page(self, page_args):
        search_term, mode, room_name, users = page_args
        core.search.do_search(search_term, mode, room=room_name, users=users)

    def on_remove_all_pages(self, *_args):
        core.search.remove_all_searches()

    def show_wishes(self):
        """Your wishes are in the "Wishes" flyout, at the end of the row of searches."""

        if self.wishes_data is None:
            return False

        self.window.change_main_page(self.window.search_page)
        idle_add(self._sd_popup_wishes_idle)
        return True

    def _sd_popup_wishes_idle(self):

        flyout = getattr(self, "sd_wishes_flyout", None)

        if flyout is not None:
            flyout.popup()

        return False

    def open_wish(self, query):
        """A wish is a search that keeps looking, so it opens as a tab of results, with its own bar."""

        for tab in self.pages.values():
            if (tab.text == query and tab.mode == SearchMode.GLOBAL and tab.container is not None
                    and self.widget.page_num(tab.container) >= 0):
                self.set_current_page(tab.container)
                self.window.change_main_page(self.window.search_page)
                return

        self.window.change_main_page(self.window.search_page)
        core.search.do_search(query, SearchMode.GLOBAL)

    def show_discover(self):
        """Discover is in Social."""

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return False

        users_view.show_discover()
        return True

    def _sd_set_up_tab_row(self):
        """The tabs go above the search field, which moves into the current search tab. "+" opens a new, empty
        search."""

        self.sd_toolbar_home = self.window.search_toolbar.get_parent()
        self.sd_new_search_page = None

        add_button = Gtk.Button(icon_name="sd-add-symbolic", valign=Gtk.Align.CENTER, visible=True,
                                tooltip_text=with_shortcut(_("New Search"), "Ctrl+T"))
        add_css_class(add_button, "flat")
        add_css_class(add_button, "sd-search-add")
        add_button.connect("clicked", self.on_new_search_tab)

        # The searches that don't fit, in the menu of "+5", and then "+", right after the last tab, as in Windows
        # Terminal, Edge and Notepad. The notebook always puts its action widget at the far end, so both float over the
        # notebook; the action widget keeps an empty place of their size
        self.pages_button_container.remove(self.pages_button)

        more_content = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        self.sd_more_label = Gtk.Label()
        self.sd_more_changed_icon = Gtk.Image(icon_name="nplus-tab-changed", visible=False)
        add_css_class(self.sd_more_changed_icon, "sd-search-more-changed")
        more_content.append(self.sd_more_label)
        more_content.append(self.sd_more_changed_icon)
        more_content.append(
            Gtk.Image(icon_name="sd-chevron-down-symbolic", css_classes=["sd-field-arrow"], margin_start=4))
        self.pages_button.set_child(more_content)
        self.pages_button.set_tooltip_text(_("More open searches"))
        self.pages_button.set_visible(False)
        remove_css_class(self.pages_button, "circular")
        add_css_class(self.pages_button, "sd-search-more")

        self.sd_tabs_end = Gtk.Box(spacing=4, halign=Gtk.Align.START, valign=Gtk.Align.START, visible=False)
        self.sd_tabs_end.append(self.pages_button)
        self.sd_tabs_end.append(add_button)
        self.sd_add_button = add_button
        self.sd_add_placeholder = Gtk.Box(visible=True, can_target=False)
        self.pages_button_container.prepend(self.sd_add_placeholder)

        notebook = self.widget
        notebook_parent = notebook.get_parent()
        overlay = Gtk.Overlay(hexpand=True, vexpand=True, visible=True)
        notebook_parent.insert_child_after(overlay, notebook)
        notebook_parent.remove(notebook)
        overlay.set_child(notebook)
        overlay.add_overlay(self.sd_tabs_end)
        overlay.connect("get-child-position", self._sd_on_place_tabs_end)
        self.sd_add_overlay = overlay
        on_every_frame(overlay, self._sd_place_tabs)
        on_new_width(overlay, self._sd_place_tabs)

        # Your wishes, discreet, at the end of the row (on the start page that row is otherwise empty)
        from pynicotine.gtkgui.sdsearchhome import WishesFlyout  # pylint: disable=import-outside-toplevel
        self.sd_wishes_flyout = WishesFlyout(self)
        # Its own place at the end of the row: the place of "+" hides when there are no searches
        end_box = Gtk.Box(spacing=0, valign=Gtk.Align.CENTER, visible=True)
        end_box.set_margin_end(PAGE_MARGIN - 8)  # the header of the tabs already leaves 8 px at the end
        self.widget.set_action_widget(end_box, Gtk.PackType.END)
        end_box.append(self.pages_button_container)
        end_box.append(self.sd_wishes_flyout.button)

        # The empty strut of Social's first row, so this one is as tall as those with a selector at 125 % and 175 %
        row_strut = Gtk.Box(can_target=False, visible=True)
        add_css_class(row_strut, "sd-social-row-strut")
        end_box.append(row_strut)

        self.widget.connect("page-removed", self._sd_on_page_removed)
        self.on_new_search_tab()

        # Ctrl+T opens a new search, as in a web browser
        Accelerator("<Primary>t", self.window.search_page, self.on_new_search_tab)

    def _update_pages_button_visibility(self):

        if self.sd_tabs_end is None:
            super()._update_pages_button_visibility()
            return

        # "+" next to the open searches. On the start page there is nothing to add to
        self.pages_button_container.set_visible(self._sd_has_searches())

    def update_pages_menu_button(self):

        if self.sd_tabs_end is None:
            super().update_pages_menu_button()

    def on_pages_button_pressed(self, *_args):

        if self.sd_tabs_end is None:
            super().on_pages_button_pressed()
            return

        self.popup_menu_pages.clear()

        for page in self.get_tab_pages():
            if not page.get_visible():
                # With "*", those with new results
                text = ("*  " if page in self.unread_pages else "") + self.get_tab_label(page).get_text()
                self.popup_menu_pages.add_items(("#" + text.replace("_", "__"), self.on_show_page, page))

        self.popup_menu_pages.add_items(
            ("", None),
            ("#" + _("Re_open Closed Tab"), self.restore_removed_page),
            ("#" + _("Close All Tabs…"), self.remove_all_pages)
        )
        self.popup_menu_pages.update_model()
        self.popup_menu_pages.actions[_("Re_open Closed Tab")].set_enabled(bool(self.recently_removed_pages))

    def set_current_page(self, page):

        # GTK doesn't open a hidden page
        page.set_visible(True)
        super().set_current_page(page)

    def set_current_page_num(self, page_num):

        page = self.get_nth_page(page_num)

        if page is not None:
            page.set_visible(True)

        super().set_current_page_num(page_num)

    def _sd_get_tab_widget(self, page):
        return self.get_tab_label(page).container.get_parent()

    def get_tab_pages(self):
        """The pages with a tab in the row, in order. The start page has none."""

        has_searches = self._sd_has_searches()
        pages = [self.get_nth_page(page_num) for page_num in range(self.get_n_pages())]
        return [page for page in pages if self.get_tab_label(page) is not None
                and (has_searches or page is not self.sd_new_search_page)]

    def _sd_fit_tabs(self, pages, width):
        """Long texts get shorter as the row fills up. When that isn't enough, the searches you haven't opened for the
        longest time go to the menu of "+5". The open one always shows."""

        current_page = self.get_current_page()

        for page in pages:
            page.set_visible(True)
            # GTK shows the text of a hidden tab only later: measured without it, every tab seemed to fit
            self.get_tab_label(page).container.set_visible(True)

        for max_chars in self.TAB_MAX_CHARS:
            for page in pages:
                self.get_tab_label(page).set_max_chars(max_chars)

            widths = {page: self._sd_get_tab_widget(page).measure(Gtk.Orientation.HORIZONTAL, -1)[1] for page in pages}

            if sum(widths.values()) <= width:
                self.pages_button.set_visible(False)
                return

        # The widest it can get
        self.sd_more_label.set_text(f"+{len(pages)}")
        self.sd_more_changed_icon.set_visible(True)
        self.pages_button.set_visible(True)
        width -= self.pages_button.measure(Gtk.Orientation.HORIZONTAL, -1)[1] + self.sd_tabs_end.get_spacing()

        shown_pages = []
        by_last_opened = sorted(
            pages, reverse=True,
            key=lambda page: (page is current_page,
                              self.sd_recent_pages.index(page) if page in self.sd_recent_pages else -1))

        for page in by_last_opened:
            if shown_pages and widths[page] > width:
                break

            shown_pages.append(page)
            width -= widths[page]

        hidden_pages = [page for page in pages if page not in shown_pages]

        for page in hidden_pages:
            # The page and not only its tab, which would leave 1 px in the row
            page.set_visible(False)

        self.sd_more_label.set_text(f"+{len(hidden_pages)}")
        self.sd_more_changed_icon.set_visible(any(page in self.unread_pages for page in hidden_pages))
        self.pages_button.set_visible(bool(hidden_pages))

    def _sd_place_tabs(self, *_args):

        overlay = self.sd_add_overlay
        placeholder = self.sd_add_placeholder
        tabs_end = self.sd_tabs_end
        is_shown = placeholder.get_mapped()

        if tabs_end.get_visible() != is_shown:
            tabs_end.set_visible(is_shown)

        if not is_shown:
            return GLib.SOURCE_CONTINUE

        is_bar_ok, bar_rect = self.window.search_toolbar.compute_bounds(overlay)
        is_wishes_ok, wishes_rect = self.sd_wishes_flyout.button.compute_bounds(overlay)

        if not is_bar_ok or not is_wishes_ok:
            return GLib.SOURCE_CONTINUE

        scale = get_ui_scale()
        pages = self.get_tab_pages()
        row_width = int(wishes_rect.get_x() - bar_rect.get_x() - bar_rect.get_width() - 2 * GAP * scale
                        - self.sd_add_button.measure(Gtk.Orientation.HORIZONTAL, -1)[1])
        state = (row_width, self.get_current_page(),
                 [(page, self.get_tab_label(page).get_text(), page in self.unread_pages) for page in pages])

        if self.sd_tabs_state != state:
            # Only when something changes, not in each frame
            self.sd_tabs_state = state
            self._sd_fit_tabs(pages, row_width)

        width, height = self._sd_get_tabs_end_size()

        if placeholder.get_size_request()[0] != width:
            # Already measured in real pixels: not scaled again for Windows (at 150 % and 175 % the row of
            # searches grew taller with each frame)
            set_size_request_unscaled(placeholder, width, height)

        if self.sd_tabs_end_place != self._sd_get_tabs_end_place():
            # The row moved without a change of size, so GTK didn't ask where it goes
            overlay.queue_allocate()

        return GLib.SOURCE_CONTINUE

    def _sd_get_tabs_end_size(self):
        return tuple(self.sd_tabs_end.measure(orientation, -1)[1]
                     for orientation in (Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL))

    def _sd_get_tabs_end_place(self):
        """4 px after the last tab and in line with it, in real pixels."""

        last_rect = None

        for page in self.get_tab_pages():
            tab_widget = self._sd_get_tab_widget(page)

            if tab_widget is None or not tab_widget.get_mapped():
                continue

            is_ok, rect = tab_widget.compute_bounds(self.sd_add_overlay)

            if is_ok and (last_rect is None or rect.get_x() > last_rect.get_x()):
                last_rect = rect

        if last_rect is None:
            return self.sd_tabs_end_place

        _width, height = self._sd_get_tabs_end_size()
        return (round(last_rect.get_x() + last_rect.get_width() + 4 * get_ui_scale()),
                max(round(last_rect.get_y() + (last_rect.get_height() - height) / 2), 0))

    def _sd_on_place_tabs_end(self, _overlay, _widget, rectangle):
        """GTK asks for it once the tabs have their place, in the same frame. Moved from the clock of the frames, "+"
        was always one behind: with the window busy, on top of the tab that had just opened."""

        self.sd_tabs_end_place = self._sd_get_tabs_end_place()
        rectangle.x, rectangle.y = self.sd_tabs_end_place
        rectangle.width, rectangle.height = self._sd_get_tabs_end_size()
        return True

    def _sd_add_new_search_page(self):

        if self.sd_new_search_page is not None:
            return

        page = Gtk.Box(visible=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, hexpand=True, visible=True)
        page.append(content)
        # Before searching: the empty screen, inside the same card as a search with results
        add_css_class(content, "sd-empty-card")
        from pynicotine.gtkgui.sdsearchhome import SearchHome
        self.sd_search_home = SearchHome(self)
        content.append(self.sd_search_home.widget)

        self.append_page(page, _("New Search"), close_callback=self.on_close_new_search_tab)
        self.sd_new_search_page = page

    def on_new_search_tab(self, *_args):

        self._sd_add_new_search_page()
        self.set_current_page(self.sd_new_search_page)

        if self.wishes_data is not None and self.sd_search_home is not None:
            # In an empty notebook the new page is switched to while it's appended, before it's known as the start page:
            # without this, a lonely "New Search ×" tab would show after closing the last search
            self._sd_update_hero(self.sd_new_search_page)

        if self.switch_page_handler is None and self.wishes_data is not None:
            # At start-up the tab signals aren't connected yet: without this, the first visit to Search
            # showed the bar above the tabs and an empty page under it
            self.sd_new_search_page.get_first_child().set_visible(True)
            self._sd_move_bar(self.sd_new_search_page)
        self.search_combobox.set_text("")
        self.window.search_entry.grab_focus()
        return True

    def sd_go_to_start(self):
        """A new search. The ones you have open stay."""

        if self.sd_new_search_page is None or self.get_current_page() is not self.sd_new_search_page:
            self.on_new_search_tab()

    def on_close_new_search_tab(self, *_args):

        if self.sd_new_search_page is not None:
            self.remove_page(self.sd_new_search_page)

    def remove_page(self, page, page_args=None):

        if self.wishes_data is None or page is self.sd_new_search_page:
            super().remove_page(page, page_args)
            return

        # Closing the last search goes back to the start of Search, as closing the last tab of a browser. The start is
        # there before the search goes: an empty notebook hides its whole first row, and shows the screen under it
        is_last = self.get_n_pages() == 1

        if is_last:
            self._sd_add_new_search_page()

        super().remove_page(page, page_args)

        if is_last:
            self.on_new_search_tab()

        elif self.get_n_pages() == 1:
            # Only the start is left, which has no tab when it's alone
            self._sd_update_hero(self.get_current_page())

    def _sd_on_page_removed(self, _notebook, page, _page_num):

        if page is self.sd_new_search_page:
            # Another one is made the next time
            self.sd_new_search_page = None
            release_page(page)

        # In case the notebook is left empty any other way
        idle_add(self._sd_after_last_tab_closed)

    def _sd_after_last_tab_closed(self):

        if self.wishes_data is not None and self.widget.get_n_pages() == 0:
            self.on_new_search_tab()

        return False

    def _sd_arrange_search_field(self):
        """A globe on the scope button, an info icon with the search tips inside the field, and no history button
        next to it (past searches are offered while typing, and the recent ones when you click the field)."""

        window = self.window
        scope_box = window.search_mode_label.get_parent()
        globe = Gtk.Image(icon_name="sd-globe-symbolic")
        add_css_class(globe, "sd-scope-icon")
        add_css_class(globe, "sd-scope-narrow")
        scope_box.prepend(globe)
        scope_box.set_spacing(8)
        # A drop-down like the others, with their ⌄ and their grey text
        scope_arrow = scope_box.get_last_child()
        scope_arrow.set_from_icon_name("sd-chevron-down-symbolic")
        add_css_class(scope_arrow, "sd-field-arrow")
        add_css_class(window.search_mode_button, "sd-field-button")
        add_css_class(window.search_mode_button, "sd-chevron-menu")
        self.sd_scope_icon = globe

        entry = window.search_entry
        entry.set_tooltip_text(None)
        # Short: the page of a new search says what you can look for. The one in mainwindow.ui isn't translated
        entry.set_placeholder_text(_("Search for music"))
        window.user_search_entry.set_placeholder_text(_("Username…"))
        # No "Search" button right under the Search tab: an arrow inside the field, on the right, as the query button of
        # Windows' AutoSuggestBox. It does the same as Enter. The search tips are in Help (F1)
        entry.props.secondary_icon_name = "sd-arrow-right-symbolic"
        entry.props.secondary_icon_tooltip_text = with_shortcut(_("Search"), _("Enter"))
        entry.props.secondary_icon_activatable = True

        # "Everyone" and the field 12 px from the edge, like the tabs and the list
        search_bar = window.search_toolbar.get_first_child()
        search_bar.set_margin_start(12)
        search_bar.set_margin_end(12)
        search_bar.set_margin_top(11)  # 12 px from the card's top edge, counting its 1 px border

        # The field grows with the window up to a readable width, and "Search" stays right after it
        widget = entry

        while widget.get_parent() is not window.search_title:
            widget.set_hexpand(True)
            widget = widget.get_parent()

        from pynicotine.gtkgui.sdlayout import FIELD_MAX_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdclamp import cap_field_width  # pylint: disable=import-outside-toplevel
        self.sd_field_width = cap_field_width(widget, FIELD_MAX_WIDTH)
        self.sd_hero = False

        # Your recent searches, under the field when you click it before typing
        from pynicotine.gtkgui.sdrecentflyout import RecentSearchesFlyout  # pylint: disable=import-outside-toplevel
        self.sd_recent_flyout = RecentSearchesFlyout(self)

        # A click that enters the field selects its text, as Ctrl+F does, so the next search can be typed right away
        clicks = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        clicks.connect("pressed", self._sd_on_field_pressed)
        entry.add_controller(clicks)

        # The gesture above doesn't hear the release: the text inside the field keeps the click for itself
        self.sd_opens_recent_on_release = False
        releases = Gtk.EventControllerLegacy(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        releases.connect("event", self._sd_on_field_event)
        entry.add_controller(releases)

        # Ctrl+F always finds the search field (inside a search with results, it filters the results)
        Accelerator("<Primary>f", window.search_page, self._sd_on_focus_field)
        # No tooltip: it would only say the placeholder again. Ctrl+F is in Help
        set_name(entry, entry.get_placeholder_text())

        history_button = next(iter(self.search_combobox.dropdown), None)

        if history_button is not None:
            history_button.set_visible(False)
            self.search_combobox.dropdown.set_size_request(width=1, height=-1)
            self.search_combobox.widget.remove_css_class("linked")
            # Without its ⌄ it's a plain field, with the 10 px of every field between the arrow and the edge
            self.search_combobox.widget.remove_css_class("sd-editable-combo")

    def _sd_move_bar(self, page):

        toolbar = self.window.search_toolbar

        # The bar always stays at the top of the section, above the row of searches, like the first row of every section
        if toolbar.get_parent() is None:
            # The window is closing
            return

        # The first row of the section and the row of searches are one row, so the results box starts at the same height
        # as in every section: the bar is the start of the notebook, before the searches
        if toolbar.get_parent() is not self.widget and self.widget.get_action_widget(Gtk.PackType.START) is None:
            toolbar.get_parent().remove(toolbar)
            self.widget.set_action_widget(toolbar, Gtk.PackType.START)

            # The searches follow right after the bar, not at the far end of the row
            widget = self.window.search_title

            while widget is not None and widget is not self.widget:
                widget.set_hexpand(False)
                widget = widget.get_parent()

        search_bar = toolbar.get_first_child()
        search_bar.set_visible(True)
        self._sd_update_hero(page)
        search_bar.set_margin_start(PAGE_MARGIN - 4)  # the header of the tabs already leaves 4 px
        search_bar.set_margin_end(GAP)
        search_bar.set_margin_top(0)
        search_bar.set_margin_bottom(0)

        if page in self.sd_recent_pages:
            self.sd_recent_pages.remove(page)

        self.sd_recent_pages.append(page)

        self.sd_filters_tab = next((tab for tab in self.pages.values() if tab.container is page), None)
        self.sd_update_filters_proxy()

        for tab in self.pages.values():
            if tab.container is page:
                # The search field shows the search of the tab
                self.search_combobox.set_text(tab.text)
                break

    def _sd_has_searches(self):
        return any(tab.container is not None and self.widget.page_num(tab.container) >= 0
                   for tab in self.pages.values())

    def _sd_update_hero(self, page):
        """The field always stays in the first row of the section, before and after searching, so nothing jumps and
        the row is never empty on the left, as in every other section. While there are no searches, the lonely
        "New search ×" tab is hidden and the field gets the focus."""

        home = self.sd_search_home
        start = (home is not None and page is not None and page is self.sd_new_search_page
                 and not self._sd_has_searches())

        if self.sd_new_search_page is not None:
            tab_widget = self.tab_labels[self.sd_new_search_page].container.get_parent()

            if tab_widget is not None:
                tab_widget.set_visible(not start)

        if start and not self.sd_hero:
            idle_add(self._sd_focus_field_idle)

        self.sd_hero = start

    def _sd_focus_field_idle(self):
        self.window.search_entry.grab_focus()
        return False

    def _sd_is_field_focused(self):

        focus_widget = self.window.search_entry.get_root().get_focus()
        return focus_widget is not None and focus_widget.is_ancestor(self.window.search_entry)

    def _sd_on_field_pressed(self, _gesture, _num_presses, pos_x, pos_y):

        # Later, once the click has put the cursor where it was made, but before drawing: while results arrive, the
        # ordinary idle time took most of a second to come
        if not self._sd_is_field_focused():
            GLib.idle_add(self._sd_select_field_idle, priority=GLib.PRIORITY_HIGH_IDLE)

        # A click on the list comes through here too, as it hangs from the field: picking a search doesn't open it again
        entry = self.window.search_entry
        self.sd_opens_recent_on_release = (
            0 <= pos_y <= entry.get_height()
            and entry.get_icon_at_pos(int(pos_x), int(pos_y)) != Gtk.EntryIconPosition.SECONDARY)

    def _sd_on_field_event(self, controller, *_args):
        """The list of recent searches opens when the button is released, never while it's pressed: on Windows, a window
        that shows up in the middle of a click can take the release, and then the field, which believes that the button
        is still down, also gets the next click, made on "Wishes" or any other button."""

        event = controller.get_current_event()  # the one of the signal can come empty

        if (self.sd_opens_recent_on_release and event is not None
                and event.get_event_type() in {Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.TOUCH_END}):
            self.sd_opens_recent_on_release = False
            GLib.idle_add(self._sd_open_recent_idle, priority=GLib.PRIORITY_HIGH_IDLE)

        return False

    def _sd_open_recent_idle(self):

        if self._sd_is_field_focused():
            self.sd_recent_flyout.open()

        return False

    def _sd_select_field_idle(self):

        entry = self.window.search_entry

        if self._sd_is_field_focused() and not entry.get_selection_bounds():
            entry.select_region(0, -1)

        return False

    def _sd_on_focus_field(self, *_args):

        if self.window.current_page_id != self.window.search_page.id:
            return False

        if not self.window.search_title.get_mapped():
            self.on_new_search_tab()

        self.window.search_entry.grab_focus()
        return True

    def sd_update_filters_proxy(self):
        """"Filters 2" shows the filters of the open search, in the bar of its results."""

        button = getattr(self, "sd_filters_button", None)

        if button is None:
            return

        tab = self.sd_filters_tab
        old_bar = button.get_parent()
        new_bar = tab.add_wish_button.get_parent() if tab is not None else None

        if old_bar is not new_bar:
            button.set_active(False)

            if old_bar is not None:
                old_bar.remove(button)

            if new_bar is not None:
                new_bar.prepend(button)

        button.set_visible(tab is not None)

        if tab is None:
            return

        num_filters = tab.num_enabled_filters
        self.sd_filters_count.set_label(str(num_filters))
        self.sd_filters_count.set_visible(num_filters > 0)

        if getattr(tab, "sd_filters_panel", None) is None and button.get_active() != tab.filters_button.get_active():
            button.set_active(tab.filters_button.get_active())

    def sd_update_toolbar_texts(self):
        """In a narrow window the last quick filter was cut. What the row can do without goes first: "Filters" keeps
        only its funnel, with the name in the tooltip, and then the count says only the results, with the users in the
        tooltip."""

        tab = self.sd_filters_tab
        row = self.sd_filters_button.get_parent()

        if tab is None or row is None or row.get_width() <= 0 or tab.sd_summary_label is None:
            return

        def get_text_width(label, text):
            return label.create_pango_layout(text).get_pixel_size()[0]

        filters_label, summary_label = self.sd_filters_label, tab.sd_summary_label
        results_text, whole_text = tab.sd_summary_texts
        name_width = (get_text_width(filters_label, filters_label.get_text())
                      + filters_label.get_parent().get_spacing())
        whole_width = get_text_width(summary_label, whole_text)

        # As wide as the row would like to be with all its texts
        needed_width = (row.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
                        - row.get_margin_start() - row.get_margin_end()
                        + (0 if filters_label.get_visible() else name_width)
                        + whole_width - get_text_width(summary_label, summary_label.get_text()))
        has_name = needed_width <= row.get_width()
        has_users = has_name or needed_width - name_width <= row.get_width()

        if has_name != filters_label.get_visible():
            filters_label.set_visible(has_name)
            self.sd_filters_button.set_tooltip_text(None if has_name else filters_label.get_text())

        text = whole_text if has_users else results_text

        if text != summary_label.get_text():
            summary_label.set_text(text)
            summary_label.set_tooltip_text(None if has_users else whole_text)

    def _sd_on_filters_proxy_toggled(self, button):
        """Opens the filters of the open search in a flyout under "Filters N", as "Wishes" opens its own."""

        tab = self.sd_filters_tab
        panel = getattr(tab, "sd_filters_panel", None)

        if not button.get_active() or panel is None:
            self.sd_filters_popover.popdown()
            return

        # The parent of the panel is a box inside the flyout, never the flyout itself, and it has no remove()
        if self.sd_filters_popover.get_child() is not panel:
            self.sd_filters_popover.set_child(panel)

        tab.sd_reset_filter_choices()
        self.sd_filters_popover.popup()
        tab.filter_include_combobox.grab_focus()

    def update_search_tab_count(self, page):
        """The tab's label: the search text and its number of results."""

        tab_label = self.tab_labels.get(page.container)

        if tab_label is None or not page.show_page:
            return

        text = page.text if page.mode_label is None else f"({page.mode_label}) {page.text}"

        # The same figure as "2,500+ results" on the right, with its "+"
        tab_label.set_name_and_count(text, page.get_count_text() if page.num_results_matching else "")

    def on_switch_search_page(self, _notebook, page, _page_num):

        if self.wishes_data is not None:
            self._sd_move_bar(page)

        if self.window.current_page_id != self.window.search_page.id:
            return

        for tab in self.pages.values():
            if tab.container != page:
                continue

            self.window.update_title()
            break

    def on_search_mode(self, action, state):

        action.set_state(state)
        search_mode = state.get_string()

        if search_mode == SearchMode.ROOMS:
            # Set from the menu of a room: the scope says which one
            room_name = self.room_search_combobox.get_text()
            self.window.search_mode_label.set_label(_("Room: %s") % room_name if room_name else self.modes[search_mode])
        else:
            self.window.search_mode_label.set_label(self.modes[search_mode])

        scope_icon = getattr(self, "sd_scope_icon", None)

        if scope_icon is not None:
            # The small icon says where you search
            scope_icon.set_from_icon_name({
                SearchMode.BUDDIES: "sd-users-symbolic",
                SearchMode.ROOMS: "sd-fl-chat-multiple-symbolic",
                SearchMode.USER: "sd-person-symbolic"
            }.get(search_mode, "sd-globe-symbolic"))

            # Always in the accent colour, "Everyone" too
            add_css_class(scope_icon, "sd-scope-narrow")

        self.user_search_combobox.set_visible(search_mode == SearchMode.USER)
        # The room is never picked here: it comes from the menu of the room
        self.room_search_combobox.set_visible(False)

        # Hide popover after click
        self.window.search_mode_button.get_popover().set_visible(False)

    def search_in_room(self, room_name):
        """From the "Search in this room" item of a room you're in: Search opens with the scope set to that room and
        the field ready to type."""

        self.room_search_combobox.set_text(room_name)
        self.window.lookup_action("search-mode").change_state(GLib.Variant.new_string(SearchMode.ROOMS))
        self.window.change_main_page(self.window.search_page)
        self.window.search_entry.grab_focus()

    def on_search(self):

        text = self.window.search_entry.get_text().strip()

        if not text:
            return

        mode = self.window.lookup_action("search-mode").get_state().get_string()
        room_name = self.room_search_combobox.get_text()
        username = self.user_search_combobox.get_text()
        users = [username] if username else []

        if mode == SearchMode.ROOMS and not room_name:
            return

        if mode == SearchMode.USER and not username.strip():
            # Who to search is missing (without a name, it would search your own files)
            self.window.user_search_entry.grab_focus()
            return

        self.search_combobox.set_text("")
        core.search.do_search(text, mode, room=room_name, users=users)

    def on_search_suggestion(self, *_args):
        """A search picked in the list under the field (click, or arrows and Enter) goes out right away."""
        self.on_search()

    def populate_search_history(self):

        self.search_combobox.freeze()

        if not config.sections["searches"]["enable_history"]:
            self.search_combobox.clear()
        else:
            for term in islice(config.sections["searches"]["history"], core.search.SEARCH_HISTORY_LIMIT):
                self.search_combobox.append(str(term))

        self.search_combobox.unfreeze()

    def add_search_history_item(self, term):

        if not config.sections["searches"]["enable_history"]:
            return

        self.search_combobox.remove_id(term)
        self.search_combobox.prepend(term)

        while self.search_combobox.get_num_items() > core.search.SEARCH_HISTORY_LIMIT:
            self.search_combobox.remove_pos(-1)

    # In a narrow window, the less useful columns of the results step aside
    COMPACT_HIDDEN_COLUMNS = ("size",)

    def on_compact_changed(self, is_compact, pages=None):

        for page in pages or self.pages.values():
            if page.sd_albums:
                page.tree_view.set_compact_hidden(self.COMPACT_HIDDEN_COLUMNS, is_compact)

    def create_page(self, token, text, mode=None, mode_label=None, room_name=None, users=None,
                    show_page=True):

        page = self.pages.get(token)

        if page is None:
            self.pages[token] = page = Search(
                self, text=text, token=token, mode=mode, mode_label=mode_label,
                room_name=room_name, users=users, show_page=show_page)
            self.on_compact_changed(sdlayout.is_compact(), pages=(page,))
        else:
            mode_label = page.mode_label

        if not show_page:
            return page

        if mode_label is not None:
            text = f"({mode_label}) {text}"

        self.append_page(
            page.container, text,
            focus_callback=page.on_focus, read_callback=page.on_read, close_callback=page.on_close
        )
        page.set_label(self.get_tab_label_inner(page.container))

        return page

    def add_search(self, token, search, switch_page=True):

        mode = search.mode
        mode_label = None
        room_name = search.room
        users = search.users

        if mode == SearchMode.ROOMS:
            mode_label = room_name.strip() if room_name else ""

        elif mode == SearchMode.USER:
            mode_label = ",".join(users)

        elif mode == SearchMode.BUDDIES:
            mode_label = _("Buddies")

        self.create_page(token, search.term, mode, mode_label, room_name=room_name, users=users)

        if switch_page:
            self.show_search(token)

        if getattr(self, "sd_new_search_page", None) is not None:
            # The empty search becomes this search
            self.remove_page(self.sd_new_search_page)

        self.add_search_history_item(search.term)

    def repeat_search(self, token, search, switch_page=True):
        """The same search as one that is open: its tab again, and whoever hasn't answered yet is added to it."""

        page = self.pages.get(token)

        if page is None:
            return

        page.wait_for_more_results()

        if switch_page:
            self.show_search(token)

        if getattr(self, "sd_new_search_page", None) is not None:
            self.remove_page(self.sd_new_search_page)

        if self.get_current_page() is page.container:
            # The tab doesn't change, so nothing else puts the search back in the field
            self.search_combobox.set_text(page.text)

        self.add_search_history_item(search.term)

    def show_search(self, token):

        page = self.pages.get(token)

        if page is None:
            return

        self.set_current_page(page.container)
        self.window.change_main_page(self.window.search_page)

        # Coming from another section, the section puts the cursor in its field first. High priority: with results
        # pouring in, a normal idle comes seconds later, when you may already be typing the next search
        GLib.idle_add(self._sd_focus_search_idle, page, priority=GLib.PRIORITY_HIGH_IDLE)

    def _sd_focus_search_idle(self, page):

        # It can be closed meanwhile
        if (page in self.pages.values() and self.get_current_page() is page.container
                and not self.sd_is_recent_list_open()):
            page.on_focus()

        return False

    def sd_is_recent_list_open(self):
        """You've gone back to the field for another search: the cursor stays there."""
        return self.sd_recent_flyout.is_open()

    def remove_search(self, token):

        page = self.pages.get(token)

        if page is None:
            return

        # Closed while results come in: the rest of an answer has nowhere to go, and there is nothing to count
        page.sd_response_steps = None
        self.sd_pages_to_count.discard(page)

        if page is self.sd_responding_page:
            self.sd_responding_page = None

        page.clear()

        if page.container in self.sd_recent_pages:
            self.sd_recent_pages.remove(page.container)

        if page is getattr(self, "sd_filters_tab", None):
            # The button of the filters outlives the search it's in
            self.sd_filters_tab = None
            self.sd_update_filters_proxy()

        if page.show_page:
            self.remove_page(page.container, page_args=(page.text, page.mode, page.room_name, page.searched_users))

        del self.pages[token]
        page.destroy()

    def search_failed(self, token, is_offline=False):

        page = self.pages.get(token)

        if is_offline:
            # The empty page promises the search goes out when you connect: keep that promise
            self.sd_offline_tokens.add(token)

        if page is not None:
            page.search_failed(is_offline)

    def _sd_send_offline_searches(self, msg):

        if not msg.success:
            return

        tokens, self.sd_offline_tokens = self.sd_offline_tokens, set()

        for token in sorted(tokens):
            if token in core.search.searches:
                if token in self.pages:
                    self.pages[token].wait_for_more_results()

                core.search.send_search_request(token)

        for page in self.pages.values():
            page.update_connection()

    def _sd_keep_interrupted_searches(self, _msg):
        """A search that was still waiting for its first results goes out again when you connect."""

        for token, page in self.pages.items():
            if page.is_waiting_for_results():
                self.sd_offline_tokens.add(token)

            page.update_connection()

    def set_quick_filters(self, quick_filters):

        config.sections["searches"]["sd_quick_filters"][:] = quick_filters
        config.write_configuration()

        for page in self.pages.values():
            page.update_quick_filter_chips()
            page.sync_filter_chips()

    def clear_search_history(self, on_undone=None):
        """With Undo. on_undone: what else to put back then."""

        history = config.sections["searches"]["history"]

        def undo():
            # What you've searched for since then stays on top
            terms = config.sections["searches"]["history"]
            config.sections["searches"]["history"] = terms + [term for term in history if term not in terms]
            config.write_configuration()
            self.search_combobox.clear()
            self.populate_search_history()

            if on_undone is not None:
                on_undone()

        if history:
            show_note(_("Recent searches deleted"), undo=undo)

        self.search_combobox.freeze()
        self.search_combobox.set_text("")

        config.sections["searches"]["history"] = []
        config.write_configuration()

        self.search_combobox.clear()
        self.search_combobox.unfreeze()

    def add_filter_history_item(self, filter_id, value):
        for page in self.pages.values():
            page.add_filter_history_item(filter_id, value)

    def clear_filter_history(self):

        # Clear filter history in config
        for filter_id in ("filterin", "filterout", "filtertype", "filtersize", "filterbr", "filterlength", "filtercc"):
            config.sections["searches"][filter_id] = []

        config.write_configuration()

        # Update filters in search tabs
        for page in self.pages.values():
            page.filters_undo = page.FILTERS_EMPTY
            page.populate_filter_history()

    # Results a few at a time #

    RESPONSES_TIME = 0.006  # seconds in a row: with 60 frames per second there are 16.7 ms for everything
    RESPONSES_MAX_TIME = 0.08  # seconds in a row, while more answers come than fit in that
    RESPONSES_PAUSE = 10    # ms, for the window to draw. Longer after a step that took longer
    COUNT_DELAY = 200       # ms

    def _sd_on_response(self, msg):
        """The answers of the users come in bunches, ten times per second. Added all at once, the window stopped for up
        to a third of a second just when the tab opens, so they wait here and go in between frames."""

        self.sd_responses.append(msg)
        self.sd_num_responses += 1

        if self.sd_responses_source_id is None:
            self.sd_responses_added_at = monotonic()  # the time without answers doesn't count
            # Not when idle: on Windows, while "Searching…" pulses there is always a frame to draw first, and the
            # results would wait until you went to another section
            self.sd_responses_source_id = GLib.timeout_add(self.RESPONSES_PAUSE, self._sd_add_responses)

    def _sd_add_responses(self):

        # As long as the window took to draw since the last time. With a fixed time, a list that takes long to draw got
        # its results seconds after they had arrived
        started_at = monotonic()
        ends_at = started_at + min(max(started_at - self.sd_responses_added_at, self.RESPONSES_TIME),
                                   self.RESPONSES_MAX_TIME)
        self.sd_is_adding_responses = True
        waiting_views = []

        try:
            waiting_views = self._sd_expect_waiting_files()

            while self.sd_responses or self.sd_responding_page is not None:
                page = self.sd_responding_page

                if page is None:
                    msg = self.sd_responses.popleft()
                    self.sd_responding_page = page = self._sd_get_response_page(msg)

                    if page is not None:
                        page.sd_start_response(msg)

                elif self.pages.get(page.token) is not page or not page.sd_continue_response():
                    # All in, or the search was closed meanwhile
                    self.sd_responding_page = None

                if monotonic() >= ends_at:
                    break

        except Exception:
            # This one is lost, not those that come after it
            self.sd_responding_page = None
            raise

        finally:
            for view in waiting_views:
                # Now, not in a moment, so that it counts in the pause
                view.show_new_rows()

            self.sd_is_adding_responses = False
            self.sd_responses_added_at = monotonic()
            has_more = bool(self.sd_responses) or self.sd_responding_page is not None
            # At least half of the time is for the window. The longer the list, the longer it takes to show it again,
            # and with thousands of rows it stopped for seconds
            pause = max(self.RESPONSES_PAUSE, int((self.sd_responses_added_at - started_at) * 1000))
            self.sd_responses_source_id = GLib.timeout_add(pause, self._sd_add_responses) if has_more else None

        return GLib.SOURCE_REMOVE

    def _sd_expect_waiting_files(self):
        """One by one, each row makes GTK go through the list again, and they never caught up with what arrived.
        Returns the lists that now wait for show_new_rows()."""

        num_files = {}
        views = []

        for msg in self.sd_responses:
            num_files[msg.token] = (
                num_files.get(msg.token, 0) + len(msg.public_files or ()) + len(msg.private_files or ()))

        for token, num_page_files in num_files.items():
            page = self.pages.get(token)

            if page is not None and not page.sd_holding and page.num_results_found < page.max_results:
                page.tree_view.expect_new_rows(num_page_files)
                views.append(page.tree_view)

        return views

    def sd_get_num_added_responses(self):
        return self.sd_num_responses - len(self.sd_responses) - int(self.sd_responding_page is not None)

    def sd_count_later(self, page):
        """The number of results changes a few times per second, not in every frame: each one measures the row of tabs
        again. True if it's left for later."""

        if not self.sd_is_adding_responses:
            return False

        self.sd_pages_to_count.add(page)

        if self.sd_count_timer_id is None:
            self.sd_count_timer_id = GLib.timeout_add(self.COUNT_DELAY, self._sd_count_pages)

        return True

    def _sd_count_pages(self):

        self.sd_count_timer_id = None
        pages = self.sd_pages_to_count
        self.sd_pages_to_count = set()

        for page in pages:
            if self.pages.get(page.token) is page:
                # Not closed meanwhile
                page.update_result_counter()

        return GLib.SOURCE_REMOVE

    def file_search_response(self, msg):

        page = self._sd_get_response_page(msg)

        if page is not None:
            page.file_search_response(msg)

    def _sd_get_response_page(self, msg):
        """The search an answer is for, or None if it isn't wanted any more."""

        page = self.pages.get(msg.token)

        if page is None:
            search_item = core.search.searches.get(msg.token)

            if search_item is None:
                return None

            if self.wishes_data is not None:
                # The results of a wish searched on its own don't open a tab: core.wishes keeps them, and the flyout and
                # the bell say when one is found
                return None

            search_term = search_item.term
            mode = SearchMode.WISHLIST
            mode_label = _("Wish")
            page = self.create_page(msg.token, search_term, mode, mode_label, show_page=False)

        # No more things to add because we've reached the result limit
        if page.num_results_found >= page.max_results:
            core.search.remove_allowed_token(msg.token)
            page.update_result_counter()
            return None

        return page

    def add_wish(self, wish, _search):
        self.update_wish_button(wish)

    def rename_wish(self, current_wish, new_wish, _search):
        self.update_wish_button(current_wish)
        self.update_wish_button(new_wish)

    def remove_wish(self, wish):
        self.update_wish_button(wish)

    def update_wish_filters(self, wish, _search):

        for page in self.pages.values():
            if page.mode == SearchMode.WISHLIST and page.text == wish:
                page.update_wish_filters()

    def update_wish_button(self, wish):

        for page in self.pages.values():
            if page.text == wish:
                page.update_wish_button()


# Locked results: everything in the row a bit dimmed, 55 % in dark and 64 % in light, which keeps above 5:1 contrast in
# both (dark text fades faster on a light card)
def get_locked_alpha():
    # The lock and "Request access" already say it; the text keeps its normal colour
    return "100%"


def get_locked_file_tooltip(tree_view, row):
    """Why a file has a lock. Other files: GTK's usual tooltip when the name doesn't fit."""

    if tree_view.get_row_value(row, "filename") and not tree_view.get_row_value(row, "public_data"):
        return _("Locked: this person only lets in the people they choose. Ask for access and they "
                 "decide; if they say yes, it downloads.")

    return None


class Search:  # pylint: disable=too-many-public-methods

    FILTER_GENERIC_FILE_TYPES = (
        ("audio", FileTypes.AUDIO),
        ("executable", FileTypes.EXECUTABLE),
        ("image", FileTypes.IMAGE),
        ("video", FileTypes.VIDEO),
        ("document", FileTypes.DOCUMENT),
        ("text", FileTypes.TEXT),
        ("archive", FileTypes.ARCHIVE)
    )
    FILTER_PRESETS = {
        "filterbr": ("!0", "128 <=192", ">192 <320", "=320", ">320"),
        "filtersize": (">50MiB", ">20MiB <=50MiB", ">10MiB <=20MiB", ">5MiB <=10MiB", "<=5MiB"),
        "filtertype": ("audio", "image", "video", "document", "text", "archive", "!executable", "audio image text"),
        "filterlength": (">15:00", ">8:00 <=15:00", ">5:00 <=8:00", ">2:00 <=5:00", "<=2:00")
    }
    FILTER_SPLIT_DIGIT_PATTERN = re.compile(r"(?:[|&\s])+(?<![<>!=]\s)")  # [pipe, ampersand, space]
    FILTER_SPLIT_TEXT_PATTERN = re.compile(r"(?:[|&,;\s])+(?<!!\s)")      # [pipe, ampersand, comma, semicolon, space]
    FILTERS_EMPTY = {
        "filterin": (None, ""),
        "filterout": (None, ""),
        "filtersize": (None, ""),
        "filterbr": (None, ""),
        "filterslot": (False, False),
        "filtercc": (None, ""),
        "filtertype": (None, ""),
        "filterlength": (None, ""),
        "filterpublic": (False, False),
        "sd_lossless": (False, False),
        "sd_hires": (False, False),
        "sd_16bit": (False, False),
        "sd_lossless_format": (None, ""),
        "sd_hide_owned": (False, False),
        "sd_music_only": (False, False),
    }
    SOULDIGGER_FILTERS = ("sd_lossless", "sd_hires", "sd_16bit", "sd_lossless_format", "sd_hide_owned",
                          "sd_music_only")
    # The types in the list that aren't sound: they have neither a bitrate nor a duration
    FILTER_SILENT_TYPES = frozenset(("image", "document text", "archive"))
    # The formats in the menu of "Lossless": id and extensions (an .m4a is ALAC by its bitrate, see is_lossless)
    LOSSLESS_FORMATS = (("flac", "FLAC", {"flac"}), ("wav", "WAV", {"wav"}), ("aiff", "AIFF", {"aif", "aiff", "aifc"}),
                        ("alac", "ALAC", {"alac", "m4a"}), ("ape", "APE", {"ape"}), ("wv", "WavPack", {"wv"}),
                        ("dsd", "DSD", {"dsf", "dff"}))

    def __init__(self, searches, text, token, mode, mode_label, room_name, users, show_page):

        (
            self.add_wish_button,
            self.add_wish_icon,
            self.add_wish_label,
            self.clear_undo_filters_button,
            self.clear_undo_filters_icon,
            self.container,
            self.expand_button,
            self.expand_icon,
            self.filter_bitrate_container,
            self.filter_bitrate_entry,
            self.filter_country_container,
            self.filter_country_entry,
            self.filter_exclude_container,
            self.filter_exclude_entry,
            self.filter_file_size_container,
            self.filter_file_size_entry,
            self.filter_file_type_container,
            self.filter_file_type_entry,
            self.filter_include_container,
            self.filter_include_entry,
            self.filter_length_container,
            self.filter_length_entry,
            self.filter_public_files_button,
            self.filter_slot_available_button,
            self.filters_button,
            self.filters_container,
            self.filters_label,
            self.grouping_button,
            self.info_bar_container,
            self.results_button,
            self.results_label,
            self.retry_button,
            self.store_filters_button,
            self.tree_container
        ) = ui.load(scope=self, path="search.ui")

        self.searches = searches
        self.window = searches.window

        self.text = text
        self.token = token
        self.mode = mode
        self.mode_label = mode_label
        self.room_name = room_name
        self.searched_users = users
        self.show_page = show_page
        self.initialized = False
        self.users = {}
        self.folders = {}
        self.all_data = []
        self.grouping_mode = None
        self.row_id = 0
        self.sd_moved_row_id = -1
        self.sd_response_steps = None
        self.sd_albums_to_open = set()
        # "Collapse all" pressed: results that keep arriving stay folded until "Expand all"
        self.sd_folded = False
        self.filters = {}
        self.filters_undo = self.FILTERS_EMPTY
        self.populating_filters = False
        self.refiltering = False
        self.num_enabled_filters = 0
        self.num_results_found = 0
        self.num_results_visible = 0
        # For the page of a search with no songs: how many files have been looked at, and what they were
        self.sd_num_checked_types = self.sd_num_songs_found = self.sd_num_other_files = 0

        # A minute after a search to Everyone, one that found nothing you can download becomes an idea for a wish
        self.sd_idea_timer_id = None

        if mode == SearchMode.GLOBAL:
            self.sd_idea_timer_id = GLib.timeout_add_seconds(60, self._sd_note_wish_idea)

        # Use dict instead of list for faster membership checks
        self.selected_users = {}
        self.selected_results = {}

        self.info_bar = InfoBar(parent=self.info_bar_container, button=self.retry_button)

        # Combo boxes
        self.filter_include_combobox = ComboBox(
            container=self.filter_include_container, has_entry=True, has_entry_completion=False,
            entry=self.filter_include_entry, item_selected_callback=self.on_refilter)

        self.filter_exclude_combobox = ComboBox(
            container=self.filter_exclude_container, has_entry=True, has_entry_completion=False,
            entry=self.filter_exclude_entry, item_selected_callback=self.on_refilter)

        self.filter_file_type_combobox = ComboBox(
            container=self.filter_file_type_container, has_entry=True, has_entry_completion=False,
            enable_arrow_keys=not SOULDIGGER_THEME_ENABLED, entry=self.filter_file_type_entry,
            item_selected_callback=self.on_filter_item_selected)

        self.filter_file_size_combobox = ComboBox(
            container=self.filter_file_size_container, has_entry=True, has_entry_completion=False,
            enable_arrow_keys=not SOULDIGGER_THEME_ENABLED, entry=self.filter_file_size_entry,
            item_selected_callback=self.on_filter_item_selected)

        self.filter_bitrate_combobox = ComboBox(
            container=self.filter_bitrate_container, has_entry=True, has_entry_completion=False,
            enable_arrow_keys=not SOULDIGGER_THEME_ENABLED, entry=self.filter_bitrate_entry,
            item_selected_callback=self.on_filter_item_selected)

        self.filter_length_combobox = ComboBox(
            container=self.filter_length_container, has_entry=True, has_entry_completion=False,
            enable_arrow_keys=not SOULDIGGER_THEME_ENABLED, entry=self.filter_length_entry,
            item_selected_callback=self.on_filter_item_selected)

        self.filter_country_combobox = ComboBox(
            container=self.filter_country_container, has_entry=True, has_entry_completion=False,
            entry=self.filter_country_entry, item_selected_callback=self.on_refilter)

        list_view_class = get_list_view_class()

        # One row per user and folder
        self.sd_albums = list_view_class is ColumnTreeView
        self.sd_num_result_rounds = 1

        self.tree_view = list_view_class(
            self.window, parent=self.tree_container, name="file_search",
            persistent_sort=True, multi_select=True, activate_row_callback=self.on_row_activated,
            focus_in_callback=self.on_refilter,
            **({"column_overrides": self.get_album_column_overrides(),
                "group_sort_callback": self._get_sort_group} if self.sd_albums else {}),
            columns={
                # Visible columns
                "user": {
                    "column_type": "text",
                    "title": _("User"),
                    "width": 200,
                    "sensitive_column": "public_data"
                },
                "country": {
                    "column_type": "icon",
                    "title": _("Country"),
                    "width": 30,
                    "hide_header": True
                },
                "speed": {
                    "column_type": "number",
                    "title": _("Speed"),
                    "width": 125,
                    "sort_column": "speed_data",
                    "sensitive_column": "public_data"
                },
                "in_queue": {
                    "column_type": "number",
                    "title": _("In Queue"),
                    "width": 110,
                    "sort_column": "in_queue_data",
                    "sensitive_column": "public_data"
                },
                "private": {
                    "column_type": "icon",
                    "title": _("Private"),
                    "width": 35,
                    "sort_column": "public_data",
                    "hide_header": True,
                    "sensitive_column": "public_data"
                },
                "folder": {
                    "column_type": "text",
                    "title": _("Folder"),
                    "width": 200,
                    "expand_column": True,
                    "sensitive_column": "public_data"
                },
                "file_type": {
                    "column_type": "icon",
                    "title": _("File Type"),
                    "width": 40,
                    "hide_header": True,
                    "sensitive_column": "public_data"
                },
                "filename": {
                    "column_type": "text",
                    "title": _("Filename"),
                    "width": 200,
                    "expand_column": True,
                    "sensitive_column": "public_data"
                },
                "downloading": {
                    "column_type": "icon",
                    "title": _("Downloading"),
                    "width": 25,
                    "hide_header": True,
                    "sensitive_column": "public_data"
                },
                "size": {
                    "column_type": "number",
                    "title": _("Size"),
                    "width": 170,
                    "sort_column": "size_data",
                    "sensitive_column": "public_data"
                },
                "quality": {
                    "column_type": "number",
                    "title": _("Quality"),
                    "width": 160,
                    "sort_column": "bitrate_data",
                    "sensitive_column": "public_data",
                    "tooltip_callback": self.on_quality_tooltip
                },
                "length": {
                    "column_type": "number",
                    "title": _("Duration"),
                    "width": 100,
                    "sort_column": "length_data",
                    "sensitive_column": "public_data"
                },

                # Hidden data columns
                "speed_data": {"data_type": GObject.TYPE_UINT},
                "in_queue_data": {"data_type": GObject.TYPE_UINT},
                "size_data": {"data_type": GObject.TYPE_UINT64},
                "bitrate_data": {"data_type": GObject.TYPE_UINT},
                "length_data": {"data_type": GObject.TYPE_UINT},
                "public_data": {"data_type": GObject.TYPE_BOOLEAN},
                "file_data": {"data_type": GObject.TYPE_PYOBJECT},
                "id_data": {
                    "data_type": GObject.TYPE_INT,
                    "default_sort_type": "ascending",
                    "iterator_key": True
                }
            }
        )

        self.sd_summary_label = None
        self.sd_summary_spinner = None
        self.sd_chips = {}
        self.sd_chips_box = None
        self.sd_quick_chips = []
        self.sd_updating_chips = False
        # "Only music" starts on (Settings › Search, or a click on the chip, turns it off)
        self.sd_filter_choices = {}
        self.sd_extra_filters = {"sd_lossless": False, "sd_hires": False, "sd_16bit": False,
                                 "sd_lossless_format": "", "sd_hide_owned": False,
                                 "sd_music_only": self._sd_starts_with_music_only()}
        self.sd_held_rows = []
        self.sd_held_users = set()
        self.sd_answered_users = set()  # also those whose results the filters hide: a repeated search skips them
        self.sd_answered_paths = {}     # user: files, only when the search goes out with and without accents
        # The same album from several users in one row
        self.sd_album_keys = sdsources.AlbumKeys()
        self.sd_folder_keys = {}      # user + folder: album key
        self.sd_folder_qualities = {}  # user + folder: (rank, AlbumQuality) of its best format
        # user + folder: [(file name, attributes, other formats)] when it mixes formats, most files first
        self.sd_folder_formats = {}
        self.sd_key_sources = {}      # album key: {user + folder} that are (or go) in the list
        self.sd_album_rows = {}       # album key: its row
        self.sd_regroup_timer_id = None
        self.sd_regroup_pending = False
        self.sd_holding = False
        self.sd_hold_timer_id = None
        self.sd_awaits_focus = False
        self.sd_download_tip = None
        self.sd_new_results_revealer = None
        self.sd_new_results_button = None

        self.sd_people = {}

        if self.sd_albums:
            self.tree_view.group_row_class = "sd-group-row"
            self.tree_view.banned_row_callback = self.is_banned_row
            self.tree_view.default_sort_key_callback = self.get_result_sort_key

            # Drag what you've selected to Transfers to download it
            from pynicotine.gtkgui.sddragresults import add_drag_source  # pylint: disable=import-outside-toplevel
            add_drag_source(self)

            # "214 results · 38 users" right after the filters, which change it, instead of the counter on the left
            self.results_button.get_parent().set_visible(False)
            self.expand_button.set_visible(False)
            self.sd_summary_texts = ("", "")  # the results, and with the users too
            self.sd_summary_label = Gtk.Label(xalign=0, margin_start=6)  # 12 with the spacing of the bar
            add_css_class(self.sd_summary_label, "sd-toolbar-summary")
            # While results are still arriving, a progress ring after the count: when it goes, the count doesn't move
            self.sd_summary_spinner = Spinner("sd-inline-spinner", valign=Gtk.Align.CENTER, visible=False,
                                              tooltip_text=_("Results are still arriving"))
            summary_box = Gtk.Box(spacing=8, hexpand=True)
            summary_box.append(self.sd_summary_label)
            summary_box.append(self.sd_summary_spinner)
            self.add_wish_button.get_parent().insert_child_after(
                summary_box, self.results_button.get_parent())

            # "Filters" is one button for all the searches, in Searches
            self.filters_button.set_visible(False)

            # A thin line between "214 results · 38 users" and the next button
            summary_separator = self.sd_summary_separator = Gtk.Separator(
                orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            add_css_class(summary_separator, "sd-summary-sep")
            # Nothing after it: saving a search as a wish is in the Wishes flyout
            summary_separator.set_visible(False)
            self.add_wish_button.get_parent().insert_child_after(summary_separator, summary_box)

            # The same button as in Transfers to fold or open all the albums at once, at the right end. Its tooltip
            # says what it will do and shows above it
            self.sd_fold_button = Gtk.Button(icon_name="sd-collapse-all-symbolic", valign=Gtk.Align.CENTER,
                                             halign=Gtk.Align.END, hexpand=True)
            add_css_class(self.sd_fold_button, "flat")
            add_css_class(self.sd_fold_button, "sd-toolbar-button")
            add_css_class(self.sd_fold_button, "sd-fold-all")
            self.sd_fold_button.connect("clicked", self.on_sd_fold_all)
            fold_motion = Gtk.EventControllerMotion()
            fold_motion.connect("enter", lambda *_args: self.update_sd_fold_button())
            self.sd_fold_button.add_controller(fold_motion)
            summary_box.append(self.sd_fold_button)
            self.update_sd_fold_button()
            sdlayout.tooltip_above(self.sd_fold_button)
            self._create_filter_chips()
            self._create_state_view()
            self._sd_put_toolbar_in_card()
            self._create_new_results_pill()

        # Popup menus
        self.popup_menu_users = UserPopupMenu(self.window.application, tab_name="search")

        self.popup_menu_copy = PopupMenu(self.window.application)
        self.popup_menu_copy.add_items(
            ("#" + _("Copy File Path"), self.on_copy_file_path),
            ("#" + _("Copy File URL"), self.on_copy_file_url),
            ("#" + _("Copy Folder URL"), self.on_copy_folder_url)
        )

        self.popup_menu = FilePopupMenu(
            self.window.application, parent=self.tree_view.widget, callback=self.on_popup_menu
        )
        if SOULDIGGER_THEME_ENABLED:
            # The results' context menu
            self.popup_menu.add_items(
                ("#" + "download_files", self.on_download_files),
                ("#" + "download_folders", self.on_download_folders),
                ("#" + "download_files_to", self.on_download_files_to)
            )
            # Only for a song you have
            self.popup_menu.add_items(("=" + _("Open your copy"), self._on_sd_open_copy))
            self.popup_menu.add_expand_item(self.tree_view)
            # The same order as in Transfers
            self.popup_menu.add_items(
                ("", None),
                # Only for what you can't download: it makes a wish that comes true when someone has it unlocked
                ("=" + _("Tell me when it's unlocked"), self.on_wish_unlocked),
                ("", None),
                ("#" + _("Copy slsk:// link"), self.on_copy_file_url),
                # The person's menu, the same everywhere, in "name ›" (see populate_popup_menu_users)
                ("@", self.popup_menu_users),
                ("", None),
                # Last, as in Windows
                ("#" + _("Properties"), self.on_file_properties)
            )
            self.popup_menu.update_model()
            self.popup_menu.set_accel_label(_("Properties"), "<Alt>Return")
        else:
            self.popup_menu.add_items(
                ("#" + "download_files", self.on_download_files),
                ("#" + "download_files_to", self.on_download_files_to),
                ("#" + "download_folders", self.on_download_folders),
                ("", None),
                ("#" + _("Properties"), self.on_file_properties),
                ("", None),
                ("#" + _("View User _Profile"), self.on_user_profile),
                ("#" + _("_Browse Folder"), self.on_browse_folder),
                ("", None),
                (">" + _("_Copy"), self.popup_menu_copy),
                (">" + _("User Actions"), self.popup_menu_users)
            )

        self.tab_menu = PopupMenu(self.window.application)
        self.tab_menu.add_items(
            ("#" + _("Edit…"), self.on_edit_search),
            ("#" + _("Search _Again"), self.on_search_again),
            ("#" + _("Copy Search Term"), self.on_copy_search_term),
            ("", None),
            ("#" + _("Close All Tabs…"), self.on_close_all_tabs),
            ("#" + _("_Close Tab"), self.on_close)
        )

        self.popup_menus = (
            self.popup_menu, self.popup_menu_users, self.popup_menu_copy, self.tab_menu
        )

        # Key bindings
        for widget in (self.container, self.tree_view.widget):
            Accelerator("<Primary>f", widget, self.on_show_filter_bar_accelerator)

        Accelerator("Escape", self.filters_container, self.on_close_filter_bar_accelerator)
        Accelerator("<Alt>Return", self.tree_view.widget, self.on_file_properties_accelerator)

        # Grouping
        self.expanding = False
        self.expand_mode = config.sections["searches"]["expand_results"]
        self.expand_button.set_active(self.expand_mode != "none")
        self.expand_button.connect("toggled", self.on_toggle_expand_all)
        self.update_expand_state()

        menu = create_grouping_menu(self.window, config.sections["searches"]["group_searches"], self.on_toggle_grouping)
        self.grouping_button.set_menu_model(menu)

        if GTK_API_VERSION >= 4:
            inner_button = next(iter(self.grouping_button))
            add_css_class(widget=inner_button, css_class="image-button")

        # Workaround for GTK bug where clicks stop working after clicking inside popover once
        if GTK_API_VERSION >= 4 and os.environ.get("GDK_BACKEND") == "broadway":
            popover = list(self.grouping_button)[-1]
            popover.set_has_arrow(False)

        # Filter button widgets
        self.filter_buttons = {
            "filterslot": self.filter_slot_available_button,
            "filterpublic": self.filter_public_files_button
        }

        # Filter combobox widgets
        self.filter_comboboxes = {
            "filterin": self.filter_include_combobox,
            "filterout": self.filter_exclude_combobox,
            "filtersize": self.filter_file_size_combobox,
            "filterbr": self.filter_bitrate_combobox,
            "filtercc": self.filter_country_combobox,
            "filtertype": self.filter_file_type_combobox,
            "filterlength": self.filter_length_combobox
        }

        # Filter text entry widgets
        for filter_id, combobox in self.filter_comboboxes.items():
            combobox.entry.filter_id = filter_id

            buffer = combobox.entry.get_buffer()
            buffer.connect_after("deleted-text", self.on_filter_entry_deleted_text)

            if GTK_API_VERSION == 3:
                add_css_class(combobox.dropdown, "dropdown-scrollbar")

        self.filter_public_files_button.set_visible(_shows_locked_results())
        self.filters_button.set_active(config.sections["searches"]["filters_visible"])
        self.store_filters_button.set_visible(core.search.is_wish(self.text))
        self.populate_filter_history()
        self.populate_default_filters()

        # Wishlist
        self.update_wish_button()

    def clear(self):
        self.clear_model(stored_results=True)

    def _create_filter_chips(self):
        """One-click filters. Most fill in Nicotine+'s result filters; "FLAC 24 bits" and "Hide What I Have" are
        Digsikah's own."""

        self.sd_chips_box = chips_box = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        add_css_class(chips_box, "sd-filter-chips")

        for chip_id, label in (
            # First, and on by default: covers, scans and videos only show if you turn it off. Downloading a whole
            # folder still brings its covers
            ("music_only", _("Only music")),
            # Every lossless format, not only FLAC (WAV, AIFF, ALAC…)
            ("flac", _("Lossless")),
            ("mp3_320", _("MP3 320")),
            # "No queue": who can start sending to you now
            ("free_slot", _("No queue")),
            ("hide_owned", _("Hide what I have"))
        ):
            chip = Gtk.ToggleButton(label=label)
            add_css_class(chip, "sd-chip")
            chip.connect("toggled", self.on_filter_chip_toggled, chip_id)

            if chip_id == "flac":
                chips_box.append(self._create_lossless_split(chip))
            else:
                chips_box.append(chip)

            self.sd_chips[chip_id] = chip

        chips_row = self.add_wish_button.get_parent()
        # In a narrow window the last chips are cut instead of making the window wider
        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        chips_scroll = shrinkable(chips_box)
        chips_row.prepend(chips_scroll)

        if hasattr(self.searches, "sd_filters_label"):
            # The row, when the window changes; the filters, when the count of results needs more room
            for widget in (chips_row, chips_scroll):
                on_new_width(widget, self.searches.sd_update_toolbar_texts)

        # The result filters go one under the other when there's no room for two in a row
        flow_box = self.filters_container.get_child().get_first_child()

        if isinstance(flow_box, Gtk.FlowBox):
            flow_box.set_min_children_per_line(1)

        # Same 12 px from the edge as the list below
        chips_row.set_margin_start(12)
        chips_row.set_margin_end(0)  # it ends where the list ends
        self.update_quick_filter_chips()

        # In the filters panel: keep these filters as a chip
        save_button = Gtk.Button(
            label=_("Save as quick filter"), valign=Gtk.Align.START, tooltip_text=_("Add a chip with these filters"))
        add_css_class(save_button, "flat")
        save_button.connect("clicked", self.on_save_quick_filter)
        self.clear_undo_filters_button.get_parent().append(save_button)
        self.sd_save_quick_button = save_button
        self._sd_build_filters_panel()

    def _sd_build_filters_panel(self):
        """The filters of a search in a 360 px flyout under "Filters N", as the flyouts of Wishes and of the bell: two
        columns, each filter with its label above. Type, bitrate, size and duration are picked in plain words, and
        "Customize…" keeps Nicotine+'s field for any condition. With lossless files, the bitrate is the resolution. The
        two icon buttons (free slot, lock) are check boxes with words."""

        from pynicotine.gtkgui.widgets.sdcountrypicker import CountryPicker  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sddropdown import create_dropdown  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdfilterchoice import FilterChoice  # pylint: disable=import-outside-toplevel

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=360)
        add_css_class(panel, "sd-filters-flyout-box")
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True,
                        margin_start=16, margin_end=16, margin_top=16, margin_bottom=16)

        def take(container, combobox, example):
            """The field, out of the old row of filters. No icon in front: the label says what it is."""

            parent = container.get_parent()

            if isinstance(parent, Gtk.FlowBoxChild):
                parent.set_child(None)
            else:
                parent.remove(container)

            container.set_hexpand(True)
            container.set_valign(Gtk.Align.CENTER)
            combobox.entry.set_placeholder_text(example)
            combobox.entry.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY, None)
            combobox.entry.set_width_chars(6)
            combobox.entry.set_max_width_chars(6)
            return container

        def add_field(text, widget, focus_widget, column, row):
            """The label and the field, in a box that is returned to hide it or to turn it off."""

            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            label = Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, mnemonic_widget=focus_widget)
            add_css_class(label, "sd-t2")
            box.append(label)
            box.append(widget)
            grid.attach(box, column, row, 1, 1)
            return box

        def add_check(text, toggle_button, row):
            check = Gtk.CheckButton(label=text)
            toggle_button.bind_property("active", check, "active",
                                        GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
            toggle_button.bind_property("visible", check, "visible", GObject.BindingFlags.SYNC_CREATE)
            grid.attach(check, 0, row, 2, 1)

        for column, (text, container, combobox, example, tooltip) in enumerate((
            (_("Must have"), self.filter_include_container, self.filter_include_combobox, _("e.g. live"),
             _("Any of several words: live|remix")),
            (_("Without"), self.filter_exclude_container, self.filter_exclude_combobox, _("e.g. karaoke"),
             _("None of several words: karaoke|cover"))
        )):
            combobox.entry.set_tooltip_text(tooltip)
            add_field(text, take(container, combobox, example), combobox.entry, column, 0)

        fields = {}

        for index, (filter_id, text, container, example, tooltip) in enumerate((
            ("filtertype", _("Type"), self.filter_file_type_container, _("e.g. flac wav"),
             _("Several types: flac wav. All but one: !mp3")),
            ("filterbr", _("Bitrate"), self.filter_bitrate_container, _("e.g. 320"),
             _("In kbps. More than 192 and less than 320: >192 <320")),
            ("filtersize", _("Size"), self.filter_file_size_container, _("e.g. >10m <1g"),
             _("More than 10 MB and less than 1 GB: >10m <1g")),
            ("filterlength", _("Duration"), self.filter_length_container, _("e.g. >6:00"),
             _("More than 6 min and less than 12: >6:00 <12:00"))
        )):
            combobox = self._sd_get_filter_combobox(filter_id)
            combobox.entry.set_tooltip_text(tooltip)
            choice = self.sd_filter_choices[filter_id] = FilterChoice(
                text, combobox, take(container, combobox, example), self._get_filter_options(filter_id),
                lambda condition, filter_id=filter_id: self._sd_on_filter_picked(filter_id, condition),
                get_condition=self._sd_get_type_condition if filter_id == "filtertype" else None)
            fields[filter_id] = add_field(text, choice.widget, choice.dropdown, index % 2, 1 + index // 2)

        # In the place of the bitrate when only lossless files are left: there, what tells them apart are the bits
        self.sd_resolution_dropdown = create_dropdown(
            [_("Any value")] + [text for _resolution, text in self._get_resolutions()], halign=Gtk.Align.START)
        set_name(self.sd_resolution_dropdown, _("Resolution"))
        self.sd_resolution_dropdown.connect("notify::selected", self._sd_on_resolution_picked)
        fields["resolution"] = add_field(
            _("Resolution"), self.sd_resolution_dropdown, self.sd_resolution_dropdown, 1, 1)
        self.sd_filter_fields = fields
        self._sd_update_filter_fields()

        # The country picker shared with Discover (flag and name, several at once), not a field for codes; it writes the
        # codes into Nicotine+'s country filter, which stays hidden
        self.sd_country_picker = CountryPicker(
            self.on_country_picked, get_counts=self._get_result_countries, any_text=_("Any value"))
        self.sd_country_picker.widget.set_halign(Gtk.Align.START)
        add_field(_("Country"), self.sd_country_picker.widget, self.sd_country_picker.widget, 0, 3)
        add_check(_("Only users without a queue"), self.filter_slot_available_button, 4)
        add_check(_("Only files without a lock"), self.filter_public_files_button, 5)
        panel.append(grid)
        panel.append(Gtk.Separator())

        footer = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_top=12, margin_bottom=12)
        self.sd_clear_filters_button = Gtk.Button(label=_("Clear Filters"), valign=Gtk.Align.CENTER, hexpand=True,
                                                  halign=Gtk.Align.START)
        add_css_class(self.sd_clear_filters_button, "flat")
        add_css_class(self.sd_clear_filters_button, "sd-link")  # as "New" of Wishes and "Mark all as read"
        self.sd_clear_filters_button.connect("clicked", self.on_clear_undo_filters)
        footer.append(self.sd_clear_filters_button)
        self.sd_save_quick_button.get_parent().remove(self.sd_save_quick_button)
        remove_css_class(self.sd_save_quick_button, "flat")
        self.sd_save_quick_button.set_valign(Gtk.Align.CENTER)
        footer.append(self.sd_save_quick_button)
        panel.append(footer)

        self.sd_filters_panel = panel
        self.filters_container.set_visible(False)

    def _sd_get_filter_combobox(self, filter_id):
        return {
            "filtertype": self.filter_file_type_combobox,
            "filterbr": self.filter_bitrate_combobox,
            "filtersize": self.filter_file_size_combobox,
            "filterlength": self.filter_length_combobox
        }[filter_id]

    @staticmethod
    def _get_filter_options(filter_id):
        """The conditions with words of their own, in order."""

        return {
            "filtertype": (
                ("mp3", "MP3"),
                ("flac", "FLAC"),
                ("lossless", _("Lossless")),  # not a condition of the field: it's the "Lossless" chip
                ("audio", _("Audio")),
                ("image", _("Images")),
                ("video", _("Videos")),
                ("document text", _("Documents")),
                ("archive", _("Compressed files"))
            ),
            "filterbr": (
                (">=320", _("320 kbps or more")),
                (">=192 <320", _("192 to 320 kbps")),
                ("<192", _("Under 192 kbps"))
            ),
            "filtersize": (
                (">50MiB", _("Over 50 MB")),
                (">20MiB <=50MiB", _("20 to 50 MB")),
                (">10MiB <=20MiB", _("10 to 20 MB")),
                (">5MiB <=10MiB", _("5 to 10 MB")),
                ("<=5MiB", _("Up to 5 MB"))
            ),
            "filterlength": (
                (">15:00", _("Over 15 min")),
                (">8:00 <=15:00", _("8 to 15 min")),
                (">5:00 <=8:00", _("5 to 8 min")),
                (">2:00 <=5:00", _("2 to 5 min")),
                ("<=2:00", _("Up to 2 min"))
            )
        }[filter_id]

    @staticmethod
    def _get_resolutions():
        """Those of a lossless file, the same in "Filters" and in the ˅ of "Lossless"."""
        return ("16", _("16 bits")), ("24", _("24 bits or more"))

    def _get_resolution(self):

        if self.sd_extra_filters["sd_hires"]:
            return "24"

        return "16" if self.sd_extra_filters["sd_16bit"] else ""

    def _set_lossless(self, is_lossless_only, format_id="", resolution=""):
        """What the "Lossless" chip and its ˅ filter."""

        self.sd_extra_filters["sd_lossless"] = is_lossless_only
        self.sd_extra_filters["sd_lossless_format"] = format_id if is_lossless_only else ""
        self.sd_extra_filters["sd_hires"] = is_lossless_only and resolution == "24"
        self.sd_extra_filters["sd_16bit"] = is_lossless_only and resolution == "16"

    def _set_type_and_bitrate(self, file_type, bitrate=""):
        """Both at once: the list isn't filtered halfway, with only one of them changed."""

        was_populating = self.populating_filters
        self.populating_filters = True
        self.filter_file_type_combobox.set_text(file_type)
        self.filter_bitrate_combobox.set_text(bitrate)
        self.populating_filters = was_populating

    def _sd_get_type_condition(self):
        """What "Type" shows: "Lossless" when the chip is on, whatever its format, except FLAC, with a name there."""

        file_type = self.filter_file_type_combobox.get_text().strip()
        return "lossless" if self.sd_extra_filters["sd_lossless"] and not file_type else file_type

    def _sd_on_filter_picked(self, filter_id, condition):

        if filter_id != "filtertype":
            self.populating_filters = True
            self._sd_get_filter_combobox(filter_id).set_text(condition)
            self.populating_filters = False
            self.on_refilter()
            return

        is_lossless_type = condition in {"flac", "lossless"}

        # The bitrate stays only between types that have the same ones: 320 kbps says nothing of a FLAC
        keeps_bitrate = not is_lossless_type and condition not in self.FILTER_SILENT_TYPES
        bitrate = self.filter_bitrate_combobox.get_text() if keeps_bitrate else ""

        self._set_lossless(is_lossless_type, "flac" if condition == "flac" else "", self._get_resolution())
        self._set_type_and_bitrate("" if condition == "lossless" else condition, bitrate)

        if condition in self.FILTER_SILENT_TYPES:
            self.populating_filters = True
            self.filter_length_combobox.set_text("")
            self.populating_filters = False

        if condition in self.FILTER_SILENT_TYPES or condition == "video":
            # "Only music" is on by default and would leave the list empty
            self.sd_extra_filters["sd_music_only"] = False

        self.on_refilter()

    def on_filter_item_selected(self, combobox, item_id):
        """An item of the list of a field where the condition is written."""

        choice = self.sd_filter_choices.get(combobox.entry.filter_id)

        if choice is None:
            self.on_refilter()
            return

        choice.pick(item_id)

    def _sd_on_resolution_picked(self, *_args):

        if self.sd_updating_chips:
            return

        position = self.sd_resolution_dropdown.get_selected()
        resolution = self._get_resolutions()[position - 1][0] if position else ""
        self.sd_lossless_resolution_action.change_state(GLib.Variant("s", resolution))

    def _sd_update_filter_fields(self):
        """Only what the type has: a lossless file is told apart by its resolution, not by its bitrate, and an image or
        a document has neither bitrate nor duration. A condition that is set is always in sight, to take it out."""

        fields = getattr(self, "sd_filter_fields", None)

        if fields is None:
            return

        resolution = self._get_resolution()
        has_bitrate = bool(self.filter_bitrate_combobox.get_text())
        shows_resolution = (self.sd_extra_filters["sd_lossless"] or bool(resolution)) and not has_bitrate
        is_silent = self.filter_file_type_combobox.get_text().strip() in self.FILTER_SILENT_TYPES

        fields["filterbr"].set_visible(not shows_resolution)
        fields["resolution"].set_visible(shows_resolution)
        fields["filterbr"].set_sensitive(not is_silent or has_bitrate)
        fields["filterlength"].set_sensitive(not is_silent or bool(self.filter_length_combobox.get_text()))

        was_updating = self.sd_updating_chips
        self.sd_updating_chips = True
        self.sd_resolution_dropdown.set_selected(("", "16", "24").index(resolution))
        self.sd_updating_chips = was_updating

    def sd_reset_filter_choices(self):
        for choice in self.sd_filter_choices.values():
            choice.reset()

    def on_country_picked(self, codes):
        self.filter_country_combobox.set_text(" ".join(codes))
        self.on_refilter()

    def _get_result_countries(self):
        """How many users of these results are from each country, for the top of the picker."""

        users = {}

        for row in self.all_data:
            code = (row[1] or "").rpartition("-")[2].upper()

            if len(code) == 2 and code != "XX":
                users.setdefault(code, set()).add(row[0])

        return {code: len(usernames) for code, usernames in users.items()}

    def _create_lossless_split(self, chip):
        """The "Lossless" chip as a Windows SplitButton (the same piece as "Give access"): a click on the chip keeps
        every lossless format; the arrow picks one format (FLAC, WAV…) and the resolution (16 bits, 24 bits or more)."""

        actions = Gio.SimpleActionGroup()
        self.sd_lossless_format_action = Gio.SimpleAction.new_stateful(
            "format", GLib.VariantType.new("s"), GLib.Variant("s", ""))
        self.sd_lossless_format_action.connect("change-state", self.on_lossless_menu_changed)
        actions.add_action(self.sd_lossless_format_action)
        self.sd_lossless_resolution_action = Gio.SimpleAction.new_stateful(
            "resolution", GLib.VariantType.new("s"), GLib.Variant("s", ""))
        self.sd_lossless_resolution_action.connect("change-state", self.on_lossless_menu_changed)
        actions.add_action(self.sd_lossless_resolution_action)

        menu = Gio.Menu()
        formats = Gio.Menu()
        item = Gio.MenuItem.new(_("Every lossless format"), None)
        item.set_action_and_target_value("sdlossless.format", GLib.Variant("s", ""))
        formats.append_item(item)

        for format_id, name, _extensions in self.LOSSLESS_FORMATS:
            item = Gio.MenuItem.new(name, None)
            item.set_action_and_target_value("sdlossless.format", GLib.Variant("s", format_id))
            formats.append_item(item)

        menu.append_section(_("Format"), formats)
        resolutions = Gio.Menu()

        for resolution_id, label in (("", _("Any resolution")), *self._get_resolutions()):
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value("sdlossless.resolution", GLib.Variant("s", resolution_id))
            resolutions.append_item(item)

        menu.append_section(_("Resolution"), resolutions)

        menu_button = Gtk.MenuButton(menu_model=menu, icon_name="sd-chevron-down-symbolic",
                                     tooltip_text=_("Choose the format and the resolution"))
        add_css_class(menu_button, "sd-chip")
        self.sd_lossless_menu_button = menu_button

        split = sdlayout.split_button(chip, menu_button)
        add_css_class(split, "sd-chip-split")
        split.insert_action_group("sdlossless", actions)
        self.sd_lossless_chip = chip
        return split

    def on_lossless_menu_changed(self, action, value):

        action.set_state(value)
        format_id = self.sd_lossless_format_action.get_state().get_string()

        if self.sd_updating_chips:
            return

        self.sd_updating_chips = True

        # Picking in the menu turns the chip on (as the other chips, MP3 320 goes off)
        self.sd_chips["flac"].set_active(True)
        self.sd_chips["mp3_320"].set_active(False)
        self._set_lossless(True, format_id, self.sd_lossless_resolution_action.get_state().get_string())
        # "FLAC" is also a type of "Filters": both say the same
        self._set_type_and_bitrate("flac" if format_id == "flac" else "")
        self._update_lossless_label()
        self.sd_updating_chips = False
        self.on_refilter()

    def _update_lossless_label(self):
        """"Lossless", or what the menu picked: "FLAC", "Lossless · 24-bit", "FLAC · 24-bit"."""

        chip = getattr(self, "sd_lossless_chip", None)

        if chip is None:
            return

        if chip.get_active():
            add_css_class(self.sd_lossless_menu_button, "sd-on")
        else:
            remove_css_class(self.sd_lossless_menu_button, "sd-on")

        format_id = self.sd_extra_filters["sd_lossless_format"]
        name = next((name for key, name, _extensions in self.LOSSLESS_FORMATS if key == format_id), _("Lossless"))
        resolution = {"16": _("16-bit"), "24": _("24-bit")}.get(self._get_resolution())
        chip.set_label(f"{name} · {resolution}" if resolution else name)

    def on_filter_chip_toggled(self, chip, chip_id):

        if self.sd_updating_chips:
            return

        self.sd_updating_chips = True
        active = chip.get_active()

        if chip_id == "free_slot":
            self.filter_slot_available_button.set_active(active)

        elif chip_id == "hide_owned":
            self.sd_extra_filters["sd_hide_owned"] = active

        elif chip_id == "music_only":
            self.sd_extra_filters["sd_music_only"] = active

        else:
            # Lossless and MP3 320 go one at a time
            for other_id in ("flac", "mp3_320"):
                if other_id != chip_id and active:
                    self.sd_chips[other_id].set_active(False)

            file_type = bitrate = ""

            if active and chip_id == "mp3_320":
                file_type = "mp3"
                bitrate = ">=320"

            # Turning "Lossless" off forgets what its menu picked
            self._set_lossless(active and chip_id == "flac")
            self._reset_lossless_menu()
            self._set_type_and_bitrate(file_type, bitrate)
            self._update_lossless_label()

        self.sd_updating_chips = False
        self.on_refilter()

    def sync_filter_chips(self):
        """The chips show what the filters do, also when they're changed by hand."""

        if not self.sd_chips:
            return

        file_type = self.filters.get("filtertype", (None, ""))[1]
        bitrate = self.filters.get("filterbr", (None, ""))[1]
        lossless = self.sd_extra_filters["sd_lossless"]
        states = {
            "flac": lossless,
            "mp3_320": file_type == "mp3" and bitrate == ">=320",
            "free_slot": bool(self.filters.get("filterslot", (False, False))[1]),
            "hide_owned": self.sd_extra_filters["sd_hide_owned"],
            "music_only": self.sd_extra_filters["sd_music_only"]
        }
        for choice in self.sd_filter_choices.values():
            choice.sync()

        self.sd_updating_chips = True

        for chip_id, active in states.items():
            self.sd_chips[chip_id].set_active(active)

        self._reset_lossless_menu()
        self._update_lossless_label()
        self._sd_update_filter_fields()

        if getattr(self, "sd_country_picker", None) is not None:
            country_text = str(self.filters.get("filtercc", (None, ""))[1] or "")
            self.sd_country_picker.set_codes(code for code in country_text.split() if not code.startswith("!"))

        current = self._get_quick_filter_values()

        for chip, values in self.sd_quick_chips:
            chip.set_active(self._with_flac_type(values) == current)

        self.sd_updating_chips = False

    def _reset_lossless_menu(self):
        """The ˅ of "Lossless" shows what the filters say (also after a quick filter or "Clear filters")."""

        if getattr(self, "sd_lossless_format_action", None) is None:
            return

        self.sd_lossless_format_action.set_state(GLib.Variant("s", self.sd_extra_filters["sd_lossless_format"]))
        self.sd_lossless_resolution_action.set_state(
            GLib.Variant("s", self._get_resolution()))

    # Save as Quick Filter #

    def _get_quick_filter_values(self):
        """The filters as they are now, in a form that can be saved."""

        values = {filter_id: h_value for filter_id, (_value, h_value) in self.filters.items() if h_value}
        return values

    @staticmethod
    def _with_flac_type(values):
        """The filters of a chip saved when the FLAC of "Type" and the one of "Lossless" were two filters."""

        if values.get("filtertype") == "flac" or values.get("sd_lossless_format") == "flac":
            return {**values, "filtertype": "flac", "sd_lossless": True, "sd_lossless_format": "flac"}

        return values

    @staticmethod
    def _get_quick_filter_name(values):
        """A short name for the chip: "MP3 320 · Free Slot", "FLAC 24 bits · -live"."""

        parts = []
        file_type = str(values.get("filtertype", ""))
        bitrate = str(values.get("filterbr", ""))

        if file_type.lower() == "mp3" and bitrate == ">=320":
            parts.append(_("MP3 320"))
            bitrate = ""

        elif file_type and file_type != values.get("sd_lossless_format"):
            parts.append(dict(Search._get_filter_options("filtertype")).get(file_type, file_type.upper()))

        format_id = values.get("sd_lossless_format")
        format_name = next((name for key, name, _extensions in Search.LOSSLESS_FORMATS if key == format_id), None)

        if format_name:
            parts.append(format_name)

        elif values.get("sd_lossless"):
            parts.append(_("Lossless"))

        if values.get("sd_hires"):
            parts.append(_("24-bit"))

        elif values.get("sd_16bit"):
            parts.append(_("16-bit"))

        if bitrate:
            words = dict(Search._get_filter_options("filterbr"))
            parts.append(words.get(bitrate) or _("%s kbps") % bitrate)

        for filter_id in ("filtersize", "filterlength"):
            if values.get(filter_id):
                condition = str(values[filter_id])
                parts.append(dict(Search._get_filter_options(filter_id)).get(condition, condition))

        if values.get("filtercc"):
            parts.append(str(values["filtercc"]))

        if values.get("filterin"):
            parts.append("+" + str(values["filterin"]))

        if values.get("filterout"):
            parts.append("-" + str(values["filterout"]))

        for filter_id, label in (
            ("filterslot", _("No queue")),
            ("filterpublic", _("Public")),
            ("sd_hide_owned", _("Not mine")),
            ("sd_music_only", _("Only music"))
        ):
            if values.get(filter_id):
                parts.append(label)

        return " · ".join(parts)

    def update_quick_filter_chips(self):

        if self.sd_chips_box is None:
            return

        for chip, _values in self.sd_quick_chips:
            self.sd_chips_box.remove(chip)

        self.sd_quick_chips.clear()

        for values in config.sections["searches"]["sd_quick_filters"]:
            chip = Gtk.ToggleButton(label=self._get_quick_filter_name(values), tooltip_text=_("Right-click to remove"))
            add_css_class(chip, "sd-chip")
            chip.connect("toggled", self.on_quick_filter_toggled, values)

            add_context_click(chip, partial(self.on_quick_filter_menu, chip, values))

            self.sd_chips_box.append(chip)
            self.sd_quick_chips.append((chip, values))

    def on_quick_filter_toggled(self, chip, values):

        if self.sd_updating_chips:
            return

        filters = dict(self.FILTERS_EMPTY)

        if chip.get_active():
            for filter_id, h_value in values.items():
                filters[filter_id] = (None, h_value)

        self.set_filters(filters)

    def on_quick_filter_menu(self, chip, values, pos_x, pos_y):
        return popup_actions(
            chip, [[(_("Remove"), lambda: self.on_remove_quick_filter(values), None, None)]], pos_x, pos_y)

    def on_remove_quick_filter(self, values):

        quick_filters = config.sections["searches"]["sd_quick_filters"]

        if values not in quick_filters:
            return

        before = quick_filters[:]
        # The menu is still closing over it
        idle_add(self.searches.set_quick_filters, [other for other in before if other != values])
        show_note(_("Filter removed"), undo=lambda: self.searches.set_quick_filters(before))

    def on_save_quick_filter(self, *_args):

        values = self._get_quick_filter_values()
        quick_filters = config.sections["searches"]["sd_quick_filters"]

        if not values or values in quick_filters:
            return

        quick_filters.append(values)
        config.write_configuration()

        for page in self.searches.pages.values():
            page.update_quick_filter_chips()

        self.sync_filter_chips()

    def get_album_column_overrides(self):
        """Columns, in order: File, Size, Quality, Queue · speed."""

        hidden = {"default_visible": False}
        return {
            # Locked files: the lock after the name, the name a bit dimmed, why on hover, and their "Request access"
            # button always visible
            "filename": {"title": _("File"), "expander_column": True, "use_markup": True, "position": 0,
                         "narrow_width": 240, "text_callback": self.get_album_title_text, "sensitive_column": None,
                         "sort_value_callback": self.get_title_sort_value,
                         # Cut in the middle: a long path keeps the user at the start and the album at the end
                         "ellipsize": Pango.EllipsizeMode.MIDDLE,
                         "start_icon_callback": self.get_flag_icon, "start_icon_classes": ("sd-cell-flag",),
                         "start_icon_tooltip_callback": self.get_flag_tooltip,
                         "end_icon_column": "private", "tooltip_callback": get_locked_file_tooltip,
                         "tag_callback": self._get_state_tag},
            "size": {"position": 1, "width": 100, "sensitive_column": None, "use_markup": True,
                     "text_callback": self.get_size_text, "sort_value_callback": self.get_size_sort_value},
            "quality": {"column_type": "text", "position": 2, "width": 170, "narrow_width": 118, "use_markup": True,
                        "text_callback": self.get_quality_text, "sensitive_column": None,
                        "sort_value_callback": self.get_quality_sort_value,
                        "header_info": _("What the other person's program says about the file. A FLAC can be an MP3 "
                                         "in disguise: when the download finishes, Digsikah can check it and mark "
                                         "it with a ✓ or as “Suspicious FLAC”.")},
            # Duration, as in Browse (same width, after Quality): an extended version or a radio edit stands apart at
            # once. Only on songs: a search brings the songs that match, so their total isn't that of the album. In a
            # narrow window (half a screen) it steps aside, so the names can be read
            "length": {"column_type": "text", "position": 3, "width": 64, "hide_when_narrow": True, "use_markup": True,
                       "text_callback": self.get_length_text, "sensitive_column": None,
                       "sort_value_callback": self.get_length_sort_value},
            "speed": {"column_type": "text", "title": _("Queue · Speed"), "position": 4, "width": 170,
                      "narrow_width": 134, "use_markup": True, "text_callback": self.get_queue_speed_text,
                      "sensitive_column": None},
            "row_action": {"virtual": True, "column_type": "button", "title": "", "hide_header": True,
                           "position": 5, "width": 130, "pinned": True, "label_callback": self.get_row_action,
                           "click_callback": self.on_row_action,
                           "css_classes": ("sd-row-download", "sd-row-request")},
            "user": hidden,
            "country": hidden,
            "in_queue": hidden,
            "private": hidden,
            "folder": hidden,
            "file_type": hidden,
            "downloading": hidden
        }

    @staticmethod
    def get_flag_icon(tree_view, row):
        """The flag before the user of a folder row, as in the lists of users. Off by default: with many results, the
        colors of the flags draw more attention than the music."""

        if not config.sections["searches"]["sd_show_flags"]:
            return None, None

        if (tree_view.get_row_value(row, "filename")
                or isinstance(tree_view.get_row_value(row, "file_data"), SdAlbumGroup)):
            return None, None

        return tree_view.get_row_value(row, "country") or None, "sd-cell-flag"

    def get_flag_tooltip(self, tree_view, row):

        icon_name, _css_class = self.get_flag_icon(tree_view, row)

        if not icon_name:
            return None

        country_code = icon_name[-2:].upper()
        country_name = core.network_filter.COUNTRIES.get(country_code)
        return f"{country_name} ({country_code})" if country_name else _("Unknown country")

    def is_banned_row(self, tree_view, row):

        username = tree_view.get_row_value(row, "user")
        return bool(username) and bool(self.get_person_order(username)[0])

    def get_album_title_text(self, tree_view, row):
        """File rows: the file name. Folder rows: user and folder (after the flag, if it shows). People you banned:
        at the end, dimmed, with "Banned by you"."""

        filename = tree_view.get_row_value(row, "filename")
        username = tree_view.get_row_value(row, "user")
        is_banned = bool(username) and self.get_person_order(username)[0]

        if filename:
            text = escape_markup(filename, quote=False)

            if is_banned:
                return text

            if not tree_view.get_row_value(row, "public_data"):
                return f"<span alpha='{get_locked_alpha()}'>{text}</span>"

            return text

        file_data = tree_view.get_row_value(row, "file_data")

        if isinstance(file_data, SdAlbumGroup):
            # "Miles Davis — Kind of Blue (1959)   5 files"; its users are inside
            num_files = ngettext("%(num)s file", "%(num)s files", file_data.num_tracks) % {
                "num": humanize(file_data.num_tracks)}
            num_users = len(file_data.sources)
            # "15 files · 2 users" goes here, not in the Size column
            num_files += " · " + ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}
            return (f"<span weight='600'>{escape_markup(file_data.title, quote=False)}</span>"
                    f"   <span weight='normal' alpha='70%'>{escape_markup(num_files, quote=False)}</span>")

        folder_path = file_data.path if file_data is not None else ""

        if folder_path.startswith("@@"):
            # Nicotine+ and Digsikah send "@@shareid\folder": the id means nothing to people
            folder_path = folder_path.partition("\\")[2]

        text = (f"<span weight='600'>{escape_markup(username, quote=False)}</span>"
                # 70 % rather than 60 %, to keep 5:1 contrast on the grey album row in both light and dark
                f"    <span weight='normal' alpha='70%'>{escape_markup(folder_path, quote=False)}</span>")

        if not is_banned and not tree_view.get_row_value(row, "public_data"):
            # Only locked files in this folder: dimmed like its files, and at the end of the list
            text = f"<span alpha='{get_locked_alpha()}'>{text}</span>"

        if is_banned:
            # Outside the f-string: inside one, the text didn't reach the translations and stayed in English
            banned_text = escape_markup(_("Banned by you"), quote=False)
            # The whole row is in one grey (sd-banned-row), so only the name keeps its weight
            text = (f"<span weight='normal'><span weight='600'>{escape_markup(username, quote=False)}</span>"
                    f"   ·   {banned_text}   ·   {escape_markup(folder_path, quote=False)}</span>")

        return text

    @staticmethod
    def get_row_action(tree_view, row):
        """The button inside a row: Download (on hover) on albums and folders, always the whole folder, or Request
        Access for locked files (downloading one is what sends the request). A folder with locked files has one
        "Request access" for all of them, always visible; on the locked files themselves it only shows on hover (CSS),
        so a folder of 12 locked files doesn't show 12 buttons. Nothing on what you have already asked for: its mark
        says so (_get_state_tag)."""

        if Search.is_asked_for(tree_view, row):
            return "", None

        if not tree_view.get_row_value(row, "filename"):
            if getattr(row, "sd_has_locked", False) or (
                    tree_view.get_row_value(row, "file_data") is not None
                    and not tree_view.get_row_value(row, "public_data")):
                return _("Request access"), "sd-row-request"

            if tree_view.get_row_value(row, "file_data") is not None:
                # An album of several users: from whoever gives it first
                return _("Download"), "sd-row-download", "sd-arrow-download-symbolic"

            return "", None

        if not tree_view.get_row_value(row, "public_data"):
            return _("Request access"), "sd-row-request"

        # No "Download" on each file: a double click, Return or the right click download it, as always in Soulseek, and
        # a button that stays after downloading is noise
        return "", None

    def on_row_action(self, tree_view, row):

        self.selected_results.clear()
        self.selected_users.clear()

        if self.get_row_action(tree_view, row)[1] == "sd-row-download":
            self._sd_download_album(row)
            return

        self.select_result(row)

        if not tree_view.get_row_value(row, "filename"):
            # A folder's "Request access": only its locked files, not the free ones next to them
            for row_id, iterator in list(self.selected_results.items()):
                if tree_view.get_row_value(iterator, "public_data"):
                    del self.selected_results[row_id]

        self.on_download_files(from_folder=not tree_view.get_row_value(row, "filename"))

    def _sd_download_album(self, album_iterator):
        """"Download" on an album or folder row: the whole folder, in its own folder, as "Download folder" does. Of an
        album of several users, the folder of who gives it first."""

        self._sd_close_download_tip()
        folder_path = self.tree_view.get_row_value(album_iterator, "file_data").path
        username = self.tree_view.get_row_value(album_iterator, "user")
        folder_data = self.folders.get(username + folder_path)

        if folder_data is None:
            return

        files = []
        locked_paths = []

        for iterator in folder_data[1]:
            file_data = self.tree_view.get_row_value(iterator, "file_data")

            if not self.tree_view.get_row_value(iterator, "public_data"):
                locked_paths.append(file_data.path)
                continue

            files.append((file_data.path, self.tree_view.get_row_value(iterator, "size_data"), file_data.attributes))
            file_data.is_downloading = True
            self.tree_view.set_row_value(iterator, "downloading", "folder-download-symbolic")

        self.searches.sd_download_whole_folder(username, folder_path, files, locked_paths)

    @staticmethod
    def _get_download(tree_view, row):

        file_data = tree_view.get_row_value(row, "file_data")

        if core.downloads is None or file_data is None:
            return None

        return core.downloads.transfers.get(tree_view.get_row_value(row, "user") + file_data.path)

    @staticmethod
    def is_asked_for(tree_view, row):
        """Whether it's in Downloads: a file, all the locked files of a folder, or a folder that you asked for whole
        (one song of it doesn't count: the rest can still be downloaded)."""

        if tree_view.get_row_value(row, "filename"):
            return Search._get_download(tree_view, row) is not None

        children = tuple(row.children or ())

        if not children:
            return False

        if not tree_view.get_row_value(children[0], "filename"):
            # An album, or a user: from any of their folders
            return any(Search.is_asked_for(tree_view, child) for child in children)

        if getattr(row, "sd_has_locked", False):
            return all(Search._get_download(tree_view, child) is not None for child in children
                       if not tree_view.get_row_value(child, "public_data"))

        downloads = (Search._get_download(tree_view, child) for child in children)
        return any(download is not None and download.num_folder_songs for download in downloads)

    @staticmethod
    def get_row_quality(row, file_data):
        """The AlbumQuality of an album or folder row, or None. A folder that mixes formats names the one with most
        files first, then the others, not its best file alone."""

        if isinstance(file_data, SdAlbumGroup):
            return file_data.best_quality[1] if file_data.best_quality is not None else None

        return getattr(row, "sd_formats", None)

    @staticmethod
    def get_quality_text(tree_view, row):

        filename = tree_view.get_row_value(row, "filename")
        file_data = tree_view.get_row_value(row, "file_data")

        if not filename:
            # An album row shows its best quality, and each user's folder inside it, its own; so does a single user's
            # folder, so a folded list tells the same about every row
            quality = Search.get_row_quality(row, file_data)
            return format_album_quality(quality, markup=True) if quality is not None else ""

        if file_data is None:
            return ""

        text = format_quality(filename, file_data.attributes, markup=True)

        if text and not tree_view.get_row_value(row, "public_data"):
            text = f"<span alpha='{get_locked_alpha()}'>{text}</span>"

        return text

    @staticmethod
    def get_folder_size(tree_view, row):
        """What the files of a folder add up to. On an album row, the size of the copy that "Download" takes, the one
        whose quality and queue the row shows."""

        file_data = tree_view.get_row_value(row, "file_data")

        if isinstance(file_data, SdAlbumGroup):
            row = file_data.sources.get(file_data.best_source[1]) if file_data.best_source else None

        return getattr(row, "sd_size", 0)

    @staticmethod
    def get_title_sort_value(tree_view, row, _is_descending):
        """The name that the row shows."""

        filename = tree_view.get_row_value(row, "filename")

        if filename:
            return filename

        file_data = tree_view.get_row_value(row, "file_data")

        if isinstance(file_data, SdAlbumGroup):
            return file_data.title

        folder_path = file_data.path if file_data is not None else ""

        if folder_path.startswith("@@"):
            folder_path = folder_path.partition("\\")[2]

        return f"{tree_view.get_row_value(row, 'user')} {folder_path}"

    @staticmethod
    def get_size_sort_value(tree_view, row, _is_descending):

        if tree_view.get_row_value(row, "filename"):
            return tree_view.get_row_value(row, "size_data")

        return Search.get_folder_size(tree_view, row) or None

    @staticmethod
    def get_quality_sort_value(tree_view, row, _is_descending):

        filename = tree_view.get_row_value(row, "filename")
        file_data = tree_view.get_row_value(row, "file_data")

        if filename:
            return get_quality_sort_value(filename, file_data.attributes if file_data is not None else None)

        quality = Search.get_row_quality(row, file_data)
        return get_quality_sort_value(quality.name, quality.known_attributes) if quality is not None else None

    @staticmethod
    def get_length_sort_value(tree_view, row, is_descending):
        """A folder goes where the first song you see in it goes: its shortest one, or its longest one if the list
        starts with the longest."""

        if tree_view.get_row_value(row, "filename"):
            return tree_view.get_row_value(row, "length_data") or None

        lengths = getattr(row, "sd_lengths", None)
        return lengths[int(is_descending)] if lengths is not None else None

    @staticmethod
    def get_size_text(tree_view, row):
        """Locked files: the whole row dimmed, so they stand apart at a glance, as in SoulseekQt."""

        if not tree_view.get_row_value(row, "filename"):
            folder_size = Search.get_folder_size(tree_view, row)
            return escape_markup(human_size(folder_size, config.sections["ui"]["file_size_unit"]),
                                 quote=False) if folder_size else ""

        text = escape_markup(tree_view.get_row_value(row, "size") or "", quote=False)

        if text and tree_view.get_row_value(row, "filename") and not tree_view.get_row_value(row, "public_data"):
            text = f"<span alpha='{get_locked_alpha()}'>{text}</span>"

        return text

    @staticmethod
    def get_length_text(tree_view, row):
        """A song's length ("3:45"). Empty when the other program doesn't send it, and on folder and album rows."""

        text = escape_markup(tree_view.get_row_value(row, "length") or "", quote=False)

        if text and not tree_view.get_row_value(row, "public_data"):
            text = f"<span alpha='{get_locked_alpha()}'>{text}</span>"

        return text

    @staticmethod
    def get_queue_speed_text(tree_view, row):
        """The queue and speed ("Free · 1.4 MiB/s", "2 queued · 600 KiB/s"), once per user and folder: on the folder
        row, not repeated on each of its files."""

        if tree_view.get_row_value(row, "filename"):
            return ""

        num_queued = tree_view.get_row_value(row, "in_queue_data")
        speed = tree_view.get_row_value(row, "speed")
        queue_text = _("Free") if not num_queued else _("%s queued") % humanize(num_queued)

        if isinstance(tree_view.get_row_value(row, "file_data"), SdAlbumGroup):
            # Who gives it first ("laia · Free")
            return escape_markup(" · ".join((tree_view.get_row_value(row, "user"), queue_text)), quote=False)

        return escape_markup(" · ".join(part for part in (queue_text, speed) if part), quote=False)

    def _sd_note_wish_idea(self):

        self.sd_idea_timer_id = None
        from pynicotine import sdwishideas  # pylint: disable=import-outside-toplevel

        if core.users.login_status != UserStatus.OFFLINE:
            sdwishideas.note_search(self.text, self.sd_get_wish_reason())

        return False

    def sd_get_wish_reason(self):
        """Why this search can be saved as a wish: it found nothing (sdwishideas.NOT_FOUND), or everything it found is
        locked (LOCKED). None while results may still arrive, or if there's something you can download now. Results
        hidden by the filters count as found."""

        from pynicotine import sdwishideas  # pylint: disable=import-outside-toplevel

        if not getattr(self, "sd_quiet", False) or core.users.login_status == UserStatus.OFFLINE:
            return None

        if not self.num_results_found:
            # A name the server hides would never come true as a wish
            return None if self._get_excluded_phrase() else sdwishideas.NOT_FOUND

        if any(row[self.ROW_IS_PUBLIC] for row in self.all_data):
            return None

        return sdwishideas.LOCKED

    def destroy(self):

        if getattr(self, "sd_idea_timer_id", None) is not None:
            GLib.source_remove(self.sd_idea_timer_id)
            self.sd_idea_timer_id = None

        if getattr(self, "sd_wish_bar", None) is not None:
            self.sd_wish_bar.destroy()
            self.sd_wish_bar = None

        popover = getattr(self.searches, "sd_filters_popover", None)

        if popover is not None and popover.get_child() is getattr(self, "sd_filters_panel", None):
            # The flyout is shared by the searches; it mustn't keep a closed search's filters
            popover.popdown()
            popover.set_child(None)

        if getattr(self, "sd_filters_panel", None) is not None:
            release_page(self.sd_filters_panel)

        if self.sd_hold_timer_id is not None:
            GLib.source_remove(self.sd_hold_timer_id)
            self.sd_hold_timer_id = None

        if getattr(self, "sd_quiet_timer_id", None) is not None:
            GLib.source_remove(self.sd_quiet_timer_id)
            self.sd_quiet_timer_id = None

        for menu in self.popup_menus:
            menu.destroy()

        for combobox in self.filter_comboboxes.values():
            combobox.destroy()

        remove_grouping_menu(self.window, self.grouping_button.get_menu_model())
        self.info_bar.destroy()
        self.tree_view.destroy()
        self.window.update_title()
        self.__dict__.clear()

    def set_label(self, label):
        self.tab_menu.set_parent(label)

    def update_filter_widgets(self):

        self.update_result_filters_label()
        self.store_filters_button.set_sensitive(True)

        if self.filters_undo == self.FILTERS_EMPTY:
            tooltip_text = _("Clear Filters")
            icon_name = "edit-clear-symbolic"
        else:
            tooltip_text = _("Restore Filters")
            icon_name = "edit-undo-symbolic"

        clear_button = getattr(self, "sd_clear_filters_button", None)

        if clear_button is not None:
            # "Clear filters", or "Restore" right after clearing them. Off when there is nothing to clear or restore
            can_restore = self.filters_undo != self.FILTERS_EMPTY
            clear_button.set_label(_("Restore") if can_restore else _("Clear Filters"))
            clear_button.set_sensitive(can_restore or self.num_enabled_filters > 0)
            self.sd_save_quick_button.set_sensitive(self.num_enabled_filters > 0)

        if self.clear_undo_filters_icon.get_icon_name() == icon_name:
            return

        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member
        self.clear_undo_filters_button.set_tooltip_text(tooltip_text)
        self.clear_undo_filters_icon.set_from_icon_name(icon_name, *icon_args)

    def populate_filter_history(self):

        for filter_id, widget in self.filter_comboboxes.items():
            if filter_id in self.sd_filter_choices:
                self._sd_fill_filter_list(filter_id)
                continue

            widget.freeze()
            widget.clear()

            presets = self.FILTER_PRESETS.get(filter_id)
            filter_history = config.sections["searches"][filter_id]

            if presets:
                for index, value in enumerate(presets):
                    widget.append(value, item_id=f"preset_{index}")

                if filter_history:
                    widget.append("")  # Separator

            for value in islice(filter_history, core.search.RESULT_FILTER_HISTORY_LIMIT):
                widget.append(value)

            widget.unfreeze()
            self._sd_update_history_arrow(filter_id)

    def _sd_fill_filter_list(self, filter_id):
        """Without the ready-made conditions of Nicotine+, that were in this list and stayed in the history."""

        presets = self.FILTER_PRESETS[filter_id]
        self.sd_filter_choices[filter_id].set_history(
            condition for condition in config.sections["searches"][filter_id] if condition not in presets)

    def _sd_update_history_arrow(self, filter_id):
        """No ⌄ in a field that has nothing in its list yet."""

        if SOULDIGGER_THEME_ENABLED and filter_id in {"filterin", "filterout"}:
            combobox = self.filter_comboboxes[filter_id]
            combobox.dropdown.set_visible(combobox.get_num_items() > 0)

    def _sd_starts_with_music_only(self):
        """As the setting says, but not in the results of a wish that isn't music."""

        if not config.sections["searches"]["sd_music_only"]:
            return False

        from pynicotine import sdwishes  # pylint: disable=import-outside-toplevel

        database = core.wishes.db if getattr(core, "wishes", None) is not None else None
        return (database is None or not core.search.is_wish(self.text)
                or sdwishes.get_kind(database.get_wish(self.text)) != sdwishes.KIND_OTHER)

    def populate_default_filters(self):

        sfilter = []

        if config.sections["searches"]["enablefilters"]:
            sfilter = config.sections["searches"]["defilter"]

        if self.mode == SearchMode.WISHLIST:
            search = core.search.wishlist.get(self.text)

            if search is not None and search.active_filters is not None:
                sfilter = search.active_filters.serialize()

        if not sfilter:
            if self.sd_extra_filters["sd_music_only"]:
                # "Only music" works from the first result, also with no saved filters
                self.on_refilter()
            return

        num_filters = len(sfilter)
        stored_filters = self.FILTERS_EMPTY.copy()

        # Convert from list to dict
        for i, filter_id in enumerate(stored_filters):
            if i >= num_filters:
                break

            if filter_id in self.filter_buttons:
                stored_filters[filter_id] = (False, bool(sfilter[i]))

            elif filter_id in self.filter_comboboxes:
                stored_filters[filter_id] = (None, str(sfilter[i]))

        # The saved filters don't keep "Only music": it stays as the setting says
        is_music_only = self._sd_starts_with_music_only()
        stored_filters["sd_music_only"] = (is_music_only, is_music_only)

        self.set_filters(stored_filters)

    def set_filters(self, stored_filters):
        """Recall result filter values from a dict."""

        self.populating_filters = True

        for filter_id, button in self.filter_buttons.items():
            _value, h_value = stored_filters.get(filter_id, (False, False))
            button.set_active(h_value)

        for filter_id, combobox in self.filter_comboboxes.items():
            _value, h_value = stored_filters.get(filter_id, (None, ""))
            combobox.set_text(h_value)

        for filter_id in self.SOULDIGGER_FILTERS:
            value = stored_filters.get(filter_id, (False, False))[1]
            # The format is a name ("flac"), the others are yes or no
            self.sd_extra_filters[filter_id] = (value or "") if filter_id == "sd_lossless_format" else bool(value)

        if (self.sd_filter_choices and self.sd_extra_filters["sd_lossless_format"] == "flac"
                and not self.filter_file_type_combobox.get_text()):
            # Saved when the FLAC of "Lossless" wasn't the one of "Type" yet
            self.filter_file_type_combobox.set_text("flac")

        self.populating_filters = False

        self.on_refilter()

    def update_wish_filters(self):
        self.populate_default_filters()
        self.store_filters_button.set_sensitive(False)

    def is_waiting_for_results(self):
        """It went out a moment ago and nobody has answered yet."""
        return self.mode != SearchMode.WISHLIST and not self.sd_quiet and not self.num_results_found

    def update_connection(self):
        """You have connected, or lost the connection."""
        self._update_state_view()

    def search_failed(self, is_offline=False):
        if is_offline:
            # No red error bar as well: the strip at the top and the empty page already say it, with "Connect", and the
            # search goes out by itself when you connect
            self._update_state_view()

    def add_result_list(self, result_list, username, country_code, num_queued_uploads, upload_speed, h_upload_speed,
                        h_num_queued_uploads, is_private=False):
        """Adds a list of search results to the treeview, stopping after each file.

        Lists can either contain publicly or privately shared files.
        """

        update_ui = False
        search = core.search.searches[self.token]
        dummy_row_id = 0

        # For performance reasons, we prepend rows to our treeview. Since we reverse the result lists before inserting
        # the rows, we need to decrement the new row ids to preserve the correct sort order. We don't know how many
        # folder parent rows will be added yet (if any), so set the end row id to the maximum possible number of new
        # rows.
        # Digsikah: three per file, not two. With album rows a file can bring its album, its folder and itself; with
        # two, the ids ran out and two rows shared one, which crashed the program
        end_row_id = self.row_id = self.row_id + (len(result_list) * 3) + 1

        for file_data in reversed(result_list):
            if self.num_results_found >= self.max_results:
                break

            file_path = file_data.path

            if not search.matches_path(file_path):
                # Has an excluded word (e.g. nicotine -music), or is a wrong result, which certain users send
                continue

            self.num_results_found += 1
            file_path_split = file_path.split("\\")

            if config.sections["ui"]["reverse_file_paths"]:
                # Reverse file path, file name is the first item. next() retrieves the name and removes
                # it from the iterator.
                file_path_split = reversed(file_path_split)
                name = next(file_path_split)

            else:
                # Regular file path, file name is the last item. Retrieve it and remove it from the list.
                name = file_path_split.pop()

            # Join the resulting items into a folder path
            folder_path = "\\".join(file_path_split)

            file_attributes = file_data.attributes
            size = file_data.size
            h_size = human_size(size, config.sections["ui"]["file_size_unit"])
            h_quality, bitrate, h_length, length = file_attributes.parse_quality_length(size)
            private_icon_name = "sd-lock-symbolic" if is_private else ""
            downloading_icon_name = ""

            is_result_visible = self.append(
                [
                    username,
                    get_flag_icon_name(country_code),
                    h_upload_speed,
                    h_num_queued_uploads,
                    private_icon_name,
                    folder_path,
                    get_file_type_icon_name(name),
                    name,
                    downloading_icon_name,
                    h_size,
                    h_quality,
                    h_length,
                    upload_speed,
                    num_queued_uploads,
                    size,
                    bitrate,
                    length,
                    not is_private,
                    SearchResultFile(file_path, file_attributes),
                    dummy_row_id
                ]
            )

            if is_result_visible:
                update_ui = True

            yield True

        self.row_id = end_row_id + 1
        return update_ui

    def file_search_response(self, msg):
        """Adds the whole answer of a user at once."""

        self.sd_start_response(msg)
        self.sd_finish_response()

    def sd_start_response(self, msg):
        """The answer of a user, to add file by file with sd_continue_response()."""

        # The ids of its rows are counted out from where the one before ended
        self.sd_finish_response()
        self.sd_response_steps = self._sd_add_response(msg)

    def sd_continue_response(self):
        """False when there is nothing left to add."""

        if self.sd_response_steps is None:
            return False

        has_more = next(self.sd_response_steps, False)

        if not has_more:
            self.sd_response_steps = None

        return has_more

    def sd_finish_response(self):

        while self.sd_continue_response():
            pass

    def _sd_add_response(self, msg):

        username = msg.username

        public_files, private_files = msg.public_files, msg.private_files

        if core.search.searches[self.token].included_plain_words:
            # Someone with names written both ways answers twice: the second time, only what is new
            answered_paths = self.sd_answered_paths.setdefault(username, set())
            public_files, private_files = (
                [file_data for file_data in files or () if file_data.path not in answered_paths]
                for files in (public_files, private_files))

            if not public_files and not private_files:
                return

            answered_paths.update(file_data.path for files in (public_files, private_files) for file_data in files)

        elif username in self.sd_answered_users:
            return

        self.initialized = True

        country_code = (
            core.network_filter.get_country_code(msg.addr.ip)
            or core.users.countries.get(username)
        )

        if msg.slot_available:
            num_queued_uploads = 0
            h_num_queued_uploads = ""
        else:
            num_queued_uploads = msg.num_queued_uploads or 1  # Ensure value is always >= 1
            h_num_queued_uploads = humanize(num_queued_uploads)

        h_upload_speed = ""
        upload_speed = msg.upload_speed or 0

        if upload_speed > 0:
            h_upload_speed = human_speed(upload_speed)

        update_ui_private = False
        self._sd_note_album_keys(username, public_files)

        if private_files and _shows_locked_results():
            update_ui_private = yield from self.add_result_list(
                private_files, username, country_code, num_queued_uploads, upload_speed, h_upload_speed,
                h_num_queued_uploads, is_private=True
            )

        update_ui = yield from self.add_result_list(
            public_files, username, country_code, num_queued_uploads, upload_speed, h_upload_speed,
            h_num_queued_uploads)
        update_ui = update_ui or update_ui_private

        if update_ui:
            # If this search wasn't initiated by us (e.g. wishlist), and the results aren't spoofed, show tab
            is_wish = (self.mode == SearchMode.WISHLIST)

            if not self.show_page:
                self.searches.create_page(self.token, self.text)
                self.show_page = True

            tab_changed = self.searches.request_tab_changed(self.container, is_important=is_wish)

            if tab_changed and is_wish:
                self.window.update_title()

                # Digsikah: no pop-up here. "Wish found" (sdactivity) already tells you once, with its own switch
                # and the wish's results as the place to go; this one came on top of it, and again each time the
                # page got new results while you weren't looking

        # Update number of results, even if they are all filtered. The first ones, at once: they bring the list
        if not self.tree_container.get_visible() or not self.searches.sd_count_later(self):
            self.update_result_counter()

    def append(self, row):

        self.all_data.append(row)
        self.sd_answered_users.add(row[0])

        if not self.check_filter(row):
            return False

        if self.sd_holding:
            # Late results wait, so that the list doesn't move under you
            self.sd_held_rows.append(row)
            self.sd_held_users.add(row[0])
            self._update_new_results_pill()
            return True

        self.add_row_to_model(row)
        self._start_holding_soon()
        return True

    # Default order #

    def get_person_order(self, username):
        """(banned, -stars) for a user, looked up once per search."""

        order = self.sd_people.get(username)

        if order is not None:
            return order

        is_banned = core.network_filter is not None and core.network_filter.is_user_banned(username)
        stars = 0
        souldigger = getattr(core, "souldigger", None)

        if souldigger is not None and souldigger.db is not None and souldigger.db.is_open:
            if souldigger.db.get_ban(username) is not None:
                is_banned = True

            person = souldigger.db.get_person(username)

            if person is not None and person["stars"]:
                stars = person["stars"]

        self.sd_people[username] = order = (int(is_banned), -stars)
        return order

    def _get_sort_group(self, row):
        """Inside a folder the songs go first and the covers and other files at the end, whatever you sort by."""

        if row.parent is None or self.grouping_mode != "folder_grouping":
            return 0

        filename = row.values[self.tree_view.column_index["filename"]]
        return int(bool(filename) and not is_song(filename))

    def get_result_sort_key(self, row):
        """Folders of results: who will download sooner first (free slot, shorter queue, faster), private stars break
        ties, folders with only locked files after the rest, as in SoulseekQt, and banned people last. Inside a
        folder, locked files go after the others, and the files go by name, as in the folder. Only rows with the same
        parent are compared."""

        view = self.tree_view
        is_locked = not view.get_row_value(row, "public_data")
        banned, stars = self.get_person_order(view.get_row_value(row, "user"))
        group_key = (banned, is_locked, view.get_row_value(row, "in_queue_data"),
                     -view.get_row_value(row, "speed_data"), stars)

        if row.parent is None or isinstance(view.get_row_value(row.parent, "file_data"), SdAlbumGroup):
            # The users of one album go as the albums themselves: who gives it first
            return group_key

        # "01, 02… 13" for everyone. They came in the order each person's client
        # sends them, and some send them backwards (ShuuNii's went from 13 to 01, elmanetES's from 01 to 13)
        return (is_locked, natural_sort_key(view.get_row_value(row, "filename")), group_key)

    # The same album from several users, in one row #

    REGROUP_DELAY_MS = 800

    def _sd_groups_albums(self):
        return (self.sd_albums and self.grouping_mode == "folder_grouping"
                and config.sections["searches"].get("sd_group_same_album", True))

    def _sd_note_album_keys(self, username, result_list):
        """Which album each folder of this user is: its name, number of tracks and year (sdsources.AlbumKeys).
        Always noted, so the switch in Settings can put them together afterwards too."""

        folders = {}
        other_files = {}

        for file_data in result_list:
            file_path = file_data.path
            folder_path, _separator, basename = file_path.rpartition("\\")

            if not sdsources.is_audio_path(file_path):
                other_files.setdefault(folder_path, []).append((basename, file_data.attributes))
                continue

            if username + folder_path in self.sd_folder_qualities:
                # Already known, from the first of the two answers of this user
                continue

            note_song(folders.setdefault(folder_path, {}), basename, file_data.attributes)

        for folder_path, files in other_files.items():
            if folder_path not in folders:
                # A series, a book… says its format, as in Downloads
                self.sd_folder_formats[username + folder_path] = get_album_quality(files)

        for folder_path, formats in folders.items():
            user_folder_path = username + folder_path
            num_tracks = sum(entry[0] for entry in formats.values())
            best_extension, best_entry = max(formats.items(), key=lambda item: item[1][2])
            self.sd_folder_qualities[user_folder_path] = (
                best_entry[2], summarize_songs({best_extension: best_entry}))
            self.sd_folder_formats[user_folder_path] = summarize_songs(formats)
            key = self.sd_album_keys.get(folder_path, num_tracks)

            if key is not None:
                self.sd_folder_keys[user_folder_path] = key

    def _sd_count_album_sources(self, rows):
        """Before the list is built again: which folders of each album will be in it (filters included)."""

        self.sd_key_sources.clear()

        if not self._sd_groups_albums():
            return

        for row in rows:
            user_folder_path = row[0] + row[18].path.rpartition("\\")[0]
            key = self.sd_folder_keys.get(user_folder_path)

            if key is not None:
                self.sd_key_sources.setdefault(key, set()).add(user_folder_path)

    def _sd_get_album_row(self, user_folder_path, row):
        """The album row a new folder row goes into, or None if it stays on its own."""

        if not self._sd_groups_albums():
            return None

        key = self.sd_folder_keys.get(user_folder_path)

        if key is None:
            return None

        sources = self.sd_key_sources.setdefault(key, set())
        sources.add(user_folder_path)
        album_iterator = self.sd_album_rows.get(key)

        if album_iterator is not None:
            return album_iterator

        if len(sources) < 2:
            return None

        earlier_sources = [source for source in sources if source != user_folder_path and source in self.folders]

        if earlier_sources and self.sd_holding:
            # The list doesn't move while you look at it: together with "Show new results"
            self._sd_schedule_regroup()
            return None

        username = row[0]
        album = SdAlbumGroup(key, sdsources.album_group_title(user_folder_path[len(username):]), key[1])
        album.path = user_folder_path[len(username):]
        album_iterator = self.tree_view.add_row(
            [
                username, "", row[2], row[3], "", "album", "", "", "", "", "", "",
                row[12], row[13], 0, 0, 0, True, album, self.row_id
            ], select_row=False
        )
        self.row_id -= 1
        album_iterator.sd_album_user = username
        self.sd_album_rows[key] = album_iterator

        for source in earlier_sources:
            # The first users' folders were already on their own in the list: they move into the album row here and now.
            # Rebuilding the whole list a moment later would make the results vanish and come back right after they
            # first showed up
            self._sd_move_folder_into_album(source)

        return album_iterator

    def _sd_move_folder_into_album(self, user_folder_path):

        folder_iterator, child_iterators = self.folders.pop(user_folder_path)
        username = self.tree_view.get_row_value(folder_iterator, "user")
        user_data = self.users.get(username)

        if user_data is not None:
            try:
                user_data[1].remove(folder_iterator)
            except ValueError:
                pass

        self.num_results_visible -= len(child_iterators)
        self.tree_view.remove_row(folder_iterator)

        folder_path = user_folder_path[len(username):]
        rows = [row for row in self.all_data
                if row[0] == username and row[18].path.rpartition("\\")[0] == folder_path and self.check_filter(row)]

        # Their own ids, below zero: the ids of this batch of results are counted out beforehand (add_result_list), and
        # taking more from them would make two rows share an id, which crashes. Added last to first, as add_result_list
        # does, so the tracks keep their order.
        batch_row_id = self.row_id
        self.row_id = self.sd_moved_row_id

        for row in reversed(rows):
            self.add_row_to_model(row)

        self.sd_moved_row_id = self.row_id
        self.row_id = batch_row_id

    def _sd_add_album_source(self, album_iterator, user_folder_path, folder_iterator):
        """A user more for this album: the album row shows the best quality and who gives it first."""

        view = self.tree_view
        album = view.get_row_value(album_iterator, "file_data")
        album.sources[user_folder_path] = folder_iterator
        folder_iterator.sd_album_iterator = album_iterator
        quality = getattr(folder_iterator, "sd_quality", None)
        is_lossless = quality is not None and quality[0][0]

        username = view.get_row_value(folder_iterator, "user")
        banned, stars = self.get_person_order(username)
        # Who gives it first, but a lossless copy before an MP3: "Download" and the quality shown are the same
        # copy, so the row never promises a FLAC and downloads an MP3
        order = (banned, not is_lossless, view.get_row_value(folder_iterator, "in_queue_data"),
                 -view.get_row_value(folder_iterator, "speed_data"), stars)

        if album.best_source is None or order < album.best_source[0]:
            album.best_source = (order, user_folder_path)
            album.best_quality = quality
            album.path = user_folder_path[len(username):]
            view.set_row_values(
                album_iterator, ["user", "speed", "in_queue", "speed_data", "in_queue_data"],
                [username, view.get_row_value(folder_iterator, "speed"),
                 view.get_row_value(folder_iterator, "in_queue"),
                 view.get_row_value(folder_iterator, "speed_data"),
                 view.get_row_value(folder_iterator, "in_queue_data")])

        for cell in album_iterator.cells:
            cell.update()

    def _sd_schedule_regroup(self):

        if self.sd_holding:
            # The list doesn't move while you look at it: it's done with "Show new results"
            self.sd_regroup_pending = True
            self._sd_show_regroup_pill()
            return

        if self.sd_regroup_timer_id is None:
            self.sd_regroup_timer_id = GLib.timeout_add(self.REGROUP_DELAY_MS, self._sd_on_regroup)

    def _sd_show_regroup_pill(self):

        if self.sd_new_results_revealer is not None and not self.sd_held_rows:
            self.sd_new_results_button.set_label("↑  " + _("Show 1 new result"))
            self.sd_new_results_revealer.set_reveal_child(True)

    def _sd_on_regroup(self):

        self.sd_regroup_timer_id = None

        if self.sd_holding:
            self.sd_regroup_pending = True
            self._sd_show_regroup_pill()
            return False

        self.clear_model()
        self.update_model()
        return False

    def _sd_collapse_albums(self):
        """Albums of several users start closed, and so do their users' folders. "Expand all" still opens everything."""

        for album_iterator in self.sd_album_rows.values():
            for child in list(album_iterator.children or ()):
                self.tree_view.collapse_row(child)

            self.tree_view.collapse_row(album_iterator)

    def update_sd_fold_button(self):

        button = getattr(self, "sd_fold_button", None)

        if button is None:
            return

        # Nothing to fold while the list is empty (searching, no results): greyed out, in its place
        has_rows = self.tree_view.root_store.get_n_items() > 0

        if button.get_sensitive() != has_rows:
            button.set_sensitive(has_rows)

        is_open = self.tree_view.is_any_root_row_expanded()
        icon_name = "sd-collapse-all-symbolic" if is_open else "sd-expand-all-symbolic"
        label = _("Collapse all") if is_open else _("Expand all")

        if button.get_icon_name() != icon_name:
            button.set_icon_name(icon_name)

        if button.get_tooltip_text() != label:
            button.set_tooltip_text(label)

    def on_sd_fold_all(self, *_args):

        if self.tree_view.is_any_root_row_expanded():
            self.sd_folded = True
            self.tree_view.collapse_all_rows()
        else:
            self.sd_folded = False
            self.tree_view.expand_all_rows()

        self.update_sd_fold_button()

    @staticmethod
    def is_album_row(tree_view, row):
        return isinstance(tree_view.get_row_value(row, "file_data"), SdAlbumGroup)

    # Late results: "Show N new results" #

    HOLD_AFTER_SECONDS = 3
    HOLD_RETRY_DELAY = 50  # ms

    # "Searching…", "No results" and "Nothing matches the filters", as in the rest of the program #

    QUIET_SECONDS = 20
    ROW_IS_PUBLIC = 17  # in the rows of all_data: False for a locked file
    ROW_FILE_DATA = 18
    DOWNLOAD_TIP = "download-a-song"
    NEW_RESULTS_PILL_TOP = 32  # the names of the columns, 24 px, and 8 more

    def _sd_put_toolbar_in_card(self):
        """The quick filters and "214 results · 38 users" act on the results, so they go inside the results box as
        its toolbar, as in File Explorer. With the row of searches in the first row, the box starts at the same
        height as in every section."""

        list_box = self.tree_container.get_parent()
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=True,
                       overflow=Gtk.Overflow.HIDDEN)
        add_css_class(card, "sd-list-card")
        add_css_class(card, "sd-results-card")
        remove_css_class(self.tree_container, "sd-list-card")
        list_box.prepend(card)

        toolbar = self.add_wish_button.get_parent()
        add_css_class(toolbar, "sd-card-toolbar")

        for widget in (toolbar, self.filters_container, self.tree_container, self.sd_state.widget):
            widget.get_parent().remove(widget)
            card.append(widget)

        # A search that is a wish has the wish's bar on top of the results
        from pynicotine.gtkgui.wishes import WishBar  # pylint: disable=import-outside-toplevel
        self.sd_wish_bar = WishBar(self)
        card.prepend(self.sd_wish_bar.widget)

        for margin_setter in (toolbar.set_margin_start, toolbar.set_margin_end, toolbar.set_margin_top,
                              toolbar.set_margin_bottom):
            margin_setter(0)

        # The groups of Nicotine+'s buttons that Digsikah hides would stay in the bar with nothing shown, each adding
        # its 6 px of spacing. A group shows only while one of its buttons does
        child = toolbar.get_first_child()

        while child is not None:
            if child.has_css_class("linked"):
                self._follow_group_visibility(child)

            child = child.get_next_sibling()

    @staticmethod
    def _follow_group_visibility(group):

        def update(*_args):
            button = group.get_first_child()
            is_shown = False

            while button is not None:
                is_shown = is_shown or button.get_visible()
                button = button.get_next_sibling()

            group.set_visible(is_shown)

        button = group.get_first_child()

        while button is not None:
            button.connect("notify::visible", update)
            button = button.get_next_sibling()

        update()

    def _create_state_view(self):

        self.sd_state = StateView("sd-search-symbolic", is_large=True)
        self.sd_state.widget.set_visible(False)
        self.tree_container.get_parent().append(self.sd_state.widget)
        self._start_quiet_timer()
        self._update_state_view()

    def _start_quiet_timer(self):
        self.sd_quiet = False
        self.sd_quiet_timer_id = GLib.timeout_add_seconds(self.QUIET_SECONDS, self._on_search_quiet)

    def _on_search_quiet(self):
        self.sd_quiet_timer_id = None
        self.sd_quiet = True
        self._update_state_view()
        return False

    def _update_state_view(self):

        state = getattr(self, "sd_state", None)

        if state is None:
            return

        has_rows = self.num_results_visible > 0

        if not has_rows:
            num_other_files = self._sd_count_other_files() if self.num_results_found else 0

            if num_other_files:
                # "Only music" is on by default: whoever looks for a book would think nobody has it
                state.show_empty(
                    ngettext("No songs, but there is %(num)s file of another type",
                             "No songs, but there are %(num)s files of another type",
                             num_other_files) % {"num": humanize(num_other_files)},
                    icon_name="sd-filter-symbolic",
                    button_label=ngettext("Show it", "Show them", num_other_files),
                    callback=self.on_show_other_files)
            elif self.num_results_found:
                state.show_empty(_("Nothing matches the filters"),
                                 icon_name="sd-filter-symbolic", button_label=_("Clear Filters"),
                                 callback=self.on_clear_undo_filters)
            elif self._goes_out_on_connect():
                # The bar above says why; no ring turning for nothing. What it is, why and what to do
                state.show_empty(_("You're not connected"), _("This search will go out when you connect."),
                                 icon_name="sd-globe-symbolic", button_label=_("Connect"),
                                 callback=lambda: self.window.application.lookup_action("connect").activate())
            elif self.mode == SearchMode.BUDDIES and not core.search.get_followed_users():
                # It went to nobody
                state.show_empty(_("You don't follow anyone yet"),
                                 _("This search only goes to the users you follow."),
                                 icon_name="sd-users-symbolic", button_label=_("Search everyone"),
                                 callback=self.on_search_everyone, primary=True)
            elif self.sd_quiet and core.search.is_wish(self.text):
                # A wish with nothing yet. The bar on top says it keeps looking
                state.show_empty(_("No results yet"),
                                 _("Nobody online has it right now. We'll keep trying and let you know when it "
                                   "shows up."))
            elif self.sd_quiet and self._get_excluded_phrase():
                # The server hides some names, and people then think nobody has it. Say why, and the way around it
                state.show_empty(_("Soulseek hides this name"),
                                 _("The Soulseek server doesn't return results with “%(phrase)s”. Search for the "
                                   "title of a song or an album instead, and open the folders of whoever has it "
                                   "to find the rest.") % {"phrase": self._get_excluded_phrase()},
                                 icon_name="sd-search-symbolic")
            elif self.sd_quiet:
                # Nothing found is when a wish helps. We ask, never add it on our own: a typo would become a wish, and
                # each wish makes the others be searched less often
                state.show_empty(_("No results"),
                                 _("Try other words, or save the search and we'll tell you if it turns up."),
                                 icon_name="sd-star-symbolic", button_label=_("Save as wish"),
                                 callback=self.on_add_wish, primary=True,
                                 # Some names never come back and aren't in the list of hidden ones that the server
                                 # sends, so we can't tell when it's that and when nobody has it
                                 note=_("Soulseek hides some names without saying so.\nTry the title of an album or "
                                        "a song."))
            else:
                state.show_waiting(_("Searching…"), _("Results usually arrive within a few seconds."),
                                   skeleton=True)

        self.tree_container.set_visible(has_rows)
        state.widget.set_visible(not has_rows)

        if has_rows and self.sd_awaits_focus:
            self._sd_focus_first_results()

        if has_rows:
            self._sd_show_download_tip()

        if self.sd_summary_spinner is not None:
            # Results keep coming for a while after the first ones. Before any, the grey rows say it, and "0 results · 0
            # users" would be an empty promise
            still_arriving = (has_rows and not self.sd_quiet and core.users.login_status != UserStatus.OFFLINE)
            self.sd_summary_spinner.set_visible(still_arriving)
            self.sd_summary_spinner.set_spinning(still_arriving)
            # With all of them hidden, the page under it says so
            self.sd_summary_label.set_visible(has_rows)
            self.sd_summary_separator.set_visible(False)

    def _sd_count_other_files(self):
        """How many files only "Only music" hides, or 0 if there are songs too: then it's another filter that leaves the
        list empty. Counted as they come, since all this runs again with every answer."""

        if not self.sd_extra_filters["sd_music_only"]:
            return 0

        for row in self.all_data[self.sd_num_checked_types:]:
            if self.check_souldigger_filter("sd_music_only", row[18], row[14]):
                self.sd_num_songs_found += 1

            elif self.check_filter(row, ignored_filter_id="sd_music_only"):
                self.sd_num_other_files += 1

        self.sd_num_checked_types = len(self.all_data)
        return 0 if self.sd_num_songs_found else self.sd_num_other_files

    def on_show_other_files(self, *_args):
        """Only that chip goes off: the other filters are still what you asked for."""

        self.sd_chips["music_only"].set_active(False)
        self.tree_view.grab_focus()

    def _goes_out_on_connect(self):
        """You aren't connected and it's waiting for that. One that already went out and found nothing isn't."""

        return core.users.login_status == UserStatus.OFFLINE and (
            not self.sd_quiet or self.token in self.searches.sd_offline_tokens or core.search.is_wish(self.text))

    def on_search_everyone(self, *_args):
        self.window.lookup_action("search-mode").change_state(GLib.Variant.new_string(SearchMode.GLOBAL))
        core.search.do_search(self.text, SearchMode.GLOBAL)

    def _sd_show_download_tip(self):
        """Nothing on the screen says how a song is downloaded: a tip does, once, under the first result."""

        if self.sd_download_tip is not None or was_seen(self.DOWNLOAD_TIP):
            return

        database = get_database()

        if core.downloads.transfers or (database is not None and database.count_all_finished("down")):
            # They have downloaded before, even if they cleared the list
            mark_as_seen(self.DOWNLOAD_TIP)
            return

        def get_first_row():
            scale = get_ui_scale()
            return 100 * scale, 24 * scale, 200 * scale, 32 * scale  # under the names of the columns

        self.sd_download_tip = TeachingTip(
            self.DOWNLOAD_TIP, self.tree_container, _("To download a song or an album, double-click it."),
            position=Gtk.PositionType.BOTTOM, get_area=get_first_row)
        self.sd_download_tip.show_when_mapped()

    def _sd_close_download_tip(self):

        if self.sd_download_tip is not None:
            self.sd_download_tip.close()

    def _get_excluded_phrase(self):
        """The phrase the server excludes from results that this search contains, if any."""

        search = core.search.searches.get(self.token)
        # As typed ("foo-bar") and as sent, without symbols ("foo bar")
        texts = [text.lower() for text in (self.text, search.term_transmitted if search else None) if text]

        return next((phrase for phrase in core.search.excluded_phrases
                     if phrase and any(phrase.lower() in text for text in texts)), None)

    def _create_new_results_pill(self):

        self.sd_new_results_button = Gtk.Button(halign=Gtk.Align.CENTER)
        add_css_class(self.sd_new_results_button, "sd-new-results")
        self.sd_new_results_button.connect("clicked", self.on_show_new_results)

        self.sd_new_results_revealer = Gtk.Revealer(
            child=self.sd_new_results_button, reveal_child=False,
            transition_type=Gtk.RevealerTransitionType.CROSSFADE, halign=Gtk.Align.CENTER, valign=Gtk.Align.START)

        # It floats over the first rows: above the list, it pushed the whole box down each time it came and went
        card = self.tree_container.get_parent()
        card_parent = card.get_parent()
        previous_widget = card.get_prev_sibling()
        overlay = Gtk.Overlay(hexpand=True, vexpand=True, visible=True)
        card_parent.remove(card)
        card_parent.insert_child_after(overlay, previous_widget)
        overlay.set_child(card)
        overlay.add_overlay(self.sd_new_results_revealer)
        overlay.connect("get-child-position", self._on_place_new_results_pill)
        # Hidden, it still has its place, and the rows under it are to be clicked
        self.sd_new_results_revealer.bind_property("reveal-child", self.sd_new_results_revealer, "can-target",
                                                   GObject.BindingFlags.SYNC_CREATE)

        # Once you scroll the results, new ones wait
        self.tree_container.get_vadjustment().connect("value-changed", self.on_results_scrolled)

    def _on_place_new_results_pill(self, overlay, widget, rectangle):
        """In the middle, 8 px under the names of the columns, wherever they are: the bars over them come and go."""

        is_ok, place = self.tree_container.compute_bounds(overlay)
        width, height = (widget.measure(orientation, -1)[1]
                         for orientation in (Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL))
        rectangle.x = (overlay.get_width() - width) // 2
        rectangle.y = int(place.get_y() if is_ok else 0) + int(self.NEW_RESULTS_PILL_TOP * get_ui_scale())
        rectangle.width, rectangle.height = width, height
        return True

    def _start_holding_soon(self):
        """The first results go in straight away; a few seconds later, new ones wait."""

        if self.sd_new_results_revealer is None or self.sd_hold_timer_id is not None or self.sd_holding:
            return

        self.sd_hold_timer_id = GLib.timeout_add_seconds(self.HOLD_AFTER_SECONDS, self._on_start_holding)

    def _on_start_holding(self, num_responses=None):

        if num_responses is None:
            num_responses = self.searches.sd_num_responses

        if self.searches.sd_get_num_added_responses() < num_responses:
            # Those that came in time and still wait for their turn aren't late
            self.sd_hold_timer_id = GLib.timeout_add(self.HOLD_RETRY_DELAY, self._on_start_holding, num_responses)
            return False

        self.sd_hold_timer_id = None
        self.sd_holding = True
        return False

    def on_results_scrolled(self, adjustment):

        if adjustment.get_value() > 0 and self.num_results_visible:
            self.sd_holding = True

    def _update_new_results_pill(self):

        if self.sd_new_results_revealer is None:
            return

        num_held = len(self.sd_held_rows)

        if num_held:
            self.sd_new_results_button.set_label(
                "↑  " + (_("Show 1 new result") if num_held == 1
                         else _("Show %(num)s new results") % {"num": humanize(num_held)}))

        self.sd_new_results_revealer.set_reveal_child(bool(num_held))

    def on_show_new_results(self, *_args):

        self.sd_finish_response()
        held_rows = self.sd_held_rows
        self.sd_held_rows = []
        self.sd_held_users.clear()
        self.tree_view.freeze()

        for row in held_rows:
            if self.check_filter(row):
                self.add_row_to_model(row)

        self.tree_view.unfreeze()

        if self.sd_regroup_pending:
            # The same album came from another user while the list was paused: put it together now
            self.clear_model()
            self.update_model()
        self.update_result_counter()
        self._update_new_results_pill()
        self.tree_container.get_vadjustment().set_value(0)

    def add_row_to_model(self, row):

        (username, flag, h_upload_speed, h_num_queued_uploads, private_icon_name, h_folder_path, _unused, _unused,
            _unused, _unused, _unused, _unused, upload_speed, num_queued_uploads, _unused, _unused, _unused,
            is_public, file_data, _unused) = row

        expand_allowed = self.initialized
        expand_user = False
        expand_folder = False
        parent_iterator = None
        user_child_iterators = None
        user_folder_child_iterators = None

        if self.grouping_mode != "ungrouped":
            # Group by folder or user

            empty_int = 0
            empty_str = ""

            if username not in self.users and self.sd_albums:
                # Folder rows carry the user, there is no user row
                self.users[username] = (None, deque())

            elif username not in self.users:
                iterator = self.tree_view.add_row(
                    [
                        username,
                        flag,
                        h_upload_speed,
                        h_num_queued_uploads,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_str,
                        empty_str,
                        upload_speed,
                        num_queued_uploads,
                        empty_int,
                        empty_int,
                        empty_int,
                        is_public,
                        None,
                        self.row_id
                    ], select_row=False
                )

                if expand_allowed:
                    expand_user = self.grouping_mode == "folder_grouping" or self.expand_mode != "none"

                self.row_id -= 1
                self.users[username] = (iterator, deque())

            user_iterator, user_child_iterators = self.users[username]

            if self.grouping_mode == "folder_grouping":
                # Group by folder

                folder_path = file_data.path.rpartition("\\")[0]
                user_folder_path = username + folder_path

                if user_folder_path not in self.folders:
                    album_iterator = self._sd_get_album_row(user_folder_path, row)

                    if album_iterator is not None:
                        user_iterator = album_iterator

                    iterator = self.tree_view.add_row(
                        [
                            username,
                            flag,
                            h_upload_speed,
                            h_num_queued_uploads,
                            private_icon_name,
                            h_folder_path,
                            empty_str,
                            empty_str,
                            empty_str,
                            empty_str,
                            empty_str,
                            empty_str,
                            upload_speed,
                            num_queued_uploads,
                            empty_int,
                            empty_int,
                            empty_int,
                            is_public,
                            SearchResultFile(folder_path),
                            self.row_id
                        ], select_row=False, parent_iterator=user_iterator
                    )
                    user_child_iterators.append(iterator)
                    iterator.sd_quality = self.sd_folder_qualities.get(user_folder_path)
                    iterator.sd_formats = self.sd_folder_formats.get(user_folder_path)

                    if album_iterator is not None:
                        self._sd_add_album_source(album_iterator, user_folder_path, iterator)

                        # Inside an album row too, each user's folder and the album row itself are open, so you see the
                        # files straight away, as in Soulseek
                        expand_folder = expand_allowed and self.expand_mode != "none"

                        if expand_folder:
                            self.sd_albums_to_open.add(album_iterator)
                    elif self.sd_albums:
                        expand_folder = expand_allowed and self.expand_mode != "none"
                    else:
                        expand_folder = expand_allowed and self.expand_mode == "all"
                    self.row_id -= 1
                    self.folders[user_folder_path] = (iterator, deque())

                row = row[:]
                row[5] = ""  # Folder not visible for file row if "group by folder" is enabled

                if not self.sd_albums:
                    # Digsikah keeps the lock on each file too, after its name
                    row[4] = ""

                user_folder_iterator, user_folder_child_iterators = self.folders[user_folder_path]
                parent_iterator = user_folder_iterator

                if is_public and not self.tree_view.get_row_value(user_folder_iterator, "public_data"):
                    # A folder with locked and free files (SoulseekQt sends both under the same folder): the folder
                    # isn't locked, only its locked files are
                    self.tree_view.set_row_values(user_folder_iterator, ["private", "public_data"], ["", True])

            else:
                parent_iterator = user_iterator

        else:
            if username not in self.users:
                self.users[username] = (None, deque())

            user_iterator, user_child_iterators = self.users[username]

        row[19] = self.row_id
        iterator = self.tree_view.add_row(row, select_row=False, parent_iterator=parent_iterator)
        self.row_id -= 1

        if user_folder_child_iterators is not None:
            user_folder_child_iterators.appendleft(iterator)
            # Its folder row shows what its files add up to; only its visible cells redraw
            parent_iterator.sd_size = getattr(parent_iterator, "sd_size", 0) + (row[14] or 0)

            # Its album row too, which was drawn before the folder had any file
            size_iterators = [parent_iterator]
            album_iterator = getattr(parent_iterator, "sd_album_iterator", None)

            if album_iterator is not None:
                size_iterators.append(album_iterator)

            for size_iterator in size_iterators:
                if row[16]:
                    # The shortest and the longest song, to sort by duration
                    shortest, longest = getattr(size_iterator, "sd_lengths", (row[16], row[16]))
                    size_iterator.sd_lengths = (min(shortest, row[16]), max(longest, row[16]))

                for cell in size_iterator.cells:
                    if cell.column_id == "size":
                        cell.update()

            if self.sd_albums:
                self.tree_view.queue_column_resort()

            if not is_public and self.sd_albums and not getattr(parent_iterator, "sd_has_locked", False):
                # The folder gets its "Request access", also when it has free files too
                parent_iterator.sd_has_locked = True

                for cell in parent_iterator.cells:
                    cell.update()
        else:
            user_child_iterators.appendleft(iterator)

        if self.sd_folded:
            # Folded with "Collapse all": the new rows come folded too
            expand_user = expand_folder = False
            self.sd_albums_to_open.clear()

        if expand_user and user_iterator is not None:
            self.tree_view.expand_row(user_iterator)

        if self.sd_albums_to_open:
            # The album row first: a folder inside a closed row can't be opened
            for album_iterator in self.sd_albums_to_open:
                self.tree_view.expand_row(album_iterator)

            self.sd_albums_to_open.clear()

        if expand_folder:
            self.tree_view.expand_row(user_folder_iterator)

        self.num_results_visible += 1
        return iterator

    # Result Filters #

    def add_filter_history_item(self, filter_id, value):

        if filter_id in self.sd_filter_choices:
            self._sd_fill_filter_list(filter_id)
            return

        combobox = self.filter_comboboxes[filter_id]
        position = len(self.FILTER_PRESETS.get(filter_id, ()))

        combobox.freeze()

        if position:
            # Separator item
            if position == combobox.get_num_items():
                combobox.append("")

            position += 1

        num_items_limit = core.search.RESULT_FILTER_HISTORY_LIMIT + position

        combobox.remove_id(value)
        combobox.insert(position=position, item=value)

        while combobox.get_num_items() > num_items_limit:
            combobox.remove_pos(-1)

        combobox.unfreeze()
        self._sd_update_history_arrow(filter_id)

    def push_history(self, filter_id, value):

        if not value:
            return

        if filter_id in self.sd_filter_choices and self.sd_filter_choices[filter_id].has_words(value):
            # It's in the list already, in plain words
            return

        history = config.sections["searches"].get(filter_id)

        if history is None:
            # Button filters do not store history
            return

        if history and history[0] == value:
            # Most recent item selected, nothing to do
            return

        if value in history:
            history.remove(value)

        elif len(history) >= core.search.RESULT_FILTER_HISTORY_LIMIT:
            del history[-1]

        history.insert(0, value)
        config.write_configuration()

        self.searches.add_filter_history_item(filter_id, value)

    @staticmethod
    def _split_operator(condition):
        """Returns (operation, digit)"""

        operators = {
            "<": operator.lt,
            "<=": operator.le,
            "==": operator.eq,
            "!=": operator.ne,
            ">=": operator.ge,
            ">": operator.gt
        }

        if condition.startswith((">=", "<=", "==", "!=")):
            return operators.get(condition[:2]), condition[2:]

        if condition.startswith((">", "<")):
            return operators.get(condition[:1]), condition[1:]

        if condition.startswith(("=", "!")):
            return operators.get(condition[:1] + "="), condition[1:]

        return operator.ge, condition

    def check_digit(self, result_filter, value, file_size=False):
        """Check if any conditions in result_filter match value."""

        allowed = blocked = False

        for condition in result_filter:
            operation, digit = self._split_operator(condition)

            if file_size:
                digit, factor = factorize(digit)

                if digit is None:
                    # Invalid Size unit
                    continue

                # Exact match unlikely, approximate to within +/- 0.1 MiB (or 1 MiB if over 100 MiB)
                adjust = factor / 8 if factor > 1024 and digit < 104857600 else factor  # TODO: GiB

            else:
                adjust = 0

                try:
                    # Bitrate in Kb/s or Duration in seconds
                    digit = int(digit)
                except ValueError:
                    if ":" not in digit:
                        # Invalid syntax
                        continue

                    try:
                        # Duration: Convert string from HH:MM:SS or MM:SS into Seconds as integer
                        digit = sum(x * int(t) for x, t in zip([1, 60, 3600], reversed(digit.split(":"))))
                    except ValueError:
                        # Invalid Duration unit
                        continue

            if (digit - adjust) <= value <= (digit + adjust):
                if operation is operator.eq:
                    return True

                if operation is operator.ne:
                    return False

            if value and operation(value, digit) and not blocked:
                allowed = True
                continue

            blocked = True

        return False if blocked else allowed

    @staticmethod
    def check_text(result_filter, row):
        """In the path, or the whole name of the user. The accents don't count: "joga" finds "Jóga"."""
        return result_filter.search(strip_accents(row[18].path)) or result_filter.fullmatch(strip_accents(row[0]))

    @staticmethod
    def check_country(result_filter, value):

        allowed = False

        for country_code in result_filter:
            if country_code == value:
                allowed = True

            elif country_code.startswith("!") and country_code[1:] != value:
                allowed = True

            elif country_code.startswith("!") and country_code[1:] == value:
                return False

        return allowed

    @staticmethod
    def check_file_type(result_filter, value):

        allowed = False
        found_inclusive = False

        for ext in result_filter:
            exclude_ext = None

            if ext.startswith("!"):
                exclude_ext = ext[1:]

                if not exclude_ext.startswith("."):
                    exclude_ext = "." + exclude_ext

            elif not ext.startswith("."):
                ext = "." + ext

            if ext.startswith("!") and value.endswith(exclude_ext):
                return False

            if not ext.startswith("!"):
                found_inclusive = True

                if value.endswith(ext):
                    allowed = True

        if not found_inclusive:
            allowed = True

        return allowed

    def check_filter(self, row, ignored_filter_id=None):

        if self.num_enabled_filters <= 0:
            return True

        for filter_id, (filter_value, _h_filter_value) in self.filters.items():
            if not filter_value or filter_id == ignored_filter_id:
                continue

            if filter_id == "filtertype" and not self.check_file_type(filter_value, row[18].path.lower()):
                return False

            if filter_id == "filtercc" and not self.check_country(filter_value, row[1][-2:].upper()):
                return False

            if filter_id == "filterin" and not self.check_text(filter_value, row):
                return False

            if filter_id == "filterout" and self.check_text(filter_value, row):
                return False

            if filter_id == "filterslot" and row[13] > 0:
                return False

            if filter_id == "filtersize" and not self.check_digit(filter_value, row[14], file_size=True):
                return False

            if filter_id == "filterbr" and not self.check_digit(filter_value, row[15]):
                return False

            if filter_id == "filterlength" and not self.check_digit(filter_value, row[16]):
                return False

            if filter_id == "filterpublic" and not row[17]:
                return False

            if filter_id in self.SOULDIGGER_FILTERS and not self.check_souldigger_filter(filter_id, row[18], row[14]):
                return False

        return True

    def check_souldigger_filter(self, filter_id, file_data, size):

        if filter_id == "sd_lossless":
            bitrate = file_data.attributes.bitrate if file_data.attributes is not None else None
            return is_lossless(file_data.path.rpartition("\\")[2], bitrate)

        if filter_id == "sd_hires":
            return file_data.attributes is not None and (file_data.attributes.bit_depth or 0) >= 24

        if filter_id == "sd_16bit":
            return file_data.attributes is not None and 0 < (file_data.attributes.bit_depth or 0) <= 16

        if filter_id == "sd_lossless_format":
            # Only this format (the "Lossless" chip keeps only lossless files: an MP3 in .m4a doesn't pass)
            format_id = self.sd_extra_filters["sd_lossless_format"]
            extensions = next((extensions for key, _name, extensions in self.LOSSLESS_FORMATS if key == format_id),
                              set())
            return file_data.path.rpartition(".")[2].lower() in extensions

        if filter_id == "sd_music_only":
            _name, dot, extension = file_data.path.rpartition(".")
            return bool(dot) and extension.lower() in FileTypes.AUDIO

        return self.get_owned_state(file_data, size) != OWNED

    @staticmethod
    def _get_state_tag(tree_view, row):
        """The mark after a name: "you have it", "requested", "in Downloads" or "better quality". A folder says it in
        words; on its files the icon is enough, and the words are in its tooltip."""

        is_file = bool(tree_view.get_row_value(row, "filename"))
        owned_state = None

        if config.sections["searches"]["sd_mark_owned"]:
            owned_state = Search._get_row_owned_state(tree_view, row)

        if owned_state == OWNED:
            return Search._describe_owned(tree_view, row), "sd-checkmark-symbolic", is_file

        if Search.is_asked_for(tree_view, row):
            is_locked = (not tree_view.get_row_value(row, "public_data") if is_file
                         else getattr(row, "sd_has_locked", False))

            if is_locked:
                return _("requested"), "sd-fl-clock-symbolic", is_file

            return _("in Downloads"), "sd-arrow-download-symbolic", is_file

        if owned_state == BETTER:
            return _("better quality"), "sd-fl-arrow-circle-up-symbolic", is_file

        return "", None, False

    @staticmethod
    def _describe_owned(tree_view, row):

        file_data = tree_view.get_row_value(row, "file_data")
        return core.ownedfiles.describe_owned(
            file_data.path.rpartition("\\")[2], tree_view.get_row_value(row, "size_data"), file_data.attributes)

    @staticmethod
    def _get_row_owned_state(tree_view, row):
        """OWNED or BETTER for a file. For a folder, only BETTER, when all its files here are: that you have some of its
        files doesn't mean that you have the album."""

        if tree_view.get_row_value(row, "filename"):
            return Search.get_owned_state(
                tree_view.get_row_value(row, "file_data"), tree_view.get_row_value(row, "size_data"))

        children = tuple(row.children or ())

        if children and all(tree_view.get_row_value(child, "filename")
                            and Search._get_row_owned_state(tree_view, child) == BETTER for child in children):
            return BETTER

        return None

    @staticmethod
    def get_owned_state(file_data, size):
        """The text of that pill: "You already have it" or "better quality"."""

        if core.ownedfiles is None or file_data is None:
            return None

        return core.ownedfiles.check(file_data.path.rpartition("\\")[2], size, file_data.attributes)

    def update_result_filters_label(self):

        if self.sd_albums or SOULDIGGER_THEME_ENABLED:
            # "Filters 2"
            label = _("_Filters")

            if self.num_enabled_filters > 0:
                label += f"  {self.num_enabled_filters}"

        elif self.num_enabled_filters > 0:
            label = _("_Result Filters [%d]") % self.num_enabled_filters
        else:
            label = _("_Result Filters")

        self.filters_label.set_label(label)

        if SOULDIGGER_THEME_ENABLED:
            filters_icon = self.filters_label.get_prev_sibling()

            if isinstance(filters_icon, Gtk.Image) and filters_icon.get_icon_name() != "sd-filter-symbolic":
                filters_icon.set_from_icon_name("sd-filter-symbolic")
                add_css_class(self.filters_button, "sd-wish-button")
        self.filters_button.set_tooltip_text(
            ngettext("%(num)s Filter Enabled", "%(num)s Filters Enabled", self.num_enabled_filters) % {
                "num": self.num_enabled_filters
            }
        )

        if SOULDIGGER_THEME_ENABLED:
            # The button of Searches does the job; this one only keeps the state
            self.filters_button.set_visible(False)
            self.searches.sd_update_filters_proxy()

    def clear_model(self, stored_results=False):

        # The ids of the rows start again from zero
        self.sd_finish_response()
        self.initialized = False

        if stored_results:
            self.all_data.clear()
            self.sd_answered_users.clear()
            self.sd_answered_paths.clear()
            self.num_results_found = 0
            self.sd_album_keys.clear()
            self.sd_folder_keys.clear()
            self.sd_folder_qualities.clear()
            self.sd_folder_formats.clear()
            self.sd_folded = False

        self.users.clear()
        self.folders.clear()
        self.sd_album_rows.clear()
        self.sd_key_sources.clear()

        if stored_results:
            self.tree_view.clear()
        else:
            # update_model() comes right after: the list on screen stays until the new one is ready
            self.tree_view.begin_rebuild()

        self.row_id = 0
        self.sd_moved_row_id = -1
        self.num_results_visible = 0
        self.sd_num_checked_types = self.sd_num_songs_found = self.sd_num_other_files = 0

    def update_model(self):

        # For performance reasons, we prepend rows to our treeview. Since we reverse the result
        # lists before inserting the rows, we need to decrement the new row ids to preserve the
        # correct sort order. We don't know how many user/folder parent rows will be added yet (if
        # any), so set the end row id to the maximum possible number of new rows.
        end_row_id = self.row_id = self.row_id + len(self.all_data) * 3

        # Everything is shown again, the late results too
        self.sd_held_rows = []
        self.sd_held_users.clear()
        self.sd_regroup_pending = False
        self._update_new_results_pill()
        visible_rows = [row for row in self.all_data if self.check_filter(row)]
        self._sd_count_album_sources(visible_rows)

        for row in visible_rows:
            row[8] = "folder-download-symbolic" if row[18].is_downloading else ""
            self.add_row_to_model(row)

        self.row_id = end_row_id + 1

        self.tree_view.presort()
        self.update_expand_state()
        self._sd_collapse_albums()

        if self.sd_folded:
            # A filter or a new grouping rebuilds the list: it stays as "Collapse all" left it
            self.tree_view.collapse_all_rows()

        self.tree_view.end_rebuild()

        # Update number of results
        self.update_result_counter()

        self.initialized = True

    def update_wish_button(self):

        if self.mode not in {SearchMode.GLOBAL, SearchMode.WISHLIST}:
            self.add_wish_button.set_visible(False)
            return

        is_wish = core.search.is_wish(self.text)

        if not is_wish:
            icon_name = "list-add-symbolic"
            label = _("Add Wi_sh")

            add_css_class(self.filters_button, "flat")
            add_css_class(self.store_filters_button, "flat")
        else:
            icon_name = "list-remove-symbolic"
            label = _("Remove Wi_sh")

            remove_css_class(self.filters_button, "flat")
            remove_css_class(self.store_filters_button, "flat")

        if SOULDIGGER_THEME_ENABLED:
            # A bordered button with a star, "Save as Wish" / "In Wishes" (accent)
            icon_name = "sd-star-symbolic"
            label = _("In Wishes") if is_wish else _("Save as wish")
            remove_css_class(self.add_wish_button, "flat")
            add_css_class(self.add_wish_button, "sd-wish-button")

            if is_wish:
                add_css_class(self.add_wish_button, "sd-on")
            else:
                remove_css_class(self.add_wish_button, "sd-on")

            # A wish has its own bar on top (with "Remove wish" in its menu), so the button would say it twice
            wish_bar = getattr(self, "sd_wish_bar", None)

            if wish_bar is not None:
                wish_bar.update()

            # Saving a search as a wish is in the Wishes flyout at the top: one way in, not a second button a few pixels
            # from it
            self.add_wish_button.set_visible(False)

            if getattr(self, "sd_state", None) is not None:
                # Saved as a wish from "No results": that screen stops offering to save it
                self._update_state_view()

        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member
        self.add_wish_icon.set_from_icon_name(icon_name, *icon_args)
        self.add_wish_label.set_label(label)

        self.store_filters_button.set_visible(is_wish)

    def on_add_wish(self, *_args):

        if core.search.is_wish(self.text):
            core.search.remove_wish(self.text)
            return

        if not SOULDIGGER_THEME_ENABLED or getattr(core, "wishes", None) is None:
            core.search.add_wish(self.text)
            return

        # A wish is a record you want; its window shows what will count as found before saving it
        from pynicotine.gtkgui.sdwishdialog import open_for_text  # pylint: disable=import-outside-toplevel
        from pynicotine.sdwishes import is_not_music  # pylint: disable=import-outside-toplevel

        records = [self.tree_view.get_row_value(iterator, "file_data").path
                   for iterator in getattr(self, "sd_album_rows", {}).values()]
        open_for_text(self.window, self.text, search_text=self.text, records=records,
                      unlocked_only=self.num_results_found > 0,
                      is_music=not is_not_music(row[self.ROW_FILE_DATA].path for row in self.all_data))

    def on_store_filters(self, *_args):

        if not core.search.is_wish(self.text):
            return

        self.on_refilter()

        filters = []

        for filter_id, (_filter_value, h_filter_value) in self.filters.items():
            # A wish keeps the filters of Nicotine+, not the ones that only Digsikah has
            if filter_id not in self.SOULDIGGER_FILTERS:
                filters.append(h_filter_value)

        core.search.set_custom_filters(self.text, *filters)

        self.store_filters_button.set_sensitive(False)

    def add_popup_menu_user(self, popup, username):

        popup.add_items(
            ("", None),
            ("#" + _("Select User's Results"), self.on_select_user_results, username)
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
                popup = UserPopupMenu(self.window.application, username=username, tab_name="search")
                # Folders opens where the result is
                popup.sd_folder_path = next(
                    (self.tree_view.get_row_value(iterator, "file_data").path.rpartition("\\")[0]
                     for iterator in self.selected_results.values()
                     if self.tree_view.get_row_value(iterator, "user") == username), None)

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

    def on_close_filter_bar_accelerator(self, *_args):
        """Escape - hide filter bar."""

        self.filters_button.set_active(False)
        return True

    def on_show_filter_bar_accelerator(self, *_args):
        """Ctrl+F - show filter bar."""

        self.filters_button.set_active(True)
        self.filter_include_combobox.grab_focus()
        return True

    def on_file_properties_accelerator(self, *_args):
        """Alt+Return - show file properties dialog."""

        self.select_results()
        self.on_file_properties()
        return True

    def on_select_user_results(self, _action, _parameter, selected_username):

        if not self.selected_users:
            return

        _user_iterator, user_child_iterators = self.users[selected_username]

        self.tree_view.unselect_all_rows()

        for iterator in user_child_iterators:
            if self.tree_view.get_row_value(iterator, "filename"):
                self.tree_view.select_row(iterator, should_scroll=False)
                continue

            user_folder_path = selected_username + self.tree_view.get_row_value(iterator, "file_data").path
            user_folder_data = self.folders.get(user_folder_path)

            if not user_folder_data:
                continue

            _user_folder_iter, user_folder_child_iterators = user_folder_data

            for i_iterator in user_folder_child_iterators:
                self.tree_view.select_row(i_iterator, should_scroll=False)

    def select_result(self, iterator):

        username = self.tree_view.get_row_value(iterator, "user")

        if username not in self.selected_users:
            self.selected_users[username] = None

        if self.tree_view.get_row_value(iterator, "filename"):
            row_id = self.tree_view.get_row_value(iterator, "id_data")

            if row_id not in self.selected_results:
                self.selected_results[row_id] = iterator

            return

        self.select_child_results(iterator, username)

    def select_child_results(self, iterator, username):

        folder_path = self.tree_view.get_row_value(iterator, "folder")

        if folder_path:
            folder_path = self.tree_view.get_row_value(iterator, "file_data").path
            user_folder_path = username + folder_path
            row_data = self.folders[user_folder_path]
        else:
            row_data = self.users[username]

        _row_iter, child_transfers = row_data

        for i_iterator in child_transfers:
            self.select_result(i_iterator)

    def select_results(self):

        self.selected_results.clear()
        self.selected_users.clear()

        for iterator in self.tree_view.get_selected_rows():
            self.select_result(iterator)

    @property
    def max_results(self):
        """The maximum of the preferences, once more for each time a full search was repeated."""
        return config.sections["searches"]["max_displayed_results"] * self.sd_num_result_rounds

    def wait_for_more_results(self):
        """The search goes out again. What it already has stays, and whoever hasn't answered yet is added."""

        self.info_bar.set_visible(False)

        if self.num_results_found >= self.max_results:
            # Full: without more room, nothing new would come in
            self.sd_num_result_rounds += 1

        if self.sd_quiet_timer_id is not None:
            GLib.source_remove(self.sd_quiet_timer_id)

        self._start_quiet_timer()
        self.update_result_counter()

    @property
    def num_results_matching(self):
        """The results that pass the filters: those in the list, and the late ones that wait for "Show new results"."""
        return self.num_results_visible + len(self.sd_held_rows)

    def get_count_text(self):
        """"2,500+": the results that pass the filters, with "+" if there are more (filtered out, or past the
        maximum)."""

        max_limit = self.max_results
        is_more = self.num_results_found >= max_limit or self.num_results_found > self.num_results_matching
        return humanize(self.num_results_matching) + ("+" if is_more else "")

    def update_result_counter(self):

        max_limit = self.max_results
        max_limited = (self.num_results_found >= max_limit)

        if max_limited or self.num_results_found > self.num_results_matching:
            # Append plus symbol "+" if Results are Filtered and/or reached 'Maximum per search'
            str_plus = "+"

            # Display total results on the tooltip, but only if we know the exact number of results
            if max_limited:
                total = f"> {max_limit}+"
            else:
                total = self.num_results_found

            self.results_button.set_tooltip_text(_("Total: %s") % total)
        else:
            str_plus = ""
            tooltip_text = _("Results")

            if self.results_button.get_tooltip_text() != tooltip_text:
                self.results_button.set_tooltip_text(tooltip_text)

        self.results_label.set_text(humanize(self.num_results_matching) + str_plus)
        self._update_state_view()
        self.update_sd_fold_button()

        if self.sd_albums:
            self.searches.update_search_tab_count(self)

        if self.sd_summary_label is not None:
            num_users = len(self.users) + len(self.sd_held_users)
            results_text = (ngettext("%(num)s result", "%(num)s results", self.num_results_matching)
                            % {"num": humanize(self.num_results_matching) + str_plus})
            self.sd_summary_texts = (results_text, results_text + " · " + ngettext(
                "%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)})
            self.sd_summary_label.set_text(self.sd_summary_texts[1])

            if self.searches.sd_filters_tab is self:
                self.searches.sd_update_toolbar_texts()

    def on_quality_tooltip(self, treeview, iterator):

        file_data = treeview.get_row_value(iterator, "file_data")

        if not treeview.get_row_value(iterator, "filename"):
            quality = self.get_row_quality(iterator, file_data)
            return explain_album_quality(quality) if quality is not None else None

        if not file_data or not file_data.attributes:
            return None

        explanation = explain_missing_quality(
            treeview.get_row_value(iterator, "filename") or "", file_data.attributes,
            username=treeview.get_row_value(iterator, "user"))

        if explanation is not None:
            return explanation

        return describe_quality(
            treeview.get_row_value(iterator, "filename"), file_data.attributes,
            treeview.get_row_value(iterator, "size_data"))

    def on_row_activated(self, treeview, iterator, _column):

        self.select_results()

        folder_path = treeview.get_row_value(iterator, "folder")
        basename = treeview.get_row_value(iterator, "filename")

        if not folder_path and not basename:
            # Don't activate user rows
            return

        if not basename:
            self.on_download_folders()
        else:
            self.on_download_files()

    def on_popup_menu(self, menu, _widget):

        self.select_results()

        num_results = len(self.selected_results)
        menu.set_num_selected_files(num_results)

        self.popup_menu.update_item_label(
            "download_files",
            _("Download _File") if num_results == 1 else _("Download _Files")
        )
        self.popup_menu.update_item_label(
            "download_files_to",
            _("Download File _To…") if num_results == 1 else _("Download Files _To…")
        )

        user_folder_paths = set()

        for iterator in self.selected_results.values():
            username = self.tree_view.get_row_value(iterator, "user")
            file_data = self.tree_view.get_row_value(iterator, "file_data")
            user_folder_paths.add((username, file_data.path.rpartition("\\")[0]))

        self.popup_menu.update_item_label(
            "download_folders",
            _("_Download Folder…") if len(user_folder_paths) == 1 else _("_Download Folders…")
        )

        self.populate_popup_menu_users()

        if SOULDIGGER_THEME_ENABLED:
            unlocked_action = self.popup_menu.actions.get(_("Tell me when it's unlocked"))

            if unlocked_action is not None:
                unlocked_action.set_enabled(self._sd_get_locked_wish() is not None)

            self.popup_menu.actions[_("Open your copy")].set_enabled(self._sd_get_copy_path() is not None)
            menu.update_expand_item(self.tree_view)
            # Enter downloads what the row is: the file, or the album
            is_album = self.tree_view.get_selected_groups_action() is not None
            menu.set_accel_label("download_files", None if is_album else "Return")
            menu.set_accel_label("download_folders", "Return" if is_album else None)

    def _sd_get_copy_path(self):
        """Where you have the selected song, if it's only one and it has the mark "you have it"."""

        selected_rows = list(self.tree_view.get_selected_rows())

        if len(selected_rows) != 1 or not self.tree_view.get_row_value(selected_rows[0], "filename"):
            return None

        file_data = self.tree_view.get_row_value(selected_rows[0], "file_data")
        size = self.tree_view.get_row_value(selected_rows[0], "size_data")

        if self.get_owned_state(file_data, size) != OWNED:
            return None

        return core.ownedfiles.find_copy(file_data.path.rpartition("\\")[2], size, file_data.attributes)

    def _on_sd_open_copy(self, *_args):

        path = self._sd_get_copy_path()

        if path is not None:
            sdopen.show_in_shares(self.window, path)

    def _sd_get_locked_wish(self):
        """The wish of "Tell me when it's unlocked", as (kind, artist, title, minimum quality): the song of a locked
        file, or the album of a locked folder, in the quality it has. None if it isn't locked, or if these results
        have it unlocked too, in that quality or better: you can download that one."""

        from pynicotine import sdwishes  # pylint: disable=import-outside-toplevel

        iterators = list(self.selected_results.values())

        if not iterators or any(self.tree_view.get_row_value(iterator, "public_data") for iterator in iterators):
            return None

        files = [self.tree_view.get_row_value(iterator, "file_data") for iterator in iterators]
        folder_paths = {file_data.path.rpartition("\\")[0] for file_data in files}

        if len(folder_paths) > 1:
            return None

        selected_rows = list(self.tree_view.get_selected_rows())

        if len(selected_rows) == 1 and self.tree_view.get_row_value(selected_rows[0], "filename"):
            kind = sdwishes.KIND_TRACK
            artist, title = sdwishes.guess_track(files[0].path)
        else:
            kind = sdwishes.KIND_ALBUM
            artist, title = sdwishes.guess_record(folder_paths.pop())

        if sdwishes.is_not_music(file_data.path for file_data in files):
            kind = sdwishes.KIND_OTHER

        min_quality = sdwishes.best_quality((file_data.path, file_data.attributes) for file_data in files)
        unlocked_files = ((row[self.ROW_FILE_DATA].path, row[self.ROW_FILE_DATA].attributes)
                          for row in self.all_data if row[self.ROW_IS_PUBLIC])

        if sdwishes.has_copy(unlocked_files, kind, artist, title, min_quality):
            return None

        return kind, artist, title, min_quality

    def on_wish_unlocked(self, *_args):
        """What you can only see locked, as a wish that comes true when someone has it unlocked."""

        from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel

        wish = self._sd_get_locked_wish()

        if wish is None:
            return

        kind, artist, title, min_quality = wish
        WishDialog(self.window, kind=kind, artist=artist, title=title, unlocked_only=True,
                   min_quality=min_quality).present()

    def on_browse_folder(self, *_args):

        iterator = next(iter(self.selected_results.values()), None)

        if iterator is None:
            return

        username = self.tree_view.get_row_value(iterator, "user")
        path = self.tree_view.get_row_value(iterator, "file_data").path

        core.userbrowse.browse_user(username, path=path)

    def on_user_profile(self, *_args):

        iterator = next(iter(self.selected_results.values()), None)

        if iterator is None:
            return

        username = self.tree_view.get_row_value(iterator, "user")
        core.userinfo.show_user(username)

    def on_file_properties(self, *_args):

        data = []
        selected_size = 0
        selected_length = 0

        for iterator in self.selected_results.values():
            file_data = self.tree_view.get_row_value(iterator, "file_data")
            file_path = file_data.path
            file_size = self.tree_view.get_row_value(iterator, "size_data")
            selected_size += file_size
            selected_length += self.tree_view.get_row_value(iterator, "length_data")
            country_code = self.tree_view.get_row_value(iterator, "country")
            folder_path, _separator, basename = file_path.rpartition("\\")

            if country_code:
                country_code = country_code[-2:].upper()

            data.append({
                "user": self.tree_view.get_row_value(iterator, "user"),
                "file_path": file_path,
                "basename": basename,
                "virtual_folder_path": folder_path,
                "size": file_size,
                "speed": self.tree_view.get_row_value(iterator, "speed_data"),
                "queue_position": self.tree_view.get_row_value(iterator, "in_queue_data"),
                "file_attributes": file_data.attributes,
                "country_code": country_code
            })

        if data:
            if self.searches.file_properties is None:
                self.searches.file_properties = FileProperties(self.window.application)

            self.searches.file_properties.update_properties(data, selected_size, selected_length)
            self.searches.file_properties.present()

    def on_download_files(self, *_args, download_folder_path=None, from_folder=False):

        self._sd_close_download_tip()
        results = []
        locked_usernames = set()
        num_locked = 0
        # Also a folder row with a single file found under it
        from_folder = (from_folder or len(self.selected_results) > 1
                       or any(not self.tree_view.get_row_value(iterator, "filename")
                              for iterator in self.tree_view.get_selected_rows()))

        for iterator in self.selected_results.values():
            username = self.tree_view.get_row_value(iterator, "user")
            file_data = self.tree_view.get_row_value(iterator, "file_data")
            file_path = file_data.path
            size = self.tree_view.get_row_value(iterator, "size_data")

            if not self.tree_view.get_row_value(iterator, "public_data") and core.accessrequests is not None:
                # Downloading something locked asks for it; remember it as a request you sent
                core.accessrequests.mark_locked_download(username, file_path)
                locked_usernames.add(username)
                num_locked += 1

            results.append(core.downloads.enqueue_download(
                username, file_path, folder_path=download_folder_path, size=size,
                file_attributes=file_data.attributes, from_folder=from_folder))

            file_data.is_downloading = True
            self.tree_view.set_row_value(iterator, "downloading", "folder-download-symbolic")

        if num_locked == len(results) and len(locked_usernames) == 1:
            show_access_note(locked_usernames.pop(), results)
        else:
            show_download_note(results)

    def on_download_files_to_selected(self, selected_folder_paths, _data):

        if not self.__dict__:
            # Tab was closed
            return

        self.window.application.previous_file_download_folder = next(iter(selected_folder_paths), None)
        self.on_download_files(download_folder_path=self.window.application.previous_file_download_folder)

    def on_download_files_to(self, *_args):

        FolderChooser(
            application=self.window.application,
            title=_("Select Destination Folder for Files"),
            callback=self.on_download_files_to_selected,
            initial_folder=(
                self.window.application.previous_file_download_folder
                or core.downloads.get_default_download_folder()
            )
        ).present()

    def on_download_folders_result(self, files):

        if not self.__dict__:
            # Tab was closed
            return

        user_file_paths = set()

        for username, file_path, *_unused in files:
            user_file_paths.add(username + file_path)

        for iterator in self.tree_view.iterators.values():
            username = self.tree_view.get_row_value(iterator, "user")
            file_data = self.tree_view.get_row_value(iterator, "file_data")

            if file_data is None:
                continue

            user_file_path = username + file_data.path

            if user_file_path not in user_file_paths:
                continue

            file_data.is_downloading = True
            self.tree_view.set_row_value(iterator, "downloading", "folder-download-symbolic")

    def on_download_folders(self, *_args):

        self._sd_close_download_tip()
        data = []
        user_folder_paths = set()

        for iterator in self.selected_results.values():
            username = self.tree_view.get_row_value(iterator, "user")
            file_data = self.tree_view.get_row_value(iterator, "file_data")
            folder_path = file_data.path.rpartition("\\")[0]
            user_folder_path = username + folder_path

            if user_folder_path in user_folder_paths:
                continue

            user_folder_paths.add(user_folder_path)

            if user_folder_path in self.folders:
                _user_folder_iter, child_iterators = self.folders[user_folder_path]
            else:
                _user_iter, child_iterators = self.users[username]

            for i_iterator in child_iterators:
                i_file_data = self.tree_view.get_row_value(i_iterator, "file_data")
                i_file_path = i_file_data.path
                i_folder_path = i_file_path.rpartition("\\")[0]

                if i_folder_path != folder_path:
                    continue

                if not self.tree_view.get_row_value(i_iterator, "public_data") and core.accessrequests is not None:
                    core.accessrequests.mark_locked_download(username, i_file_path)

                i_size = self.tree_view.get_row_value(i_iterator, "size_data")
                i_selected = self.tree_view.get_row_value(i_iterator, "id_data") in self.selected_results

                data.append((username, i_file_path, i_size, i_file_data.attributes, i_selected, None))

        if not data:
            # Nothing chosen: Enter in the list with its row unselected
            return

        if self.searches.download_dialog is None:
            self.searches.download_dialog = Download(self.window.application)

        self.searches.download_dialog.update_files(data, download_callback=self.on_download_folders_result)
        self.searches.download_dialog.present()

    def on_copy_file_path(self, *_args):

        iterator = next(iter(self.selected_results.values()), None)

        if iterator is None:
            return

        file_path = self.tree_view.get_row_value(iterator, "file_data").path
        clipboard.copy_text(file_path)

    def on_copy_file_url(self, *_args):

        iterator = next(iter(self.selected_results.values()), None)

        if iterator is None:
            return

        username = self.tree_view.get_row_value(iterator, "user")
        file_path = self.tree_view.get_row_value(iterator, "file_data").path
        url = core.userbrowse.get_soulseek_url(username, file_path)
        clipboard.copy_text(url)

    def on_copy_folder_url(self, *_args):

        iterator = next(iter(self.selected_results.values()), None)

        if iterator is None:
            return

        username = self.tree_view.get_row_value(iterator, "user")
        file_path = self.tree_view.get_row_value(iterator, "file_data").path
        folder_path, separator, _basename = file_path.rpartition("\\")
        url = core.userbrowse.get_soulseek_url(username, folder_path + separator)

        clipboard.copy_text(url)

    def on_counter_button(self, *_args):

        if self.num_results_found > self.num_results_visible:
            self.on_clear_undo_filters()
        else:
            self.window.application.lookup_action("preferences").activate()

    def on_toggle_grouping(self, action, state):

        mode = state.get_string()

        if self.sd_albums:
            # Digsikah always groups by user and folder; the grouping menu is hidden
            mode = "folder_grouping"
            self.grouping_button.set_visible(False)

        active = mode != "ungrouped"
        popover = self.grouping_button.get_popover()

        if popover is not None:
            popover.set_visible(False)

        if GTK_API_VERSION >= 4:
            self.grouping_button.set_has_frame(active)
        else:
            self.grouping_button.set_relief(
                Gtk.ReliefStyle.NORMAL if active else Gtk.ReliefStyle.NONE
            )

        if not self.sd_albums:
            config.sections["searches"]["group_searches"] = mode

        self.tree_view.set_show_expanders(active)
        self.expand_button.set_visible(active and not self.sd_albums)

        self.grouping_mode = mode

        self.clear_model()
        self.tree_view.has_tree = active
        self.tree_view.create_model()
        self.update_model()

        action.set_state(state)

    def update_expand_state(self):

        if not self.expand_button.get_visible() and not self.sd_albums:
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

            if self.sd_albums:
                # The files show straight away, also inside the rows of the same album from several users
                self.tree_view.expand_all_rows()
            else:
                self.tree_view.expand_root_rows()

        else:
            icon_name = "view-fullscreen-symbolic"
            tooltip_text = _("Expand All")

            self.expand_button.set_active(False)
            self.tree_view.collapse_all_rows()

        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member
        self.expand_icon.set_from_icon_name(icon_name, *icon_args)
        self.expand_button.set_tooltip_text(tooltip_text)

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

        config.sections["searches"]["expand_results_depth"] = self.expand_mode
        config.write_configuration()

    def on_toggle_filters(self, *_args):

        visible = self.filters_button.get_active()

        if getattr(self.searches, "sd_filters_tab", None) is self:
            self.searches.sd_update_filters_proxy()

        self.filters_container.set_reveal_child(visible)
        config.sections["searches"]["filters_visible"] = visible

        if visible:
            self.filter_include_combobox.grab_focus()
            return

        self.tree_view.grab_focus()

    def on_copy_search_term(self, *_args):
        clipboard.copy_text(self.text)

    def on_edit_search(self, *_args):

        if self.mode == SearchMode.WISHLIST:
            self.window.application.lookup_action("wishlist").activate()
            return

        if self.mode == SearchMode.ROOMS:
            self.window.search.room_search_combobox.set_text(self.room_name)

        elif self.mode == SearchMode.USER:
            self.window.search.user_search_combobox.set_text(self.searched_users[0])

        self.window.lookup_action("search-mode").change_state(GLib.Variant.new_string(self.mode))

        self.window.search.search_combobox.set_text(self.text)
        self.window.search_entry.set_position(-1)
        self.window.search_entry.grab_focus_without_selecting()

    def on_search_again(self, *_args):
        self.wait_for_more_results()
        core.search.send_search_request(self.token)

    def on_refilter(self, *_args):

        if self.populating_filters:
            return

        self.refiltering = True
        self._sd_match_flac_type()

        filter_in = filter_out = filter_size = filter_bitrate = filter_country = filter_file_type = filter_length = None
        filter_in_str = self.filter_include_combobox.get_text().strip()
        filter_out_str = self.filter_exclude_combobox.get_text().strip()
        filter_size_str = self.filter_file_size_combobox.get_text().strip()
        filter_bitrate_str = self.filter_bitrate_combobox.get_text().strip()
        filter_country_str = self.filter_country_combobox.get_text().strip()
        filter_file_type_str = self.filter_file_type_combobox.get_text().strip()
        filter_length_str = self.filter_length_combobox.get_text().strip()
        filter_slot_available = self.filter_slot_available_button.get_active()
        filter_public = self.filter_public_files_button.get_active()

        # Include/exclude text
        error_entries = set()

        if filter_in_str:
            try:
                filter_in = re.compile(strip_accents(filter_in_str), flags=re.IGNORECASE)
            except re.error:
                error_entries.add(self.filter_include_entry)

        if filter_out_str:
            try:
                filter_out = re.compile(strip_accents(filter_out_str), flags=re.IGNORECASE)
            except re.error:
                error_entries.add(self.filter_exclude_entry)

        for entry in (self.filter_include_entry, self.filter_exclude_entry):
            # Set red background if invalid regex pattern is detected
            css_class_function = add_css_class if entry in error_entries else remove_css_class
            css_class_function(entry, "error")

        # Split at | pipes ampersands & space(s) but don't split <>=! math operators spaced before digit condition
        seperator_pattern = self.FILTER_SPLIT_DIGIT_PATTERN

        if filter_size_str:
            filter_size = seperator_pattern.split(filter_size_str)

        if filter_bitrate_str:
            filter_bitrate = seperator_pattern.split(filter_bitrate_str)

        if filter_length_str:
            filter_length = seperator_pattern.split(filter_length_str)

        # Split at commas, in addition to | pipes ampersands & space(s) but don't split ! not operator before condition
        seperator_pattern = self.FILTER_SPLIT_TEXT_PATTERN

        if filter_country_str:
            filter_country = seperator_pattern.split(filter_country_str.upper())

        if filter_file_type_str:
            filter_file_type = seperator_pattern.split(filter_file_type_str.lower())

            # Replace generic file type filters with real file extensions
            for filter_name, file_extensions in self.FILTER_GENERIC_FILE_TYPES:
                excluded_filter_name = f"!{filter_name}"

                if filter_name in filter_file_type:
                    filter_file_type.remove(filter_name)
                    filter_file_type += list(file_extensions)

                elif excluded_filter_name in filter_file_type:
                    filter_file_type.remove(excluded_filter_name)
                    filter_file_type += ["!" + x for x in file_extensions]

        filters = {
            "filterin": (filter_in, filter_in_str),
            "filterout": (filter_out, filter_out_str),
            "filtersize": (filter_size, filter_size_str),
            "filterbr": (filter_bitrate, filter_bitrate_str),
            "filterslot": (filter_slot_available, filter_slot_available),
            "filtercc": (filter_country, filter_country_str),
            "filtertype": (filter_file_type, filter_file_type_str),
            "filterlength": (filter_length, filter_length_str),
            "filterpublic": (filter_public, filter_public),
            "sd_lossless": (self.sd_extra_filters["sd_lossless"], self.sd_extra_filters["sd_lossless"]),
            "sd_hires": (self.sd_extra_filters["sd_hires"], self.sd_extra_filters["sd_hires"]),
            "sd_16bit": (self.sd_extra_filters["sd_16bit"], self.sd_extra_filters["sd_16bit"]),
            "sd_lossless_format": (self.sd_extra_filters["sd_lossless_format"] or None,
                                   self.sd_extra_filters["sd_lossless_format"]),
            "sd_hide_owned": (self.sd_extra_filters["sd_hide_owned"], self.sd_extra_filters["sd_hide_owned"]),
            "sd_music_only": (self.sd_extra_filters["sd_music_only"], self.sd_extra_filters["sd_music_only"]),
        }

        if self.filters == filters:
            # Filters have not changed, no need to refilter
            self.refiltering = False
            return

        if self.filters and filters == self.FILTERS_EMPTY:
            # Filters cleared, enable Restore Filters
            self.filters_undo = self.filters
        else:
            # Filters active, enable Clear Filters
            self.filters_undo = self.FILTERS_EMPTY

        # Add filters to history
        for filter_id, (_value, h_value) in filters.items():
            if not h_value:
                continue

            if filter_id == "filterpublic" and not _shows_locked_results():
                continue

            if filter_id not in self.SOULDIGGER_FILTERS:
                self.push_history(filter_id, h_value)

        self.num_enabled_filters = self._count_filters(filters)

        # Apply the new filters
        self.filters = filters
        self.update_filter_widgets()
        self.sync_filter_chips()
        self.refiltering = False

        if SOULDIGGER_THEME_ENABLED and self.all_data and self.container.get_mapped():
            # What you clicked shows its new state first, and the list follows. Several filters in a row: once
            sdlayout.after_first_frame(self.container, self._sd_apply_filters)
            return

        self._sd_apply_filters()

    def _sd_match_flac_type(self):
        """FLAC as a type, also when it's written by hand, is the "Lossless" chip in FLAC: one filter in two places."""

        if not self.sd_filter_choices:
            return

        old_type = self.filters.get("filtertype", (None, ""))[1].lower()
        new_type = self.filter_file_type_combobox.get_text().strip().lower()

        if new_type == "flac":
            self._set_lossless(True, "flac", self._get_resolution())

        elif old_type == "flac" and self.sd_extra_filters["sd_lossless_format"] == "flac":
            self._set_lossless(False)

    @staticmethod
    def _count_filters(filters):
        """The number in "Filters 2": as many as you see on. A chip is one filter, also when it sets several values:
        "FLAC · 24-bit" (lossless, its format, its resolution and the type) and "MP3 320" (type and bitrate)."""

        enabled = {filter_id for filter_id, (_value, h_value) in filters.items() if h_value}

        if not _shows_locked_results():
            enabled.discard("filterpublic")

        if enabled & {"sd_hires", "sd_16bit", "sd_lossless_format"}:
            enabled -= {"sd_hires", "sd_16bit", "sd_lossless_format"}
            enabled.add("sd_lossless")

        if "sd_lossless" in enabled and filters["filtertype"][1].lower() == "flac":
            enabled.discard("filtertype")

        if SOULDIGGER_THEME_ENABLED and filters["filtertype"][1] == "mp3" and filters["filterbr"][1] == ">=320":
            enabled.discard("filterbr")

        return len(enabled)

    def _sd_apply_filters(self):

        if not hasattr(self, "tree_view"):
            # Closed in the meantime
            return

        self.clear_model()
        self.update_model()

    def on_filter_entry_deleted_text(self, buffer, *_args):
        if not self.refiltering and buffer.get_length() <= 0:
            self.on_refilter()

    def on_filter_entry_icon_press(self, entry, *_args):

        entry_text = entry.get_text()
        filter_id = entry.filter_id
        _filter_value, h_filter_value = self.filters.get(filter_id)

        if not entry_text:
            # Recall last filter
            history = config.sections["searches"].get(filter_id)
            recall_text = history[0] if history else ""

            entry.set_text(recall_text)
            entry.set_position(-1)
            entry.grab_focus_without_selecting()

        elif entry_text == h_filter_value:
            # Clear Filter
            entry.set_text("")
            return

        # Activate new, edited or recalled filter
        self.on_refilter()

    def on_clear_undo_filters(self, *_args):

        self.set_filters(self.filters_undo)
        self.sd_reset_filter_choices()

        if not self.filters_button.get_active():
            self.tree_view.grab_focus()

    def on_focus(self, *_args):

        # The field shows the search of the tab: any other text is a new search being written
        if self.window.search_entry.get_text() in {"", self.text}:
            self.sd_focus_results()

        return True

    def sd_focus_results(self):
        """After searching, the cursor leaves the field for the list. While there is no list, it only leaves the field,
        and the first results take the focus if it hasn't gone anywhere else."""

        if self.tree_view.widget.get_mapped():
            self.tree_view.grab_focus()
            return

        window = self.window.widget
        field = get_focused_field(window)
        self.sd_awaits_focus = True

        if field is not None:
            leave_field(window, field)

    def _sd_focus_first_results(self):

        self.sd_awaits_focus = False
        window = self.window.widget

        if (self.searches.get_current_page() is self.container and not self.searches.sd_is_recent_list_open()
                and window.get_focus() in {None, window.sd_click_away_box}):
            self.tree_view.grab_focus()

    def on_read(self, *_args):

        search = core.search.wishlist.get(self.text)

        if search is None or search.token != self.token:
            return

        for row in self.all_data:
            if self.check_filter(row):
                username = row[0]
                search.ignored_users.add(username)

    def on_close(self, *_args):
        core.search.remove_search(self.token)

    def on_close_all_tabs(self, *_args):
        self.searches.remove_all_pages()
