# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2013 SeeSchloss <see@seos.fr>
# SPDX-FileCopyrightText: 2009-2010 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import threading

from html import escape as escape_markup
from types import SimpleNamespace

from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.dialogs.download import Download
from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdfolderindex import FolderIndex
from pynicotine.gtkgui.sdfolderindex import get_parent_path
from pynicotine.gtkgui.sdfolderindex import link_folders
from pynicotine.gtkgui.sdstatus import describe_empty_list
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets import ui
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.columnview import describe_quality
from pynicotine.gtkgui.widgets.columnview import explain_missing_quality
from pynicotine.gtkgui.widgets.combobox import ComboBox
from pynicotine.gtkgui.widgets.dialogs import EntryDialog
from pynicotine.gtkgui.widgets.filechooser import FolderChooser
from pynicotine.gtkgui.widgets.iconnotebook import IconNotebook
from pynicotine.gtkgui.widgets.infobar import InfoBar
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import FilePopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.popupmenu import user_actions_item
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.sdidle import on_new_width
from pynicotine.gtkgui.widgets.sdnote import confirm_on_button
from pynicotine.gtkgui.widgets.sdnote import open_file
from pynicotine.gtkgui.widgets.sdnote import open_folder
from pynicotine.gtkgui.widgets.sdnote import show_download_note
from pynicotine.gtkgui.widgets.sdnote import show_saved_note
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_file_type_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.columnview import ColumnTreeView
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.columnview import get_list_view_class
from pynicotine.gtkgui.widgets.columnview import get_quality_sort_value
from pynicotine.gtkgui.widgets.sdpagestack import PageStack
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.i18n import elide_before_name
from pynicotine.logfacility import log
from pynicotine.sdgc import go_first
from pynicotine.sdgc import pause_garbage_collection
from pynicotine.sddates import format_date
from pynicotine.sdowned import OWNED
from pynicotine.sdsongs import is_song
from pynicotine.shares import LOCKED_FOLDER_SUFFIX
from pynicotine.shares import PermissionLevel
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_percent
from pynicotine.utils import human_size
from pynicotine.utils import humanize
from pynicotine.utils import natural_sort_key

# The files are never narrower than this beside the folder tree; with less room the tree hides
FILES_MIN_WIDTH = 360
FILES_MIN_WIDTH_IN_USERS = 480  # with the tree beside who they are, the names of the songs were left out
MANY_FILES = 20000  # a longer list is indexed in a thread
MAX_OPEN_FOLDERS = 2000  # what a chip shows is opened whole up to here: past it, it takes seconds


class UserBrowses(IconNotebook):

    def __init__(self, window):

        super().__init__(
            window,
            parent=window.userbrowse_content,
            parent_page=window.userbrowse_page
        )

        self.page = window.userbrowse_page
        self.page.id = "userbrowse"
        self.toolbar = window.userbrowse_toolbar
        self.toolbar_start_content = window.userbrowse_title
        self.toolbar_end_content = window.userbrowse_end
        self.toolbar_default_widget = window.userbrowse_entry

        self.download_dialog = None
        self.file_properties = None

        self.userbrowse_combobox = ComboBox(
            container=self.window.userbrowse_title, has_entry=True,
            entry=self.window.userbrowse_entry, item_selected_callback=self.on_get_shares
        )

        self.sd_home = None
        self.sd_home_page = None
        self.sd_tab_bar_holder = None
        self.sd_field_width = None

        if SOULDIGGER_THEME_ENABLED and GTK_API_VERSION >= 4:
            self._sd_arrange_toolbar()
            self._sd_arrange_home()
            self._sd_join_first_row()

        # Events
        for event_name, callback in (
            ("quit", self.quit),
            ("server-disconnect", self.server_disconnect),
            ("server-login", self.server_login),
            ("shared-file-list-failed", self.shared_file_list_failed),
            ("shared-file-list-progress", self.shared_file_list_progress),
            ("shared-file-list-response", self.shared_file_list),
            ("shared-file-list-save-failed", self.shared_file_list_save_failed),
            ("shared-file-list-saved", self.shared_file_list_saved),
            ("user-browse-remove-user", self.remove_user),
            ("user-browse-show-user", self.show_user),
            ("user-status", self.user_status),
            ("ban-user", self.sd_refresh_head),
            ("unban-user", self.sd_refresh_head),
            ("user-country", self.sd_refresh_head),
            ("user-info-response", lambda msg: idle_add(self.sd_refresh_head, msg.username)),
            ("user-stats", lambda msg: self.sd_refresh_head(msg.username))
        ):
            events.connect(event_name, callback)

    # Top bar #

    def _sd_arrange_toolbar(self):
        """The name of whose list you're looking at, and its numbers after it."""

        # 12 px from the edges, lined up with the cards under it
        toolbar_box = self.window.userbrowse_title.get_parent()
        toolbar_box.set_margin_start(12)
        toolbar_box.set_margin_end(12)

        # The main field of the first row grows up to a readable width, as in every section
        entry = self.window.userbrowse_entry
        entry.set_width_chars(22)
        entry.set_hexpand(True)
        self.window.userbrowse_title.set_hexpand(True)
        self.window.userbrowse_title.set_halign(Gtk.Align.FILL)
        entry.set_placeholder_text(_("Search for a user"))  # the one in mainwindow.ui isn't translated
        add_css_class(entry, "sd-browse-entry")

        # The ▾ of the entry: its recent names go in the 🕘 menu
        combobox_button = self.userbrowse_combobox.dropdown
        combobox_button.set_visible(False)
        remove_css_class(self.userbrowse_combobox.widget, "linked")
        # Without its ⌄ it's a plain field, with the 10 px of every field between the arrow and the edge
        remove_css_class(self.userbrowse_combobox.widget, "sd-editable-combo")

        # No "Browse" button right under the Browse tab: an arrow inside the field, on the right, as the query button of
        # Windows' AutoSuggestBox. It does the same as Enter
        from pynicotine.gtkgui.sdlayout import with_shortcut  # pylint: disable=import-outside-toplevel
        entry.props.secondary_icon_name = "sd-arrow-right-symbolic"
        entry.props.secondary_icon_tooltip_text = with_shortcut(_("Browse"), _("Enter"))
        entry.props.secondary_icon_activatable = True

        # No history button. "Open a saved list…" is in the ··· of "Your people"; "Save list" in the tab's menu and
        # Ctrl+S. The names you browsed lately show under the field with the Down key, as in Search
        self.sd_stats_label = Gtk.Label(valign=Gtk.Align.CENTER, margin_start=12, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(self.sd_stats_label, "sd-toolbar-summary")
        self.window.userbrowse_title.append(self.sd_stats_label)  # pylint: disable=no-member

        # On "Your people", what you write filters the list
        entry.connect("changed", self.on_sd_entry_changed)
        self.update_sd_recent_names()

        from pynicotine.gtkgui.sdlayout import FIELD_MAX_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdclamp import cap_field_width  # pylint: disable=import-outside-toplevel
        field_width = self.sd_field_width = cap_field_width(self.userbrowse_combobox.widget, FIELD_MAX_WIDTH)

        # The field shares its row with the tabs and the bar of the open tab, so in a narrow window it gives up some
        # width first
        def on_compact(is_compact):
            field_width.maximum = FIELD_MAX_WIDTH * 2 // 3 if is_compact else FIELD_MAX_WIDTH
            field_width.queue_resize()

        sdlayout.connect_compact(on_compact)
        on_compact(sdlayout.is_compact())

        # "Open List" goes in the 🕘 menu
        for widget in self.window.userbrowse_end:
            widget.set_visible(False)

        # One tab per person, like the searches: name, ✕ and the same right click
        add_css_class(self.widget, "sd-search-tabs")
        self.widget.connect("switch-page", self.on_sd_switch_page)

    def _sd_arrange_home(self):
        """Browse's lists (browsed lately, saved lists) are views of Social. The empty frame that would show while no
        list is open never shows: the people tab is always there."""

        from pynicotine.gtkgui.sdbrowsehome import BrowseHome

        placeholder = self.window.userbrowse_content.get_prev_sibling()

        if placeholder is not None:
            child = placeholder.get_first_child()

            while child is not None:
                next_child = child.get_next_sibling()
                placeholder.remove(child)
                child = next_child

        self.sd_home = BrowseHome(self.window)

    def _sd_join_first_row(self):
        """The username field, the tabs and the bar of the open tab in one row, so the box below starts at the same
        height as in every section."""

        window = self.window
        toolbar = window.userbrowse_toolbar
        end = window.userbrowse_end

        end.get_parent().remove(end)
        row_end = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER, margin_start=8)
        self.sd_tab_bar_holder = Gtk.Box(valign=Gtk.Align.CENTER)
        row_end.append(self.sd_tab_bar_holder)
        row_end.append(end)

        # The end only takes room (and the space before it) when something in it shows
        def update_end_visible(*_args):
            child = end.get_first_child()
            is_visible = False

            while child is not None:
                is_visible = is_visible or child.get_visible()
                child = child.get_next_sibling()

            end.set_visible(is_visible)

        child = end.get_first_child()

        while child is not None:
            child.connect("notify::visible", update_end_visible)
            child = child.get_next_sibling()

        update_end_visible()
        # The notebook's own end (the ˅ with all the tabs) hides when it isn't needed: the bar goes next to it
        pages_button_container = self.pages_button_container
        # The header of the tabs leaves 8 px at its end: 4 more, and the bar ends where the box under it ends
        end_box = Gtk.Box(valign=Gtk.Align.CENTER, margin_end=4)
        self.widget.set_action_widget(end_box, Gtk.PackType.END)
        # In a narrow window, what doesn't fit is cut at the end instead of widening the window
        end_box.append(sdlayout.shrinkable(row_end))
        end_box.append(pages_button_container)

        toolbar.get_parent().remove(toolbar)
        self.widget.set_action_widget(toolbar, Gtk.PackType.START)

        # The tabs follow right after the field
        widget = window.userbrowse_title

        while widget is not None and widget is not self.widget:
            widget.set_hexpand(False)
            # The row is as tall as the field (32 px), as in Search: the 12 px down to the box are the header's
            widget.set_margin_top(0)
            widget.set_margin_bottom(0)
            widget = widget.get_parent()

        toolbar_box = window.userbrowse_title.get_parent()
        toolbar_box.set_margin_top(0)
        toolbar_box.set_margin_bottom(0)
        toolbar_box.set_margin_end(8)

        # "Your users" alone is not a tab, as "New search ×" in Search
        self.widget.connect("page-added", self._sd_update_home_tab)
        self.widget.connect("page-removed", self._sd_update_home_tab)

        # In a narrow window, what doesn't fit is cut at the end instead of widening the window
        toolbar_parent = toolbar_box.get_parent()
        toolbar_parent.remove(toolbar_box)
        toolbar_parent.append(sdlayout.shrinkable(toolbar_box))
        # The header of the tabs already leaves 4 px: the field starts where the box under it starts
        toolbar_box.set_margin_start(sdlayout.PAGE_MARGIN - 4)

    def _sd_update_home_tab(self, *_args):

        if self.sd_home_page is None:
            return

        tab_widget = self.tab_labels[self.sd_home_page].container.get_parent()

        if tab_widget is not None:
            tab_widget.set_visible(self.widget.get_n_pages() > 1)

    def sd_install_home(self, widget):
        """The first tab of Social's people: the people you follow, suggestions, bans and browsed lately. It can't be
        closed or moved, as Wishes in Search."""

        page = Gtk.Box(visible=True, hexpand=True, vexpand=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=True)
        content.append(widget)
        page.append(content)
        self.insert_page(page, _("Your users"), position=0)
        self.set_tab_reorderable(page, False)
        self.tab_labels[page].set_close_button_visibility(False)
        self.sd_home_page = page
        self.set_current_page(page)
        self._sd_update_home_tab()

    def sd_show_home(self):

        if self.sd_home_page is not None:
            self.set_current_page(self.sd_home_page)

        self.window.change_main_page(self.window.userbrowse_page)

    def _sd_create_page(self, username):

        # In Users, with who they are. Yours has a page of its own: what others see
        users_view = getattr(self.window, "sd_users", None)
        own_username = core.users.login_username or config.sections["server"]["login"]
        is_in_users = users_view is not None and self.sd_home_page is not None and username != own_username
        self.pages[username] = page = UserBrowse(self, username, is_in_users)

        if is_in_users:
            if core.userbrowse.users[username].num_files is not None:
                # Another page already had it
                page.show_kept_list()

            return page

        self.append_page(page.container, username, focus_callback=page.on_focus, close_callback=page.on_close,
                         username=username)
        page.set_label(self.get_tab_label_inner(page.container))
        return page

    def sd_get_place_state(self):
        """Back returns to the same view, with the same person in Following and their albums or their folders:
        (view, username, "albums" or "folders")."""

        users_view = getattr(self.window, "sd_users", None)
        username = self.get_sd_current_username()

        if users_view is None:
            return (None, username, None)

        music_view = None

        if username is None and users_view.view_id == "following":
            username = users_view.following_page.selected_username
            music_view = users_view.following_page.music_view

        return (users_view.view_id, username, music_view)

    def sd_show_place_state(self, state):

        view_id, username, music_view = state
        users_view = getattr(self.window, "sd_users", None)

        if users_view is None or self.get_current_page() is not self.sd_home_page:
            return

        users_view.set_view(view_id)

        if view_id == "following" and username is not None:
            users_view.following_page.show_person(username)
            page = self.pages.get(username)

            if music_view == "folders" and page is not None:
                users_view.following_page.show_folders(page)
            else:
                users_view.following_page.show_music("albums")

        self.window.sd_chrome.chat_sidebar.refresh()

    def _sd_remember_place(self, container):
        """Discover › someone, someone › someone else: a jump inside the section, which back must
        remember too. From another section, the section change already remembers it."""

        chrome = getattr(self.window, "sd_chrome", None)

        if (chrome is None or self.window.notebook.get_current_page() is not self.window.userbrowse_page
                or self.get_current_page() == container):
            return

        chrome.remember_current_place()

    def sd_leave_subview(self, stay=False):
        """Out of the songs that took the place of the albums, or out of Banned users, to where you were or to your
        users (always to your users with Esc); in a narrow window, first to its list."""

        chrome = self.window.sd_chrome
        users_view = getattr(self.window, "sd_users", None)

        if users_view is not None and users_view.leave_songs():
            return True

        if chrome.chat_sidebar.leave_subview(stay):
            return True

        if (chrome.back_stack and not stay) or chrome.chat_sidebar.get_current_key() != ("nav", "banned"):
            return False

        self.window.sd_users.leave_subpage()
        return True

    def sd_local_back(self):
        """The mouse's back button among someone's folders: the folder you came from first, as Alt+Left."""

        page = self.pages.get(self.get_sd_current_username() or self.sd_get_place_state()[1])
        return page is not None and page.sd_go_back_in_folders()

    def sd_open_person(self, username, subpage="profile", switch_page=True, folder_path=None):
        """Someone from anywhere, in Following: "profile", who they are and their albums, or "folders", with all their
        folders. folder_path: at this album of theirs."""

        own_username = core.users.login_username or config.sections["server"]["login"]
        users_view = getattr(self.window, "sd_users", None)

        if subpage == "folders" or (username == own_username and users_view is None):
            core.userbrowse.browse_user(username, switch_page=switch_page)
            return

        if username == own_username:
            # What's yours opens from the avatar
            users_view.show_own_profile(subpage, switch_page=switch_page)
            return

        if switch_page:
            is_here = users_view.is_showing_person(username)
            users_view.open_person(username, folder_path=folder_path)

            if is_here:
                users_view.person_profile.point_at_picture()

    def get_sd_current_username(self):

        current_page = self.get_current_page()

        for username, page in self.pages.items():
            if page.container == current_page:
                return username

        return None

    def update_sd_header(self, username=None):

        if not hasattr(self, "sd_stats_label"):
            return

        username = username or self.get_sd_current_username()
        entry = self.window.userbrowse_entry

        if username is None:
            self.sd_stats_label.set_text("")
            entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, None)

            if entry.get_focus_child() is None:
                entry.set_text("")
            return

        if entry.get_focus_child() is None or not entry.get_text():
            # The entry shows whose list you're looking at, unless you're writing another name
            entry.set_text(username)
            entry.set_position(-1)

        # ◉ after the name: they use Digsikah
        uses_souldigger = core.souldigger is not None and core.souldigger.uses_souldigger(username)
        entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
                                      "sd-logo-symbolic" if uses_souldigger else None)
        entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY,
                                    _("Uses Digsikah") if uses_souldigger else None)

        # "12.480 files · 38 locked"
        browsed_user = core.userbrowse.users.get(username)
        stats_text = ""

        if browsed_user is not None and browsed_user.num_files is not None:
            num_locked = sum(len(files) for files in browsed_user.private_folders.values())
            stats_text = ngettext("%(num)s file", "%(num)s files", browsed_user.num_files) % {
                "num": humanize(browsed_user.num_files)}

            if num_locked:
                stats_text += " · " + _("%(num)s locked") % {"num": humanize(num_locked)}

        self.sd_stats_label.set_text(stats_text)

    def on_sd_switch_page(self, _notebook, page_container, _page_num):

        for username, page in self.pages.items():
            if page.container == page_container:
                self.update_sd_header(username)
                return

        # Also once the switch is over: the header of the tab you left could be filled in after this
        self.update_sd_header(None)
        idle_add(self.update_sd_header)

    def update_sd_recent_names(self):
        """The names you browsed lately, under the username field with the Down key."""

        from pynicotine.gtkgui.sdbrowsehome import get_recent  # pylint: disable=import-outside-toplevel

        combobox = self.userbrowse_combobox
        combobox.freeze()
        combobox.clear()

        for username, _timestamp in get_recent()[:15]:
            combobox.append(username)

        combobox.unfreeze()

    def on_sd_entry_changed(self, *_args):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is not None:
            users_view.on_query_changed()

    def quit(self):
        self.freeze()

    def destroy(self):

        self.userbrowse_combobox.destroy()

        if self.download_dialog is not None:
            self.download_dialog.destroy()

        if self.file_properties is not None:
            self.file_properties.destroy()

        super().destroy()

    def on_focus(self, *_args):

        if self.window.current_page_id != self.window.userbrowse_page.id:
            return True

        if self.get_n_pages():
            return True

        if self.window.userbrowse_entry.is_sensitive() and (
                self.sd_field_width is None or self.sd_field_width.get_visible()):
            self.window.userbrowse_entry.grab_focus()
            return True

        return False

    def on_remove_all_pages(self, *_args):
        core.userbrowse.remove_all_users()

    def on_restore_removed_page(self, page_args):
        username, = page_args
        core.userbrowse.browse_user(username)

    def on_get_shares(self, *_args):

        entry_text = self.window.userbrowse_entry.get_text().strip()

        if not entry_text:
            return

        self.window.userbrowse_entry.set_text("")

        if entry_text.startswith("slsk://"):
            core.userbrowse.open_soulseek_url(entry_text)
        else:
            core.userbrowse.browse_user(entry_text)

    def show_user(self, username, path=None, new_request=False, switch_page=True):

        page = self.pages.get(username)

        if page is None:
            page = self._sd_create_page(username)

        if self.sd_home is not None:
            from pynicotine.gtkgui.sdbrowsehome import remember_browsed
            remember_browsed(username)
            self.update_sd_recent_names()

        if switch_page:
            if not page.sd_folders_widget.get_mapped() if page.sd_is_in_users else (
                    self.get_current_page() != page.container or self.window.current_page_id != self.page.id):
                # The mouse's back button goes to where you came from, not to a folder of another visit
                page.sd_back_history.clear()

            if page.sd_is_in_users:
                users_view = self.window.sd_users
                users_view.open_person(username)
                users_view.following_page.show_folders(page)
            else:
                self._sd_remember_place(page.container)
                self.set_current_page(page.container)
                self.window.change_main_page(self.window.userbrowse_page)

        if new_request:
            page.forget_index()
            page.clear_model()
            page.set_indeterminate_progress()

        page.queued_path = path
        page.browse_queued_path()
        self.update_sd_header()

    def remove_user(self, username):

        page = self.pages.get(username)

        if page is None:
            return

        if self.sd_home_page is not None and self.get_current_page() == page.container:
            # Not the tab beside it, the folders of someone else
            self.set_current_page(self.sd_home_page)

        page.clear()

        if page.sd_is_in_users:
            self.window.sd_users.following_page.forget_folders(page)
        else:
            self.remove_page(page.container, page_args=(username,))

        del self.pages[username]
        page.destroy()
        self.update_sd_header()

    def user_status(self, msg):

        page = self.pages.get(msg.username)

        if page is not None and not page.sd_is_in_users:
            self.set_user_status(page.container, msg.username, msg.status)
            self.sd_refresh_head(msg.username)

        if self.sd_home is not None:
            self.sd_home.on_user_status(msg)

    def sd_refresh_head(self, username, *_args):
        """Something new about them: their status, their numbers, their picture, that you banned them."""

        page = self.pages.get(username)

        if page is not None and page.sd_folder_page is not None and page.sd_folder_page.widget.get_mapped():
            page.sd_folder_page.refresh_head()

    def shared_file_list_failed(self, username, is_offline=False, disk_error=None):

        page = self.pages.get(username)

        if page is not None:
            page.shared_file_list_failed(is_offline, disk_error)

    def shared_file_list_progress(self, username, _sock, position, total):

        page = self.pages.get(username)

        if page is not None:
            page.shared_file_list_progress(position, total)

    def shared_file_list_save_failed(self, username, file_path, error):

        page = self.pages.get(username)

        if page is not None:
            page.shared_file_list_save_failed(file_path, error)

    def shared_file_list_saved(self, username, file_path):

        page = self.pages.get(username)

        if page is not None:
            page.shared_file_list_saved(file_path)

    def shared_file_list(self, msg):

        page = self.pages.get(msg.username)

        if page is not None:
            page.shared_file_list(msg)
            self.update_sd_header()

    def server_disconnect(self, *_args):
        for username, page in self.pages.items():
            if not page.sd_is_in_users:
                self.set_user_status(page.container, username, UserStatus.OFFLINE)

            if page.refreshing and username != config.sections["server"]["login"]:
                # The answer won't come now: "Reconnecting…" instead of waiting for ever
                page.shared_file_list_failed()

    def server_login(self, msg):

        if not msg.success:
            return

        for page in self.pages.values():
            if page.sd_retry_on_login:
                page.sd_retry_on_login = False
                page.sd_retrying = True
                page.on_refresh()
                page.sd_retrying = False


