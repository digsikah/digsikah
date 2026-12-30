# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2016-2018 Mutnick <mutnick@techie.com>
# SPDX-FileCopyrightText: 2008-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2009 hedonist <ak@sensi.org>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys
import time

from types import SimpleNamespace

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

import pynicotine
from pynicotine import sdidle
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.buddies import Buddies
from pynicotine.gtkgui.chatrooms import ChatRooms
from pynicotine.gtkgui.downloads import Downloads
from pynicotine.gtkgui.interests import Interests
from pynicotine.gtkgui.myshares import MyShares
from pynicotine.gtkgui.privatechat import PrivateChats
from pynicotine.gtkgui.search import Searches
from pynicotine.gtkgui.sdwindowpicture import create_window_picture
from pynicotine.gtkgui.uploads import Uploads
from pynicotine.gtkgui.userbrowse import UserBrowses
from pynicotine.gtkgui.userinfo import UserInfos
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets import sdoverscroll
from pynicotine.gtkgui.widgets import ui
from pynicotine.gtkgui.widgets.dialogs import MessageDialog
from pynicotine.gtkgui.widgets.iconnotebook import IconNotebook
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdminimizeanimation import create_minimize_animation
from pynicotine.gtkgui.widgets.sdteachingtip import mark_as_seen
from pynicotine.gtkgui.widgets.sdteachingtip import was_seen
from pynicotine.gtkgui.widgets.textentry import MessageEntry
from pynicotine.gtkgui.widgets.textentry import TextSearchBar
from pynicotine.gtkgui.widgets.textview import TextView
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui.widgets.theme import USER_STATUS_ICON_NAMES
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import install_accessible_names
from pynicotine.gtkgui.widgets.theme import install_popover_rules
from pynicotine.gtkgui.widgets.theme import install_px_scaling
from pynicotine.gtkgui.widgets.theme import set_global_style
from pynicotine.gtkgui.widgets.theme import set_use_header_bar
from pynicotine.gtkgui.widgets.window import Window
from pynicotine.i18n import elide_before_name
from pynicotine.logfacility import log
from pynicotine.notifications import make_target
from pynicotine.slskmessages import MentionType
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize
from pynicotine.utils import open_folder_path


