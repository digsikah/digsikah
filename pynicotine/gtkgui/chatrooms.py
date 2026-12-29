# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2016 Mutnick <muhing@yahoo.com>
# SPDX-FileCopyrightText: 2008-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2007 gallows <g4ll0ws@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

import random
import time

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.popovers.commandhelp import CommandHelp
from pynicotine.gtkgui.popovers.roomwall import RoomWall
from pynicotine.gtkgui.widgets import ui
from pynicotine.gtkgui.widgets.combobox import ComboBox
from pynicotine.gtkgui.widgets.iconnotebook import IconNotebook
from pynicotine.gtkgui.widgets.dialogs import EntryDialog
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.textentry import MessageEntry
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.textentry import TextSearchBar
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.textview import TextView
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui.widgets.theme import USER_STATUS_ICON_NAMES
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.treeview import TreeView
from pynicotine.i18n import elide_before_name
from pynicotine.logfacility import log
from pynicotine.sddates import format_clock
from pynicotine.sdfind import strip_accents
from pynicotine.slskmessages import MentionType
from pynicotine.slskmessages import MessageType
from pynicotine.slskmessages import RoomType
from pynicotine.slskmessages import UserStats
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize
from pynicotine.utils import human_speed

# The column on the right while it shows someone's Profile or Folders