class UserBrowse:  # pylint: disable=too-many-public-methods

    TREE_WIDTH = 360
    NARROW_TREE_WIDTH = 300
    NARROW_TREE_BELOW = 1100      # px at 100 % of the tree and the files
    QUALITY_COLUMN_FROM = 720     # px at 100 %: narrower, the names have its room

    def __init__(self, userbrowses, username, is_in_users=False):

        (
            self.container,
            self.expand_button,
            self.expand_icon,
            self.file_list_container,
            self.folder_tree_container,
            self.info_bar_container,
            self.num_folders_label,
            self.path_bar,
            self.path_bar_container,
            self.progress_bar,
            self.refresh_button,
            self.retry_button,
            self.save_button,
            self.save_icon,
            self.save_spinner,
            self.save_success_icon,
            self.search_button,
            self.search_entry,
            self.search_entry_revealer,
            self.share_size_label
        ) = ui.load(scope=self, path="userbrowse.ui")

        self.userbrowses = userbrowses
        self.window = userbrowses.window
        self.username = username
        self.sd_is_in_users = is_in_users  # in the box of the chosen person, that has the selector over the folders
        self.sd_is_own = (username == (core.users.login_username or config.sections["server"]["login"]))
        self.indeterminate_progress = False
        self.refreshing = False
        self.sd_retry_on_login = self.sd_retrying = False
        self.local_permission_level = None
        self.queued_path = None
        self.save_button_timer_id = None

        self.active_folder_path = None
        self.selected_files = {}

        # As in File Explorer: the folders inside the one you're in, before its files
        self.sd_folder_info = {}       # folder path: [files, size, length, Counter of formats, locked]
        self.sd_folder_children = {}   # folder path: list of the folder paths right inside it
        self._sd_index = None          # FolderIndex of their list
        self._sd_indexing = None       # what a thread is indexing
        self.sd_back_history = []      # folders you came from, for ← and Alt+←
        self.sd_owned_folders = {}     # folder path: OWNED when you have every file right inside it
        self.sd_chip_folders = {}      # chip: the folder paths it shows
        self._sd_going_back = False
        self.sd_page_stack = None
        self.sd_state = None
        self.sd_tree_width = self.TREE_WIDTH

        self.search_folder_paths = []
        self.query = None
        self.search_position = 0

        self.info_bar = InfoBar(parent=self.info_bar_container, button=self.retry_button)
        self.path_bar_container.get_hadjustment().connect("changed", self.on_path_bar_scroll)

        # Lists with Gtk.ColumnView
        list_view_class = get_list_view_class()
        self.sd_layout = list_view_class is ColumnTreeView
        self.sd_hide_owned = False

        # Setup folder_tree_view
        self.folder_tree_view = list_view_class(
            self.window, parent=self.folder_tree_container, has_tree=True,
            multi_select=True, activate_row_callback=self.on_folder_row_activated,
            select_row_callback=self.on_select_folder,
            columns={
                # Visible columns
                "folder": {
                    "column_type": "text",
                    "title": _("Folder"),
                    "hide_header": True
                },

                # Hidden data columns
                "folder_path_data": {"iterator_key": True},
                "lock_icon_data": {"data_type": GObject.TYPE_STRING}
            },
            **({"column_overrides": {
                "folder": {"start_icon": "sd-folder-symbolic", "end_icon_column": "lock_icon_data",
                           "expand_column": True, "default_sort_type": "ascending"}
            }} if self.sd_layout else {})
        )

        # Popup Menu (folder_tree_view)
        self.user_popup_menu = UserPopupMenu(
            self.window.application, callback=self.on_tab_popup, username=username, tab_name="userbrowse"
        )
        self.user_popup_menu.add_items(
            ("", None),
            ("#" + _("_Save Shares List to Disk"), self.on_save)
        )

        self.folder_popup_menu = PopupMenu(self.window.application, self.folder_tree_view.widget,
                                           self.on_folder_popup_menu)

        if username == config.sections["server"]["login"]:
            self.folder_lock_popup_menu = self.create_lock_popup_menu(self.on_lock_folders)
            self.folder_popup_menu.add_items(
                ("#" + "upload_folder", self.on_upload_folder),
                ("#" + "upload_folder_recursive", self.on_upload_folder_recursive),
                ("", None),
                (">" + _("_Lock"), self.folder_lock_popup_menu),
                ("", None)
            )
            if not self.window.application.isolated_mode:
                self.folder_popup_menu.add_items(
                    ("#" + _("Open in File _Manager"), self.on_file_manager)
                )
            self.folder_popup_menu.add_items(
                ("#" + _("Copy _Folder Path"), self.on_copy_folder_path),
                ("#" + (_("Copy slsk:// link") if SOULDIGGER_THEME_ENABLED else _("Copy Folder _URL")),
                 self.on_copy_folder_url),
                ("", None),
                user_actions_item(self.user_popup_menu, self.username),
                ("", None),
                ("#" + _("Properties"), self.on_file_properties, True)
            )
        else:
            self.folder_popup_menu.add_items(
                ("#" + "download_folder", self.on_download_folder),
                ("#" + "download_folder_recursive", self.on_download_folder_recursive),
                ("", None),
                ("#" + _("Copy _Folder Path"), self.on_copy_folder_path),
                ("#" + (_("Copy slsk:// link") if SOULDIGGER_THEME_ENABLED else _("Copy Folder _URL")),
                 self.on_copy_folder_url),
                ("", None),
                user_actions_item(self.user_popup_menu, self.username),
                ("", None),
                ("#" + _("Properties"), self.on_file_properties, True)
            )

        # Setup file_list_view
        self.file_list_view = list_view_class(
            self.window, parent=self.file_list_container, name="user_browse",
            multi_select=True, activate_row_callback=self.on_file_row_activated,
            select_row_callback=self._on_sd_selection_changed,
            **({"column_overrides": self._get_sd_file_column_overrides()} if self.sd_layout else {}),
            columns={
                # Visible columns
                "file_type": {
                    "column_type": "icon",
                    "title": _("File Type"),
                    "width": 30,
                    "hide_header": True
                },
                "filename": {
                    "column_type": "text",
                    "title": _("File Name"),
                    "width": 150,
                    "expand_column": True,
                    "default_sort_type": "ascending",
                    "iterator_key": True
                },
                "size": {
                    "column_type": "number",
                    "title": _("Size"),
                    "width": 170,
                    "sort_column": "size_data"
                },
                "quality": {
                    "column_type": "number",
                    "title": _("Quality"),
                    "width": 160,
                    "sort_column": "bitrate_data",
                    "tooltip_callback": self._on_quality_tooltip
                },
                "length": {
                    "column_type": "number",
                    "title": _("Duration"),
                    "width": 100,
                    "sort_column": "length_data"
                },

                # Hidden data columns
                "size_data": {"data_type": GObject.TYPE_UINT64},
                "bitrate_data": {"data_type": GObject.TYPE_UINT},
                "length_data": {"data_type": GObject.TYPE_UINT},
                "file_attributes_data": {"data_type": GObject.TYPE_PYOBJECT},

                # A folder among the files: its icon, its whole path and its lock
                "sd_icon_data": {"data_type": GObject.TYPE_STRING},
                "sd_folder_data": {"data_type": GObject.TYPE_STRING},
                "sd_lock_data": {"data_type": GObject.TYPE_STRING}
            },
            **({"group_sort_callback": self._get_sd_sort_group} if self.sd_layout else {})
        )

        # Popup Menu (file_list_view)
        self.file_popup_menu = FilePopupMenu(
            self.window.application, parent=self.file_list_view.widget, callback=self.on_file_popup_menu
        )
        if username == config.sections["server"]["login"]:
            self.file_lock_popup_menu = self.create_lock_popup_menu(self.on_lock_files)
            self.file_popup_menu.add_items(
                ("#" + "upload_files", self.on_upload_files),
                ("", None),
                (">" + _("_Lock"), self.file_lock_popup_menu),
                ("", None)
            )
            if not self.window.application.isolated_mode:
                self.file_popup_menu.add_items(
                    ("#" + _("_Open File"), self.on_open_file),
                    ("#" + _("Open in File _Manager"), self.on_file_manager)
                )
            self.file_popup_menu.add_items(
                ("#" + _("Copy _File Path"), self.on_copy_file_path),
                ("#" + (_("Copy slsk:// link") if SOULDIGGER_THEME_ENABLED else _("Copy File _URL")),
                 self.on_copy_file_url),
                ("", None),
                user_actions_item(self.user_popup_menu, self.username),
                ("", None),
                ("#" + _("Properties"), self.on_file_properties)
            )
        else:
            self.file_popup_menu.add_items(
                ("#" + "download_files", self.on_download_files),
                ("#" + "download_files_to", self.on_download_files_to),
                ("", None),
                ("#" + _("Copy _File Path"), self.on_copy_file_path),
                ("#" + (_("Copy slsk:// link") if SOULDIGGER_THEME_ENABLED else _("Copy File _URL")),
                 self.on_copy_file_url),
                ("", None),
                user_actions_item(self.user_popup_menu, self.username),
                ("", None),
                ("#" + _("Properties"), self.on_file_properties)
            )

        for menu in (self.folder_popup_menu, self.file_popup_menu):
            menu.update_model()
            menu.set_accel_label(_("Properties"), "<Alt>Return")

        # Key Bindings (folder_tree_view)
        Accelerator("Right", self.folder_tree_view.widget, self.on_folder_expand_accelerator)

        Accelerator("<Shift>Return", self.folder_tree_view.widget, self.on_folder_focus_filetree_accelerator)
        Accelerator("<Primary>Return", self.folder_tree_view.widget, self.on_folder_transfer_recursive_accelerator)
        Accelerator("<Shift><Primary>Return", self.folder_tree_view.widget, self.on_folder_transfer_accelerator)
        Accelerator("<Primary><Alt>Return", self.folder_tree_view.widget, self.on_folder_open_manager_accelerator)
        Accelerator("<Alt>Return", self.folder_tree_view.widget, self.on_file_properties_accelerator, True)

        # Key Bindings (file_list_view)
        for accelerator in ("BackSpace", "backslash"):  # Navigate up, "\"
            Accelerator(accelerator, self.file_list_view.widget, self.on_focus_folder_accelerator)

        Accelerator("Left", self.file_list_view.widget, self.on_focus_folder_left_accelerator)

        Accelerator("<Shift>Return", self.file_list_view.widget, self.on_file_transfer_multi_accelerator)
        Accelerator("<Primary>Return", self.file_list_view.widget, self.on_file_transfer_to_accelerator)
        Accelerator("<Shift><Primary>Return", self.file_list_view.widget, self.on_file_transfer_accelerator)
        Accelerator("<Primary><Alt>Return", self.file_list_view.widget, self.on_file_open_manager_accelerator)
        Accelerator("<Alt>Return", self.file_list_view.widget, self.on_file_properties_accelerator)

        # Key Bindings (General)
        for widget in (self.container, self.folder_tree_view.widget, self.file_list_view.widget):
            Accelerator("<Primary>f", widget, self.on_search_accelerator)  # Find focus

        Accelerator("Escape", self.search_entry, self.on_search_escape_accelerator)
        Accelerator("F3", self.container, self.on_search_next_accelerator)
        Accelerator("<Shift>F3", self.container, self.on_search_previous_accelerator)
        Accelerator("<Primary>g", self.container, self.on_search_next_accelerator)  # Next search match
        Accelerator("<Shift><Primary>g", self.container, self.on_search_previous_accelerator)
        Accelerator("Up", self.search_entry, self.on_search_previous_accelerator)
        Accelerator("Down", self.search_entry, self.on_search_next_accelerator)

        Accelerator("<Primary>backslash", self.container, self.on_expand_accelerator)  # expand / collapse all (button)
        Accelerator("F5", self.container, self.on_refresh_accelerator)
        Accelerator("<Primary>r", self.container, self.on_refresh_accelerator)  # Refresh
        Accelerator("<Primary>s", self.container, self.on_save_accelerator)  # Save Shares List

        self.popup_menus = (
            self.folder_popup_menu, self.file_popup_menu, self.user_popup_menu
        )

        self.expand_button.set_active(config.sections["userbrowse"]["expand_folders"])

        self.sd_folders_widget = None
        self.sd_folder_page = None

        if self.sd_layout:
            self._sd_arrange_page()
            self._sd_add_folders_box()

    # The folders, in the card of their page #

    def _sd_add_folders_box(self):
        from pynicotine.gtkgui.sdfolderpage import FolderPage  # pylint: disable=import-outside-toplevel

        overlay = self.container.get_first_child()
        self.container.remove(overlay)
        self.sd_folders_widget = overlay

        if not self.sd_is_in_users:
            self.sd_folder_page = FolderPage(self)
            self.sd_folder_page.holder.append(overlay)
            self.container.append(self.sd_folder_page.widget)

        self.sd_update_download_button()
        self._update_sd_navigation_buttons()

    def sd_go_back_in_folders(self):
        """The folder you came from, if the folders are on screen and there's one."""

        if not self.sd_back_history or not self.sd_folders_widget.get_mapped():
            return False

        return self._on_sd_back()

    def _on_sd_selection_changed(self, *_args):
        """It changes several times while a folder opens."""

        if hasattr(self, "sd_download_folder_button") and self._sd_button_id is None:
            self._sd_button_id = idle_add(self._sd_update_download_button_idle)

    def _sd_update_download_button_idle(self):

        if "username" in self.__dict__:
            # Not closed meanwhile
            self._sd_button_id = None
            self.sd_update_download_button()

        return False

    def _get_selected_sd_files(self):
        """The files chosen in the folder on screen: [(file, is locked)]."""

        self.select_files()
        return [(file_data, is_locked) for file_data, is_locked in self._get_sd_files(self.active_folder_path)
                if file_data.path in self.selected_files] if self.selected_files else []

    def sd_update_download_button(self):
        """What the button over the files does: download the ones you've chosen or, without any, the whole folder. If
        all of it has a lock, ask for it."""

        if not hasattr(self, "sd_download_folder_button"):
            return

        folder_path = self.active_folder_path or ""
        selected_folders = self._get_selected_sd_folders()
        selected_files = self._get_selected_sd_files()
        has_selection = bool(selected_folders or selected_files)
        files = selected_files if has_selection else self._get_sd_files(folder_path)
        has_folders = selected_folders if has_selection else self.sd_folder_children.get(folder_path)
        # The main button of the page while there's something here to get. It stays grey with every file already yours,
        # and in a folder of folders: that's someone's whole discography
        is_main = bool(selected_folders) or any(
            core.ownedfiles is None
            or core.ownedfiles.check(file_data.path, file_data.size, file_data.attributes) != OWNED
            for file_data, _is_locked in files)
        self.sd_is_locked_choice = not has_folders and bool(files) and all(is_locked for _file_data, is_locked in files)
        icon_name = "sd-arrow-download-symbolic" if has_selection else "sd-folder-arrow-down-symbolic"

        if self.sd_is_locked_choice:
            text = _("Request access")
            icon_name = "sd-lock-symbolic"
        elif not has_selection:
            text = _("Download the folder")
        elif not selected_folders and all(is_song(file_data.path) for file_data, _is_locked in files):
            text = ngettext("Download the song", "Download the %(num)s selected", len(files)) % {
                "num": humanize(len(files))}
        else:
            text = _("Download the selection")

        self.sd_download_folder_icon.set_from_icon_name(icon_name)
        self.sd_download_folder_label.set_label(text)
        self.sd_download_folder_button.set_tooltip_text(text if self.sd_compact_breadcrumb else None)
        self.sd_download_folder_button.update_property([Gtk.AccessibleProperty.LABEL], [text])
        self.sd_download_folder_button.set_sensitive(bool(files or has_folders))
        (add_css_class if is_main else remove_css_class)(self.sd_download_folder_button, "suggested-action")
        # Not at the top of the list without anything chosen: it would download the whole collection
        # Nor with only what's locked on screen: it would also get the rest of what the folders inside have
        self.sd_download_folder_button.set_visible(has_selection or (
            "\\" in folder_path.strip("\\") and not (has_folders and self._sd_shows_only_locked())))

    def _sd_arrange_page(self):
        """Left: the search field, the chips and the folders. Right: the path, "Hide What I Have" and the files. The
        counters, "Expand All", "Save" and "Refresh" of Nicotine+'s toolbar go (Ctrl+Backslash, the menu, F5 and the
        Browse button do the same)."""

        content_box = self.info_bar_container.get_parent()
        toolbar_box = self.path_bar_container.get_parent()
        flow_box = self.search_entry_revealer.get_next_sibling()
        is_own_list = self.sd_is_own

        toolbar_box.remove(self.path_bar_container)
        self.search_entry_revealer.set_child(None)

        for widget in (self.folder_tree_container, self.file_list_container):
            widget.get_parent().remove(widget)
            remove_css_class(widget, "sd-list-card")
            remove_css_class(widget, "userbrowse-view")

        for widget in (toolbar_box, self.search_entry_revealer, flow_box):
            content_box.remove(widget)

        # The tree has no column title
        header = self.folder_tree_view.widget.get_first_child()

        if header is not None:
            header.set_visible(False)

        add_css_class(self.folder_tree_view.widget, "sd-browse-tree")

        # Left card
        self.search_entry.set_placeholder_text(
            _("Search their folders") if self.sd_is_in_users else elide_before_name(
                _("Search in %s's list") % self.username, self.username))
        self.search_entry.set_hexpand(True)
        add_css_class(self.search_entry, "sd-panel-search")
        # As the field over your own folders' tree: the tree sets its width, not the 24 characters of Nicotine+'s field
        self.search_entry.set_width_chars(-1)
        self.search_entry.set_max_width_chars(-1)

        for margin_function in (self.search_entry.set_margin_start, self.search_entry.set_margin_end,
                                self.search_entry.set_margin_bottom):
            margin_function(0)

        # The field sits in the 48 px header of the box (8 + 32 + 8), on the line of the chips under it
        search_box = self.sd_search_box = Gtk.Overlay(margin_start=16, margin_end=16, margin_top=8)
        self.sd_search_tools = Gtk.Box(spacing=8)
        self.sd_search_tools.append(self.search_entry)
        search_box.set_child(self.sd_search_tools)

        # Only what they keep locked, beside the field and as in their albums. It adds to the chip that's chosen
        locked_content = Gtk.Box(spacing=6)
        self.sd_locked_icon = Gtk.Image(icon_name="sd-lock-symbolic", visible=False)
        self.sd_locked_label = Gtk.Label()
        locked_content.append(self.sd_locked_icon)
        locked_content.append(self.sd_locked_label)
        self.sd_num_locked = 0
        self.sd_locked_toggle = Gtk.ToggleButton(child=locked_content, valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.sd_locked_toggle, "sd-quiet-toggle")
        self.sd_locked_toggle.connect("toggled", self._on_sd_locked_toggled)
        self.sd_search_tools.append(self.sd_locked_toggle)
        # No tooltip: it would only say the placeholder again. Ctrl+F is in Help
        sdkeyboard.set_name(self.search_entry, self.search_entry.get_placeholder_text() or "")

        if self.sd_layout:
            # Type to jump to a folder or a file, as in File Explorer
            sdlayout.add_column_view_type_ahead(self.folder_tree_view, "folder")
            sdlayout.add_column_view_type_ahead(self.file_list_view, "filename")

        self.folder_tree_container.set_vexpand(True)
        self.folder_tree_container.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        left_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(left_card, "sd-card")
        add_css_class(left_card, "sd-side")

        if self.sd_is_in_users:
            # Under the selector of Following, where the field of their albums is
            left_card.append(self._create_selector_place())
            search_box.set_margin_top(12)

        # In a side panel the field stays open
        left_card.append(search_box)

        if not self.sd_is_in_users:
            # The field of the tree ends on the same line as the path bar beside it
            sdlayout.add_header_line(left_card, search_box, min_space=8)

        from pynicotine.gtkgui.sdlistdetail import ViewChips  # pylint: disable=import-outside-toplevel
        self.sd_chips = ViewChips((
            ("all", _("All of them"), None),
            ("news", _("New ones"), _("What they added in the last 30 days")),
            ("downloaded", _("Downloaded from them"), None)
        ), self._on_sd_chip)
        self.sd_chips.widget.set_visible(False)
        left_card.append(self.sd_chips.widget)
        self.folder_tree_container.set_margin_top(4)
        left_card.append(self.folder_tree_container)
        self.sd_left_card = left_card

        # Right card
        self.path_bar_container.set_valign(Gtk.Align.CENTER)
        path_header = self.sd_path_header = Gtk.Box(spacing=8)
        add_css_class(path_header, "sd-breadcrumb-bar")
        sdlayout.add_header_reference(path_header)

        # In a narrow box the path is only the folder you're in: ← and ↑ go out of it, as in File Explorer. With the
        # whole path, its parts do, and the ← of the title bar goes to where you came from
        nav_box = self.sd_nav_box = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER, visible=False)
        self.sd_back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back (Alt+Left)"),
                                         sensitive=False)
        add_css_class(self.sd_back_button, "sd-back-arrow")  # the arrow narrows while pressed
        self.sd_up_button = Gtk.Button(icon_name="sd-arrow-up-symbolic",
                                       tooltip_text=_("Up to the folder above (Alt+Up)"), sensitive=False)

        for button in (self.sd_back_button, self.sd_up_button):
            add_css_class(button, "flat")
            add_css_class(button, "sd-icon-button")
            nav_box.append(button)

        self.sd_back_button.connect("clicked", self._on_sd_back)
        self.sd_up_button.connect("clicked", self._on_sd_up)
        path_header.append(nav_box)
        path_header.append(self.path_bar_container)

        for widget in (self.container, self.folder_tree_view.widget, self.file_list_view.widget):
            Accelerator("<Alt>Left", widget, self._on_sd_back)
            Accelerator("<Alt>Up", widget, self._on_sd_up)

        if not is_own_list:
            hide_owned_button = Gtk.ToggleButton(label=_("Hide what I have"), valign=Gtk.Align.CENTER)
            # As high as the button beside it, not a chip
            add_css_class(hide_owned_button, "sd-quiet-toggle")
            hide_owned_button.connect("toggled", self._on_sd_hide_owned_toggled)
            path_header.append(hide_owned_button)
            self.sd_hide_owned_button = hide_owned_button

            download_content = Gtk.Box(spacing=8)
            self.sd_is_locked_choice = False
            self._sd_button_id = None
            self.sd_download_folder_icon = Gtk.Image(icon_name="sd-folder-arrow-down-symbolic")
            download_content.append(self.sd_download_folder_icon)
            self.sd_download_folder_label = Gtk.Label(label=_("Download the folder"))
            download_content.append(self.sd_download_folder_label)
            self.sd_download_folder_button = Gtk.Button(child=download_content, valign=Gtk.Align.CENTER,
                                                        sensitive=False)
            self.sd_download_folder_button.connect("clicked", self._on_sd_download_folder_button)
            path_header.append(self.sd_download_folder_button)

        self.file_list_container.set_vexpand(True)
        # The .ui asks for 450 px, more than half a small window
        self.file_list_container.set_size_request(-1, -1)

        right_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(right_card, "sd-card")
        add_css_class(right_card, "sd-browse-files")
        # In a narrow box the two buttons keep only their icon, as a CommandBar
        self.sd_compact_breadcrumb = False
        on_every_frame(right_card, self._on_sd_files_card_tick)
        on_new_width(right_card, lambda: self._on_sd_files_card_tick(right_card, None))
        # With no room for the tree, the selector is over the path
        self.sd_selector_place = self._create_selector_place()
        self.sd_selector_place.set_visible(False)
        right_card.append(self.sd_selector_place)
        right_card.append(path_header)

        if self.sd_is_in_users:
            content_box.remove(self.info_bar_container)
            right_card.append(self.info_bar_container)

        # A folder without files or folders of its own: say so instead of an empty list
        empty_state = StateView("sd-folder-symbolic", is_large=True)
        empty_state.show_empty(_("This folder is empty"))
        # It scrolls, like the state of the whole list below: hidden, it still sets the height of the box
        empty = Gtk.ScrolledWindow(child=empty_state.widget, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)

        self.sd_files_stack = Gtk.Stack(vexpand=True)
        self.sd_files_stack.add_named(self.file_list_container, "files")
        self.sd_files_stack.add_named(empty, "empty")
        right_card.append(self.sd_files_stack)

        paned = self.sd_folders_paned = Gtk.Paned(
            orientation=Gtk.Orientation.HORIZONTAL, position=int(self.TREE_WIDTH * get_ui_scale()),
            wide_handle=True, vexpand=True)
        add_css_class(paned, "sd-myshares-paned")
        # The tree is a side column: it hides by itself when the files would be left narrower than FILES_MIN_WIDTH (a
        # narrow window, or the folders in the card beside a private chat), as the navigation pane of File Explorer
        if self.sd_is_in_users:
            # Before the files are left with less than they need, not once the tree can't get any narrower
            left_card.sd_min_width_func = lambda: round(self.NARROW_TREE_WIDTH * get_ui_scale())

        self.sd_tree_holder = sdlayout.side_column(
            left_card, FILES_MIN_WIDTH_IN_USERS if self.sd_is_in_users else FILES_MIN_WIDTH,
            on_change=self._on_tree_hidden)
        paned.set_start_child(self.sd_tree_holder)
        paned.set_shrink_start_child(False)
        # What the card gains at full width goes to the files; the tree keeps the width it had
        paned.set_resize_start_child(False)
        paned.set_end_child(right_card)
        paned.set_shrink_end_child(False)
        # While their list comes, or if it doesn't, the common state screen instead of an empty paned
        self.sd_state = StateView("sd-folder-symbolic", is_large=True)
        state_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        add_css_class(state_card, "sd-card")

        if self.sd_is_in_users:
            state_card.append(self._create_selector_place())

        # On a short screen (1366×768 at 125 %) it scrolls: with its grey rows it made the window taller than the
        # screen, also once the list was there, and the field to write to them ended up off it
        state_card.append(Gtk.ScrolledWindow(child=self.sd_state.widget, vexpand=True,
                                             hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.sd_page_stack = PageStack(vexpand=True)
        self.sd_page_stack.add_named(paned, "list")
        self.sd_page_stack.add_named(state_card, "state")
        content_box.append(self.sd_page_stack)

    @staticmethod
    def _create_selector_place():
        """The header where the selector of Following is, over it."""

        place = Gtk.Box()
        add_css_class(place, "sd-dash-header")
        add_css_class(place, "sd-plain-header")  # like that of the folder, on the same line
        return place

    def _on_tree_hidden(self, is_hidden):
        """With no room for the tree, what's over it goes over the files: the selector of Following, the field and the
        chips. Otherwise one that was on would go on hiding files with nothing to turn it off."""

        if not self.sd_is_in_users:
            return

        self.sd_selector_place.set_visible(is_hidden)
        self.sd_search_box.set_child(None)

        tools = self.sd_search_tools

        if tools.get_parent() is not None:
            tools.get_parent().remove(tools)

        chips = self.sd_chips.widget
        chips.get_parent().remove(chips)

        if is_hidden:
            self.sd_selector_place.append(tools)
            self.sd_selector_place.get_parent().insert_child_after(chips, self.sd_selector_place)
        else:
            self.sd_search_box.set_child(tools)
            self.sd_left_card.insert_child_after(chips, self.sd_search_box)

        tools.set_halign(Gtk.Align.END if is_hidden else Gtk.Align.FILL)
        tools.set_valign(Gtk.Align.CENTER if is_hidden else Gtk.Align.FILL)
        self.search_entry.set_size_request(240 if is_hidden else -1, -1)
        self._update_sd_locked_toggle()

    def show_kept_list(self):
        """Their list was already here when their folders opened."""

        browsed_user = core.userbrowse.users[self.username]
        self.shared_file_list(SimpleNamespace(
            public_folders=browsed_user.public_folders, private_folders=browsed_user.private_folders,
            permission_level=None, sd_saved_time=browsed_user.saved_time))

    def _on_sd_hide_owned_toggled(self, button):

        self.sd_hide_owned = button.get_active()
        folder_path = self.active_folder_path
        self.active_folder_path = None
        self.set_active_folder(folder_path)

    def clear(self):
        self.clear_model()

    def destroy(self):

        if self.save_button_timer_id is not None:
            GLib.Source.remove(self.save_button_timer_id)
            self.save_button_timer_id = None

        for menu in self.popup_menus:
            menu.destroy()

        self.info_bar.destroy()
        self.folder_tree_view.destroy()
        self.file_list_view.destroy()
        self.__dict__.clear()

        self.indeterminate_progress = False  # Stop progress bar timer

    def set_label(self, label):
        self.user_popup_menu.set_parent(label)

    # Folder/File Views #

    def forget_index(self):
        """Another list is asked for: the one a thread may still be indexing isn't shown."""
        self._sd_index = self._sd_indexing = None

    def clear_model(self):

        self.search_position = 0
        self.search_folder_paths.clear()

        self.active_folder_path = None
        self.populate_path_bar()
        self.selected_files.clear()
        self.sd_folder_info = {}
        self.sd_folder_children = {}
        self.sd_back_history.clear()

        self.folder_tree_view.clear()
        self.file_list_view.clear()

    def rebuild_model(self):

        self.clear_model()
        browsed_user = core.userbrowse.users.get(self.username)

        if browsed_user is None or browsed_user.num_folders is None or browsed_user.shared_size is None:
            return

        if self._sd_indexing is not None:
            # Built when the thread finishes
            return

        # Generate the folder tree and select first folder
        if self.sd_layout:
            if self._sd_index is None:
                self._sd_index = FolderIndex(
                    browsed_user.public_folders.items(), browsed_user.private_folders.items())

            self.sd_folder_info = self._sd_index.info
            self.sd_folder_children = self._sd_index.children

            if self.sd_update_chips():
                # What was on has nothing in the new list: turning it off built the folders already
                return

            self._create_sd_folder_tree(browsed_user)
        else:
            self.create_folder_tree(browsed_user.public_folders)

            if browsed_user.private_folders:
                self.create_folder_tree(browsed_user.private_folders, private=True)

        self.num_folders_label.set_text(humanize(browsed_user.num_folders))
        self.share_size_label.set_text(human_size(browsed_user.shared_size))

        shown_folders = self._get_sd_shown_folders() if self.sd_layout else None

        if (shown_folders is not None and len(shown_folders) <= MAX_OPEN_FOLDERS
                or not self.sd_layout and self.expand_button.get_active()):
            # The new ones or the ones you downloaded from: they're few, and what you look for is inside
            self.folder_tree_view.expand_all_rows()
        else:
            # Folded, as Shared Folders: a list of thousands of files opened whole is hard to read
            self.folder_tree_view.expand_root_rows()

        self.select_search_match_folder()

    def _create_sd_folder_tree(self, browsed_user):
        """The folders at the top. The ones inside are added as you get to them."""

        roots = self._sd_index.roots
        children = self._sd_index.children
        shown_folders = self._get_sd_shown_folders()

        if self.query or shown_folders is not None:
            tree_paths = {}  # as a set, but in order

            for folders in (browsed_user.public_folders, browsed_user.private_folders):
                for folder_path, files in folders.items():
                    if shown_folders is not None and folder_path not in shown_folders:
                        continue

                    if self.query and self.query not in folder_path.lower() and not any(
                            self.query in file_data.path.lower() for file_data in files):
                        continue

                    tree_paths[self._sd_index.get_tree_path(folder_path)] = None

            if self.query:
                self.search_folder_paths.extend(tree_paths)

            roots, children = link_folders(tuple(tree_paths))

        def get_load_children(folder_path):
            return (lambda iterator: add_rows(children[folder_path], iterator)) if folder_path in children else None

        def add_rows(folder_paths, parent_iterator=None):
            self.folder_tree_view.add_rows(
                folder_paths, self._get_sd_folder_row, parent_iterator, get_load_children)

        add_rows(roots)

    def _get_sd_folder_row(self, folder_path):

        name = folder_path.rpartition("\\")[2]
        lock_icon_name = ""

        if folder_path in self._sd_index.locked:
            # "Rarities 🔒", the lock in the accent colour
            name = name.removesuffix(LOCKED_FOLDER_SUFFIX)
            lock_icon_name = "sd-lock-symbolic"

        # Without a name, most likely a root folder
        return [name or "\\", folder_path, lock_icon_name]

    def _get_folder_iterator(self, folder_path):
        """The row of a folder in the tree, or None if it isn't there."""

        if not self.sd_layout:
            return self.folder_tree_view.iterators.get(folder_path)

        iterator = self.folder_tree_view.get_row(folder_path)

        if iterator is not None or folder_path not in self.sd_folder_info:
            return iterator

        # The folders it's in, up to one that's already in the tree
        parent_path = get_parent_path(folder_path)
        parent_iterator = self._get_folder_iterator(parent_path) if parent_path is not None else None

        if parent_iterator is None:
            return None

        self.folder_tree_view.load_children(parent_iterator)
        return self.folder_tree_view.get_row(folder_path)

    def create_folder_tree(self, folders, private=False):

        if not folders:
            return

        iterators = self.folder_tree_view.iterators
        add_row = self.folder_tree_view.add_row
        query = self.query
        private_template = _("[PRIVATE]  %s")

        if SOULDIGGER_THEME_ENABLED:
            # "Album (locked)" instead of "[PRIVATE]  Album [locked]"
            private_template = _("%s (locked)")
        has_files_template = _("%s  ·")

        for folder_path, files in reversed(list(folders.items())):
            current_path = parent = None
            root_processed = False
            skip_folder = (query and query not in folder_path.lower())

            if skip_folder:
                for file_data in files:
                    if query in file_data.path.lower():
                        skip_folder = False

            if skip_folder:
                continue

            for subfolder in folder_path.split("\\"):
                if not root_processed:
                    current_path = subfolder
                    root_processed = True
                else:
                    current_path += f"\\{subfolder}"

                if current_path in iterators:
                    # Folder was already added to tree
                    parent = iterators[current_path]
                    continue

                if not subfolder:
                    # Most likely a root folder
                    subfolder = "\\"

                if private:
                    subfolder = private_template % subfolder.removesuffix(LOCKED_FOLDER_SUFFIX)

                if current_path in folders and folders[current_path]:
                    subfolder = has_files_template % subfolder

                parent = add_row(
                    [subfolder, current_path, ""], select_row=False, parent_iterator=parent
                )

            if query:
                self.search_folder_paths.append(folder_path)

        self.search_folder_paths.reverse()

    def browse_queued_path(self):

        if not self.queued_path:
            return

        # Reset search to show all folders
        self.search_entry.set_text("")
        self.search_button.set_active(False)

        if self.sd_layout:
            self.sd_locked_toggle.set_active(False)
            self.sd_chips.chips["all"].set_active(True)

        folder_path, _separator, basename = self.queued_path.rpartition("\\")
        iterator = self._get_folder_iterator(folder_path)

        if not iterator:
            return

        self.queued_path = None

        # Scroll to the requested folder. The one it opened with isn't a place to go back to
        self.folder_tree_view.select_row(iterator)
        self.sd_back_history.clear()
        self._update_sd_navigation_buttons()

        iterator = (self.file_list_view.get_row(basename) if self.sd_layout
                    else self.file_list_view.iterators.get(basename))

        if not iterator:
            self.folder_tree_view.grab_focus()
            return

        # Scroll to the requested file
        self.file_list_view.select_row(iterator)
        self.file_list_view.grab_focus()

    def shared_file_list(self, msg):

        if self.username not in core.userbrowse.users:
            # A list asked for in the background (Discover, the news of people you follow, the minimum to download)
            # while only their profile is open: this page didn't ask for it, and must not show it
            return

        browsed_user = core.userbrowse.users[self.username]
        self._sd_index = self._sd_indexing = None
        self.local_permission_level = msg.permission_level

        if self.sd_layout and (browsed_user.num_files or 0) >= MANY_FILES:
            self._index_in_thread(msg, browsed_user)
            return

        self._show_shared_file_list(msg)

    def _index_in_thread(self, msg, browsed_user):

        folders = self._sd_indexing = (
            list(browsed_user.public_folders.items()), list(browsed_user.private_folders.items()))

        def on_indexed(index):
            if self.__dict__.get("_sd_indexing") is not folders:
                # The tab was closed, or a newer list came
                return

            self._sd_indexing = None
            self._sd_index = index
            self._show_shared_file_list(msg)
            self.userbrowses.update_sd_header()

        def index_folders():
            with pause_garbage_collection(), go_first():
                index = FolderIndex(*folders)

            call_from_thread(on_indexed, index)

        threading.Thread(target=index_folders, name="DigsikahIndexFolders", daemon=True).start()

    def _show_shared_file_list(self, msg):

        is_empty = (not msg.public_folders and not msg.private_folders)

        self.rebuild_model()
        self.info_bar.set_visible(False)

        if self.sd_page_stack is not None:
            self.sd_page_stack.set_visible_child_name("state" if is_empty else "list")

            if is_empty:
                # Message is in the header of the page
                title, text = describe_empty_list(self.username)
                self.sd_state.show_empty(title, text, button_label=_("Try again"), callback=self.on_refresh)

        if msg.sd_saved_time is not None and not is_empty:
            saved_day = format_date(msg.sd_saved_time)

            if core.users.statuses.get(self.username, UserStatus.OFFLINE) != UserStatus.OFFLINE:
                # Shown without asking them (beside a chat): the copy we kept, and refresh asks for the new one
                self.info_bar.show_info_message(_("This is the copy of their list from %s.") % saved_day)
                self.retry_button.set_label(_("Refresh"))
            else:
                # They can't be reached: this is the list we kept
                self.info_bar.show_info_message(
                    _("They can't be reached right now. This is their list from %s.") % saved_day)
                self.retry_button.set_label(_("Retry"))

            self.retry_button.set_visible(True)

        if is_empty and self.sd_page_stack is None:
            self.info_bar.show_info_message(
                _("User's list of shared files is empty. Either the user is not sharing anything, "
                  "or they are sharing files privately.")
            )
            self.retry_button.set_visible(False)
        elif not is_empty:
            self.browse_queued_path()

        self.set_finished()

    def shared_file_list_failed(self, is_offline=False, disk_error=None):

        retry_enabled = True

        if disk_error is None and self.sd_page_stack is not None and core.users.login_status == UserStatus.OFFLINE:
            # It's you who isn't connected, not them: say so, and ask again on your own when you connect
            self.sd_retry_on_login = True

            if self.folder_tree_view.is_empty():
                from pynicotine.gtkgui.sdstatus import describe_connection  # pylint: disable=import-outside-toplevel

                self.sd_state.show_empty(describe_connection(self.window),
                                         _("Their folders will be asked for as soon as you're connected."),
                                         icon_name="sd-globe-symbolic")
                self.sd_page_stack.set_visible_child_name("state")

            self.set_finished()
            return

        if disk_error is not None:
            log.add_debug("Can't open the saved list of %s: %s", (self.username, disk_error))
            error_message = _("The file isn't a saved list, or it's damaged. If they're connected, ask for their "
                              "folders again and save it.")
            retry_enabled = False

        elif self.sd_page_stack is not None and self.folder_tree_view.is_empty():
            # The same plain words as "Why isn't it downloading?"
            from pynicotine.gtkgui.sdstatus import show_unreachable  # pylint: disable=import-outside-toplevel

            show_unreachable(self.sd_state, self.username, is_offline, self.on_refresh)
            self.sd_page_stack.set_visible_child_name("state")
            self.set_finished()
            return

        else:
            from pynicotine.gtkgui.sdstatus import describe_unreachable  # pylint: disable=import-outside-toplevel

            error_message = ". ".join(describe_unreachable(self.username, is_offline))

        if self.sd_page_stack is not None and self.folder_tree_view.is_empty():
            # Nothing to show yet: say so in the middle, with "Try again"
            self.sd_state.show_error(_("Couldn't get their list"), error_message,
                                     retry_callback=self.on_refresh if retry_enabled else None)
            self.sd_page_stack.set_visible_child_name("state")
        else:
            self.info_bar.show_error_message(error_message)
            self.retry_button.set_visible(retry_enabled)

        self.set_finished()

    def pulse_progress(self, repeat=True):

        if not self.indeterminate_progress:
            return False

        self.progress_bar.pulse()
        return repeat

    def shared_file_list_progress(self, position, total):

        self.indeterminate_progress = False

        if total <= 0 or position <= 0:
            fraction = 0.0

        elif position < total:
            fraction = float(position) / total

        else:
            fraction = 1.0
            GLib.timeout_add(1000, self.set_finishing)

        self.progress_bar.set_fraction(fraction)

        if (self.sd_page_stack is not None and 0.0 < fraction < 1.0 and self.folder_tree_view.is_empty()
                and self.sd_page_stack.get_visible_child_name() == "state"):
            # Once their list is on its way, how much of it has come, as the bar on top of a list does
            percent = int(fraction * 100)

            if percent != getattr(self, "sd_last_percent", None):
                self.sd_last_percent = percent
                self._sd_show_received(percent)

    def _sd_show_received(self, percent):
        self.sd_state.show_waiting(elide_before_name(_("Receiving %s's list…") % self.username, self.username),
                                   _("%(percent)s received") % {"percent": human_percent(percent)}, skeleton=True)

    def set_indeterminate_progress(self):

        if self.indeterminate_progress:
            return

        self.indeterminate_progress = self.refreshing = True
        self.sd_last_percent = None
        self.info_bar.set_visible(False)

        if self.sd_page_stack is not None and self.folder_tree_view.is_empty():
            # The first time: the progress ring in the middle, instead of the bar
            self.sd_state.show_waiting(elide_before_name(_("Asking for %s's list…") % self.username, self.username),
                                       _("A long list can take a minute."), skeleton=True)
            self.sd_page_stack.set_visible_child_name("state")
            # The grey rows already say it's on its way: not the bar too
            self.progress_bar.get_parent().set_reveal_child(False)
        else:
            self.progress_bar.get_parent().set_reveal_child(True)

        self.progress_bar.pulse()
        GLib.timeout_add(320, self.pulse_progress, False)
        GLib.timeout_add(1000, self.pulse_progress)

        self.refresh_button.set_sensitive(False)
        self.save_button.set_sensitive(False)

    def shared_file_list_save_failed(self, _file_path, _error):

        stack = self.save_icon.get_parent()
        stack.set_visible_child(self.save_icon)

        self.save_spinner.stop()
        show_saved_note(False)

    def shared_file_list_saved(self, _file_path):

        stack = self.save_success_icon.get_parent()
        stack.set_visible_child(self.save_success_icon)

        self.save_spinner.stop()
        show_saved_note(True)

        def reset_button():

            self.save_button_timer_id = None

            stack = self.save_icon.get_parent()
            stack.set_visible_child(self.save_icon)

        if self.save_button_timer_id is not None:
            GLib.Source.remove(self.save_button_timer_id)

        self.save_button_timer_id = GLib.timeout_add(2000, reset_button)

    def set_finishing(self):

        if hasattr(self, "refresh_button") and not self.refresh_button.get_sensitive():
            self.set_indeterminate_progress()

            if self.sd_page_stack is not None and self.folder_tree_view.is_empty():
                # All of it is here and being read: not "Asking for their list…" again
                self._sd_show_received(100)

        return False

    def set_finished(self):

        self.indeterminate_progress = self.refreshing = False

        if not self.sd_is_in_users:
            self.userbrowses.request_tab_changed(self.container)

        self.progress_bar.set_fraction(1.0)
        self.progress_bar.get_parent().set_reveal_child(False)

        self.refresh_button.set_sensitive(True)
        self.save_button.set_sensitive(not self.folder_tree_view.is_empty())

    def populate_path_bar(self, folder_path=""):

        old_widgets = list(self.path_bar)

        for widget in old_widgets:
            self.path_bar.remove(widget)

        if not folder_path:
            return

        folder_path_split = folder_path.split("\\")

        if self.sd_layout:
            self._sd_populate_path_bar(folder_path_split)
            return

        for index, folder in enumerate(folder_path_split):
            i_folder_path = "\\".join(folder_path_split[:index + 1])

            if index:
                label = Gtk.Label(label="\\", visible=True)

                add_css_class(label, "dim-label")
                add_css_class(label, "heading")

                if GTK_API_VERSION >= 4:
                    self.path_bar.append(label)  # pylint: disable=no-member
                else:
                    self.path_bar.add(label)     # pylint: disable=no-member

            if len(folder) > 10:
                width_chars = 10
                ellipsize = Pango.EllipsizeMode.END
            else:
                width_chars = -1
                ellipsize = Pango.EllipsizeMode.NONE

            button_label = Gtk.Label(label=folder, ellipsize=ellipsize, width_chars=width_chars, visible=True)
            button = Gtk.Button(child=button_label, visible=True)
            button.connect("clicked", self.on_path_bar_clicked, i_folder_path)
            button_label.set_mnemonic_widget(button)

            add_css_class(button, "flat")
            remove_css_class(button, "text-button")

            if index == len(folder_path_split) - 1:
                container = Gtk.Box(visible=True)
                menu_button = Gtk.MenuButton(tooltip_text=_("Folder Actions"), visible=True)
                self.folder_popup_menu.set_menu_button(menu_button)

                add_css_class(button_label, "heading")
                add_css_class(menu_button, "narrow")

                if GTK_API_VERSION >= 4:
                    menu_button.set_has_frame(False)                                 # pylint: disable=no-member
                    menu_button.set_create_popup_func(self.on_folder_popup_menu)     # pylint: disable=no-member

                    container.append(button)                                         # pylint: disable=no-member
                    container.append(menu_button)                                    # pylint: disable=no-member
                    self.path_bar.append(container)                                  # pylint: disable=no-member
                else:
                    add_css_class(menu_button, "flat")
                    menu_button.connect("clicked", self.on_folder_popup_menu)

                    container.add(button)                                            # pylint: disable=no-member
                    container.add(menu_button)                                       # pylint: disable=no-member
                    self.path_bar.add(container)                                     # pylint: disable=no-member
            else:
                add_css_class(button_label, "normal")

                if GTK_API_VERSION >= 4:
                    self.path_bar.append(button)  # pylint: disable=no-member
                else:
                    self.path_bar.add(button)     # pylint: disable=no-member

    def _sd_populate_path_bar(self, folder_path_split):
        """"D:\\Música › Stereolab › Dots and Loops (1997)": the drive goes with the first folder, and the
        folder you're in is bold. Each part opens that folder."""

        num_parts = len(folder_path_split)
        first_part = 2 if num_parts > 2 and folder_path_split[0].endswith(":") else 1

        if getattr(self, "sd_compact_breadcrumb", False) and num_parts > first_part:
            # Beside the chat there's room only for the folder you're in (back and up go out of it); a long name ends in
            # an ellipsis, as in File Explorer, instead of being cut at its start
            label = sdlayout.full_text_when_cut(
                Gtk.Label(label=folder_path_split[-1], ellipsize=Pango.EllipsizeMode.END, xalign=0))
            add_css_class(label, "sd-box-title")
            button = Gtk.Button(child=label, valign=Gtk.Align.CENTER)
            add_css_class(button, "flat")
            add_css_class(button, "sd-crumb")
            add_css_class(button, "sd-crumb-current")
            button.connect("clicked", self.on_path_bar_clicked, "\\".join(folder_path_split))
            self.path_bar.append(button)  # pylint: disable=no-member
            return

        for index in range(first_part - 1, num_parts):
            i_folder_path = "\\".join(folder_path_split[:index + 1])
            text = i_folder_path if index == first_part - 1 else folder_path_split[index]

            if index >= first_part:
                separator = Gtk.Image(icon_name="go-next-symbolic")
                add_css_class(separator, "sd-crumb-sep")
                self.path_bar.append(separator)  # pylint: disable=no-member

            button = Gtk.Button(label=text or "\\", valign=Gtk.Align.CENTER)
            add_css_class(button, "flat")
            add_css_class(button, "sd-crumb")

            if index == num_parts - 1:
                # The title of the box, as in your own shared folders
                add_css_class(button, "sd-crumb-current")
                add_css_class(button.get_child(), "sd-box-title")

            button.connect("clicked", self.on_path_bar_clicked, i_folder_path)
            self.path_bar.append(button)  # pylint: disable=no-member

    def _get_folder_files(self, browsed_user, folder_path):
        """Files of a folder. In Digsikah, a folder with locked and unlocked files arrives
        as two (the locked ones in a "[locked]" sibling) and is shown as one."""

        files = browsed_user.public_folders.get(folder_path)

        if not files:
            return browsed_user.private_folders.get(folder_path)

        if self.sd_layout:
            locked_files = browsed_user.private_folders.get(folder_path + LOCKED_FOLDER_SUFFIX)

            if locked_files:
                return list(files) + list(locked_files)

        return files

    def set_active_folder(self, folder_path):

        if self.active_folder_path == folder_path:
            return

        browsed_user = core.userbrowse.users.get(self.username)

        if browsed_user is None:
            # Redundant row selection event when closing tab, prevent crash
            return

        if self.sd_layout and self.active_folder_path and folder_path and not self._sd_going_back:
            # Back goes to where you were, as in File Explorer
            self.sd_back_history.append(self.active_folder_path)
            del self.sd_back_history[:-50]

        self.populate_path_bar(folder_path)
        self.file_list_view.clear()

        self.active_folder_path = folder_path
        self._update_sd_navigation_buttons()
        self.sd_update_download_button()

        if not folder_path:
            return

        files = self._get_folder_files(browsed_user, folder_path)
        subfolders = self.sd_folder_children.get(folder_path, ()) if self.sd_layout else ()
        locked_files = ()

        if self.sd_layout:
            locked_files = {file_data for file_data, is_locked in self._get_sd_files(folder_path) if is_locked}

        if self._sd_shows_only_locked():
            files = [file_data for file_data in files or () if file_data in locked_files]
            subfolders = [path for path in subfolders if self.sd_folder_info[path][4]]

        if hasattr(self, "sd_files_stack"):
            self.sd_files_stack.set_visible_child_name("files" if files or subfolders else "empty")

        if not files and not subfolders:
            return

        # Temporarily disable sorting for increased performance
        self.file_list_view.freeze()

        if subfolders:
            self._add_sd_folder_rows(browsed_user, subfolders)

        if not files:
            self.file_list_view.unfreeze()
            return

        hide_owned = (self.sd_hide_owned and core.ownedfiles is not None
                      and self.username != config.sections["server"]["login"])

        shown_files = {}

        for file_data in reversed(files):
            if hide_owned and core.ownedfiles.check(
                    file_data.path, file_data.size, file_data.attributes) == OWNED:
                # "Hide What I Have"
                continue

            shown_files.setdefault(file_data.path, file_data)

        def create_values(basename):

            file_data = shown_files[basename]
            size = file_data.size
            file_attributes = file_data.attributes
            h_size = human_size(size, config.sections["ui"]["file_size_unit"])
            h_quality, bitrate, h_length, length = file_attributes.parse_quality_length(size)

            return [
                get_file_type_icon_name(basename),
                basename,
                h_size,
                h_quality,
                h_length,
                size,
                bitrate,
                length,
                file_attributes,
                sdlayout.get_file_icon_name(basename) if self.sd_layout else "", "",
                "sd-lock-symbolic" if file_data in locked_files else ""
            ]

        if self.sd_layout:
            self.file_list_view.add_rows(sorted(shown_files, key=natural_sort_key), create_values)
        else:
            for basename in shown_files:
                self.file_list_view.add_row(create_values(basename), select_row=False)

        self.file_list_view.unfreeze()
        self.select_search_match_files()

    # Folders among the files, as in File Explorer #

    def sd_update_chips(self):
        """All · New · Downloaded from them: the folders they added lately, if you follow them, and the ones you got
        something from, while they still share them. Beside the field, the files you have to ask for.
        True if one of them was on with nothing in it: turned off, and the folders are already built again."""

        from pynicotine.gtkgui.sdfollowing import get_news  # pylint: disable=import-outside-toplevel

        browsed_user = core.userbrowse.users.get(self.username)

        if browsed_user is None or browsed_user.num_folders is None:
            return False

        news = ()
        downloaded = ()

        if not self.sd_is_own:
            news = [folder_path for folder_path, _num_files, _first_seen in get_news(get_database()).get(
                self.username, ())]
            database = get_database()
            downloaded = () if database is None else {
                folder["folder"] for folder in database.get_downloaded_folders(self.username)}

        for key, folder_paths in (("news", news), ("downloaded", downloaded)):
            self.sd_chip_folders[key] = {
                path for folder_path in folder_paths for path in (folder_path, folder_path + LOCKED_FOLDER_SUFFIX)
                if path in browsed_user.public_folders or path in browsed_user.private_folders}

        locked = {folder_path: len(files) for folder_path, files in browsed_user.private_folders.items() if files}
        self.sd_num_locked = sum(locked.values())
        self.sd_chip_folders["locked"] = set(locked)
        self._update_sd_locked_toggle()
        self.sd_chips.set_count("news", len(self.sd_chip_folders["news"]))
        self.sd_chips.set_count("downloaded", len(self.sd_chip_folders["downloaded"]))
        self.sd_chips.set_count("all", browsed_user.num_folders)

        is_rebuilt = False

        if self.sd_locked_toggle.get_active() and not self.sd_num_locked:
            self.sd_locked_toggle.set_active(False)
            is_rebuilt = True

        if self.sd_chips.current != "all" and not self.sd_chip_folders[self.sd_chips.current]:
            self.sd_chips.chips["all"].set_active(True)
            is_rebuilt = True

        return is_rebuilt

    def _update_sd_locked_toggle(self):
        """In files, as in their profile. Beside a narrow tree, a lock says the word, so the field keeps its room."""

        is_compact = self.sd_tree_width == self.NARROW_TREE_WIDTH and not self.sd_selector_place.get_visible()
        num_files = humanize(self.sd_num_locked)
        text = ngettext("%(num)s locked file", "%(num)s locked files", self.sd_num_locked) % {"num": num_files}
        self.sd_locked_icon.set_visible(is_compact)
        self.sd_locked_label.set_label(num_files if is_compact else _("Locked · %s") % num_files)
        self.sd_locked_toggle.set_tooltip_text(text)
        self.sd_locked_toggle.update_property([Gtk.AccessibleProperty.LABEL], [text])
        self.sd_locked_toggle.set_visible(bool(self.sd_num_locked))

    def _get_sd_shown_folders(self):
        """The folders that the chip and "Locked" leave, or None if they're all."""

        folders = self.sd_chip_folders.get(self.sd_chips.current)

        if not self._sd_shows_only_locked():
            return folders

        locked = self.sd_chip_folders["locked"]
        return locked if folders is None else folders & locked

    def _on_sd_locked_toggled(self, toggle):

        if toggle.get_active() and not self._get_sd_shown_folders():
            # Nothing locked among the new ones or the ones you downloaded from: the number is of the whole list
            self.sd_chips.chips["all"].set_active(True)
            return

        self._on_sd_chip()

    def _on_sd_chip(self, _key=None):

        if self._sd_shows_only_locked() and not self._get_sd_shown_folders():
            self.sd_locked_toggle.set_active(False)
            return

        folder_path = self.active_folder_path
        self.rebuild_model()
        iterator = self._get_folder_iterator(folder_path)

        if iterator is None and self._sd_shows_only_locked():
            # The folder you were in has nothing locked: the first one that has
            iterator = self._get_folder_iterator(min(
                map(self._sd_index.get_tree_path, self._get_sd_shown_folders()), key=natural_sort_key))

        if iterator is not None:
            self.folder_tree_view.select_row(iterator)

    def _sd_shows_only_locked(self):
        return self.sd_layout and self.sd_locked_toggle.get_active()

    def _get_sd_files(self, folder_path):
        """The files right inside a folder that can be seen: [(file, is locked)]."""

        browsed_user = core.userbrowse.users.get(self.username)

        if browsed_user is None or not folder_path:
            return []

        locked_files = (browsed_user.private_folders.get(folder_path + LOCKED_FOLDER_SUFFIX)
                        or browsed_user.private_folders.get(folder_path) or ())
        public_files = () if self._sd_shows_only_locked() else browsed_user.public_folders.get(folder_path) or ()
        return [(file_data, False) for file_data in public_files] + [(file_data, True) for file_data in locked_files]

    def sd_download_folder(self, folder_path):
        """The files of a folder, or what's inside it too, with the dialog to choose. True if something was added."""

        if self.sd_folder_children.get(folder_path):
            self._download_folders_recursive([folder_path])
            return False

        return show_download_note(core.userbrowse.download_folder(self.username, folder_path) or [])

    def _get_sd_folder_summary(self, folder_path):
        """"FLAC · 12 files", the format most of its files have."""

        entry = self.sd_folder_info.get(folder_path)

        if not entry or not entry[0]:
            return _("Empty")

        num_files, _size, _length, formats, _locked = entry
        text = ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}

        if formats:
            main_format, count = formats.most_common(1)[0]

            if count * 2 >= num_files:
                text = f"{main_format} · {text}"

        return text

    def _add_sd_folder_rows(self, browsed_user, subfolders):

        check_owned = core.ownedfiles is not None and not self.sd_is_own
        folder_paths = {
            (folder_path.rpartition("\\")[2] or "\\").removesuffix(LOCKED_FOLDER_SUFFIX): folder_path
            for folder_path in subfolders}

        def create_values(name):

            folder_path = folder_paths[name]
            num_files, size, length, _formats, is_locked = self.sd_folder_info.get(
                folder_path, (0, 0, 0, None, False))

            if check_owned:
                # "you have it" on an album when you have every file right inside it
                own_files = self._get_folder_files(browsed_user, folder_path) or ()
                self.sd_owned_folders[folder_path] = OWNED if own_files and all(
                    core.ownedfiles.check(file_data.path, file_data.size, file_data.attributes) == OWNED
                    for file_data in own_files) else None

            h_length = ""

            if length > 0:
                hours, remainder = divmod(length, 3600)
                h_length = f"{hours}:{remainder // 60:02d}:{remainder % 60:02d}" if hours else \
                    f"{remainder // 60}:{remainder % 60:02d}"

            return [
                "folder-symbolic",
                name,
                human_size(size, config.sections["ui"]["file_size_unit"]) if num_files else "",
                "",
                h_length,
                size,
                0,
                max(length, 0),
                None,
                "sd-folder-symbolic",
                folder_path,
                "sd-lock-symbolic" if is_locked else ""
            ]

        self.file_list_view.add_rows(folder_paths, create_values)

    def _sd_open_folder(self, folder_path, focus_list=True):
        """Opens a folder from the list, the path or the buttons, and keeps the tree on it."""

        iterator = self._get_folder_iterator(folder_path)

        if iterator is None:
            return

        self.folder_tree_view.select_row(iterator)

        if focus_list:
            self.file_list_view.grab_focus()

    def _on_sd_back(self, *_args):

        while self.sd_back_history:
            folder_path = self.sd_back_history.pop()

            if self._get_folder_iterator(folder_path) is not None:
                self._sd_going_back = True

                try:
                    self._sd_open_folder(folder_path)
                finally:
                    self._sd_going_back = False

                break
        else:
            # No folder to go back to: Alt+Left goes on to the program-wide back, to where you came from (Search, the
            # chat…), instead of doing nothing
            self._update_sd_navigation_buttons()
            return False

        self._update_sd_navigation_buttons()
        return True

    def _on_sd_up(self, *_args):

        parent_path = (self.active_folder_path or "").rpartition("\\")[0]

        if parent_path:
            self._sd_open_folder(parent_path)

        return True

    COMPACT_FILES_WIDTH = 560

    def _on_sd_files_card_tick(self, card, _clock):

        if not hasattr(self, "sd_hide_owned_button"):
            return False

        is_compact = 0 < card.get_width() < round(self.COMPACT_FILES_WIDTH * get_ui_scale())

        self._set_sd_compact_breadcrumb(is_compact)

        if self.sd_is_in_users and card.get_width() > 0:
            self._fit_folders(card.get_width() / get_ui_scale(), self.sd_folders_paned.get_width() / get_ui_scale())

        return True

    def _fit_folders(self, files_width, width):
        """Beside who they are there's less room than in a page of their own: a narrower tree, and the quality of each
        song goes when the names don't fit (the folder still says it)."""

        self.file_list_view.set_compact_hidden(("quality",), files_width < self.QUALITY_COLUMN_FROM)
        tree_width = self.NARROW_TREE_WIDTH if width < self.NARROW_TREE_BELOW else self.TREE_WIDTH

        if tree_width != self.sd_tree_width:
            self.sd_tree_width = tree_width
            self.sd_folders_paned.set_position(round(tree_width * get_ui_scale()))
            self._update_sd_locked_toggle()

    def _set_sd_compact_breadcrumb(self, is_compact):

        if not hasattr(self, "sd_hide_owned_button"):
            return

        if is_compact != self.sd_compact_breadcrumb:
            self.sd_compact_breadcrumb = is_compact
            self.sd_nav_box.set_visible(is_compact)
            hide_label = _("Hide what I have")

            if is_compact:
                self.sd_hide_owned_button.set_icon_name("sd-eye-off-symbolic")
            else:
                self.sd_hide_owned_button.set_label(hide_label)

            self.sd_hide_owned_button.set_tooltip_text(hide_label if is_compact else None)
            self.sd_download_folder_label.set_visible(not is_compact)
            self.sd_update_download_button()
            self.path_bar_container.set_policy(
                Gtk.PolicyType.NEVER if is_compact else Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
            self.populate_path_bar(self.active_folder_path or "")

    def _update_sd_navigation_buttons(self):

        if not hasattr(self, "sd_back_button"):
            return

        self.sd_back_button.set_sensitive(bool(self.sd_back_history))
        self.sd_up_button.set_sensitive("\\" in (self.active_folder_path or ""))

    def select_files(self):

        self.selected_files.clear()

        for iterator in self.file_list_view.get_selected_rows():
            if self.sd_layout and self._is_sd_folder_row(self.file_list_view, iterator):
                continue

            basename = self.file_list_view.get_row_value(iterator, "filename")
            file_size = self.file_list_view.get_row_value(iterator, "size_data")

            self.selected_files[basename] = file_size

    def _get_selected_sd_folders(self):
        """Folders selected among the files."""

        if not self.sd_layout:
            return []

        return [self.file_list_view.get_row_value(iterator, "sd_folder_data")
                for iterator in self.file_list_view.get_selected_rows()
                if self._is_sd_folder_row(self.file_list_view, iterator)]

    def get_selected_folder_path(self):

        for iterator in self.folder_tree_view.get_selected_rows():
            folder_path = self.folder_tree_view.get_row_value(iterator, "folder_path_data")
            return f'{folder_path or ""}\\'

        return None

    def get_selected_file_path(self):
        selected_folder = self.get_selected_folder_path()

        if selected_folder is None:
            return None

        selected_file = next(iter(self.selected_files), "")
        return f"{selected_folder}{selected_file}"

    # Search #

    def select_search_match_folder(self):

        iterator = None

        if self.search_folder_paths:
            folder_path = self.search_folder_paths[self.search_position]
            iterator = self._get_folder_iterator(folder_path)

        self.folder_tree_view.select_row(iterator)

    def select_search_match_files(self):

        if not self.query:
            return

        result_files = []
        found_first_match = False

        if self.sd_layout:
            self.file_list_view.add_all_waiting_rows()

        for filepath, iterator in self.file_list_view.iterators.items():
            if self.query in filepath.lower():
                result_files.append(iterator)

        self.file_list_view.unselect_all_rows()

        for iterator in result_files:
            # Select each matching file in folder
            self.file_list_view.select_row(iterator, should_scroll=(not found_first_match))
            found_first_match = True

    def find_search_matches(self, reverse=False):

        query = self.search_entry.get_text().lower() or None

        if self.query != query:
            # New search query, rebuild result list
            active_folder_path = self.active_folder_path

            self.query = query
            self.rebuild_model()

            if not self.search_folder_paths:
                iterator = self._get_folder_iterator(active_folder_path)

                if iterator:
                    self.folder_tree_view.select_row(iterator)

                return False

        elif query:
            # Increment/decrement search position
            self.search_position += -1 if reverse else 1

        else:
            return False

        if self.search_position < 0:
            self.search_position = len(self.search_folder_paths) - 1

        elif self.search_position >= len(self.search_folder_paths):
            self.search_position = 0

        # Set active folder
        self.select_search_match_folder()

        # Get matching files in the current folder
        self.select_search_match_files()
        return True

    # Callbacks (folder_tree_view) #

    def on_select_folder(self, tree_view, iterator):

        if iterator is None:
            return

        selected_iterators = tree_view.get_selected_rows()
        folder_path = None

        # Skip first folder
        next(selected_iterators)

        if next(selected_iterators, None):
            # Multiple folders selected. Avoid any confusion by clearing the path bar and file list view.
            folder_path = None
        else:
            folder_path = tree_view.get_row_value(iterator, "folder_path_data")

        self.set_active_folder(folder_path)

    def on_folder_popup_menu(self, *_args):

        self.folder_popup_menu.update_model()
        self.user_popup_menu.toggle_user_items()

        num_folders = self.folder_tree_view.get_num_selected_rows()

        if self.username == config.sections["server"]["login"]:
            self.folder_popup_menu.update_item_label(
                "upload_folder",
                _("Upload _Folder…") if num_folders == 1 else _("Upload _Folders…")
            )
            self.folder_popup_menu.update_item_label(
                "upload_folder_recursive",
                _("Upload Folder & _Subfolders…") if num_folders == 1 else _("Upload Folders & _Subfolders…")
            )
            return

        self.folder_popup_menu.update_item_label(
            "download_folder",
            _("Download _Folder") if num_folders == 1 else _("Download _Folders")
        )
        self.folder_popup_menu.update_item_label(
            "download_folder_recursive",
            _("Download Folder & _Subfolders…") if num_folders == 1 else _("Download Folders & _Subfolders…")
        )

    def on_download_folder(self, *_args):

        results = []

        for iterator in self.folder_tree_view.get_selected_rows():
            folder_path = self.folder_tree_view.get_row_value(iterator, "folder_path_data")
            results += core.userbrowse.download_folder(self.username, folder_path) or []

        return show_download_note(results)

    def _on_sd_download_folder_button(self, button):

        folder_path = self.active_folder_path
        selected_files = self._get_selected_sd_files()

        if self.sd_is_locked_choice:
            from pynicotine.gtkgui.sddiscover import RecordRows  # pylint: disable=import-outside-toplevel

            files = [file_data for file_data, _is_locked in self._get_sd_files(folder_path)]
            RecordRows.on_download_folder(
                button, self.username, {"folder": folder_path, "locked": True, "files": files},
                files=[file_data for file_data, _is_locked in selected_files] or None)
            return

        if selected_files or self._get_selected_sd_folders():
            is_added = self.on_download_files()
        else:
            is_added = self.sd_download_folder(folder_path)

        if is_added:
            confirm_on_button(button, None if self.sd_compact_breadcrumb else _("Added"))

    def on_download_folder_recursive(self, *_args):
        self._download_folders_recursive(
            [self.folder_tree_view.get_row_value(iterator, "folder_path_data")
             for iterator in self.folder_tree_view.get_selected_rows()])

    def _download_folders_recursive(self, selected_folder_paths):

        data = []
        prev_folder_path = None
        selected = True

        for selected_folder_path in selected_folder_paths:
            if prev_folder_path and prev_folder_path in selected_folder_path:
                continue

            for folder_path, files in core.userbrowse.iter_matching_folders(
                selected_folder_path, browsed_user=core.userbrowse.users[self.username], recurse=True
            ):
                for file_data in files:
                    file_path = "\\".join([folder_path, file_data.path])

                    data.append((
                        self.username,
                        file_path,
                        file_data.size,
                        file_data.attributes,
                        selected,
                        selected_folder_path
                    ))

            prev_folder_path = selected_folder_path

        if self.userbrowses.download_dialog is None:
            self.userbrowses.download_dialog = Download(self.window.application)

        self.userbrowses.download_dialog.update_files(data, partial_files=False)
        self.userbrowses.download_dialog.present()

    def on_upload_folder_response(self, dialog, _response_id, recurse):

        if "username" not in self.__dict__:
            # Tab was closed
            return

        username = dialog.get_entry_value().strip()

        if not username:
            return

        prev_folder_path = None
        sent_upload_notification = False

        for iterator in self.folder_tree_view.get_selected_rows():
            folder_path = self.folder_tree_view.get_row_value(iterator, "folder_path_data")

            if recurse and prev_folder_path and prev_folder_path in folder_path:
                # Already recursing, avoid redundant request for subfolder
                continue

            if not sent_upload_notification:
                core.userbrowse.send_upload_attempt_notification(username)
                sent_upload_notification = True

            core.userbrowse.upload_folder(
                username, folder_path, local_browsed_user=core.userbrowse.users[self.username], recurse=recurse)

            prev_folder_path = folder_path

    def on_upload_folder(self, *_args, recurse=False):

        num_folders = self.folder_tree_view.get_num_selected_rows()

        if recurse:
            str_title = _(
                "Upload Folder (with Subfolders) To User") if num_folders == 1 else _(
                "Upload Folders (with Subfolders) To User")
        else:
            str_title = _("Upload Folder To User") if num_folders == 1 else _("Upload Folders To User")

        EntryDialog(
            application=self.window.application,
            title=str_title,
            message=_("Enter the name of the user you want to upload to:"),
            action_button_label=_("_Upload"),
            callback=self.on_upload_folder_response,
            callback_data=recurse,
            droplist=sorted(core.buddies.users)
        ).present()

    def on_upload_folder_recursive(self, *_args):
        self.on_upload_folder(recurse=True)

    def on_copy_folder_path(self, *_args):
        folder_path = self.get_selected_folder_path()

        if folder_path is None:
            # The list changed with the menu open
            return

        clipboard.copy_text(folder_path)

    def on_copy_folder_url(self, *_args):
        folder_path = self.get_selected_folder_path()

        if folder_path is None:
            # The list changed with the menu open
            return

        folder_url = core.userbrowse.get_soulseek_url(self.username, folder_path)
        clipboard.copy_text(folder_url)

    # Key Bindings (folder_tree_view) #

    def on_folder_row_activated(self, tree_view, iterator, _column_id):

        if iterator is None:
            return

        # Keyboard accessibility support for <Return> key behaviour
        if tree_view.is_row_expanded(iterator):
            expandable = tree_view.collapse_row(iterator)
        else:
            expandable = tree_view.expand_row(iterator)

        if not expandable and not self.file_list_view.is_empty():
            # This is the deepest level, so move focus over to Files if there are any
            self.file_list_view.grab_focus()

        # Note: Other Folder actions are handled by Accelerator functions [Shift/Ctrl/Alt+Return]
        # TODO: Mouse double-click actions will need keycode state & mods [Shift/Ctrl+DblClick]

    def on_folder_expand_accelerator(self, *_args):
        """Right, Shift+Right (Gtk), "+" (Gtk) - expand row."""

        iterator = self.folder_tree_view.get_focused_row()

        if iterator is None:
            return False

        if not self.file_list_view.is_empty():
            self.file_list_view.grab_focus()

        return True

    def on_folder_focus_filetree_accelerator(self, *_args):
        """Shift+Enter - focus selection over FileTree."""

        if not self.file_list_view.is_empty():
            self.file_list_view.grab_focus()
            return True

        iterator = self.folder_tree_view.get_focused_row()

        if iterator is None:
            return False

        self.folder_tree_view.expand_row(iterator)
        return True

    def on_folder_transfer_recursive_accelerator(self, *_args):
        """Ctrl+Enter - Upload Folder & Subfolders, Download Folder & Subfolders."""

        if self.username == config.sections["server"]["login"]:
            self.on_upload_folder_recursive()
        else:
            self.on_download_folder_recursive()

        return True

    def on_folder_transfer_accelerator(self, *_args):
        """Shift+Ctrl+Enter - Upload Folder, Download Folder (without prompt)."""

        if self.username == config.sections["server"]["login"]:
            self.on_upload_folder()
        else:
            self.on_download_folder()  # without prompt

        return True

    def on_folder_open_manager_accelerator(self, *_args):
        """Ctrl+Alt+Enter - Open folder in File Manager."""

        if self.username != config.sections["server"]["login"]:
            return False

        self.on_file_manager()
        return True

    # Callbacks (file_list_view) #

    # File list #

    def _get_sd_file_column_overrides(self):
        """Columns: File, Size, Quality, Duration, and Download on hover."""

        is_own_list = self.sd_is_own
        return {
            "file_type": {"default_visible": False},
            "filename": {"title": _("Name"), "use_markup": True, "text_callback": self._get_sd_file_name_text,
                         "tag_callback": self._get_sd_owned_tag, "start_icon_column": "sd_icon_data",
                         "end_icon_column": "sd_lock_data"},
            # Fixed widths; the rest goes to the file name
            "size": {"column_type": "text", "width": 80},
            "quality": {"column_type": "text", "width": 170, "use_markup": True,
                        "text_callback": self._get_sd_quality_text,
                        "sort_value_callback": self._get_sd_quality_sort_value},
            "length": {"column_type": "text", "width": 64,
                       # Without a length, last in both directions
                       "sort_value_callback": lambda view, row, _is_descending:
                       view.get_row_value(row, "length_data") or None},
            "row_action": {"virtual": True, "column_type": "button", "title": "", "hide_header": True,
                           "position": 1001, "width": 110, "pinned": True, "default_visible": not is_own_list,
                           "label_callback": self._get_sd_row_action, "click_callback": self._on_sd_row_action,
                           "css_classes": ("sd-row-download",)},
            # A discreet "›" at the end of a folder row: you can go into it (double click)
            "sd_chevron": {"virtual": True, "column_type": "icon", "title": "", "hide_header": True,
                           "position": 1002, "width": 36, "pinned": True, "css_classes": ("sd-row-chevron",),
                           "icon_callback": lambda view, row: "sd-chevron-right-symbolic"
                           if self._is_sd_folder_row(view, row) else None}
        }

    def _get_sd_sort_group(self, row):
        """Folders first, then the songs, then the covers and other files, whatever you sort by."""

        column_index = self.file_list_view.column_index

        if row.values[column_index["sd_folder_data"]]:
            return 0

        return 1 if is_song(row.values[column_index["filename"]]) else 2

    @staticmethod
    def _is_sd_folder_row(tree_view, row):
        return bool(tree_view.get_row_value(row, "sd_folder_data"))

    def _get_sd_owned_state(self, tree_view, row):

        if core.ownedfiles is None:
            return None

        if self._is_sd_folder_row(tree_view, row):
            return self.sd_owned_folders.get(tree_view.get_row_value(row, "sd_folder_data"))

        return core.ownedfiles.check(
            tree_view.get_row_value(row, "filename"), tree_view.get_row_value(row, "size_data"),
            tree_view.get_row_value(row, "file_attributes_data"))

    def _get_sd_file_name_text(self, tree_view, row):
        """A file name, dimmed when you already have it."""

        text = escape_markup(tree_view.get_row_value(row, "filename") or "", quote=False)

        if self.username != config.sections["server"]["login"] and self._get_sd_owned_state(tree_view, row) == OWNED:
            return f"<span alpha='60%'>{text}</span>"

        return text

    def _get_sd_owned_tag(self, tree_view, row):
        """The mark after the name that says you already have it: in words on a folder, only the icon on a file."""

        if self.username != config.sections["server"]["login"] and self._get_sd_owned_state(tree_view, row) == OWNED:
            if self._is_sd_folder_row(tree_view, row):
                return _("you have it"), "sd-checkmark-symbolic", False

            return core.ownedfiles.describe_owned(
                tree_view.get_row_value(row, "filename"), tree_view.get_row_value(row, "size_data"),
                tree_view.get_row_value(row, "file_attributes_data")), "sd-checkmark-symbolic", True

        return "", None, False

    def _get_sd_quality_text(self, tree_view, row):

        if self._is_sd_folder_row(tree_view, row):
            return escape_markup(self._get_sd_folder_summary(tree_view.get_row_value(row, "sd_folder_data")),
                                 quote=False)

        return format_quality(tree_view.get_row_value(row, "filename") or "",
                              tree_view.get_row_value(row, "file_attributes_data"), markup=True)

    def _get_sd_quality_sort_value(self, tree_view, row, _is_descending):

        if self._is_sd_folder_row(tree_view, row):
            # "FLAC · 12 files": by format, then by number of files
            return self._get_sd_folder_summary(tree_view.get_row_value(row, "sd_folder_data"))

        return get_quality_sort_value(tree_view.get_row_value(row, "filename") or "",
                                      tree_view.get_row_value(row, "file_attributes_data"))

    def _get_sd_row_action(self, _tree_view, _row):

        if self.username == config.sections["server"]["login"]:
            return "", None

        return _("Download"), "sd-row-download"

    def _on_sd_row_action(self, tree_view, row):

        if self._is_sd_folder_row(tree_view, row):
            # A folder's Download: everything inside it, as "Download Folder" does
            self._download_folders_recursive([tree_view.get_row_value(row, "sd_folder_data")])
            return

        self.selected_files.clear()
        self.selected_files[tree_view.get_row_value(row, "filename")] = tree_view.get_row_value(row, "size_data")
        self.on_download_files(include_folders=False)

    def _on_quality_tooltip(self, treeview, iterator):

        file_attributes = treeview.get_row_value(iterator, "file_attributes_data")

        if not file_attributes:
            return None

        is_own = self.sd_is_own
        explanation = explain_missing_quality(
            treeview.get_row_value(iterator, "filename") or "", file_attributes,
            username=None if is_own else self.username)

        if explanation is not None:
            return explanation

        return describe_quality(
            treeview.get_row_value(iterator, "filename") or "", file_attributes,
            treeview.get_row_value(iterator, "size_data"))

    def on_file_popup_menu(self, menu, _widget):

        self.select_files()

        num_files = len(self.selected_files)
        menu.set_num_selected_files(num_files)

        if self.username == config.sections["server"]["login"]:
            menu.update_item_label(
                "upload_files",
                _("Up_load File…") if num_files == 1 else _("Up_load Files…")
            )
            return

        menu.update_item_label(
            "download_files",
            _("_Download File") if num_files == 1 else _("_Download Files")
        )
        menu.update_item_label(
            "download_files_to",
            _("Download File _To…") if num_files == 1 else _("Download Files _To…")
        )

        # Enter downloads a file, and goes into a folder
        menu.set_accel_label("download_files", None if self._get_selected_sd_folders() else "Return")
        self.user_popup_menu.toggle_user_items()

    def on_download_files(self, *_args, download_folder_path=None, include_folders=True):

        folder_path = self.active_folder_path
        browsed_user = core.userbrowse.users.get(self.username)

        if browsed_user is None:
            return False

        selected_folders = self._get_selected_sd_folders() if include_folders else []

        if selected_folders:
            # Folders selected among the files: everything inside them
            self._download_folders_recursive(selected_folders)

            if not self.selected_files:
                return False

        files = self._get_folder_files(browsed_user, folder_path)

        if hasattr(self, "sd_files_stack"):
            self.sd_files_stack.set_visible_child_name("files" if files else "empty")

        if not files:
            return False

        locked_files = set(browsed_user.private_folders.get(folder_path + LOCKED_FOLDER_SUFFIX) or ())

        results = []

        for file_data in files:
            # Find the wanted file
            if self.selected_files and file_data.path not in self.selected_files:
                continue

            results.append(core.userbrowse.download_file(
                self.username, folder_path + LOCKED_FOLDER_SUFFIX if file_data in locked_files else folder_path,
                file_data, download_folder_path=download_folder_path, from_folder=len(self.selected_files) != 1))

        return show_download_note(results)

    def on_download_files_to_selected(self, selected_folder_paths, _data):

        if "username" not in self.__dict__:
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

    def on_upload_files_response(self, dialog, _response_id, _data):

        if "username" not in self.__dict__:
            # Tab was closed
            return

        username = dialog.get_entry_value().strip()
        folder_path = self.active_folder_path

        if not username or folder_path is None:
            return

        core.userbrowse.send_upload_attempt_notification(username)

        for basename in self.selected_files:
            core.userbrowse.upload_file(username, folder_path, basename)

    def on_upload_files(self, *_args):

        EntryDialog(
            application=self.window.application,
            title=_("Upload files to a user"),
            message=_("Enter the name of the user you want to upload to:"),
            action_button_label=_("_Upload"),
            callback=self.on_upload_files_response,
            droplist=sorted(core.buddies.users)
        ).present()

    def create_lock_popup_menu(self, callback):

        lock_popup_menu = PopupMenu(self.window.application)
        lock_popup_menu.add_items(
            # Digsikah: the buddy level holds locked files, and the trusted level invisible files. Access is given per
            # person or group.
            ("#" + _("Open to everyone"), callback, PermissionLevel.PUBLIC),
            ("#" + _("On request"), callback, PermissionLevel.BUDDY),
            ("#" + _("Hidden"), callback, PermissionLevel.TRUSTED),
            ("", None),
            ("#" + _("_Same as parent folder"), callback, None)
        )
        return lock_popup_menu

    def on_lock_folders(self, _action, _state, permission_level):

        real_paths = []

        for iterator in self.folder_tree_view.get_selected_rows():
            folder_path = self.folder_tree_view.get_row_value(iterator, "folder_path_data")
            real_paths.append(core.shares.virtual2real(folder_path))

        from pynicotine.gtkgui.myshares import lock_limit_reached  # pylint: disable=import-outside-toplevel

        if lock_limit_reached(self.window.application, real_paths, permission_level):
            return

        core.shares.set_locked_paths(real_paths, permission_level)

    def on_lock_files(self, _action, _state, permission_level):

        folder_path = core.shares.virtual2real(self.active_folder_path)
        real_paths = [os.path.join(folder_path, basename) for basename in self.selected_files]

        from pynicotine.gtkgui.myshares import lock_limit_reached  # pylint: disable=import-outside-toplevel

        if lock_limit_reached(self.window.application, real_paths, permission_level):
            return

        core.shares.set_locked_paths(real_paths, permission_level)

    def on_open_file(self, *_args):

        folder_path = core.shares.virtual2real(self.active_folder_path)

        for basename in self.selected_files:
            open_file(os.path.join(folder_path, basename))

    def on_file_manager(self, *_args):

        for iterator in self.folder_tree_view.get_selected_rows():
            folder_path = self.folder_tree_view.get_row_value(iterator, "folder_path_data")
            open_folder(core.shares.virtual2real(folder_path))
            return

    def on_file_properties(self, _action=None, _state=None, all_files=False):

        data = []
        selected_size = 0
        selected_length = 0
        watched_user = core.users.watched.get(self.username)
        speed = 0

        if watched_user is not None:
            speed = watched_user.stats.upload_speed or 0

        if all_files:
            prev_folder_path = None

            for iterator in self.folder_tree_view.get_selected_rows():
                selected_folder_path = self.folder_tree_view.get_row_value(iterator, "folder_path_data")

                if prev_folder_path and prev_folder_path in selected_folder_path:
                    # Already recursing, avoid duplicates
                    continue

                for folder_path, files in core.userbrowse.iter_matching_folders(
                    selected_folder_path, browsed_user=core.userbrowse.users[self.username], recurse=True
                ):
                    for file_data in files:
                        basename = file_data.path
                        file_path = "\\".join([folder_path, basename])
                        file_size = file_data.size
                        file_attributes = file_data.attributes
                        selected_size += file_size

                        if file_attributes.length:
                            selected_length += file_attributes.length

                        data.append({
                            "user": self.username,
                            "file_path": file_path,
                            "basename": basename,
                            "virtual_folder_path": folder_path,
                            "speed": speed,
                            "size": file_size,
                            "file_attributes": file_attributes
                        })

                prev_folder_path = selected_folder_path

        else:
            selected_folder_path = self.active_folder_path

            for iterator in self.file_list_view.get_selected_rows():
                if self.sd_layout and self._is_sd_folder_row(self.file_list_view, iterator):
                    continue

                basename = self.file_list_view.get_row_value(iterator, "filename")
                file_path = "\\".join([selected_folder_path, basename])
                file_size = self.file_list_view.get_row_value(iterator, "size_data")
                selected_size += file_size
                selected_length += self.file_list_view.get_row_value(iterator, "length_data")

                data.append({
                    "user": self.username,
                    "file_path": file_path,
                    "basename": basename,
                    "virtual_folder_path": selected_folder_path,
                    "speed": speed,
                    "size": file_size,
                    "file_attributes": self.file_list_view.get_row_value(iterator, "file_attributes_data"),
                    "country_code": core.users.countries.get(self.username)
                })

        if data:
            if self.userbrowses.file_properties is None:
                self.userbrowses.file_properties = FileProperties(self.window.application)

            self.userbrowses.file_properties.update_properties(data, selected_size, selected_length)
            self.userbrowses.file_properties.present()

    def on_copy_file_path(self, *_args):
        file_path = self.get_selected_file_path()

        if file_path is None:
            # The list changed with the menu open
            return

        clipboard.copy_text(file_path)

    def on_copy_file_url(self, *_args):
        file_path = self.get_selected_file_path()

        if file_path is None:
            # The list changed with the menu open
            return

        file_url = core.userbrowse.get_soulseek_url(self.username, file_path)
        clipboard.copy_text(file_url)

    # Key Bindings (file_list_view) #

    def on_file_row_activated(self, tree_view, iterator, _column_id):

        if self.sd_layout and iterator is not None and self._is_sd_folder_row(tree_view, iterator):
            # Double click or Enter on a folder: go inside, as in File Explorer
            self._sd_open_folder(tree_view.get_row_value(iterator, "sd_folder_data"))
            return

        self.select_files()

        if self.username == config.sections["server"]["login"]:
            self.on_open_file()
        else:
            self.on_download_files()

    def on_focus_folder_left_accelerator(self, *_args):
        """Left - focus back parent folder (left arrow)."""

        column_id = self.file_list_view.get_focused_column()

        if next(self.file_list_view.get_visible_columns(), None) != column_id:
            return False  # allow horizontal scrolling

        self.folder_tree_view.grab_focus()
        return True

    def on_focus_folder_accelerator(self, *_args):
        """BackSpace, \backslash - focus selection back parent folder"""

        if self.sd_layout:
            # As in File Explorer: to the folder above
            return self._on_sd_up()

        self.folder_tree_view.grab_focus()
        return True

    def on_file_transfer_to_accelerator(self, *_args):
        """Ctrl+Enter - Upload File(s) To, Download File(s) Into."""

        if self.file_list_view.is_empty():  # avoid navigation trap
            self.folder_tree_view.grab_focus()
            return True

        self.select_files()

        if self.username == config.sections["server"]["login"]:
            if self.file_list_view.is_selection_empty():
                self.on_upload_folder()
            else:
                self.on_upload_files()

            return True

        self.on_download_files_to()
        return True

    def on_file_transfer_accelerator(self, *_args):
        """Shift+Ctrl+Enter - Upload File(s) To, Download File(s) (without prompt)."""

        if self.file_list_view.is_empty():
            self.folder_tree_view.grab_focus()  # avoid nav trap
            return True

        self.select_files()

        if self.username == config.sections["server"]["login"]:
            if self.file_list_view.is_selection_empty():
                self.on_upload_folder()
            else:
                self.on_upload_files()

            return True

        self.on_download_files()
        return True

    def on_file_transfer_multi_accelerator(self, *_args):
        """Shift+Enter - Open File, Download Files (multiple)."""

        if self.file_list_view.is_empty():
            self.folder_tree_view.grab_focus()  # avoid nav trap
            return True

        self.select_files()  # support multi-select with Up/Dn keys

        if self.username == config.sections["server"]["login"]:
            self.on_open_file()
        else:
            self.on_download_files()

        return True

    def on_file_open_manager_accelerator(self, *_args):
        """Ctrl+Alt+Enter - Open in File Manager."""

        if self.username == config.sections["server"]["login"]:
            self.on_file_manager()

        else:  # [user is not self]
            self.on_file_properties_accelerator()  # same as Alt+Enter

        return True

    def on_file_properties_accelerator(self, *_args):
        """Alt+Enter - show file properties dialog."""

        if self.file_list_view.is_empty():
            self.folder_tree_view.grab_focus()  # avoid nav trap

        self.on_file_properties(*_args)
        return True

    # Callbacks (General) #

    def on_show_progress_bar(self, progress_bar):
        """Enables indeterminate progress bar mode when tab is active."""

        if not self.indeterminate_progress and progress_bar.get_fraction() <= 0.0:
            self.set_indeterminate_progress()

    def on_hide_progress_bar(self, progress_bar):
        """Disables indeterminate progress bar mode when switching to another tab."""

        if self.indeterminate_progress:
            self.indeterminate_progress = False
            progress_bar.set_fraction(0.0)

    def on_path_bar_clicked(self, _button, folder_path):

        iterator = self._get_folder_iterator(folder_path)

        if iterator:
            self.folder_tree_view.select_row(iterator)
            self.folder_tree_view.grab_focus()

    def on_path_bar_scroll(self, adjustment, *_args):

        adjustment_end = (adjustment.get_upper() - adjustment.get_page_size())

        if adjustment.get_value() < adjustment_end:
            self.path_bar_container.emit("scroll-child", Gtk.ScrollType.END, True)

    def on_user_statistics(self, *_args):
        core.userbrowse.show_user_statistics(self.username)

    def on_expand(self, *_args):

        active = self.expand_button.get_active()

        if active:
            icon_name = "view-restore-symbolic"
            tooltip_text = _("Collapse All")
            self.folder_tree_view.expand_all_rows()
        else:
            icon_name = "view-fullscreen-symbolic"
            tooltip_text = _("Expand All")
            self.folder_tree_view.collapse_all_rows()

        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member
        self.expand_icon.set_from_icon_name(icon_name, *icon_args)
        self.expand_button.set_tooltip_text(tooltip_text)

        config.sections["userbrowse"]["expand_folders"] = active

    def on_tab_popup(self, *_args):
        self.user_popup_menu.toggle_user_items()

    def on_search_enabled(self, *_args):
        self.search_button.set_active(self.search_entry_revealer.get_reveal_child())

    def on_show_search(self, *_args):

        active = self.search_button.get_active()

        if active:
            self.search_entry.grab_focus()

        elif not self.file_list_view.is_selection_empty():
            self.file_list_view.grab_focus()

        else:
            self.folder_tree_view.grab_focus()

        self.search_entry_revealer.set_reveal_child(active)

    def on_search(self, *_args):
        self.find_search_matches()

    def on_search_entry_changed(self, *_args):
        if len(self.search_entry.get_text()) <= 0:
            self.find_search_matches()

    def on_save(self, *_args):

        if self.save_button_timer_id is not None:
            GLib.Source.remove(self.save_button_timer_id)
            self.save_button_timer_id = None

        self.save_spinner.start()

        stack = self.save_spinner.get_parent()
        stack.set_visible_child(self.save_spinner)

        core.userbrowse.save_shares_list_to_disk(self.username)

    def on_refresh(self, *_args):

        if self.refreshing:
            return

        # Remember selection after refresh
        self.select_files()
        file_path = self.get_selected_file_path()

        if self.username == config.sections["server"]["login"]:
            core.userbrowse.browse_local_shares(
                path=file_path, permission_level=self.local_permission_level, new_request=True)
        else:
            # Asked again on its own when you connect: stay where you are
            core.userbrowse.browse_user(self.username, path=file_path, new_request=True,
                                        switch_page=not self.sd_retrying)

    def on_focus(self):

        if self.file_list_view.is_selection_empty():
            self.folder_tree_view.grab_focus()
        else:
            self.file_list_view.grab_focus()

        return True

    def on_close(self, *_args):

        if self.username not in core.userbrowse.users:
            # A tab with only their profile: there's no list to forget
            self.userbrowses.remove_user(self.username)
            return

        core.userbrowse.remove_user(self.username)

    # Key Bindings (General) #

    def on_expand_accelerator(self, *_args):
        """Ctrl+\backslash - Expand / Collapse All."""

        self.expand_button.set_active(not self.expand_button.get_active())
        return True

    def on_save_accelerator(self, *_args):
        """Ctrl+S - Save Shares List."""

        if not self.save_button.get_sensitive():
            return False

        self.on_save()
        return True

    def on_refresh_accelerator(self, *_args):
        """Ctrl+R or F5 - Refresh."""

        self.on_refresh()
        return True

    def on_search_accelerator(self, *_args):
        """Ctrl+F - Find."""

        if self.search_button.get_sensitive():
            self.search_button.set_active(True)
            self.search_entry.grab_focus()

        return True

    def on_search_next_accelerator(self, *_args):
        """Ctrl+G or F3 - Find Next."""

        if not self.find_search_matches():
            self.search_entry.grab_focus()

        return True

    def on_search_previous_accelerator(self, *_args):
        """Shift+Ctrl+G or Shift+F3 - Find Previous."""

        if not self.find_search_matches(reverse=True):
            self.search_entry.grab_focus()

        return True

    def on_search_escape_accelerator(self, *_args):
        """Escape - empty search_entry, as in every other search field, or navigate out of it."""

        if sdkeyboard.clear_text(self.search_entry):
            return True

        self.search_button.set_active(False)
        return True