class MainWindow(Window):

    sd_backdrop = True  # Mica, if turned on in the experimental features

    def __init__(self, application):

        self.application = application
        self.current_page_id = ""

        if SOULDIGGER_THEME_ENABLED:
            # Before any widget of the window exists: at 125 % on Windows, the margins and spacing set in code have to
            # follow the scale too. Applied only with the CSS, after the window was built, pages kept 8 + 12 px where
            # the CSS had grown
            install_px_scaling()
            install_accessible_names()
            install_popover_rules()
            sdkeyboard.install()
            sdoverscroll.install()
        self.auto_away = False
        self.away_timer_id = None
        self.sd_idle_timer_id = None
        self.away_cooldown_time = 0
        self.gesture_click = None
        self.window_active_handler = None
        self.window_visible_handler = None

        # Load UI

        self.myshares_ui = SimpleNamespace()
        self.sd_chrome = None
        self.starts_in_collection = False
        self.sd_users = None
        (
            self.add_buddy_entry,
            self.buddy_list_container,
            self.chatrooms_buddy_list_container,
            self.chatrooms_container,
            self.chatrooms_content,
            self.chatrooms_end,
            self.chatrooms_entry,
            self.chatrooms_entry_container,
            self.chatrooms_page,
            self.chatrooms_paned,
            self.chatrooms_title,
            self.chatrooms_toolbar,
            self.connections_label,
            self.container,
            self.content,
            self.download_files_label,
            self.download_status_button,
            self.download_status_label,
            self.download_users_button,
            self.download_users_label,
            self.downloads_content,
            self.downloads_end,
            self.downloads_expand_button,
            self.downloads_expand_icon,
            self.downloads_grouping_button,
            self.downloads_page,
            self.downloads_title,
            self.downloads_toolbar,
            self.header_bar,
            self.header_end,
            self.header_end_container,
            self.header_menu,
            self.header_title,
            self.hide_window_button,
            self.horizontal_paned,
            self.interests_container,
            self.interests_end,
            self.interests_page,
            self.interests_title,
            self.interests_toolbar,
            self.log_container,
            self.log_search_bar,
            self.log_view_container,
            self.message_entry_container,
            self.myshares_ui.container,
            self.myshares_ui.end,
            self.myshares_ui.page,
            self.myshares_ui.title,
            self.myshares_ui.toolbar,
            self.private_content,
            self.private_end,
            self.private_entry,
            self.private_entry_container,
            self.private_page,
            self.private_title,
            self.private_toolbar,
            self.room_search_entry,
            self.scan_progress_button,
            self.scan_progress_button_icon,
            self.scan_progress_container,
            self.scan_progress_error_icon,
            self.scan_progress_label,
            self.scan_progress_spinner,
            self.scan_progress_stack,
            self.search_content,
            self.search_end,
            self.search_entry,
            self.search_mode_button,
            self.search_mode_label,
            self.search_page,
            self.search_title,
            self.search_toolbar,
            self.status_label,
            self.upload_files_label,
            self.upload_status_button,
            self.upload_status_label,
            self.upload_users_button,
            self.upload_users_label,
            self.uploads_content,
            self.uploads_end,
            self.uploads_expand_button,
            self.uploads_expand_icon,
            self.uploads_grouping_button,
            self.uploads_page,
            self.uploads_title,
            self.uploads_toolbar,
            self.user_search_entry,
            self.user_status_button,
            self.user_status_icon,
            self.user_status_label,
            self.userbrowse_content,
            self.userbrowse_end,
            self.userbrowse_entry,
            self.userbrowse_page,
            self.userbrowse_title,
            self.userbrowse_toolbar,
            self.userinfo_content,
            self.userinfo_end,
            self.userinfo_entry,
            self.userinfo_page,
            self.userinfo_title,
            self.userinfo_toolbar,
            self.userlist_content,
            self.userlist_end,
            self.userlist_page,
            self.userlist_title,
            self.userlist_toolbar,
            self.vertical_paned
        ) = ui.load(scope=self, path="mainwindow.ui")

        super().__init__(widget=Gtk.ApplicationWindow(child=self.container))
        self.sd_minimize_animation = create_minimize_animation(self.widget)
        self.sd_window_picture = create_window_picture(self.widget)
        self.header_bar.pack_end(self.header_end)

        if GTK_API_VERSION >= 4:
            try:
                self.header_bar.set_use_native_controls(True)  # pylint: disable=no-member

            except AttributeError:
                # Older GTK version
                pass

            self.header_bar.set_show_title_buttons(True)

            self.horizontal_paned.set_resize_start_child(True)
            self.horizontal_paned.set_shrink_start_child(False)
            self.horizontal_paned.set_resize_end_child(False)
            self.chatrooms_paned.set_resize_end_child(False)
            self.chatrooms_paned.set_shrink_start_child(False)

            self.vertical_paned.set_resize_start_child(True)
            self.vertical_paned.set_shrink_start_child(False)
            self.vertical_paned.set_resize_end_child(False)
            self.vertical_paned.set_shrink_end_child(False)

            # Workaround for screen reader support in GTK <4.12
            for label, button in (
                (self.search_mode_label, self.search_mode_button),
                (self.download_status_label, self.download_status_button),
                (self.upload_status_label, self.upload_status_button)
            ):
                inner_button = next(iter(button))
                label.set_mnemonic_widget(inner_button)
        else:
            self.header_bar.set_has_subtitle(False)
            self.header_bar.set_show_close_button(True)

            self.horizontal_paned.child_set_property(self.vertical_paned, "resize", True)
            self.horizontal_paned.child_set_property(self.vertical_paned, "shrink", False)
            self.horizontal_paned.child_set_property(self.buddy_list_container, "resize", False)
            self.chatrooms_paned.child_set_property(self.chatrooms_buddy_list_container, "resize", False)
            self.chatrooms_paned.child_set_property(self.chatrooms_container, "shrink", False)

            self.vertical_paned.child_set_property(self.content, "resize", True)
            self.vertical_paned.child_set_property(self.content, "shrink", False)
            self.vertical_paned.child_set_property(self.log_container, "resize", False)
            self.vertical_paned.child_set_property(self.log_container, "shrink", False)

        # Avoid unnecessary 'notify' signals when updating number of currently scanned folders
        self.scan_progress_label.freeze_notify()

        # Logging
        self.message_entry = MessageEntry(
            self.application, command_callback=core.pluginhandler.trigger_cli_command_event,
            is_compact=True, enable_tab_completion=True
        )
        self.log_view = TextView(
            self.log_view_container, auto_scroll=not config.sections["logging"]["logcollapsed"],
            parse_urls=False, editable=False, vertical_margin=2, pixels_below_lines=2,
            message_entry=self.message_entry
        )
        self.log_search_bar = TextSearchBar(
            self.log_view.widget, self.log_search_bar, controller_widget=self.log_container,
            placeholder_text=_("Search log…")
        )
        self.message_entry.set_parent(container=self.message_entry_container, chat_view=self.log_view)

        self.create_log_context_menu()

        # Events
        for event_name, callback in (
            ("cli-completions", self.update_completions),
            ("log-message", self.log_callback),
            ("quit", self.on_quit),
            ("server-login", self.server_login),
            ("server-disconnect", self.server_disconnect),
            ("set-connection-stats", self.set_connection_stats),
            ("shares-ready", self.shares_ready),
            ("shares-scanning", self.shares_scanning),
            ("user-status", self.user_status)
        ):
            events.connect(event_name, callback)

        # Main notebook
        self.notebook = IconNotebook(
            self,
            parent=self.content,
            switch_page_callback=self.on_switch_page,
            reorder_page_callback=self.on_page_reordered
        )

        # Secondary notebooks
        self.interests = Interests(self)
        self.chatrooms = ChatRooms(self)
        self.search = Searches(self)
        self.downloads = Downloads(self)
        self.uploads = Uploads(self)
        self.buddies = Buddies(self)
        self.privatechat = PrivateChats(self)
        self.userinfo = UserInfos(self)
        self.userbrowse = UserBrowses(self)
        self.myshares = MyShares(self)

        self.tabs = {
            "chatrooms": self.chatrooms,
            "downloads": self.downloads,
            "interests": self.interests,
            "private": self.privatechat,
            "search": self.search,
            "uploads": self.uploads,
            "userbrowse": self.userbrowse,
            "userinfo": self.userinfo,
            "userlist": self.buddies,
            "myshares": self.myshares
        }

        # Actions and menu
        self.set_up_actions()
        self.set_up_menu()

        # Tab visibility/order
        self.append_main_tabs()
        self.set_tab_positions()
        self.set_main_tabs_order()
        self.set_main_tabs_visibility()
        self.set_last_session_tab()
        self.connect_tab_signals()

        if GTK_API_VERSION >= 4 and SOULDIGGER_THEME_ENABLED:
            # Title bar, top tabs and toolbars
            from pynicotine.gtkgui.sdchrome import SouldiggerChrome

            if self.current_page_id:
                self.hide_current_header_bar()

            self.content.set_orientation(Gtk.Orientation.VERTICAL)
            self.notebook.widget.set_vexpand(True)
            self.sd_chrome = SouldiggerChrome(self)

            # A picture brought from Nicotine+ goes to 512 × 512 before anyone asks for it, and an old 3:2 copy becomes
            # square (once: False); the round avatar shows it right away
            # pylint: disable-next=import-outside-toplevel
            from pynicotine.gtkgui.sdpicturedialog import make_own_copy_if_needed
            idle_add(lambda: make_own_copy_if_needed() and self.sd_chrome.update_me_button() and False)
            self.sd_chrome.show_header_bar()

            current_page = self.notebook.get_current_page()

            if current_page is not None:
                self.set_active_header_bar(current_page.id)

            if self.starts_in_collection:
                self.sd_chrome.show_collection()

        # Apply UI customizations
        set_global_style(self.application.isolated_mode)

        # Show window
        self.init_window()

    # Initialize #

    def init_window(self):

        isolated_mode = self.application.isolated_mode

        # Set main window title and icon
        self.set_title(pynicotine.__application_name__)
        self.widget.set_default_icon_name(pynicotine.__application_id__)

        # Default size on first start: 1100 × 720, not maximized, at the Windows scale. Also applied once for anyone who
        # had Nicotine+'s (maximized) size saved
        if not config.sections["souldigger"]["window_size_set"]:
            ui_scale = get_ui_scale()
            config.sections["ui"]["width"] = round(1100 * ui_scale)
            config.sections["ui"]["height"] = round(720 * ui_scale)
            config.sections["ui"]["maximized"] = False
            config.sections["souldigger"]["window_size_set"] = True

        self._repair_window_size()

        # Set main window size
        self.widget.set_default_size(
            width=0 if isolated_mode else config.sections["ui"]["width"],
            height=0 if isolated_mode else config.sections["ui"]["height"]
        )

        # Hide close button in isolated_mode mode (e.g. Broadway backend)
        if isolated_mode:
            self.widget.set_deletable(False)

            if os.environ.get("GDK_BACKEND") == "broadway":
                self.widget.set_resizable(False)

        # Set main window position
        elif GTK_API_VERSION == 3:
            x_pos = config.sections["ui"]["xposition"]
            y_pos = config.sections["ui"]["yposition"]

            if x_pos == -1 and y_pos == -1:
                self.widget.set_position(Gtk.WindowPosition.CENTER)
            else:
                self.widget.move(x_pos, y_pos)

        # Maximize main window if necessary
        if config.sections["ui"]["maximized"] or isolated_mode:
            self.widget.maximize()

        # Auto-away mode
        if GTK_API_VERSION >= 4:
            self.gesture_click = Gtk.GestureClick()
            self.widget.add_controller(self.gesture_click)

            key_controller = Gtk.EventControllerKey()
            key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            key_controller.connect("key-released", self.on_cancel_auto_away)
            self.widget.add_controller(key_controller)

        else:
            self.gesture_click = Gtk.GestureMultiPress(widget=self.widget)
            self.widget.connect("key-release-event", self.on_cancel_auto_away)

        self.gesture_click.set_button(0)
        self.gesture_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.gesture_click.connect("pressed", self.on_cancel_auto_away)

        # Clear notifications when main window is focused
        self.window_active_handler = self.widget.connect("notify::is-active", self.on_window_active_changed)
        self.window_visible_handler = self.widget.connect("notify::visible", self.on_window_visible_changed)

        # System window close (X) and fullscreen
        if GTK_API_VERSION >= 4:
            self.widget.connect("close-request", self.on_close_window_request)
            self.widget.connect("notify::fullscreened", self.on_window_fullscreen_changed_gtk4)
        else:
            self.widget.connect("delete-event", self.on_close_window_request)
            self.widget.connect("window-state-event", self.on_window_state_changed_gtk3)

        self.application.add_window(self.widget)

    def set_help_overlay(self, help_overlay):
        self.widget.set_help_overlay(help_overlay)

    # Window State #

    def on_window_active_changed(self, *_args):

        self.save_window_state()

        if not self.is_active():
            return

        self.chatrooms.clear_notifications()
        self.privatechat.clear_notifications()
        self.on_cancel_auto_away()

        self.set_urgency_hint(False)

    def on_window_fullscreen_changed_gtk4(self, *_args):
        self.toggle_fullscreen_toolbar()

    def on_window_state_changed_gtk3(self, _window, event):

        if not event.changed_mask & Gdk.WindowState.FULLSCREEN:
            return

        self.toggle_fullscreen_toolbar()

    def on_window_visible_changed(self, *_args):
        self.application.tray_icon.update()

    def update_title(self):

        notification_text = ""

        if not config.sections["notifications"]["notification_window_title"]:
            # Reset Title
            pass

        elif self.privatechat.highlighted_users:
            # Private Chats have a higher priority
            username, (mention_type, mention_keyword) = list(self.privatechat.highlighted_users.items())[-1]

            if mention_type == MentionType.SELF:
                notification_text = _("Mentioned by %(user)s in Private") % {"user": username}

            elif mention_type == MentionType.KEYWORD:
                notification_text = _("Keyword %(keyword)s Mentioned by %(user)s in Private") % {
                    "keyword": mention_keyword,
                    "user": username
                }
            else:
                notification_text = elide_before_name(
                    _("Private Message from %(user)s") % {"user": username}, username)

            # The taskbar icon flashes for private messages, unless it never should
            self.set_urgency_hint(config.sections["souldigger"].get("taskbar_flash", "mentions") != "never")

        elif self.chatrooms.highlighted_rooms:
            # Allow for the possibility the username is not available
            room_name, username, mention_type, mention_keyword = list(self.chatrooms.highlighted_rooms.values())[-1]

            if mention_type == MentionType.SELF:
                notification_text = _("Mentioned by %(user)s in Room %(room)s") % {"user": username, "room": room_name}

            elif mention_type == MentionType.KEYWORD:
                notification_text = _("Keyword %(keyword)s Mentioned by %(user)s in Room %(room)s") % {
                    "keyword": mention_keyword,
                    "user": username,
                    "room": room_name
                }

            elif mention_type == MentionType.USERNAME:
                notification_text = elide_before_name(
                    _("Message by Watched User %(user)s in Room %(room)s"), mention_keyword, "%(user)s") % {
                    "user": mention_keyword,
                    "room": room_name
                }

            # In a busy room the icon would flash all the time. Only when someone writes your name, unless you chose
            # otherwise
            flash = config.sections["souldigger"].get("taskbar_flash", "mentions")
            self.set_urgency_hint(flash == "all" or (flash == "mentions" and mention_type == MentionType.SELF))

        elif any(is_important for is_important in self.search.unread_pages.values()):
            notification_text = _("Wishlist Results Found")

        if not notification_text:
            self.set_title(pynicotine.__application_name__)
            return

        self.set_title(f"{pynicotine.__application_name__} - {notification_text}")

    def set_urgency_hint(self, enabled):

        surface = self.get_surface()
        is_active = self.is_active()

        if config.sections["notifications"].get("sd_dnd"):
            # Digsikah: "Do not disturb" silences everything, the flashing taskbar icon too
            enabled = False

        try:
            surface.set_urgency_hint(enabled and not is_active)

        except AttributeError:
            # No support for urgency hints
            pass

    def reset_window_size(self):
        """The window goes back to its first size (1100 × 720 at the Windows scale), not maximized, and on Windows
        also back to the middle of the main screen: a rescue when it's too small or off screen, e.g. after
        unplugging a second monitor."""

        ui_scale = get_ui_scale()
        width = round(1100 * ui_scale)
        height = round(720 * ui_scale)

        config.sections["ui"]["width"] = width
        config.sections["ui"]["height"] = height
        config.sections["ui"]["xposition"] = -1
        config.sections["ui"]["yposition"] = -1
        config.sections["ui"]["maximized"] = False

        if self.is_maximized():
            self.widget.unmaximize()

        if GTK_API_VERSION >= 4 and self.widget.is_fullscreen():
            self.widget.unfullscreen()

        self.widget.set_default_size(width, height)

        if GTK_API_VERSION == 3:
            self.widget.resize(width, height)
            self.widget.set_position(Gtk.WindowPosition.CENTER)

        elif sys.platform == "win32":
            idle_add(self._center_window_win32)

    @staticmethod
    def _repair_window_size():
        """Earlier versions could save the size of the maximized window as its normal size: once restored, it still
        filled the screen and its status bar was behind the taskbar. Such a size goes back to the first one."""

        if GTK_API_VERSION == 3 or Gdk.Display.get_default() is None:
            return

        width = config.sections["ui"]["width"]
        height = config.sections["ui"]["height"]
        monitors = [monitor.get_geometry() for monitor in Gdk.Display.get_default().get_monitors()]

        # Nine tenths of the height: the rest can be the taskbar
        if monitors and all(width >= monitor.width and height >= monitor.height * 0.9 for monitor in monitors):
            ui_scale = get_ui_scale()
            config.sections["ui"]["width"] = round(1100 * ui_scale)
            config.sections["ui"]["height"] = round(720 * ui_scale)

    def _center_window_win32(self):
        """GTK 4 can't place a window: on Windows it's moved with SetWindowPos (as the menu of the tray)."""

        try:
            from ctypes import byref, windll, wintypes  # pylint: disable=import-outside-toplevel

            surface = self.get_surface()

            if surface is None:
                return False

            h_wnd = surface.get_handle()
            user32 = windll.user32

            work_area = wintypes.RECT()
            user32.SystemParametersInfoW(0x0030, 0, byref(work_area), 0)  # SPI_GETWORKAREA, the main screen
            window_rect = wintypes.RECT()
            user32.GetWindowRect(h_wnd, byref(window_rect))
            width = window_rect.right - window_rect.left
            height = window_rect.bottom - window_rect.top
            x_pos = work_area.left + max((work_area.right - work_area.left - width) // 2, 0)
            y_pos = work_area.top + max((work_area.bottom - work_area.top - height) // 2, 0)

            swp_nosize = 0x0001
            swp_nozorder = 0x0004
            swp_noactivate = 0x0010
            user32.SetWindowPos(h_wnd, 0, x_pos, y_pos, 0, 0, swp_nosize | swp_nozorder | swp_noactivate)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("The window couldn't be centered: %s", error)

        return False

    def save_window_state(self):

        config.sections["ui"]["maximized"] = self.is_maximized()

        if config.sections["ui"]["maximized"]:
            return

        if GTK_API_VERSION >= 4:
            # The size it had when neither maximized nor full screen: while the window is being minimized or maximized,
            # is_maximized() can be False and get_width() still that of the whole screen
            width, height = self.widget.get_default_size()
        else:
            width = self.get_width()
            height = self.get_height()

        if width <= 0 or height <= 0:
            return

        config.sections["ui"]["width"] = width
        config.sections["ui"]["height"] = height

        position = self.get_position()

        if position is None:
            return

        x_pos, y_pos = position

        config.sections["ui"]["xposition"] = x_pos
        config.sections["ui"]["yposition"] = y_pos

    # Actions #

    def add_action(self, action):
        self.widget.add_action(action)

    def lookup_action(self, action_name):
        return self.widget.lookup_action(action_name)

    def set_up_actions(self):

        # Main

        if GTK_API_VERSION == 3:
            action = Gio.SimpleAction(name="main-menu")
            action.connect("activate", self.on_menu)
            self.add_action(action)

        action = Gio.SimpleAction(name="focus-top-bar")
        action.connect("activate", self.on_focus_top_bar)
        self.add_action(action)

        action = Gio.SimpleAction(name="change-focus-view")
        action.connect("activate", self.on_change_focus_view)
        self.add_action(action)

        action = Gio.SimpleAction(name="toggle-status")
        action.connect("activate", self.on_toggle_status)
        self.add_action(action)

        # View

        state = GLib.Variant.new_boolean(not config.sections["logging"]["logcollapsed"])
        action = Gio.SimpleAction(name="show-log-pane", state=state)
        action.connect("change-state", self.on_show_log_pane)
        self.add_action(action)

        # Search

        state = GLib.Variant.new_string("global")
        action = Gio.SimpleAction(name="search-mode", parameter_type=state.get_type(), state=state)
        action.connect("change-state", self.search.on_search_mode)
        self.add_action(action)

        # Notebook Tabs

        action = Gio.SimpleAction(name="reopen-closed-tab")
        action.connect("activate", self.on_reopen_closed_tab)
        self.add_action(action)

        action = Gio.SimpleAction(name="close-tab")
        action.connect("activate", self.on_close_tab)
        self.add_action(action)

        action = Gio.SimpleAction(name="cycle-tabs")
        action.connect("activate", self.on_cycle_tabs)
        self.add_action(action)

        action = Gio.SimpleAction(name="cycle-tabs-reverse")
        action.connect("activate", self.on_cycle_tabs, True)
        self.add_action(action)

        for num in range(1, 10):
            action = Gio.SimpleAction(name=f"primary-tab-{num}")
            action.connect("activate", self.on_change_primary_tab, num)
            self.add_action(action)

    # Primary Menus #

    def set_up_menu(self):
        # No Nicotine+ hamburger menu; the title bar is SouldiggerChrome's
        return

    def on_menu(self, *_args):
        self.header_menu.set_active(not self.header_menu.get_active())

    # Headerbar/Toolbar #

    def show_header_bar(self, page_id, leaving_fullscreen=False):
        """Set a headerbar for the main window (client side decorations
        enabled)"""

        if leaving_fullscreen or self.widget.get_titlebar() != self.header_bar:
            if not leaving_fullscreen:
                self.widget.set_titlebar(self.header_bar)

            self.widget.set_show_menubar(False)

            if GTK_API_VERSION == 3:
                self.lookup_action("main-menu").set_enabled(True)

                # Avoid "Untitled window" in certain desktop environments
                self.header_bar.set_title(self.widget.get_title())

        title_widget = self.tabs[page_id].toolbar_start_content
        title_widget.get_parent().remove(title_widget)

        end_widget = self.tabs[page_id].toolbar_end_content
        end_widget.get_parent().remove(end_widget)

        for widget in end_widget:
            # Themes decide if header bar buttons should be flat
            if isinstance(widget, Gtk.Button):
                remove_css_class(widget, "flat")

        if GTK_API_VERSION >= 4:
            self.header_title.append(title_widget)
            self.header_end_container.append(end_widget)
        else:
            self.header_title.add(title_widget)
            self.header_end_container.add(end_widget)

    def hide_current_header_bar(self):
        """Hide the current CSD headerbar."""

        if not self.current_page_id:
            return

        if self.header_bar.get_focus_child():
            # Unfocus the header bar
            self.notebook.grab_focus()

        title_widget = self.tabs[self.current_page_id].toolbar_start_content
        end_widget = self.tabs[self.current_page_id].toolbar_end_content
        self.header_title.remove(title_widget)
        self.header_end_container.remove(end_widget)

        toolbar = self.tabs[self.current_page_id].toolbar
        toolbar_content = next(iter(toolbar))

        if GTK_API_VERSION >= 4:
            toolbar_content.append(title_widget)
            toolbar_content.append(end_widget)
        else:
            toolbar_content.add(title_widget)
            toolbar_content.add(end_widget)

    def show_toolbar(self, page_id, entering_fullscreen=False):
        """Show the non-CSD toolbar."""

        if not self.widget.get_show_menubar():
            self.widget.set_show_menubar(True)
            if self.header_menu.get_popover() is not None:
                self.header_menu.get_popover().set_visible(False)

            if GTK_API_VERSION == 3:
                # Don't override builtin accelerator for menu bar
                self.lookup_action("main-menu").set_enabled(False)

            if not entering_fullscreen and self.widget.get_titlebar():
                self.widget.unrealize()
                self.widget.set_titlebar(None)
                self.widget.map()

        for widget in self.tabs[page_id].toolbar_end_content:
            # Make secondary buttons at the end of the toolbar flat. Keep buttons
            # next to text entries raised for more prominence.
            if isinstance(widget, Gtk.Button):
                add_css_class(widget, "flat")

        toolbar = self.tabs[page_id].toolbar
        toolbar.set_visible(True)

    def hide_current_toolbar(self):
        """Hide the current toolbar."""

        if not self.current_page_id:
            return

        toolbar = self.tabs[self.current_page_id].toolbar
        toolbar.set_visible(False)

    def set_active_header_bar(self, page_id):
        """Switch out the active headerbar for another one.

        This is used when changing the active notebook tab.
        """

        if self.sd_chrome is not None:
            self.sd_chrome.set_active_page(page_id)

        elif config.sections["ui"]["header_bar"] and not self.is_fullscreen():
            self.hide_current_header_bar()
            self.show_header_bar(page_id)
        else:
            self.hide_current_toolbar()
            self.show_toolbar(page_id)

        self.current_page_id = config.sections["ui"]["last_tab_id"] = page_id

    def _show_dialogs(self, dialogs):
        for dialog in dialogs:
            dialog.present()

    def set_use_header_bar(self, enabled):

        if self.sd_chrome is not None:
            # Digsikah always has its own title bar
            return

        if enabled == (not self.widget.get_show_menubar()):
            return

        active_dialogs = Window.active_dialogs

        # Hide active dialogs to prevent parenting issues
        for dialog in reversed(active_dialogs):
            dialog.hide()

        # Toggle header bar
        if enabled:
            self.hide_current_toolbar()
            self.show_header_bar(self.current_page_id)
        else:
            self.hide_current_header_bar()
            self.show_toolbar(self.current_page_id)

        set_use_header_bar(enabled)
        config.sections["ui"]["header_bar"] = enabled

        # Show active dialogs again after a slight delay
        if active_dialogs:
            GLib.idle_add(self._show_dialogs, active_dialogs, priority=GLib.PRIORITY_HIGH_IDLE)

    def toggle_fullscreen_toolbar(self):

        if self.sd_chrome is not None:
            return

        if not config.sections["ui"]["header_bar"]:
            return

        if self.is_fullscreen():
            self.hide_current_header_bar()
            self.show_toolbar(self.current_page_id, entering_fullscreen=True)
            return

        self.hide_current_toolbar()
        self.show_header_bar(self.current_page_id, leaving_fullscreen=True)

    def on_focus_top_bar(self, *_args):
        """Ctrl+L - focus top bar."""

        tab = self.tabs[self.current_page_id]

        if tab.toolbar_default_widget is not None:
            tab.toolbar_default_widget.grab_focus()

    def _get_focus_areas(self, page):
        """The row of buttons and fields at the top of a page, and what is under it"""

        area = page

        while True:
            if isinstance(area, Gtk.Overlay):
                # Not what floats over the page
                area = area.get_child()

            children = []
            child = area.get_first_child()

            while child is not None:
                if child.get_mapped() and child.get_height() > 0:
                    children.append(child)

                child = child.get_next_sibling()

            if len(children) != 1:
                return children

            area = children[0]

    def on_change_focus_view(self, *_args):
        """F6 - move focus between the areas of the page: the bar at the top and the content."""

        tab = self.tabs[self.current_page_id]
        focus = self.widget.get_focus()
        areas = self._get_focus_areas(tab.page)
        current = next((index for index, area in enumerate(areas)
                        if focus is not None and (focus is area or focus.is_ancestor(area))), -1)

        for step in range(1, len(areas) + 1):
            index = (current + step) % len(areas)

            if index != current and self._focus_area(tab, areas[index], is_bar=index == 0):
                return

    def _focus_area(self, tab, area, is_bar):

        def is_inside():
            focus = self.widget.get_focus()
            return focus is not None and focus.is_ancestor(area)

        if is_bar:
            # The field to write in, before the buttons beside it
            field = tab.toolbar_default_widget

            if field is not None and field.get_mapped() and field.is_ancestor(area):
                field.grab_focus()

                if is_inside():
                    return True

        elif isinstance(tab, IconNotebook):
            # The list of the open search or user. The page a section starts with has no callback
            focus_callback = getattr(tab.get_current_page(), "focus_callback", None)

            if focus_callback is not None:
                focus_callback()

                if is_inside():
                    return True

        return sdkeyboard.enter_area(self.widget, area)

    # Main Notebook #

    def append_main_tabs(self):

        for tab_id, tab_text, tab_icon_name in (
            ("search", _("Search Files"), "system-search-symbolic"),
            ("downloads", _("Downloads"), "folder-download-symbolic"),
            ("uploads", _("Uploads"), "emblem-shared-symbolic"),
            ("userbrowse", _("Browse Shares"), "folder-symbolic"),
            ("userinfo", _("User Profiles"), "avatar-default-symbolic"),
            ("private", _("Private Chat"), "mail-unread-symbolic"),
            ("userlist", _("Buddies"), "system-users-symbolic"),
            ("chatrooms", _("Chat Rooms"), "user-available-symbolic"),
            ("interests", _("Interests"), "emblem-default-symbolic"),
            ("myshares", _("My shares"), "changes-prevent-symbolic")
        ):
            tab = self.tabs[tab_id]
            self.notebook.append_page(tab.page, tab_text, focus_callback=tab.on_focus)

            tab_label = self.notebook.get_tab_label(tab.page)
            tab_label.set_start_icon_name(tab_icon_name)
            # The order is changed in Settings › Appearance, not by dragging
            self.notebook.set_tab_reorderable(tab.page, not SOULDIGGER_THEME_ENABLED)
            self.set_tab_expand(tab.page)

    def connect_tab_signals(self):

        self.notebook.connect_signals()
        self.chatrooms.connect_signals()
        self.search.connect_signals()
        self.privatechat.connect_signals()
        self.userinfo.connect_signals()
        self.userbrowse.connect_signals()

    def on_switch_page(self, _notebook, page, _page_num):
        self.set_active_header_bar(page.id)

        if getattr(self, "sd_chrome", None) is not None:
            # Remember where you were, to go back
            self.sd_chrome.on_main_page_switched(page)

    def on_page_reordered(self, *_args):

        page_ids = []

        for i in range(self.notebook.get_n_pages()):
            page = self.notebook.get_nth_page(i)
            page_ids.append(page.id)

        config.sections["ui"]["modes_order"] = page_ids

    def _get_shown_notebook(self):
        """The tabs of the section, or None if it has none or a page covers them (Settings, Help, your profile): the
        shortcuts would close a search that isn't on the screen."""

        tab = self.tabs[self.current_page_id]

        if not isinstance(tab, IconNotebook) or not tab.widget.get_mapped():
            return None

        return tab

    def on_reopen_closed_tab(self, *_args):
        """Ctrl+Shift+T - reopen recently closed tab."""

        notebook = self._get_shown_notebook()

        if notebook is None:
            return False

        notebook.restore_removed_page()
        return True

    def on_close_tab(self, *_args):
        """Ctrl+W and Ctrl+F4 - close current secondary tab."""

        notebook = self._get_shown_notebook()

        if notebook is None:
            return False

        secondary_page = notebook.get_current_page()

        if secondary_page is None:
            return False

        close_callback = notebook.get_tab_label(secondary_page).close_callback

        if close_callback is None:
            # The page a section starts with, as in Users, stays
            return False

        close_callback()
        return True

    def on_cycle_tabs(self, _widget, _state, backwards=False):
        """Ctrl+Tab and Shift+Ctrl+Tab - cycle through secondary tabs."""

        notebook = self._get_shown_notebook()

        if notebook is None:
            return False

        num_pages = notebook.get_n_pages()
        current_page_num = notebook.get_current_page_num()

        if self.sd_chrome is not None:
            # Only what has a tab (not the start page of Search), and from the last one back to the first, as in a web
            # browser
            shown_pages = [notebook.page_num(page) for page in notebook.get_tab_pages()]

            if not shown_pages:
                return False

            if current_page_num in shown_pages:
                index = shown_pages.index(current_page_num) + (-1 if backwards else 1)
            else:
                index = -1 if backwards else 0

            notebook.set_current_page_num(shown_pages[index % len(shown_pages)])
            return True

        if backwards:
            if current_page_num <= 0:
                notebook.set_current_page_num(num_pages - 1)
            else:
                notebook.prev_page()

            return True

        if current_page_num == (num_pages - 1):
            notebook.set_current_page_num(0)
        else:
            notebook.next_page()

        return True

    def on_change_primary_tab(self, _widget, _state, tab_num=1):
        """Alt+1-9 or Ctrl+1-9 - change main tab."""

        if self.sd_chrome is not None:
            # Ctrl+1...6 are the 6 top tabs, not Nicotine+'s views
            return self.sd_chrome.select_group_num(tab_num)

        visible_pages = []

        for i in range(self.notebook.get_n_pages()):
            page = self.notebook.get_nth_page(i)

            if page.get_visible():
                visible_pages.append(page)

        if len(visible_pages) < tab_num:
            return False

        page_num = self.notebook.page_num(visible_pages[tab_num - 1])
        self.notebook.set_current_page_num(page_num)
        return True

    def change_main_page(self, page):

        if getattr(self, "sd_chrome", None) is not None:
            # Going to a section from Settings, Help or your profile closes them, and back returns there
            self.sd_chrome.before_main_page_change()

        if page is self.userlist_page and self.sd_users is not None:
            # The old Users page is the People tab of Users
            self.userbrowse.sd_show_home()
            return

        previous_page_id = self.current_page_id

        if getattr(self, "sd_chrome", None) is not None and page.id != previous_page_id:
            self.sd_chrome.turn_page()

        self.show_tab(page)
        self.notebook.set_current_page(page)

        if getattr(self, "sd_chrome", None) is not None:
            self.sd_chrome.after_main_page_change(previous_page_id)

    def show_tab(self, page):

        config.sections["ui"]["modes_visible"][page.id] = True
        page.set_visible(True)

        self.content.set_visible(True)

    def hide_tab(self, page):

        config.sections["ui"]["modes_visible"][page.id] = False
        page.set_visible(False)

        if self.notebook.get_n_pages() <= 1:
            self.content.set_visible(False)

    def set_main_tabs_order(self):

        for order, page_id in enumerate(config.sections["ui"]["modes_order"]):
            tab = self.tabs.get(page_id)

            if tab is not None:
                self.notebook.reorder_child(tab.page, order)

    def set_main_tabs_visibility(self):

        visible_tab_found = False
        buddies_tab_active = (config.sections["ui"]["buddylistinchatrooms"] == "tab")

        for i in range(self.notebook.get_n_pages()):
            page = self.notebook.get_nth_page(i)

            if config.sections["ui"]["modes_visible"].get(page.id, True):
                if page.id == "userlist" and not buddies_tab_active:
                    continue

                visible_tab_found = True
                self.show_tab(page)
                continue

            self.hide_tab(page)

        if not visible_tab_found:
            # Ensure at least one tab is visible
            self.show_tab(self.search_page)

    def set_last_session_tab(self):

        if not config.sections["ui"]["tab_select_previous"]:
            return

        last_tab_id = config.sections["ui"]["last_tab_id"]
        start_page = config.sections["souldigger"].get("start_page", "last")

        if start_page != "last":
            # The start screen chosen in Settings › General (for the Chat, the side seen last)
            start_pages = {"search": "search", "transfers": "downloads", "downloads": "downloads",
                           "browse": "userbrowse", "users": "userbrowse", "myshares": "myshares",
                           "collection": "collection",
                           "chat": config.sections["souldigger"].get("chat_side") or "private",
                           "social": config.sections["souldigger"].get("chat_side") or "private"}
            last_tab_id = start_pages.get(start_page, last_tab_id)

        self.starts_in_collection = (last_tab_id == "collection")  # It has no page here: sdchrome.py shows it
        tab = self.tabs.get(last_tab_id)

        if tab is None:
            return

        if tab.page.get_visible():
            self.notebook.set_current_page(tab.page)

    def set_tab_expand(self, page):

        tab_position = config.sections["ui"]["tabmain"]
        expand = tab_position in {"Top", "Bottom"}
        self.notebook.set_tab_expand(page, expand)

    def set_tab_positions(self):

        default_pos = Gtk.PositionType.TOP
        positions = {
            "Top": Gtk.PositionType.TOP,
            "Bottom": Gtk.PositionType.BOTTOM,
            "Left": Gtk.PositionType.LEFT,
            "Right": Gtk.PositionType.RIGHT
        }

        # Main notebook
        main_position = positions.get(config.sections["ui"]["tabmain"], default_pos)
        self.notebook.set_tab_pos(main_position)

        # Ensure title/menubar borders are visible when needed
        remove_css_class(self.widget, "menubar-border")
        remove_css_class(self.widget, "titlebar-border")

        if main_position != Gtk.PositionType.TOP:
            if config.sections["ui"]["header_bar"]:
                add_css_class(self.widget, "titlebar-border")

            add_css_class(self.widget, "menubar-border")

        # Other notebooks
        self.chatrooms.set_tab_pos(positions.get(config.sections["ui"]["tabrooms"], default_pos))
        self.privatechat.set_tab_pos(positions.get(config.sections["ui"]["tabprivate"], default_pos))
        self.userinfo.set_tab_pos(positions.get(config.sections["ui"]["tabinfo"], default_pos))
        self.userbrowse.set_tab_pos(positions.get(config.sections["ui"]["tabbrowse"], default_pos))
        self.search.set_tab_pos(positions.get(config.sections["ui"]["tabsearch"], default_pos))

    # Connection #

    def update_user_status(self, *_args):

        status = core.users.login_status
        is_away = (status == UserStatus.AWAY)

        # Away mode
        if not is_away:
            self.set_auto_away(False)
        else:
            self.remove_away_timer()

        # Status bar
        if core.uploads.pending_shutdown:
            return

        username = core.users.login_username
        icon_name = USER_STATUS_ICON_NAMES[status]
        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member

        if status == UserStatus.AWAY:
            status_text = _("Away")

        elif status == UserStatus.ONLINE:
            status_text = _("Online")

        else:
            username = None
            status_text = _("Offline")

        if SOULDIGGER_THEME_ENABLED and status != UserStatus.AWAY:
            # Connected / Disconnected, as in the status menu
            status_text = _("Connected") if status == UserStatus.ONLINE else _("Disconnected")

            if status == UserStatus.OFFLINE and getattr(getattr(self, "sd_chrome", None), "offline_connecting", False):
                # The same as the strip at the top while it tries again on its own
                status_text = _("Reconnecting…")

        if self.user_status_button.get_tooltip_text() != username:
            # Hide widget to keep tooltips for other widgets visible
            self.user_status_button.set_visible(False)
            self.user_status_button.set_tooltip_text(username)
            self.user_status_button.set_visible(True)

        if self.user_status_label.get_text() != status_text:
            self.user_status_icon.set_from_icon_name(icon_name, *icon_args)
            self.user_status_label.set_text(status_text)

        if self.user_status_button.get_active():
            toggle_status_action = self.lookup_action("toggle-status")

            toggle_status_action.set_enabled(False)
            self.user_status_button.set_active(False)
            toggle_status_action.set_enabled(True)

    def server_login(self, msg):
        if msg.success:
            self.update_user_status()

    def server_disconnect(self, *_args):
        self.update_user_status()

    def user_status(self, msg):
        if msg.username == core.users.login_username:
            self.update_user_status()

    # Search #

    def on_search(self, *_args):
        self.search.on_search()

    def on_search_entry_changed(self, entry, *_args):

        has_text = bool(entry.get_text_length())

        if SOULDIGGER_THEME_ENABLED and entry is self.search_entry:
            # The arrow stays; there's no clear icon
            return

        entry.props.secondary_icon_name = "edit-clear-symbolic" if has_text else ""
        entry.props.secondary_icon_tooltip_text = _("Clear") if has_text else ""

    def on_search_entry_icon_press(self, entry, icon_pos, *_args):

        if icon_pos == Gtk.EntryIconPosition.SECONDARY:
            if not SOULDIGGER_THEME_ENABLED:
                entry.set_text("")
                return

            # The arrow at the right searches, like Enter
            self.on_search()
            return

        self.on_search()

    # User Info #

    def on_show_user_profile(self, *_args):
        self.userinfo.on_show_user_profile()

    # Shares #

    def on_get_shares(self, *_args):
        self.userbrowse.on_get_shares()

    # Chat #

    def on_get_private_chat(self, *_args):
        self.privatechat.on_get_private_chat()

    def on_create_room(self, *_args):
        self.chatrooms.on_create_room()

    # Away Mode #

    def set_auto_away(self, active=True):

        if active:
            self.auto_away = True
            self.away_timer_id = None

            if core.users.login_status != UserStatus.AWAY:
                core.users.set_away_mode(True)

            return

        if self.auto_away:
            self.auto_away = False

            if core.users.login_status == UserStatus.AWAY:
                core.users.set_away_mode(False)

        # Reset away timer
        self.remove_away_timer()
        self.create_away_timer()

    def create_away_timer(self):

        if sdidle.AVAILABLE:
            # On Windows, the idle time of the whole computer decides (see _sd_check_idle)
            self._sd_start_idle_check()
            return

        if core.users.login_status != UserStatus.ONLINE:
            return

        away_interval = config.sections["server"]["autoaway"]

        if away_interval > 0:
            self.away_timer_id = events.schedule(delay=(60 * away_interval), callback=self.set_auto_away)

    def remove_away_timer(self):
        events.cancel_scheduled(self.away_timer_id)

    def _sd_start_idle_check(self):
        """Every 5 s, look at the idle time of the whole computer and whether Windows is locked. Nicotine+ only
        counted clicks and keys inside this window, so from the tray you were always away."""

        if self.sd_idle_timer_id is None:
            self.sd_idle_timer_id = events.schedule(delay=5, callback=self._sd_check_idle, repeat=True)

    def _sd_check_idle(self):

        status = core.users.login_status

        if status == UserStatus.OFFLINE:
            return

        action = sdidle.decide(
            is_online=(status == UserStatus.ONLINE),
            # "Away" chosen by hand (saved in the config) is never undone by the computer
            is_auto_away=(self.auto_away and not config.sections["server"]["away"]),
            away_minutes=config.sections["server"]["autoaway"],
            idle_seconds=sdidle.get_idle_seconds(), locked=sdidle.is_session_locked()
        )

        if action == "away":
            self.set_auto_away(True)

        elif action == "back":
            self.set_auto_away(False)

    def on_cancel_auto_away(self, *_args):

        current_time = time.monotonic()

        if (current_time - self.away_cooldown_time) >= 5:
            self.set_auto_away(False)
            self.away_cooldown_time = current_time

    # User Actions #

    def on_add_buddy(self, entry, *_args):
        self.buddies.on_add_buddy(entry)

    # Log Pane #

    def create_log_context_menu(self):

        self.popup_menu_log_categories = PopupMenu(self.application)
        self.popup_menu_log_categories.add_items(
            ("$" + _("Downloads"), "app.log-downloads"),
            ("$" + _("Uploads"), "app.log-uploads"),
            ("$" + _("Search"), "app.log-searches"),
            ("$" + _("Chat"), "app.log-chat"),
            ("", None),
            ("$" + _("[Debug] [SLOW] Connections"), "app.log-connections"),
            ("$" + _("[Debug] [SLOW] Messages"), "app.log-messages"),
            ("$" + _("[Debug] [SLOW] Transfers"), "app.log-transfers"),
            ("$" + _("[Debug] Miscellaneous"), "app.log-miscellaneous"),
        )

        self.popup_menu_log_view = PopupMenu(self.application, self.log_view.widget, self.on_popup_menu_log)
        self.popup_menu_log_view.add_items(
            ("#" + _("_Find…"), self.on_find_log_window),
            ("", None),
            ("#" + _("_Copy"), self.log_view.on_copy_text),
            ("#" + _("Copy _All"), self.log_view.on_copy_all_text),
            ("", None)
        )
        if not self.application.isolated_mode:
            self.popup_menu_log_view.add_items(
                ("#" + _("View _Debug Logs"), self.on_view_debug_logs),
                ("#" + _("View _Transfer Logs"), self.on_view_transfer_logs),
                ("", None)
            )
        self.popup_menu_log_view.add_items(
            (">" + _("_Log Categories"), self.popup_menu_log_categories),
            ("", None),
            ("#" + _("Clear Log View"), self.on_clear_log_view)
        )

    def log_callback(self, timestamp_format, msg, title, level):
        events.invoke_main_thread(self.update_log, timestamp_format, msg, title, level)

    def update_completions(self, completions):
        self.message_entry.set_completions(completions)

    def update_log(self, timestamp_format, msg, title, level):

        if title:
            MessageDialog(application=self.application, title=title, message=msg, selectable=True).present()

        # Keep verbose debug messages out of statusbar to make it more useful
        if level not in {"transfer", "connection", "message", "miscellaneous", "command"}:
            self.set_status_text(msg)

        self.log_view.add_line(msg, timestamp_format=timestamp_format)

    def on_popup_menu_log(self, menu, _textview):
        menu.actions[_("_Copy")].set_enabled(self.log_view.get_has_selection())

    def on_find_log_window(self, *_args):
        self.log_search_bar.set_visible(True)

    @staticmethod
    def on_view_debug_logs(*_args):
        open_folder_path(log.debug_folder_path, create_folder=True)

    @staticmethod
    def on_view_transfer_logs(*_args):
        open_folder_path(log.transfer_folder_path, create_folder=True)

    def on_clear_log_view(self, *_args):
        self.log_view.on_clear_all_text()
        self.set_status_text("")

    def on_show_log_pane(self, action, state):

        action.set_state(state)
        visible = state.get_boolean()
        self.log_view.auto_scroll = visible

        if visible:
            self.log_view.scroll_bottom()

        config.sections["logging"]["logcollapsed"] = not visible

    # Status Bar #

    def set_status_text(self, msg):

        # Hide widget to keep tooltips for other widgets visible
        self.status_label.set_visible(False)
        self.status_label.set_text(msg)
        self.status_label.set_tooltip_text(msg)
        self.status_label.set_visible(True)

    def set_connection_stats(self, total_conns=0, **_kwargs):

        total_conns_text = repr(total_conns)

        if self.connections_label.get_text() != total_conns_text:
            self.connections_label.set_text(total_conns_text)

    def shares_scanning(self, folder_count=None):

        if self.sd_chrome is not None:
            self.sd_chrome.scan_failed_button.set_visible(False)

        self.scan_progress_stack.set_visible(True)

        if folder_count is not None:
            if self.scan_progress_stack.get_visible_child() != self.scan_progress_button:
                # Hide widget to keep tooltips for other widgets visible
                self.scan_progress_container.set_visible(False)
                self.scan_progress_container.set_tooltip_text(_("Scanning Shares"))
                self.scan_progress_container.set_visible(True)

                self.scan_progress_stack.set_visible_child(self.scan_progress_button)

            self.scan_progress_label.set_label(
                _("Scanned Folders: %s") % humanize(folder_count))
            return

        label = _("Preparing Shares")

        remove_css_class(self.scan_progress_container, "error")
        add_css_class(self.scan_progress_container, "dim-label")

        # Hide widget to keep tooltips for other widgets visible
        self.scan_progress_container.set_visible(False)

        self.scan_progress_error_icon.set_visible(False)
        self.scan_progress_label.set_label(label)
        self.scan_progress_container.set_tooltip_text(label)
        self.scan_progress_stack.set_visible_child(self.scan_progress_spinner)
        self.scan_progress_spinner.start()

        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member
        self.scan_progress_button_icon.set_from_icon_name("media-playback-stop-symbolic", *icon_args)
        self.scan_progress_button.set_action_name("app.stop-scanner")
        self.scan_progress_button.set_tooltip_text(_("Stop Scanning"))

        self.scan_progress_container.set_visible(True)

    def shares_ready(self, successful):

        self.scan_progress_container.set_visible(not successful)
        self.scan_progress_spinner.stop()

        if self.sd_chrome is not None:
            self.sd_chrome.scan_failed_button.set_visible(False)

        if successful:
            return

        label = _("Rescan Failed")

        remove_css_class(self.scan_progress_container, "dim-label")
        add_css_class(self.scan_progress_container, "error")

        # Hide widget to keep tooltips for other widgets visible
        self.scan_progress_container.set_visible(False)

        self.scan_progress_error_icon.set_visible(True)
        self.scan_progress_label.set_label(label)
        self.scan_progress_container.set_tooltip_text(label)
        self.scan_progress_stack.set_visible_child(self.scan_progress_button)

        icon_args = (Gtk.IconSize.BUTTON,) if GTK_API_VERSION == 3 else ()  # pylint: disable=no-member
        self.scan_progress_button_icon.set_from_icon_name("view-refresh-symbolic", *icon_args)
        self.scan_progress_button.set_action_name("app.rescan-shares")
        self.scan_progress_button.set_tooltip_text(_("Retry"))

        if self.sd_chrome is not None:
            # One state, told in one place. The status bar says it and takes you to Shared folders, where a red dot
            # shows, with the reason and Try again
            self.sd_chrome.scan_failed_button.set_visible(True)
            return

        self.scan_progress_container.set_visible(True)

    def on_toggle_status(self, *_args):

        self.user_status_button.set_active(False)

        if core.uploads.pending_shutdown:
            core.uploads.cancel_shutdown()
            return

        # Connected opens the status menu, with the same choices as the avatar's, instead of setting you as away with
        # one click
        self.sd_chrome.show_status_menu(self.user_status_button)

    # Exit #

    def on_close_window_request(self, *_args):

        ui_config = config.sections["ui"]

        if self.application.can_stay_in_tray():
            # "When you close the window, stay in the tray"
            self.hide()
            self._tell_about_tray()

        elif not ui_config["exitdialog"] or not (ui_config["trayicon"] or core.uploads.has_active_uploads()):
            # You turned that off, and nobody is halfway through a download. With it on but without a tray, as in some
            # Linux desktops, closing asks first
            core.quit()

        else:
            core.confirm_quit()

        return True

    TRAY_TIP = "closed-to-tray"

    def _tell_about_tray(self):
        """The first time, so that nobody thinks it's closed."""

        if was_seen(self.TRAY_TIP) or config.sections["notifications"].get("sd_dnd"):
            # With Do Not Disturb it wouldn't show: it waits for the next time
            return

        mark_as_seen(self.TRAY_TIP)
        core.notifications.show_notification(
            _("It keeps sharing and downloading from the tray, next to the clock. To close it, right-click its icon."),
            title=_("Digsikah is still open"), target=make_target("downloads"),
            high_priority=True)  # otherwise Windows drops it when it can't show it right away

    def on_quit(self, *_args):
        self.save_window_state()

    def hide(self):

        if not self.is_visible():
            return

        # Close any visible dialogs
        for dialog in reversed(Window.active_dialogs):
            dialog.close()

        # Save config, in case application is killed later
        config.write_configuration()

        # Hide window
        if sys.platform == "darwin":
            # macOS-specific way to hide the application, to ensure it is restored when clicking the dock icon
            self.hide_window_button.set_action_name("gtkinternal.hide")
            self.hide_window_button.emit("clicked")
            return

        # Workaround for GTK issue where window size is wrong after restoring minimized window
        if GTK_API_VERSION >= 4 and sys.platform == "win32" and self.widget.is_suspended():
            if self.sd_minimize_animation is not None:
                # It's about to be hidden: it doesn't come back from the taskbar for that
                self.sd_minimize_animation.is_paused = True

            self.widget.unminimize()

            if self.sd_minimize_animation is not None:
                self.sd_minimize_animation.is_paused = False

        super().hide()

    def destroy(self):

        if self.sd_chrome is not None and self.sd_chrome.status_popover is not None:
            self.sd_chrome.status_popover.unparent()

        for tab in self.tabs.values():
            tab.destroy()

        self.notebook.destroy()
        self.log_search_bar.destroy()
        self.log_view.destroy()
        self.message_entry.destroy()
        self.popup_menu_log_view.destroy()
        self.popup_menu_log_categories.destroy()

        self.widget.disconnect(self.window_active_handler)
        self.widget.disconnect(self.window_visible_handler)

        super().destroy()