class ChatRooms(IconNotebook):

    def __init__(self, window):

        super().__init__(
            window,
            parent=window.chatrooms_content,
            parent_page=window.chatrooms_page,
            switch_page_callback=self.on_switch_chat,
            reorder_page_callback=self.on_reordered_page
        )

        self.page = window.chatrooms_page
        self.page.id = "chatrooms"
        self.toolbar = window.chatrooms_toolbar
        self.toolbar_start_content = window.chatrooms_title
        self.toolbar_end_content = window.chatrooms_end
        self.toolbar_default_widget = window.chatrooms_entry

        self.message_entry = MessageEntry(
            self.window.application,
            command_callback=core.pluginhandler.trigger_chatroom_command_event,
            send_message_callback=core.chatrooms.send_message,
            enable_spell_check=config.sections["ui"]["spellcheck"],
            enable_tab_completion=config.sections["words"]["tab"],
            enable_completion_popup=config.sections["words"]["dropdown"],
            min_completion_key_length=config.sections["words"]["characters"]
        )
        self.command_help = None
        self.room_wall = None
        self.highlighted_rooms = {}

        self.join_room_combobox = ComboBox(
            container=window.chatrooms_entry_container, has_entry=True, has_dropdown=False,
            entry=window.chatrooms_entry, visible=True
        )
        window.chatrooms_entry.set_max_length(core.chatrooms.ROOM_NAME_MAX_LENGTH)

        if GTK_API_VERSION >= 4:
            window.chatrooms_paned.set_resize_start_child(True)
        else:
            window.chatrooms_paned.child_set_property(window.chatrooms_container, "resize", True)

        for event_name, callback in (
            ("add-room-member", self.add_room_member),
            ("add-room-operator", self.add_room_operator),
            ("ban-user", self.update_ban),
            ("clear-room-messages", self.clear_room_messages),
            ("echo-room-message", self.echo_room_message),
            ("global-room-message", self.global_room_message),
            ("ignore-user", self.ignore_user),
            ("ignore-user-ip", self.ignore_user),
            ("join-room", self.join_room),
            ("leave-room", self.leave_room),
            ("peer-address", self.peer_address),
            ("quit", self.quit),
            ("remove-room", self.remove_room),
            ("remove-room-member", self.remove_room_member),
            ("remove-room-operator", self.remove_room_operator),
            ("room-membership-granted", self.room_membership_granted),
            ("room-membership-revoked", self.room_membership_revoked),
            ("room-operatorship-granted", self.room_operatorship_granted),
            ("room-operatorship-revoked", self.room_operatorship_revoked),
            ("room-ticker-added", self.room_ticker_added),
            ("room-ticker-removed", self.room_ticker_removed),
            ("room-completions", self.update_completions),
            ("room-list", self.room_list),
            ("say-chat-room", self.say_chat_room),
            ("server-disconnect", self.server_disconnect),
            ("show-room", self.show_room),
            ("start", self.start),
            ("unban-user", self.update_ban),
            ("unignore-user", self.unignore_user),
            ("unignore-user-ip", self.unignore_user),
            ("user-country", self.user_country),
            ("user-joined-room", self.user_joined_room),
            ("user-left-room", self.user_left_room),
            ("user-stats", self.user_stats),
            ("user-status", self.user_status)
        ):
            events.connect(event_name, callback)

        self.freeze()

    def start(self):
        self.unfreeze()

    def quit(self):
        self.freeze()

    def destroy(self):

        self.message_entry.destroy()
        self.join_room_combobox.destroy()

        if self.command_help is not None:
            self.command_help.destroy()

        if self.room_wall is not None:
            self.room_wall.destroy()

        super().destroy()

    def on_focus(self, *_args):

        if self.window.current_page_id != self.window.chatrooms_page.id:
            return True

        if self.get_n_pages():
            return True

        # Hidden while the list of rooms has its own field: with the focus in it, no key worked until the next click
        if self.window.chatrooms_entry.is_sensitive() and self.window.chatrooms_entry.get_mapped():
            self.window.chatrooms_entry.grab_focus()
            return True

        return False

    def sd_leave_subview(self, stay=False):
        """Out of the profile or folders of someone in the room; in a narrow window, then to the list of rooms."""

        page = self.get_current_page()

        for room in self.pages.values():
            if room.container == page and room.sd_member_view is not None and room.sd_member_view.widget.get_mapped():
                room.sd_show_room_view(None)
                return True

        return self.window.sd_chrome.chat_sidebar.leave_subview(stay)

    def on_remove_all_pages(self, *_args):
        core.chatrooms.remove_all_rooms()

    def on_restore_removed_page(self, page_args):
        room_name, is_private = page_args
        core.chatrooms.show_room(room_name, is_private=is_private)

    def on_reordered_page(self, *_args):

        room_tab_order = {}

        # Find position of opened auto-joined rooms
        for room_name, room_page in self.pages.items():
            room_position = self.page_num(room_page.container)
            room_tab_order[room_position] = room_name

        config.sections["server"]["autojoin"] = [room for room_index, room in sorted(room_tab_order.items())]

    def on_switch_chat(self, _notebook, page, _page_num):

        if self.window.current_page_id != self.window.chatrooms_page.id:
            return

        for room_name, tab in self.pages.items():
            if tab.container != page:
                continue

            joined_room = core.chatrooms.joined_rooms.get(room_name)

            self.message_entry.set_parent(tab.message_entry_container, tab.chat_view, room_name)
            self.message_entry.set_sensitive(joined_room is not None and joined_room.users)
            tab.toggle_chat_buttons()
            tab.update_room_user_completions()

            if self.command_help is None:
                self.command_help = CommandHelp(window=self.window, interface="chatroom")

            if self.room_wall is None:
                self.room_wall = RoomWall(window=self.window)

            self.command_help.set_menu_button(tab.help_button)
            self.room_wall.set_menu_button(tab.room_wall_button)
            self.room_wall.room_name = room_name

            if not tab.loaded:
                tab.load()

            break

    def on_create_room_response(self, dialog, _response_id, room_name):
        private = dialog.get_option_value()
        core.chatrooms.show_room(room_name, private)

    def on_create_room(self, *_args):

        room_name = self.window.chatrooms_entry.get_text().strip()

        if not room_name:
            return

        if (core.users.login_status != UserStatus.OFFLINE
                and room_name not in core.chatrooms.server_rooms and room_name not in core.chatrooms.private_rooms):
            room_name = core.chatrooms.sanitize_room_name(room_name)
            OptionDialog(
                application=self.window.application,
                title=_("Create New Room?"),
                message=_('Do you really want to create a new room "%s"?') % room_name,
                option_label=_("Make room private"),
                buttons=[
                    ("cancel", _("_Cancel")),
                    ("ok", _("Cre_ate"))
                ],
                callback=self.on_create_room_response,
                callback_data=room_name
            ).present()
        else:
            core.chatrooms.show_room(room_name)

        self.window.chatrooms_entry.set_text("")

    def clear_room_messages(self, room_name):

        page = self.pages.get(room_name)

        if page is not None:
            page.chat_view.clear()
            page.activity_view.clear()

    def clear_notifications(self):

        if self.window.current_page_id != self.window.chatrooms_page.id:
            return

        page = self.get_current_page()

        if page is not None and self.is_page_on_screen(page):
            self.remove_tab_changed(page)

    def is_page_on_screen(self, page):
        """With the window in the tray or behind another one, nobody is reading the room."""
        return super().is_page_on_screen(page) and self.window.is_active()

    def _remove_unread_page(self, page):
        """The tray icon and the window title forget a mention together with the dot of its room."""

        super()._remove_unread_page(page)

        for room_name, tab in self.pages.items():
            if tab.container == page:
                self.unhighlight_room(room_name)
                break

    def show_room(self, room_name, is_private=False, switch_page=True, remembered=False):

        if room_name not in self.pages:
            is_global = (room_name == core.chatrooms.GLOBAL_ROOM_NAME)
            tab_position = 0 if is_global and not remembered else -1
            self.pages[room_name] = tab = ChatRoom(self, room_name, is_private=is_private, is_global=is_global)

            self.insert_page(
                tab.container, room_name, focus_callback=tab.on_focus, close_callback=tab.on_leave_room,
                position=tab_position
            )
            tab.set_label(self.get_tab_label_inner(tab.container))

            if not is_global:
                combobox = self.window.search.room_search_combobox
                combobox.append(room_name)

        if switch_page:
            self.set_current_page(self.pages[room_name].container)
            self.window.change_main_page(self.window.chatrooms_page)

    def remove_room(self, room_name):

        page = self.pages.get(room_name)

        if page is None:
            return

        if page.container == self.get_current_page():
            self.message_entry.set_parent(None)

            if self.command_help is not None:
                self.command_help.set_menu_button(None)

            if self.room_wall is not None:
                self.room_wall.set_menu_button(None)
                self.room_wall.room_name = None

        page.clear()
        self.remove_page(page.container, page_args=(room_name, page.is_private))
        del self.pages[room_name]
        page.destroy()

        self.message_entry.clear_unsent_message(room_name)

        if room_name != core.chatrooms.GLOBAL_ROOM_NAME:
            combobox = self.window.search.room_search_combobox
            combobox.remove_id(room_name)

    def highlight_room(self, room_name, username, mention_type, mention_keyword, source_room_name=None):
        """room_name: the room whose page has the message. source_room_name: where it was written, if it's another one
        (the feed of all public rooms)."""

        if not room_name:
            return

        self.highlighted_rooms[room_name] = (source_room_name or room_name, username, mention_type, mention_keyword)
        self.window.update_title()
        self.window.application.tray_icon.update()

    def unhighlight_room(self, room_name):

        if room_name not in self.highlighted_rooms:
            return

        del self.highlighted_rooms[room_name]
        self.window.update_title()
        self.window.application.tray_icon.update()

    def join_room(self, msg):

        room_name = msg.room_name
        page = self.pages.get(room_name)
        self.join_room_combobox.append(room_name)

        if page is None:
            return

        page.join_room(msg)
        self.window.sd_chrome.chat_sidebar.update_joined_rooms()

        if page.container == self.get_current_page():
            self.message_entry.set_sensitive(True)
            page.on_focus()

    def leave_room(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.leave_room()

    def ignore_user(self, username, *_args):
        for page in self.pages.values():
            page.ignore_user(username)

    def update_ban(self, username, *_args):
        for page in self.pages.values():
            page.sd_update_ban(username)

    def unignore_user(self, username, *_args):
        for page in self.pages.values():
            page.unignore_user(username)

    def peer_address(self, msg):
        for page in self.pages.values():
            page.peer_address(msg)

    def user_stats(self, msg):
        for page in self.pages.values():
            page.user_stats(msg)

    def user_status(self, msg):
        for page in self.pages.values():
            page.user_status(msg)

    def user_country(self, username, country):
        for page in self.pages.values():
            page.user_country(username, country)

    def user_joined_room(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.user_joined_room(msg)

    def user_left_room(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.user_left_room(msg)

    def room_list(self, msg):

        self.join_room_combobox.freeze()
        self.join_room_combobox.clear()

        for rooms in (msg.rooms, msg.rooms_owner, msg.rooms_member):
            for room_stats in rooms:
                self.join_room_combobox.append(room_stats.name)

        self.join_room_combobox.unfreeze()

    def echo_room_message(self, room_name, text, message_type):

        page = self.pages.get(room_name)

        if page is not None:
            page.echo_room_message(text, message_type)

    def say_chat_room(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.say_chat_room(msg)

    def global_room_message(self, msg):

        page = self.pages.get(core.chatrooms.GLOBAL_ROOM_NAME)

        if page is not None:
            page.global_room_message(msg)

    def room_membership_granted(self, msg):
        self.join_room_combobox.append(msg.room_name)

    def room_operatorship_granted(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.room_operatorship_granted()

    def add_room_operator(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.add_room_operator(msg)

    def add_room_member(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.add_room_member(msg)

    def room_membership_revoked(self, msg):

        self.join_room_combobox.remove_id(msg.room_name)
        page = self.pages.get(msg.room_name)

        if page is not None:
            page.sd_set_revoked()

    def room_operatorship_revoked(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.room_operatorship_revoked()

    def remove_room_member(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.remove_room_member(msg)

    def remove_room_operator(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.remove_room_operator(msg)

    def room_ticker_added(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.room_ticker_added(msg)

    def room_ticker_removed(self, msg):

        page = self.pages.get(msg.room_name)

        if page is not None:
            page.room_ticker_removed(msg)

    def update_completions(self, completions):

        page = self.get_current_page()

        self.message_entry.set_tab_completion_enabled(config.sections["words"]["tab"])
        self.message_entry.set_completion_popup_enabled(
            config.sections["words"]["dropdown"], config.sections["words"]["characters"]
        )

        for tab in self.pages.values():
            if tab.container == page:
                tab.update_completions(completions)
                break

    def update_widgets(self):

        self.message_entry.set_spell_check_enabled(config.sections["ui"]["spellcheck"])

        for tab in self.pages.values():
            tab.toggle_chat_buttons()
            tab.update_tags()

    def server_disconnect(self, *_args):

        self.message_entry.set_sensitive(False)

        for page in self.pages.values():
            page.server_disconnect()


class ChatRoom:

    def __init__(self, chatrooms, room_name, is_private, is_global):

        (
            self.activity_container,
            self.activity_search_bar,
            self.activity_view_container,
            self.add_room_member_button,
            self.chat_container,
            self.chat_paned,
            self.chat_search_bar,
            self.chat_view_container,
            self.container,
            self.help_button,
            self.log_toggle,
            self.message_entry_container,
            self.message_entry_row,
            self.room_wall_button,
            self.room_wall_label,
            self.user_list_button,
            self.users_container,
            self.users_description_label,
            self.users_label,
            self.users_list_container
        ) = ui.load(scope=self, path="chatrooms.ui")

        self.chatrooms = chatrooms
        self.window = chatrooms.window
        self.room_name = room_name
        self.is_private = is_private
        self.is_global = is_global

        if GTK_API_VERSION >= 4:
            self.chat_paned.set_shrink_end_child(False)

            inner_button = next(iter(self.room_wall_button))
            self.room_wall_button.set_has_frame(False)
            self.room_wall_label.set_mnemonic_widget(inner_button)
        else:
            self.chat_paned.child_set_property(self.chat_container, "shrink", False)

        self.loaded = False
        self.unread_room_wall_users = set()

        self.activity_view = TextView(
            self.activity_view_container, parse_urls=False, editable=False,
            horizontal_margin=10, vertical_margin=5, pixels_below_lines=2
        )
        # Event Text Search
        self.activity_search_bar = TextSearchBar(
            self.activity_view.widget, self.activity_search_bar,
            placeholder_text=_("Search activity log…")
        )

        if SOULDIGGER_THEME_ENABLED and not is_global:
            # A room is shown as a private chat, with each person's picture and name (the feed of all public rooms keeps
            # its rows: there each line says its room)
            from pynicotine.gtkgui.widgets.sdbubbles import BubbleChatView  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.sdbubbles import BubbleSearchBar  # pylint: disable=import-outside-toplevel

            self.chat_view = BubbleChatView(
                self.chat_view_container, message_entry=self.chatrooms.message_entry,
                username_event=self.username_event
            )
            self.chat_search_bar = BubbleSearchBar(
                self.chat_view, self.chat_search_bar,
                controller_widget=self.chat_container, focus_widget=self.chatrooms.message_entry,
                placeholder_text=_("Search chat log…")
            )
        else:
            self.chat_view = ChatView(
                self.chat_view_container, message_entry=self.chatrooms.message_entry, editable=False,
                horizontal_margin=10, vertical_margin=5, pixels_below_lines=2,
                status_users=core.chatrooms.joined_rooms[room_name].users,
                room_name_event=(self.room_name_event if is_global else None),
                username_event=self.username_event
            )

            # Chat Text Search
            self.chat_search_bar = TextSearchBar(
                self.chat_view.widget, self.chat_search_bar,
                controller_widget=self.chat_container, focus_widget=self.chatrooms.message_entry,
                placeholder_text=_("Search chat log…")
            )

        self.user_list_button.connect("toggled", self.on_toggle_user_list_visibility)
        self.user_list_button.set_active(config.sections["chatrooms"]["user_list_visible"])

        self.log_toggle.set_active(room_name in config.sections["logging"]["rooms"])
        self.toggle_chat_buttons()

        if GTK_API_VERSION >= 4:
            inner_button = next(iter(self.help_button))
            add_css_class(widget=inner_button, css_class="image-button")

            room_wall_button = next(iter(self.room_wall_button))
        else:
            room_wall_button = self.room_wall_button

        room_wall_button.connect("toggled", self.on_show_room_wall)

        self.sd_header_count = None
        self.sd_shared_text = ""       # "Sharing 11,212,000 files", as it was last counted
        self.sd_header_picture = None
        self.sd_people_header = None
        self.sd_filter = None  # None (everyone), "known", "followed" or a country code
        self.sd_hidden_rows = {}       # username: row values, for the people the filter leaves out
        self.sd_filter_dropdown = None
        self.sd_room_view = "people"
        self.sd_title_views = self.sd_resources = self.sd_member_view = None
        self.sd_say_hello_button = None
        self.sd_people_widgets = []
        self.sd_exchanged = (0, {})    # when it was read, and what you've exchanged with each person

        if SOULDIGGER_THEME_ENABLED:
            self._sd_arrange()

        self.users_list_view = TreeView(
            self.window, parent=self.users_list_container, name="chat_room", secondary_name=room_name,
            persistent_sort=True, persistent_widths=False, activate_row_callback=self.on_row_activated,
            columns={
                # Visible columns
                "status": {
                    "column_type": "icon",
                    "title": _("Status"),
                    "width": 25,
                    "hide_header": True,
                    "sensitive_column": "is_unignored_data"
                },
                "country": {
                    "column_type": "icon",
                    "title": _("Country"),
                    "width": 32,
                    "hide_header": True,
                    "sort_column": "country_name_data",
                    "sensitive_column": "is_unignored_data"
                },
                "user": {
                    "column_type": "text",
                    "title": _("User"),
                    "width": 110,
                    "expand_column": True,
                    "iterator_key": True,
                    "default_sort_type": "ascending",
                    "text_underline_column": "username_underline_data",
                    "text_weight_column": "username_weight_data",
                    "sensitive_column": "is_unignored_data",
                    "tooltip_callback": self.on_username_tooltip
                },
                # Hidden: the filter and the chips read it, the list shows the flag
                "country_code": {"data_type": GObject.TYPE_STRING},
                "speed": {
                    "column_type": "number",
                    "title": _("Speed"),
                    "width": 136,
                    "sort_column": "speed_data",
                    "sensitive_column": "is_unignored_data"
                },
                "files": {
                    "column_type": "number",
                    "title": _("Files"),
                    "width": 96,
                    "sort_column": "files_data",
                    "expand_column": True,
                    "sensitive_column": "is_unignored_data",
                    "tooltip_callback": self.on_files_tooltip
                },

                # Hidden data columns
                "speed_data": {"data_type": GObject.TYPE_UINT},
                "files_data": {"data_type": GObject.TYPE_UINT},
                "folders_data": {"data_type": GObject.TYPE_UINT},
                "username_weight_data": {"data_type": Pango.Weight},
                "username_underline_data": {"data_type": Pango.Underline},
                "is_unignored_data": {"data_type": GObject.TYPE_BOOLEAN},
                "country_name_data": {"data_type": GObject.TYPE_STRING}
            }
        )

        if self.sd_header_count is not None:
            self._sd_arrange_people()

        self.popup_menu_user_chat = UserPopupMenu(
            self.window.application, parent=self.chat_view.widget, connect_events=False,
            tab_name="chatrooms"
        )
        self.popup_menu_user_list = UserPopupMenu(
            self.window.application, parent=self.users_list_view.widget,
            callback=self.on_popup_menu_user, tab_name="chatrooms"
        )

        self.popup_menu_activity_view = PopupMenu(self.window.application, self.activity_view.widget,
                                                  self.on_popup_menu_log)
        self.popup_menu_activity_view.add_items(
            ("#" + _("Find…"), self.on_find_activity_log),
            ("", None),
            ("#" + _("Copy"), self.activity_view.on_copy_text),
            ("#" + _("Copy All"), self.activity_view.on_copy_all_text),
            ("", None),
            ("#" + _("Clear Activity View"), self.activity_view.on_clear_all_text)
        )

        self.popup_menu_chat_view = PopupMenu(self.window.application, self.chat_view.widget, self.on_popup_menu_chat)
        self.popup_menu_chat_view.add_items(
            ("#" + _("Reply"), self.on_reply_message),
            ("", None),
            ("#" + _("Find…"), self.on_find_room_log),
            ("", None),
            ("#" + _("Copy"), self.chat_view.on_copy_text),
            ("#" + _("Copy Link"), self.chat_view.on_copy_link),
            ("#" + _("Copy All"), self.chat_view.on_copy_all_text),
            ("", None)
        )
        if not self.window.application.isolated_mode:
            self.popup_menu_chat_view.add_items(
                ("#" + _("View Room Log"), self.on_view_room_log)
            )
        self.popup_menu_chat_view.add_items(
            ("#" + _("Delete Room Log…"), self.on_delete_room_log),
            ("", None),
            ("#" + _("Clear Message View"), self.chat_view.on_clear_all_text)
        )

        self.tab_menu = PopupMenu(self.window.application)
        self.tab_menu.add_items(
            ("#" + _("_Leave Room"), self.on_leave_room)
        )

        self.popup_menus = (
            self.popup_menu_user_chat, self.popup_menu_user_list,
            self.popup_menu_activity_view, self.popup_menu_chat_view, self.tab_menu
        )

        self.setup_public_feed()
        self.prepend_old_messages()

    def load(self):
        idle_add(self.read_room_logs_finished)
        self.loaded = True

    def clear(self):

        self.activity_view.clear()
        self.chat_view.clear()
        self.users_list_view.clear()
        self.sd_hidden_rows.clear()

    def destroy(self):

        for menu in self.popup_menus:
            menu.destroy()

        for hint in getattr(self.chatrooms, "sd_room_hints", ())[:]:
            if hint.is_ancestor(self.container):
                self.chatrooms.sd_room_hints.remove(hint)

        # Out of the page, with the log of who comes and goes: nobody else takes it apart
        release_page(self.chat_paned)

        self.unread_room_wall_users.clear()
        self.activity_view.destroy()
        self.chat_view.destroy()
        self.users_list_view.destroy()
        self.__dict__.clear()

    def set_label(self, label):
        self.tab_menu.set_parent(label)

    def setup_public_feed(self):

        if not self.is_global:
            return

        for widget in (self.activity_container, self.message_entry_container, self.help_button, self.user_list_button):
            widget.set_visible(False)

        self.message_entry_row.set_halign(Gtk.Align.END)

    def add_user(self, username, stats=None):

        if stats is None:
            stats = UserStats(username=username)

        status = stats.status or UserStatus.OFFLINE
        status_icon_name = self._sd_get_status_icon(username, status)
        flag_icon_name = get_flag_icon_name(stats.country_code)
        upload_speed = stats.upload_speed or 0
        num_files = stats.num_files or 0
        num_folders = stats.num_folders or 0
        h_num_files = humanize(num_files)
        weight = Pango.Weight.NORMAL
        underline = Pango.Underline.NONE
        is_unignored = not self._sd_is_dimmed(username)
        private_room = core.chatrooms.private_rooms.get(self.room_name)

        if private_room is not None:
            if username == private_room.owner:
                weight = Pango.Weight.BOLD
                underline = Pango.Underline.SINGLE

            elif username in private_room.operators:
                weight = Pango.Weight.BOLD
                underline = Pango.Underline.NONE

        values = [
            status_icon_name,
            flag_icon_name,
            username,
            stats.country_code or "",
            human_speed(upload_speed) if upload_speed > 0 else "",
            h_num_files,
            upload_speed,
            num_files,
            num_folders,
            weight,
            underline,
            is_unignored,
            self._sd_get_country_sort_key(stats.country_code)
        ]
        self.sd_hidden_rows.pop(username, None)

        if self.sd_filter is not None and not self._sd_matches_filter(username, values[3]):
            # Left out by the country or People you follow filter, until it changes
            self.sd_hidden_rows[username] = values
            return

        self.users_list_view.add_row(values, select_row=False)

    def _sd_set_hidden_values(self, username, column_ids, values):
        """The same change as in a row of the list, for someone the filter leaves out."""

        hidden_values = self.sd_hidden_rows.get(username)

        if hidden_values is None:
            return

        indexes = self.users_list_view._column_ids  # pylint: disable=protected-access

        for column_id, value in zip(column_ids, values):
            hidden_values[indexes[column_id]] = value

    def read_room_logs_finished(self):

        if not hasattr(self, "chat_view"):
            # Tab was closed
            return

        self.activity_view.scroll_bottom()
        self.chat_view.scroll_bottom()

        self.activity_view.auto_scroll = self.chat_view.auto_scroll = True

    def prepend_old_messages(self):

        log_lines = log.read_log(
            folder_path=log.room_folder_path,
            basename=self.room_name,
            num_lines=config.sections["logging"]["readroomlines"]
        )

        if not log_lines:
            return

        self.chat_view.prepend_log_lines(log_lines, login_username=config.sections["server"]["login"])

    def populate_room_users(self, joined_users):

        # Temporarily disable sorting for increased performance
        self.users_list_view.freeze()

        for stats in joined_users:
            username = stats.username
            iterator = self.users_list_view.iterators.get(username)

            if iterator is not None:
                self.users_list_view.remove_row(iterator)

            self.add_user(username, stats)

        private_room = core.chatrooms.private_rooms.get(self.room_name)

        # List private room members who are offline/not currently joined
        if private_room is not None:
            owner = private_room.owner

            for username in private_room.members:
                if username not in self.users_list_view.iterators and username not in self.sd_hidden_rows:
                    self.add_user(username)

            if owner and owner not in self.users_list_view.iterators and owner not in self.sd_hidden_rows:
                self.add_user(owner)

        self.users_list_view.unfreeze()

        # Update user count
        self.update_user_count()

        # Update all username tags in chat log
        self.chat_view.update_user_tags()

        # Add room users to completion list
        if self.chatrooms.get_current_page() == self.container:
            self.update_room_user_completions()

    def populate_user_menu(self, username, menu):
        menu.set_user(username)
        menu.toggle_user_items()

    def get_selected_username(self):

        for iterator in self.users_list_view.get_selected_rows():
            return self.users_list_view.get_row_value(iterator, "user")

        return None

    def on_username_tooltip(self, treeview, iterator):

        username = treeview.get_row_value(iterator, "user")
        username_underline = treeview.get_row_value(iterator, "username_underline_data")

        if username_underline != Pango.Underline.NONE:
            return _("%(username)s (%(role)s)") % {"username": username, "role": _("Room Owner")}

        username_weight = treeview.get_row_value(iterator, "username_weight_data")

        if username_weight != Pango.Weight.NORMAL:
            return _("%(username)s (%(role)s)") % {"username": username, "role": _("Room Operator")}

        from pynicotine.gtkgui.sdusers import get_ban_tooltip  # pylint: disable=import-outside-toplevel

        reason = get_ban_tooltip(username) or (None if self.is_global else self._sd_get_known_reason(username))
        return f"{username}\n{reason}" if reason else username

    def on_row_activated(self, _list_view, _path, _column):

        username = self.get_selected_username()

        if username is not None:
            # Their profile in the column on the right, beside the room
            self.sd_show_member(username)

    def on_popup_menu_user(self, menu, _widget):
        username = self.get_selected_username()
        self.populate_user_menu(username, menu)

    def on_popup_menu_log(self, menu, _textview):
        menu.actions[_("Copy")].set_enabled(self.activity_view.get_has_selection())

    def on_reply_message(self, *_args):

        username, message = self.chat_view.get_message_for_current_pos()

        if username:
            self.chatrooms.message_entry.reply_to(username, message)

    def on_popup_menu_chat(self, menu, _textview):
        menu.actions[_("Copy")].set_enabled(self.chat_view.get_has_selection())
        menu.actions[_("Copy Link")].set_enabled(bool(self.chat_view.get_url_for_current_pos()))
        menu.actions[_("Reply")].set_enabled(bool(self.chat_view.get_message_for_current_pos()[0]))

    def toggle_chat_buttons(self):

        is_log_toggle_visible = not config.sections["logging"]["chatrooms"]

        self.log_toggle.set_visible(is_log_toggle_visible)

        if self.is_global:
            self.message_entry_row.set_visible(is_log_toggle_visible)

        self.user_list_button.set_active(config.sections["chatrooms"]["user_list_visible"])

    def _show_notification(self, room_name, username, text, mention_type, mention_keyword):

        if room_name in config.sections["souldigger"]["muted_rooms"] and mention_type != MentionType.SELF:
            # A muted room only tells you when someone writes your name
            return

        if self.is_global and room_name in core.chatrooms.joined_rooms:
            # Don't show notifications about the Public feed that's duplicated in an open tab
            return

        is_mention = (mention_type != MentionType.NONE)

        # The ordinary traffic of a room doesn't reach the Chat tab up top (the room's own row still shows it's unread);
        # a mention does, with a dot
        self.chatrooms.request_tab_changed(self.container, is_important=is_mention, is_quiet=True)

        if mention_type == MentionType.SELF:
            log.add(_("%(user)s mentioned you in room %(room)s") % {"user": username, "room": room_name})

        elif mention_type == MentionType.KEYWORD:
            log.add(_("Keyword %(keyword)s mentioned by %(user)s in room %(room)s") % {
                "keyword": mention_keyword,
                "user": username,
                "room": room_name
            })

        elif mention_type == MentionType.USERNAME:
            log.add(_("Message by watched user %(user)s in room %(room)s") % {
                "user": mention_keyword,
                "room": room_name
            })

        if self.chatrooms.is_page_on_screen(self.container):
            # Don't show notifications if the chat is open and the window is in use
            return

        if is_mention:
            # We were mentioned, update tray icon and show urgency hint
            self.chatrooms.highlight_room(
                self.room_name, username, mention_type, mention_keyword, source_room_name=room_name)

        from pynicotine.sdactivity import is_kind_enabled  # pylint: disable=import-outside-toplevel

        # Its own switch in Settings › Notifications, on by default
        if config.sections["notifications"]["notification_popup_chatroom_mention"] and is_kind_enabled("room"):
            if mention_type == MentionType.SELF:
                core.notifications.show_chatroom_notification(
                    room_name, text,
                    title=_("Mentioned by %(user)s in Room %(room)s") % {"user": username, "room": room_name},
                    high_priority=True
                )
                return

            if mention_type == MentionType.KEYWORD:
                core.notifications.show_chatroom_notification(
                    room_name, text,
                    title=_("Keyword %(keyword)s Mentioned by %(user)s in Room %(room)s") % {
                        "keyword": mention_keyword,
                        "user": username,
                        "room": room_name
                    },
                    high_priority=True
                )
                return

            if mention_type == MentionType.USERNAME:
                core.notifications.show_chatroom_notification(
                    room_name, text,
                    title=elide_before_name(
                        _("Message by Watched User %(user)s in Room %(room)s"), mention_keyword, "%(user)s") % {
                        "user": mention_keyword,
                        "room": room_name
                    },
                    high_priority=True
                )
                return

        if not self.is_global and config.sections["notifications"]["notification_popup_chatroom"]:
            # Don't show notifications for public feed room, they're too noisy
            core.notifications.show_chatroom_notification(
                room_name, text,
                title=elide_before_name(
                    _("Message by %(user)s in Room %(room)s"), username, "%(user)s") % {
                    "user": username, "room": room_name}
            )

    def say_chat_room(self, msg):

        room_name = msg.room_name
        username = msg.username
        message = msg.message
        message_type = msg.message_type
        mention_type = msg.mention_type
        mention_keyword = msg.mention_keyword

        if message_type != MessageType.LOCAL:
            self._show_notification(room_name, username, message, mention_type, mention_keyword)

        if mention_type != MentionType.NONE:
            message_type = MessageType.HILITE

        self.chat_view.add_line(
            message, message_type=message_type, room_name=room_name if self.is_global else None, username=username,
            timestamp_format=config.sections["logging"]["rooms_timestamp"]
        )

    def global_room_message(self, msg):
        self.say_chat_room(msg)

    def echo_room_message(self, message, message_type):

        if message_type != MessageType.COMMAND:
            timestamp_format = config.sections["logging"]["rooms_timestamp"]
        else:
            timestamp_format = None

        self.chat_view.add_line(message, message_type=message_type, timestamp_format=timestamp_format)

    def user_joined_room(self, msg):

        username = msg.username
        iterator = self.users_list_view.iterators.get(username)

        if iterator is not None:
            if not self.is_private:
                return

            self.users_list_view.remove_row(iterator)

        # Add to completion list, and completion drop-down
        if self.chatrooms.get_current_page() == self.container:
            self.chatrooms.message_entry.add_completion(username)

        if (username != core.users.login_username
                and not core.network_filter.is_user_ignored(username)
                and not core.network_filter.is_user_ip_ignored(username)):
            self.activity_view.add_line(
                _("%s joined the room") % username,
                timestamp_format=config.sections["logging"]["rooms_timestamp"]
            )
            self._sd_show_join_or_leave(username, _("%s joined the room") % username)

        self.add_user(username, msg.stats)

        self.chat_view.update_user_tag(username)
        self.update_user_count()

    def user_left_room(self, msg):

        username = msg.username
        iterator = self.users_list_view.iterators.get(username)

        if iterator is None and username not in self.sd_hidden_rows:
            return

        # Remove from completion list, and completion drop-down
        if self.chatrooms.get_current_page() == self.container and username not in core.buddies.users:
            self.chatrooms.message_entry.remove_completion(username)

        if not core.network_filter.is_user_ignored(username) and \
                not core.network_filter.is_user_ip_ignored(username):
            timestamp_format = config.sections["logging"]["rooms_timestamp"]
            self.activity_view.add_line(_("%s left the room") % username, timestamp_format=timestamp_format)
            self._sd_show_join_or_leave(username, _("%s left the room") % username)

        if self.is_private:
            status_icon_name = self._sd_get_status_icon(username, UserStatus.OFFLINE)
            empty_str = ""
            empty_int = 0

            column_ids = ["status", "files", "files_data", "folders_data", "speed", "speed_data", "country",
                          "country_code", "country_name_data"]
            values = [status_icon_name, empty_str, empty_int, empty_int, empty_str, empty_int, empty_str, empty_str,
                      self._sd_get_country_sort_key(None)]

            if iterator is None:
                self._sd_set_hidden_values(username, column_ids, values)
            else:
                self.users_list_view.set_row_values(iterator, column_ids=column_ids, values=values)

        elif iterator is None:
            del self.sd_hidden_rows[username]
        else:
            self.users_list_view.remove_row(iterator)

        self.chat_view.update_user_tag(username)
        self.update_user_count()

    def room_operatorship_granted(self):
        self.add_room_member_button.set_visible(True)

    def add_room_member(self, msg):

        username = msg.username

        if username in self.users_list_view.iterators or username in self.sd_hidden_rows:
            return

        self.add_user(username)

        self.chat_view.update_user_tag(username)
        self.update_user_count()

    def add_room_operator(self, msg):

        iterator = self.users_list_view.iterators.get(msg.username)

        column_ids = ["username_weight_data", "username_underline_data"]
        values = [Pango.Weight.BOLD, Pango.Underline.NONE]

        if iterator is None:
            self._sd_set_hidden_values(msg.username, column_ids, values)
            return

        self.users_list_view.set_row_values(iterator, column_ids=column_ids, values=values)

    def room_operatorship_revoked(self):
        self.add_room_member_button.set_visible(False)

    def remove_room_member(self, msg):

        username = msg.username
        iterator = self.users_list_view.iterators.get(username)

        if iterator is not None:
            self.users_list_view.remove_row(iterator)

        elif self.sd_hidden_rows.pop(username, None) is None:
            return

        self.chat_view.update_user_tag(username)
        self.update_user_count()

    def remove_room_operator(self, msg):

        iterator = self.users_list_view.iterators.get(msg.username)

        column_ids = ["username_weight_data", "username_underline_data"]
        values = [Pango.Weight.NORMAL, Pango.Underline.NONE]

        if iterator is None:
            self._sd_set_hidden_values(msg.username, column_ids, values)
            return

        self.users_list_view.set_row_values(iterator, column_ids=column_ids, values=values)

    def room_ticker_added(self, msg):

        username = msg.ticker.username

        if username == core.users.login_username:
            return

        self.unread_room_wall_users.add(username)
        self.update_room_wall_label()

        if self.sd_resources is not None:
            self.sd_resources.queue_refresh()

    def room_ticker_removed(self, msg):
        self.unread_room_wall_users.discard(msg.username)
        self.update_room_wall_label()

        if self.sd_resources is not None:
            self.sd_resources.queue_refresh()

    def _sd_arrange(self):
        """A header with the room and its people, the conversation in a card and the people of the room always on the
        right. The room log above the chat is hidden."""

        from pynicotine.gtkgui.sdchat import create_chat_header

        from pynicotine.gtkgui.sdchat import create_room_menu

        is_global = (self.room_name == core.chatrooms.GLOBAL_ROOM_NAME)
        header, self.sd_header_count = create_chat_header(self.room_name, is_private=self.is_private)
        self.sd_header_picture = header.sd_picture
        # What the feed of all public rooms is (you can't write in it), or why you aren't in the room yet
        self.sd_header_count.set_text(
            _("Messages from all public rooms. You can only read them.") if is_global
            else self.sd_absence_text() or "")
        self.chat_container.prepend(header)

        # ··· has the same items as a right click on the room in the left column
        more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"), valign=Gtk.Align.CENTER,
                                     has_frame=False)
        add_css_class(more_button, "sd-chat-more")
        more_button.set_create_popup_func(
            lambda button: button.set_menu_model(create_room_menu(self.room_name)))
        header.append(more_button)

        if not is_global and not config.sections["souldigger"]["room_hint_seen"]:
            # The first time, a line that explains that you keep getting the room's messages
            self._sd_add_room_hint(header)

        for widget in (self.activity_container, self.help_button, self.user_list_button):
            widget.set_visible(False)

        self.users_container.set_visible(True)

        # The people in the room don't set the window's minimum width: the column hides by itself when the conversation
        # would be narrower than CONVERSATION_MIN_WIDTH, and comes back when there's room
        from pynicotine.gtkgui.sdchatperson import CONVERSATION_MIN_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdchatperson import PANE_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import side_column  # pylint: disable=import-outside-toplevel

        users_parent = self.users_container.get_parent()
        users_before = self.users_container.get_prev_sibling()
        users_parent.remove(self.users_container)
        # The people in a column as wide as every side pane, as the card beside a private chat; the conversation takes
        # the rest
        self.users_container.set_hexpand(False)
        self.users_container.set_size_request(PANE_WIDTH, -1)
        self.users_container.set_margin_end(12)
        self.sd_users_holder = side_column(self.users_container, CONVERSATION_MIN_WIDTH, scroll_when_short=True,
                                           fixed_width=True)
        users_parent.insert_child_after(self.sd_users_holder, users_before)
        chat_paned = self.chat_container.get_parent()
        chat_paned.set_end_child(None)
        users_parent.remove(chat_paned)
        users_parent.prepend(self.chat_container)
        add_css_class(self.chat_container, "sd-chat-card")
        add_css_class(self.chat_container, "sd-chat-private")
        add_css_class(self.users_container, "sd-chat-card")
        add_css_class(self.users_container, "sd-chat-people")

        for widget in (self.chat_container, self.users_container):
            widget.set_overflow(Gtk.Overflow.HIDDEN)

        if not is_global:
            self._sd_add_people_header()
            # The wall and the greeting are of the room, so they go with its name. They're there too when a narrow
            # window hides the people
            header.insert_child_after(self.room_wall_button, more_button.get_prev_sibling())
            header.insert_child_after(self.sd_say_hello_button, self.room_wall_button)

            # Soulseek doesn't keep what was said before you came, so a room you've just joined is empty
            self.chat_view.set_empty_state(
                _("No messages yet"),
                _("Soulseek doesn't keep what was said in a room: you'll see the messages from now on."),
                "sd-fl-chat-multiple-symbolic")

        if is_global:
            # Nobody is "in" the feed of all public rooms: the conversation takes the whole width
            self.users_container.set_visible(False)
            add_css_class(self.chat_container, "sd-chat-private")

    def _sd_show_join_or_leave(self, username, text):
        """In the conversation, only for the people you follow (the people on the right say who's in)."""

        if not SOULDIGGER_THEME_ENABLED or self.is_global:
            return

        show = config.sections["souldigger"]["room_joins"]

        if show == "all" or (show == "followed" and username in core.buddies.users):
            if username in core.buddies.users:
                text = f"{text} · {_('You follow them')}"

            self.chat_view.add_event(text)

    def _sd_add_room_hint(self, header):

        hint = Gtk.Box(spacing=12, visible=True)
        add_css_class(hint, "sd-chat-notice")
        # The text can be shorter than the button: the icon goes with the text
        text_box = Gtk.Box(spacing=12, hexpand=True, valign=Gtk.Align.CENTER, visible=True)
        text_box.append(sdlayout.first_line_icon("sd-info-symbolic"))
        # As wide as the strip, like every other one
        text_box.append(Gtk.Label(
            label=_("While you're in this room you'll get all its messages, even if you're looking at something "
                    "else. When you leave it, you'll stop getting them."),
            xalign=0, wrap=True, hexpand=True, visible=True))
        hint.append(text_box)
        ok_button = Gtk.Button(label=_("Got it"), valign=Gtk.Align.CENTER, visible=True)
        ok_button.connect("clicked", self.on_sd_room_hint_ok)
        hint.append(ok_button)
        self.chat_container.insert_child_after(hint, header)

        hints = getattr(self.chatrooms, "sd_room_hints", None)

        if hints is None:
            hints = self.chatrooms.sd_room_hints = []

        hints.append(hint)

    def on_sd_room_hint_ok(self, *_args):

        config.sections["souldigger"]["room_hint_seen"] = True
        config.write_configuration()

        for hint in self.chatrooms.sd_room_hints:
            hint.set_visible(False)

    def _sd_add_people_header(self):
        """Users · Resources as the title of the box, like Conversations · Rooms in the list of the left. Who the list
        shows goes at the end (see _sd_add_people_filter)."""

        from pynicotine.gtkgui.sdlayout import card_header  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlistdetail import TitleViews  # pylint: disable=import-outside-toplevel

        old_header = self.room_wall_button.get_parent()
        old_header.set_visible(False)
        self.sd_people_header, label = card_header(self.users_container)
        self.sd_people_header.remove(label)
        self.sd_title_views = TitleViews((
            ("people", "sd-users-symbolic", _("Users"), None),
            ("resources", "sd-folder-symbolic", _("Resources"), None)
        ), "people", self.on_sd_room_view_clicked)
        self.sd_title_views.widget.set_hexpand(True)
        self.sd_title_views.widget.set_halign(Gtk.Align.START)
        self.sd_people_header.append(self.sd_title_views.widget)

        for button in (self.add_room_member_button, self.room_wall_button):
            button.unparent()
            button.set_valign(Gtk.Align.CENTER)

        self.sd_people_header.append(self.add_room_member_button)

        for css_class in ("circular", "image-button"):
            self.add_room_member_button.remove_css_class(css_class)

        # The same + as in the list of rooms
        self.add_room_member_button.set_icon_name("sd-add-symbolic")
        add_css_class(self.add_room_member_button, "sd-icon-button")
        set_name(self.add_room_member_button, _("Add Room Member"))

        # Text only: it says how many messages you haven't read
        self.room_wall_button.remove_css_class("flat")
        self.room_wall_button.set_has_frame(True)
        self.room_wall_label.get_prev_sibling().set_visible(False)
        self.update_room_wall_label()

        self.sd_say_hello_button = Gtk.Button(
            icon_name="sd-hand-wave-symbolic", valign=Gtk.Align.CENTER, visible=True,
            tooltip_text=_("Write a greeting to the room, to send whenever you want"))
        add_css_class(self.sd_say_hello_button, "sd-icon-button")
        set_name(self.sd_say_hello_button, _("Say hello"))
        self.sd_say_hello_button.connect("clicked", self.on_sd_say_hello)

    def on_sd_say_hello(self, *_args):

        from pynicotine.gtkgui.sdchat import ROOM_GREETINGS  # pylint: disable=import-outside-toplevel

        message_entry = self.chatrooms.message_entry
        # In English, as the message to leechers, because a room gathers people of any language. One of a few, so it
        # doesn't read as a bot; it stays in the field so you can change it before sending
        message_entry.set_text(random.choice(ROOM_GREETINGS))
        message_entry.grab_focus()
        message_entry.set_position(-1)

    def _sd_arrange_people(self):
        """Status · Flag · User · Speed · Files, with the column headers of the other tables."""

        # One click on someone opens their profile; the right click keeps the full menu
        self.users_list_view.widget.set_activate_on_single_click(True)
        self.users_list_view.widget.set_tooltip_text(None)
        add_css_class(self.users_list_view.widget, "sd-room-people")

        for column in self.users_list_view.widget.get_columns():
            column_id = getattr(column, "id", None)

            if column_id == "speed" and not self.is_global:
                # The speed doesn't fit in a side pane, and is in the profile of each one
                column.set_visible(False)

            elif column_id not in {"status", "country", "user"}:
                add_css_class(column.get_button(), "sd-col-line")

            if column_id in {"status", "country"}:
                # Halfway up the capitals of the name, which are a little lower than the middle of the row
                column.get_cells()[0].set_alignment(1.0, 0.63)

            if column_id == "status":
                continue

            if column_id in {"user", "files"}:
                # Under the text of the header, at every size of the interface
                cell = column.get_cells()[0]
                cell.set_padding(round(12 * get_ui_scale()) - 2, cell.get_padding()[1])

            if column_id == "files":
                # "0" in red: someone who shares nothing
                column.set_cell_data_func(column.get_cells()[0], self._sd_files_cell_data)
                column.set_expand(False)

            elif column_id == "user":
                # The name takes all the room left and a long one ends in "...", as in every other list
                column.set_expand(True)
                column.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)

            elif column_id == "country":
                self._sd_arrange_country_header(column)

        self.users_list_container.remove_css_class("sd-list-card")
        self.users_list_container.set_overflow(Gtk.Overflow.VISIBLE)

        if not self.is_global:
            self._sd_add_room_views()
            self._sd_add_people_filter()

    @staticmethod
    def _sd_arrange_country_header(column):
        """A small flag instead of "Country", which doesn't fit over the flags. While the list is sorted by country, the
        arrow takes its place."""

        icon = Gtk.Image(icon_name="sd-fl-flag-symbolic", visible=True)
        button = column.get_button()
        column.set_widget(icon)
        add_css_class(button, "sd-col-flag")
        button.set_tooltip_text(_("Country"))
        set_name(button, _("Country"))

        # "hide_header" hid the place of the title
        title_place = next(iter(button)).get_first_child()

        def on_sort_changed(*_args):

            is_sorted = column.get_sort_indicator()
            title_place.set_visible(not is_sorted)

            # GTK keeps the room of the arrow while there is none: the CSS takes it away
            if is_sorted:
                add_css_class(button, "sd-sorted")
            else:
                button.remove_css_class("sd-sorted")

        column.connect("notify::sort-indicator", on_sort_changed)
        on_sort_changed()

    @staticmethod
    def _sd_get_country_sort_key(country_code):
        """What the flags are sorted by: the name you read over them ("Germany", not "DE"); the unknown last."""

        country_name = core.network_filter.COUNTRIES.get(country_code)
        return f"0{strip_accents(country_name)}" if country_name else "1"

    # Users · Resources under the room's card, and someone's Profile and Folders in the column #

    def _sd_add_room_views(self):

        from pynicotine.gtkgui.sdchat import RoomMemberView  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdchat import RoomResources  # pylint: disable=import-outside-toplevel

        # What "Users" shows: the filter (when it's added) and the list
        self.sd_people_widgets = [self.users_list_container.get_parent()]
        self.sd_people_widgets[0].set_margin_top(12)

        self.sd_resources = RoomResources(self)
        self.users_container.append(self.sd_resources.widget)
        self.sd_member_view = RoomMemberView(self)
        self.users_container.append(self.sd_member_view.widget)
        if hasattr(self.chat_view, "link_callback"):
            self.chat_view.link_callback = self.on_sd_link

    def sd_header_end(self):
        """The line that ends the header of the people in the room."""

        return self.sd_people_header.get_next_sibling().get_next_sibling()

    def on_sd_room_view_clicked(self, view):
        self.sd_room_view = self.sd_title_views.current = view
        self.sd_show_room_view(None)

    def sd_show_room_view(self, view):
        """view: "member", or None for the one chosen under the header ("people" or "resources")."""

        if self.sd_member_view is None:
            return

        is_member = (view == "member")
        chosen = self.sd_room_view

        header_line = self.sd_header_end()

        for widget in (self.sd_people_header, header_line.get_prev_sibling(), header_line):
            widget.set_visible(not is_member)

        for view_id, button in self.sd_title_views.buttons.items():
            button.set_active(view_id == chosen)

        for widget in self.sd_people_widgets:
            widget.set_visible(not is_member and chosen == "people")

        self.sd_resources.widget.set_visible(not is_member and chosen == "resources")
        self.sd_member_view.widget.set_visible(is_member)

    def sd_show_member(self, username):

        if self.sd_member_view is None:
            core.userinfo.show_user(username)
            return

        self.sd_member_view.show(username)

    def on_sd_link(self, url):

        from pynicotine.gtkgui.sdchatperson import split_soulseek_url  # pylint: disable=import-outside-toplevel

        owner, path = split_soulseek_url(url)

        if not owner:
            return False

        core.userbrowse.browse_user(owner, path=path)
        return True

    # Who you see on the right: everyone, the people you follow or one country #

    def _sd_add_people_filter(self):

        self.sd_filter_keys = [None]
        self.sd_filter_labels = []
        self.sd_filter_counts = []
        self.sd_filter_queued = False
        # Only an icon while it shows everyone; with someone chosen, tinted and with what you chose. The numbers are
        # only in the open list: how many everyone are is under the name of the room
        self.sd_filter_dropdown = create_dropdown(
            visible=True, valign=Gtk.Align.CENTER, show_arrow=False, get_details=lambda: self.sd_filter_counts)
        add_css_class(self.sd_filter_dropdown, "sd-icon-filter")
        field_factory = Gtk.SignalListItemFactory()
        field_factory.connect("setup", self._sd_on_filter_field_setup)
        field_factory.connect("bind", self._sd_on_filter_field_bind)
        self.sd_filter_dropdown.set_factory(field_factory)
        self.sd_filter_handler = self.sd_filter_dropdown.connect("notify::selected", self.on_sd_filter_selected)

        self.sd_people_header.append(self.sd_filter_dropdown)
        self.sd_people_widgets.append(self.sd_filter_dropdown)
        self._sd_update_filter_choices()

    @staticmethod
    def _sd_on_filter_field_setup(_factory, list_item):

        box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        box.append(Gtk.Image(icon_name="sd-filter-symbolic"))
        # A long name of a country leaves room for the two views
        box.append(Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=14))
        list_item.set_child(box)

    def _sd_on_filter_field_bind(self, _factory, list_item):

        label = list_item.get_child().get_last_child()
        is_filtered = list_item.get_position() > 0
        text = list_item.get_item().get_string()
        label.set_text(text)
        label.set_visible(is_filtered)

        # On the button inside, which is the one with the focus
        button = self.sd_filter_dropdown.get_first_child()
        purpose = _("Show only some of the people in the room")
        button.set_tooltip_text(f"{purpose}: {text}" if is_filtered else purpose)
        set_name(button, f"{purpose}: {text}")

        if is_filtered:
            add_css_class(self.sd_filter_dropdown, "sd-on")
        else:
            self.sd_filter_dropdown.remove_css_class("sd-on")

    def _sd_get_exchanged(self):
        """{username: (files from them, files to them)}, read at most once a minute."""

        from pynicotine.gtkgui.sdcommon import get_database  # pylint: disable=import-outside-toplevel

        read_at, exchanged = self.sd_exchanged
        now = time.monotonic()

        if not read_at or now - read_at > 60:
            database = get_database()
            exchanged = database.summarize_people() if database is not None else {}
            self.sd_exchanged = (now, exchanged)

        return exchanged

    def _sd_get_known_reason(self, username):
        """Why you know someone: you follow them or have exchanged music. None if you don't."""

        if username == core.users.login_username:
            return None

        if username in core.buddies.users:
            return _("You follow them")

        num_files_down, num_files_up = self._sd_get_exchanged().get(username, (0, 0))

        if num_files_down:
            return ngettext("You downloaded %(num)s file from them", "You downloaded %(num)s files from them",
                            num_files_down) % {"num": humanize(num_files_down)}

        if num_files_up:
            return ngettext("Has downloaded %s file from you", "Has downloaded %s files from you",
                            num_files_up) % humanize(num_files_up)

        return None

    def _sd_matches_filter(self, username, country_code):

        if self.sd_filter is None:
            return True

        if self.sd_filter == "known":
            return self._sd_get_known_reason(username) is not None

        if self.sd_filter == "followed":
            return username in core.buddies.users

        return country_code == self.sd_filter

    def _sd_queue_filter_choices(self):

        if self.sd_filter_dropdown is None or self.sd_filter_queued:
            return

        self.sd_filter_queued = True
        GLib.timeout_add(500, self._sd_update_filter_choices)

    def _sd_country_counts(self):

        users_list_view = self.users_list_view
        counts = {}
        usernames = list(self.sd_hidden_rows)

        for username, iterator in users_list_view.iterators.items():
            usernames.append(username)
            country_code = users_list_view.get_row_value(iterator, "country_code")

            if country_code:
                counts[country_code] = counts.get(country_code, 0) + 1

        for values in self.sd_hidden_rows.values():
            if values[3]:
                counts[values[3]] = counts.get(values[3], 0) + 1

        num_followed = sum(1 for username in usernames
                           if username in core.buddies.users and username != core.users.login_username)
        num_known = sum(1 for username in usernames if self._sd_get_known_reason(username) is not None)
        return len(usernames), num_known, num_followed, counts

    def _sd_update_filter_choices(self):

        if not self.__dict__:
            # Tab was closed while the update was waiting
            return False

        self.sd_filter_queued = False

        if self.sd_filter_dropdown is None or not hasattr(self, "users_list_view"):
            return False

        num_people, num_known, num_followed, counts = self._sd_country_counts()
        countries = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        choices = [(None, _("Everyone"), num_people)]

        if num_known or self.sd_filter == "known":
            choices.append(("known", _("You know"), num_known))

        if num_followed or self.sd_filter == "followed":
            choices.append(("followed", _("You follow"), num_followed))

        choices += [(country_code, core.network_filter.COUNTRIES.get(country_code, country_code), num)
                    for country_code, num in countries]
        keys = [key for key, _label, _num in choices]

        if self.sd_filter not in keys:
            # Nobody from there any more: the choice stays until you change it
            keys.append(self.sd_filter)
            choices.append((self.sd_filter, core.network_filter.COUNTRIES.get(self.sd_filter, self.sd_filter), 0))

        labels = [label for _key, label, _num in choices]
        self.sd_filter_counts = [humanize(num) for _key, _label, num in choices]

        if labels != self.sd_filter_labels:
            self.sd_filter_keys = keys
            self.sd_filter_labels = labels

            with self.sd_filter_dropdown.handler_block(self.sd_filter_handler):
                self.sd_filter_dropdown.set_model(Gtk.StringList.new(labels))

        selected = keys.index(self.sd_filter)

        if self.sd_filter_dropdown.get_selected() != selected:
            with self.sd_filter_dropdown.handler_block(self.sd_filter_handler):
                self.sd_filter_dropdown.set_selected(selected)

        self._sd_update_summary()
        return False

    def _sd_update_summary(self):
        """"39 users · sharing 11,212,000 files" under the room's name. While you aren't in it, why."""

        joined_room = core.chatrooms.joined_rooms.get(self.room_name)
        absence = self.sd_absence_text()
        self.sd_say_hello_button.set_sensitive(absence is None)
        self.sd_header_count.set_tooltip_text(self.sd_absence_text(long=True) if absence else None)

        if absence or joined_room is None:
            self.sd_header_count.set_text(absence or "")
            return

        num_files = 0

        for username in joined_room.users:
            watched_user = core.users.watched.get(username)

            if watched_user is not None and watched_user.stats is not None:
                num_files += watched_user.stats.num_files or 0

        self.sd_shared_text = (
            ngettext("Sharing %s file", "Sharing %s files", num_files) % humanize(num_files) if num_files else "")
        self._sd_show_summary()

    def _sd_show_summary(self):

        # Not how many are online: the server only lists those who are
        num_users = len(self.users_list_view.iterators) + len(self.sd_hidden_rows)
        users_text = ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}
        self.sd_header_count.set_text(" · ".join(text for text in (users_text, self.sd_shared_text) if text))

    def on_sd_filter_selected(self, dropdown, *_args):

        selected = dropdown.get_selected()

        if 0 <= selected < len(self.sd_filter_keys):
            self.sd_set_filter(self.sd_filter_keys[selected])

    def sd_set_filter(self, key):

        if key == self.sd_filter:
            return

        self.sd_filter = key
        users_list_view = self.users_list_view
        num_columns = users_list_view.model.get_n_columns()
        country_column = users_list_view._column_ids["country_code"]  # pylint: disable=protected-access
        users_list_view.freeze()

        for username, iterator in list(users_list_view.iterators.items()):
            if not self._sd_matches_filter(username, users_list_view.model.get_value(iterator, country_column)):
                self.sd_hidden_rows[username] = [users_list_view.model.get_value(iterator, column)
                                                 for column in range(num_columns)]
                users_list_view.remove_row(iterator)

        for username, values in list(self.sd_hidden_rows.items()):
            if self._sd_matches_filter(username, values[3]):
                del self.sd_hidden_rows[username]
                users_list_view.add_row(values, select_row=False)

        users_list_view.unfreeze()

        # An option without anybody goes when you choose another one. Never while GTK is still saying which one you
        # chose: it would go on with the list that's gone, and the program closed without a word
        GLib.idle_add(self._sd_update_filter_choices)

    def _sd_files_cell_data(self, _column, renderer, model, iterator, _data=None):

        column_ids = self.users_list_view._column_ids  # pylint: disable=protected-access
        num_files = model.get_value(iterator, column_ids["files_data"])

        if num_files:
            renderer.set_property("foreground-set", False)
            return

        # The same reds as --sd-red in the dark and light themes
        foreground = self.users_list_view.widget.get_color()
        is_dark = (foreground.red + foreground.green + foreground.blue) / 3 > 0.5
        red = Gdk.RGBA()
        red.parse("#ff8a80" if is_dark else "#b8281a")
        renderer.set_property("foreground-rgba", red)

    def update_user_count(self):
        user_count = len(self.users_list_view.iterators) + len(self.sd_hidden_rows)
        self.users_label.set_text(humanize(user_count))

        if self.sd_header_count is not None and not self.is_global:
            absence = self.sd_absence_text()

            if absence:
                # Not "0 users" while you aren't in it: why you aren't
                self.sd_header_count.set_text(absence)
            else:
                # At once. Their files take longer to count and come after
                self._sd_show_summary()

        self._sd_queue_filter_choices()

        if self.sd_resources is not None:
            self.sd_resources.queue_refresh()

    @staticmethod
    def _sd_is_dimmed(username):
        """Someone you ignore or banned: their row steps back."""

        return (core.network_filter.is_user_ignored(username) or core.network_filter.is_user_ip_ignored(username)
                or core.network_filter.is_user_banned(username))

    @staticmethod
    def _sd_get_status_icon(username, status):
        """The dot of their status, or the ⊘ of someone you banned, as on their picture in the other lists."""

        if core.network_filter.is_user_banned(username):
            return "sd-prohibited-small-symbolic"

        return USER_STATUS_ICON_NAMES.get(status, "")

    def sd_update_ban(self, username):

        column_ids = ["status", "is_unignored_data"]
        values = [self._sd_get_status_icon(username, core.users.statuses.get(username, UserStatus.ONLINE)),
                  not self._sd_is_dimmed(username)]
        iterator = self.users_list_view.iterators.get(username)

        if iterator is None:
            self._sd_set_hidden_values(username, column_ids, values)
        else:
            self.users_list_view.set_row_values(iterator, column_ids=column_ids, values=values)

    def ignore_user(self, username):

        iterator = self.users_list_view.iterators.get(username)

        if iterator is None:
            self._sd_set_hidden_values(username, ["is_unignored_data"], [False])
            return

        if self.users_list_view.get_row_value(iterator, "is_unignored_data"):
            self.users_list_view.set_row_value(iterator, "is_unignored_data", False)

    def unignore_user(self, username):

        iterator = self.users_list_view.iterators.get(username)

        if self._sd_is_dimmed(username):
            return

        if iterator is None:
            self._sd_set_hidden_values(username, ["is_unignored_data"], [True])
            return

        if not self.users_list_view.get_row_value(iterator, "is_unignored_data"):
            self.users_list_view.set_row_value(iterator, "is_unignored_data", True)

    def peer_address(self, msg):

        username = msg.username

        if not core.network_filter.is_user_ip_ignored(username):
            return

        self.ignore_user(username)

    def user_stats(self, msg):

        username = msg.username
        iterator = self.users_list_view.iterators.get(username)

        if iterator is None:
            return

        if username not in core.chatrooms.joined_rooms[self.room_name].users:
            # Private room member offline/not currently joined
            return

        stats = msg.stats
        upload_speed = stats.upload_speed or 0
        num_files = stats.num_files or 0
        num_folders = stats.num_folders or 0
        column_ids = []
        column_values = []

        if upload_speed != self.users_list_view.get_row_value(iterator, "speed_data"):
            column_ids.extend(("speed", "speed_data"))
            column_values.extend((human_speed(upload_speed) if upload_speed > 0 else "", upload_speed))

        if num_files != self.users_list_view.get_row_value(iterator, "files_data"):
            h_num_files = humanize(num_files)

            column_ids.extend(("files", "files_data"))
            column_values.extend((h_num_files, num_files))

        if num_folders != self.users_list_view.get_row_value(iterator, "folders_data"):
            column_ids.append("folders_data")
            column_values.append(num_folders)

        if column_ids:
            self.users_list_view.set_row_values(iterator, column_ids, column_values)

    def user_status(self, msg):

        username = msg.username
        iterator = self.users_list_view.iterators.get(username)

        if iterator is None:
            hidden_values = self.sd_hidden_rows.get(username)

            if hidden_values is not None and msg.status in USER_STATUS_ICON_NAMES:
                hidden_values[0] = self._sd_get_status_icon(username, msg.status)
            return

        if username not in core.chatrooms.joined_rooms[self.room_name].users:
            # Private room member offline/not currently joined
            return

        if core.network_filter.is_user_banned(username):
            # Their row has the ⊘ in the place of the dot, and nobody needs to know when they come and go
            self.chat_view.update_user_tag(username)
            return

        status = msg.status
        status_icon_name = USER_STATUS_ICON_NAMES.get(status, "")

        if status_icon_name == self.users_list_view.get_row_value(iterator, "status"):
            return

        if status == UserStatus.AWAY:
            action = _("%s has gone away")

        elif status == UserStatus.ONLINE:
            action = _("%s has returned")

        else:
            # If we reach this point, the server did something wrong. The user should have
            # left the room before an offline status is sent.
            return

        if not core.network_filter.is_user_ignored(username) and not core.network_filter.is_user_ip_ignored(username):
            self.activity_view.add_line(
                action % username, timestamp_format=config.sections["logging"]["rooms_timestamp"])

        self.users_list_view.set_row_value(iterator, "status", status_icon_name)

        self.chat_view.update_user_tag(username)

    def user_country(self, username, country_code):

        iterator = self.users_list_view.iterators.get(username)

        if iterator is None:
            hidden_values = self.sd_hidden_rows.get(username)

            if hidden_values is not None and country_code:
                hidden_values[1] = get_flag_icon_name(country_code)
                hidden_values[3] = country_code
                hidden_values[-1] = self._sd_get_country_sort_key(country_code)

                if self._sd_matches_filter(username, country_code):
                    del self.sd_hidden_rows[username]
                    self.users_list_view.add_row(hidden_values, select_row=False)

                self._sd_queue_filter_choices()
            return

        if username not in core.chatrooms.joined_rooms[self.room_name].users:
            # Private room member offline/not currently joined
            return

        flag_icon_name = get_flag_icon_name(country_code)

        if flag_icon_name and flag_icon_name != self.users_list_view.get_row_value(iterator, "country"):
            self.users_list_view.set_row_value(iterator, "country", flag_icon_name)

        if country_code and country_code != self.users_list_view.get_row_value(iterator, "country_code"):
            self.users_list_view.set_row_values(
                iterator, column_ids=["country_code", "country_name_data"],
                values=[country_code, self._sd_get_country_sort_key(country_code)])

    def room_name_event(self, _pos_x, _pos_y, room_name):
        core.chatrooms.show_room(room_name)

    def username_event(self, pos_x, pos_y, username):

        menu = self.popup_menu_user_chat
        menu.update_model()
        self.populate_user_menu(username, menu)
        menu.popup(pos_x, pos_y)

    def update_tags(self):
        self.chat_view.update_tags()

    def server_disconnect(self):
        self.leave_room()

    def join_room(self, msg):

        self.is_private = (msg.room_type == RoomType.PRIVATE)
        login_username = core.users.login_username
        private_room = core.chatrooms.private_rooms.get(self.room_name)

        self.users_description_label.set_label(
            _("In the room") if self.sd_header_count is not None
            else _("Members") if self.is_private else _("Online"))
        self.add_room_member_button.set_visible(
            private_room is not None
            and (login_username == private_room.owner or login_username in private_room.operators)
        )

        if self.sd_header_picture is not None:
            # Whether it's private is only known for sure once you're in
            self.sd_header_picture.set_room(self.room_name, self.is_private)

        self.populate_room_users(msg.users)

        if getattr(self, "sd_missed_from", False) and not self.is_global:
            self.sd_missed_from = False
            self.chat_view.add_event(_("Back in the room at %s") % format_clock())

        self.activity_view.add_line(
            _("%s joined the room") % core.users.login_username,
            timestamp_format=config.sections["logging"]["rooms_timestamp"]
        )

    def sd_absence_text(self, long=False):
        """None while you're in the room. Otherwise why you aren't, in the header (short) and on the room's
        card (long): you were removed, you aren't connected, or you're on your way in."""

        joined_room = core.chatrooms.joined_rooms.get(self.room_name)

        if joined_room is not None and joined_room.users:
            return None

        if self.room_name in core.chatrooms.sd_revoked_rooms:
            return (_("You were removed from this private room, or it was closed. To take it off "
                      "your list, leave the room.") if long
                    else _("You're no longer a member"))

        if core.users.login_status == UserStatus.OFFLINE:
            from pynicotine.gtkgui.sdstatus import describe_connection  # pylint: disable=import-outside-toplevel

            return (_("You'll be back in the room as soon as you're connected.") if long
                    else describe_connection(self.window))

        return _("Joining the room…")

    def sd_set_revoked(self):
        """You were removed from this private room (or its owner closed it): say it where you're looking."""

        if not self.is_global:
            self.chat_view.add_event(_("You're no longer a member of this private room"))

        if self.chatrooms.get_current_page() == self.container:
            self.chatrooms.message_entry.set_sensitive(False)

        self.update_user_count()

    def leave_room(self):

        was_in = bool(self.users_list_view.iterators or self.sd_hidden_rows)
        self.users_list_view.clear()
        self.sd_hidden_rows.clear()
        self.update_user_count()
        self.add_room_member_button.set_visible(False)

        if self.chatrooms.get_current_page() == self.container:
            self.update_room_user_completions()

        self.chat_view.update_user_tags()

        leave_message = _("--- disconnected ---")

        if core.users.login_status != UserStatus.OFFLINE:
            leave_message = _("%s left the room") % core.users.login_username

        self.activity_view.add_line(
            leave_message, timestamp_format=config.sections["logging"]["rooms_timestamp"])

        if was_in and not self.is_global and core.users.login_status == UserStatus.OFFLINE:
            # Soulseek doesn't keep what's said in a room: mark the gap in the conversation
            self.chat_view.add_event(_("Disconnected at %s: what's said meanwhile won't reach you")
                                     % format_clock())
            self.sd_missed_from = True

    def on_focus(self, *_args):

        if self.window.current_page_id == self.window.chatrooms_page.id:
            widget = self.chatrooms.message_entry if self.chatrooms.message_entry.get_sensitive() else self.chat_view
            widget.grab_focus()

        return True

    def on_files_tooltip(self, treeview, iterator):

        num_files = treeview.get_row_value(iterator, "files_data")
        num_folders = treeview.get_row_value(iterator, "folders_data")
        upload_speed = treeview.get_row_value(iterator, "speed_data")

        return (
            _("Files: %(num_files)s") % {"num_files": humanize(num_files)} + "\n"
            + _("Folders: %(num_folders)s") % {"num_folders": humanize(num_folders)} + "\n"
            + _("Speed: %(speed)s") % {"speed": human_speed(upload_speed) if upload_speed > 0 else _("Unknown")}
        )

    def on_find_activity_log(self, *_args):
        self.activity_search_bar.set_visible(True)

    def on_find_room_log(self, *_args):
        self.chat_search_bar.set_visible(True)

    def on_leave_room(self, *_args):
        core.chatrooms.remove_room(self.room_name)

    def on_add_room_member_response(self, dialog, _response_id, _data):

        if not self.__dict__:
            # Tab was closed
            return

        username = dialog.get_entry_value().strip()
        private_room = core.chatrooms.private_rooms.get(self.room_name)

        if not username or private_room is None:
            return

        if username == private_room.owner or username in private_room.members:
            show_note(_("%s is already in the room") % username, INFO_ICON)
            return

        core.chatrooms.request_add_room_member(self.room_name, username)

    def on_add_room_member(self, *_args):

        if self.room_name not in core.chatrooms.private_rooms:
            return

        EntryDialog(
            application=self.window.application,
            title=_("Add Room Member"),
            message=_("Enter the name of the user you want to add to the private room:"),
            action_button_label=_("_Add"),
            callback=self.on_add_room_member_response,
            droplist=sorted(core.buddies.users)
        ).present()

    def on_log_toggled(self, *_args):

        if not self.log_toggle.get_active():
            if self.room_name in config.sections["logging"]["rooms"]:
                config.sections["logging"]["rooms"].remove(self.room_name)
            return

        if self.room_name not in config.sections["logging"]["rooms"]:
            config.sections["logging"]["rooms"].append(self.room_name)

    def on_view_room_log(self, *_args):
        log.open_log(log.room_folder_path, self.room_name)

    def on_delete_room_log_response(self, *_args):

        if not self.__dict__:
            # Tab was closed
            return

        log.delete_log(log.room_folder_path, self.room_name)
        self.activity_view.clear()
        self.chat_view.clear()

    def on_delete_room_log(self, *_args):

        OptionDialog(
            application=self.window.application,
            title=_("Delete Logged Messages?"),
            message=_("What this computer has saved from this room is deleted. It can't be undone."),
            buttons=[
                ("cancel", _("_Cancel")),
                ("ok", _("Delete"))
            ],
            destructive_response_id="ok",
            callback=self.on_delete_room_log_response
        ).present()

    def on_toggle_user_list_visibility(self, *_args):

        if self.is_global:
            return

        visible = self.user_list_button.get_active()
        config.sections["chatrooms"]["user_list_visible"] = visible
        tooltip = _("Hide Room Users") if visible else _("Show Room Users")

        self.user_list_button.set_tooltip_text(tooltip)
        self.users_container.set_visible(visible)

    def on_show_room_wall(self, button):

        if button.get_active():
            return

        self.unread_room_wall_users.clear()
        self.update_room_wall_label()

    def update_room_wall_label(self):

        num_unread_messages = len(self.unread_room_wall_users)

        # Beside the name of the room, only "Wall"; the whole name is in the tooltip and in what it opens
        label = _("_Wall")
        tooltip_text = _("Room Wall")

        if num_unread_messages > 0:
            num_messages = ngettext("%(num)s Unread Message", "%(num)s Unread Messages", num_unread_messages) % {
                "num": num_unread_messages
            }
            label = f"{label} ({humanize(num_unread_messages)})"
            tooltip_text = f"{tooltip_text} · {num_messages}"

        self.room_wall_label.set_label(label)
        self.room_wall_button.set_tooltip_text(tooltip_text)

    def update_room_user_completions(self):
        self.update_completions(core.chatrooms.completions.copy())

    def update_completions(self, completions):

        # We want to include users for this room only
        if config.sections["words"]["roomusers"]:
            room_users = core.chatrooms.joined_rooms[self.room_name].users
            completions.update(room_users)

        self.chatrooms.message_entry.set_completions(completions)
