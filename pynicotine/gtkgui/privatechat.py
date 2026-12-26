# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2008-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2007 gallows <g4ll0ws@gmail.com>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.popovers.commandhelp import CommandHelp
from pynicotine.gtkgui.widgets import ui
from pynicotine.gtkgui.widgets.combobox import ComboBox
from pynicotine.gtkgui.widgets.iconnotebook import IconNotebook
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.popupmenu import user_actions_item
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.textentry import MessageEntry
from pynicotine.gtkgui.widgets.textentry import TextSearchBar
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.logfacility import log
from pynicotine.slskmessages import MentionType
from pynicotine.slskmessages import MessageType
from pynicotine.slskmessages import UserStatus


class _ConversationUserMenu(UserPopupMenu):
    """In a conversation, Folders opens in the card beside it. Profile is only for a window too narrow for the card:
    beside the chat, the profile is already on screen."""

    def __init__(self, *args, page=None, **kwargs):
        self.sd_page = page
        super().__init__(*args, **kwargs)

    def _is_other_user(self):
        """Your own name in the messages."""
        return self.username != self.sd_page.username

    def on_user_profile(self, *args):

        if self._is_other_user():
            super().on_user_profile(*args)
            return

        self.sd_page.sd_show_person("profile")

    def on_browse_user(self, *args):

        if self._is_other_user():
            super().on_browse_user(*args)
            return

        self.sd_page.sd_show_person("folders")

    def toggle_user_items(self):

        super().toggle_user_items()

        profile = _("Profile")

        if SOULDIGGER_THEME_ENABLED and profile in self.actions:
            self.actions[profile].set_enabled(self._is_other_user() or not self.sd_page.sd_is_person_beside())


class PrivateChats(IconNotebook):

    def __init__(self, window):

        super().__init__(
            window,
            parent=window.private_content,
            parent_page=window.private_page,
            switch_page_callback=self.on_switch_chat,
            reorder_page_callback=self.on_reordered_page
        )

        self.page = window.private_page
        self.page.id = "private"
        self.toolbar = window.private_toolbar
        self.toolbar_start_content = window.private_title
        self.toolbar_end_content = window.private_end
        self.toolbar_default_widget = window.private_entry

        self.message_entry = MessageEntry(
            window.application,
            command_callback=core.pluginhandler.trigger_private_chat_command_event,
            send_message_callback=core.privatechat.send_reply,
            enable_spell_check=config.sections["ui"]["spellcheck"],
            enable_tab_completion=config.sections["words"]["tab"],
            enable_completion_popup=config.sections["words"]["dropdown"],
            min_completion_key_length=config.sections["words"]["characters"],
            attach_callback=self.on_sd_send_folder
        )
        self.username_combobox = ComboBox(
            container=window.private_entry_container, has_entry=True, has_dropdown=False,
            entry=window.private_entry, visible=True
        )
        self.command_help = None
        self.highlighted_users = {}

        for event_name, callback in (
            ("clear-private-messages", self.clear_messages),
            ("echo-private-message", self.echo_private_message),
            ("message-user", self.message_user),
            ("private-chat-completions", self.update_completions),
            ("private-chat-show-user", self.show_user),
            ("private-chat-remove-user", self.remove_user),
            ("quit", self.quit),
            ("server-disconnect", self.server_disconnect),
            ("server-login", self.server_login),
            ("user-country", self.user_country),
            ("start", self.start),
            ("user-status", self.user_status)
        ):
            events.connect(event_name, callback)

        self.freeze()

    def on_sd_send_folder(self, username):
        """📎 in the chat bar: Send Them a Folder..., as in the person's menu."""

        page = self.pages.get(username)

        if page is not None:
            page.popup_menu_user_tab.on_send_folder()

    def start(self):

        self.unfreeze()

        for username in self.window.application.chat_history.list_view.iterators:
            self.username_combobox.append(username)

    def quit(self):
        self.freeze()

    def destroy(self):

        self.message_entry.destroy()
        self.username_combobox.destroy()

        if self.command_help is not None:
            self.command_help.destroy()

        super().destroy()

    def on_focus(self, *_args):

        if self.window.current_page_id != self.window.private_page.id:
            return True

        if self.get_n_pages():
            return True

        if self.window.private_entry.is_sensitive():
            self.window.private_entry.grab_focus()
            return True

        return False

    def on_remove_all_pages(self, *_args):
        core.privatechat.remove_all_users()

    def on_restore_removed_page(self, page_args):
        username, = page_args
        core.privatechat.show_user(username)

    def on_reordered_page(self, *_args):

        tab_order = {}

        for username, tab in self.pages.items():
            tab_position = self.page_num(tab.container)
            tab_order[tab_position] = username

        config.sections["privatechat"]["users"] = [username for tab_index, username in sorted(tab_order.items())]

    def on_switch_chat(self, _notebook, page, _page_num):

        if self.window.current_page_id != self.window.private_page.id:
            return

        for username, tab in self.pages.items():
            if tab.container != page:
                continue

            self.message_entry.set_parent(tab.message_entry_container, tab.chat_view, username)
            tab.update_room_user_completions()

            if self.command_help is None:
                self.command_help = CommandHelp(window=self.window, interface="private_chat")

            self.command_help.set_menu_button(tab.help_button)

            if not tab.loaded:
                tab.load()

            break

    def is_page_on_screen(self, page):
        """A conversation hidden by its user's card at full width isn't being read: what arrives is new. Nor with the
        window in the tray or behind another one."""

        return super().is_page_on_screen(page) and self.window.is_active() and not any(
            tab.container == page and tab.sd_is_person_full for tab in self.pages.values())

    def _is_first_child_shown(self, page):
        """The conversation stays hidden while the card of its user has the whole width."""
        return not any(tab.container == page and tab.sd_is_person_full for tab in self.pages.values())

    def _remove_unread_page(self, page):
        """The tray icon and the window title forget a message together with the badge of its conversation."""

        super()._remove_unread_page(page)

        for username, tab in self.pages.items():
            if tab.container == page:
                self.unhighlight_user(username)
                break

    # Back: the conversation, and whether its user's card had the whole width #

    def sd_get_place_state(self):

        page = self.get_current_page()

        return next(((username, tab.sd_is_person_full) for username, tab in self.pages.items()
                     if tab.container == page), None)

    def sd_show_place_state(self, state):

        username, is_full = state
        page = self.pages.get(username)

        if page is not None:
            page.sd_set_person_full(is_full, remember=False)

    def sd_reopen_place(self, state):
        """Someone you only looked at: their conversation closed by itself when you moved on. Returns its page again, or
        None if it was closed by you."""

        chrome = getattr(self.window, "sd_chrome", None)

        if state is None or chrome is None or not chrome.chat_sidebar.reopen_visit(state[0]):
            return None

        return self.pages[state[0]].container

    def sd_leave_subview(self, stay=False):
        """Out of the archived conversations; in a narrow window, then to the list. With Esc (stay), first a card at
        full width goes back beside its conversation: Alt+Left does it as a place you were."""

        state = self.sd_get_place_state() if stay else None
        page = self.pages.get(state[0]) if state is not None else None

        if page is not None and page.sd_is_person_full and not page.sd_is_full_for_width:
            page.sd_set_person_full(False)
            return True

        return self.window.sd_chrome.chat_sidebar.leave_subview(stay)

    def sd_local_back(self):
        """The mouse's back button in someone's folders: the folder you came from first, as Alt+Left."""

        state = self.sd_get_place_state()
        browse_page = self.window.userbrowse.pages.get(state[0]) if state is not None else None
        return browse_page is not None and browse_page.sd_go_back_in_folders()

    def on_get_private_chat(self, *_args):

        username = self.window.private_entry.get_text().strip()

        if not username:
            return

        self.window.private_entry.set_text("")
        core.privatechat.show_user(username)

    def clear_messages(self, username):

        page = self.pages.get(username)

        if page is not None:
            page.chat_view.clear()

    def clear_notifications(self):

        if self.window.current_page_id != self.window.private_page.id:
            return

        page = self.get_current_page()

        if page is not None and self.is_page_on_screen(page):
            self.remove_tab_changed(page)

    def user_status(self, msg):

        username = msg.username
        page = self.pages.get(username)

        if page is not None:
            self.set_user_status(page.container, username, msg.status)
            page.chat_view.update_user_tag(username)
            page.update_sd_status(msg.status)

        if username == core.users.login_username:
            for page in self.pages.values():
                # We've enabled/disabled away mode, update our username color in all chats
                page.chat_view.update_user_tag(username)

    def show_user(self, username, switch_page=True, remembered=False):

        if username not in self.pages:
            self.pages[username] = page = PrivateChat(self, username)
            tab_position = -1 if remembered else 0

            self.insert_page(
                page.container, username, focus_callback=page.on_focus, close_callback=page.on_close,
                username=username, position=tab_position
            )
            page.set_label(self.get_tab_label_inner(page.container))

        if switch_page:
            # Their messages, also if their card had the whole width
            self.pages[username].sd_set_person_full(False)
            self.set_current_page(self.pages[username].container)
            self.window.change_main_page(self.window.private_page)

    def remove_user(self, username):

        page = self.pages.get(username)

        if page is None:
            return

        if page.container == self.get_current_page():
            self.message_entry.set_parent(None)

            if self.command_help is not None:
                self.command_help.set_menu_button(None)

        page.clear()
        self.remove_page(page.container, page_args=(username,))
        del self.pages[username]
        page.destroy()

        self.message_entry.clear_unsent_message(username)

    def highlight_user(self, username, mention_type, mention_keyword):

        if not username:
            return

        self.highlighted_users[username] = (mention_type, mention_keyword)
        self.window.update_title()
        self.window.application.tray_icon.update()

    def unhighlight_user(self, username):

        if username not in self.highlighted_users:
            return

        del self.highlighted_users[username]
        self.window.update_title()
        self.window.application.tray_icon.update()

    def echo_private_message(self, username, text, message_type):

        page = self.pages.get(username)

        if page is not None:
            page.echo_private_message(text, message_type)

    def message_user(self, msg, **_unused):

        page = self.pages.get(msg.username)

        if page is not None:
            page.message_user(msg)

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

    def user_country(self, username, _country_code):

        page = self.pages.get(username)

        if page is not None:
            page.update_sd_status()

    def server_login(self, msg):

        if not msg.success:
            return

        page = self.get_current_page()
        self.message_entry.set_sensitive(True)

        for tab in self.pages.values():
            tab.update_sd_status()

        for tab in self.pages.values():
            if tab.container == page:
                tab.on_focus()
                break

    def server_disconnect(self, *_args):

        self.message_entry.set_sensitive(False)

        for username, page in self.pages.items():
            page.server_disconnect()
            self.set_user_status(page.container, username, UserStatus.OFFLINE)


class PrivateChat:

    def __init__(self, chats, username):

        (
            self.chat_view_container,
            self.container,
            self.help_button,
            self.log_toggle,
            self.message_entry_container,
            self.search_bar
        ) = ui.load(scope=self, path="privatechat.ui")

        self.username = username
        self.chats = chats
        self.window = chats.window

        self.loaded = False
        self.offline_message = False

        if SOULDIGGER_THEME_ENABLED:
            # The conversation in bubbles, as in phone messaging apps
            from pynicotine.gtkgui.widgets.sdbubbles import BubbleChatView  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.sdbubbles import BubbleSearchBar  # pylint: disable=import-outside-toplevel

            self.chat_view = BubbleChatView(
                self.chat_view_container, message_entry=self.chats.message_entry,
                username_event=self.username_event
            )
            self.chat_view.set_empty_state(_("You haven't written to each other yet"))
            self.search_bar = BubbleSearchBar(
                self.chat_view, self.search_bar,
                controller_widget=self.container, focus_widget=self.chats.message_entry,
                placeholder_text=_("Search chat log…")
            )
        else:
            self.chat_view = ChatView(
                self.chat_view_container, message_entry=self.chats.message_entry, editable=False,
                horizontal_margin=10, vertical_margin=5, pixels_below_lines=2,
                username_event=self.username_event
            )

            # Text Search
            self.search_bar = TextSearchBar(
                self.chat_view.widget, self.search_bar,
                controller_widget=self.container, focus_widget=self.chats.message_entry,
                placeholder_text=_("Search chat log…")
            )

        self.log_toggle.set_active(username in config.sections["logging"]["private_chats"])
        self.toggle_chat_buttons()

        if GTK_API_VERSION >= 4:
            inner_button = next(iter(self.help_button))
            add_css_class(widget=inner_button, css_class="image-button")

        self.sd_status_label = None
        self.sd_person_pane = self.sd_pane_button = None
        self.sd_is_person_full = self.sd_is_full_for_width = False

        if SOULDIGGER_THEME_ENABLED:
            # A header with the person, the conversation in a card
            from pynicotine.gtkgui.sddiscover import PersonHead

            self.sd_head = PersonHead(lambda *_args: self.sd_show_person("profile"))
            self.sd_head.name_label.set_text(username)
            self.sd_head.avatar.set_username(username)
            self.sd_head.open_button.set_visible(False)  # in the card beside it
            header = self.sd_head.widget
            header.set_visible(True)
            self.sd_status_label = self.sd_head.info_label
            self.sd_header_avatar = self.sd_head.avatar
            self.update_sd_status()
            content = self.container.get_first_child()
            content.prepend(header)
            add_css_class(content, "sd-chat-card")
            add_css_class(content, "sd-chat-private")
            # The conversation takes the width between the inbox and the person's card
            self.help_button.set_visible(False)

        self.popup_menu_user_chat = _ConversationUserMenu(
            self.window.application, page=self, parent=self.chat_view.widget, connect_events=False,
            username=username, tab_name="privatechat"
        )
        self.popup_menu_user_tab = _ConversationUserMenu(
            self.window.application, page=self, callback=self.on_popup_menu_user, username=username,
            tab_name="privatechat"
        )

        for menu in (self.popup_menu_user_chat, self.popup_menu_user_tab):
            menu.add_items(
                ("", None),
                ("#" + _("Close All Tabs…"), self.on_close_all_tabs),
                ("#" + _("_Close Tab"), self.on_close)
            )

        if SOULDIGGER_THEME_ENABLED:
            self._sd_add_header_actions(header)
            self._sd_add_person_pane()

        self.popup_menu = PopupMenu(self.window.application, self.chat_view.widget, self.on_popup_menu_chat)
        self.popup_menu.add_items(
            ("#" + _("Reply"), self.on_reply_message),
            ("", None),
            ("#" + _("Find…"), self.on_find_chat_log),
            ("", None),
            ("#" + _("Copy"), self.chat_view.on_copy_text),
            ("#" + _("Copy Link"), self.chat_view.on_copy_link),
            ("#" + _("Copy All"), self.chat_view.on_copy_all_text),
            ("", None)
        )
        if not self.window.application.isolated_mode:
            self.popup_menu.add_items(
                ("#" + _("View Chat Log"), self.on_view_chat_log)
            )
        self.popup_menu.add_items(
            ("#" + _("Delete Chat Log…"), self.on_delete_chat_log),
            ("", None),
            ("#" + _("Clear Message View"), self.chat_view.on_clear_all_text),
            ("", None),
            user_actions_item(self.popup_menu_user_tab),
        )

        self.popup_menus = (self.popup_menu, self.popup_menu_user_chat, self.popup_menu_user_tab)

        self.prepend_old_messages()

    def load(self):
        idle_add(self.read_private_log_finished)
        self.loaded = True

    def read_private_log_finished(self):

        if not hasattr(self, "chat_view"):
            # Tab was closed
            return

        self.chat_view.scroll_bottom()
        self.chat_view.auto_scroll = True

    def prepend_old_messages(self):

        log_lines = log.read_log(
            folder_path=log.private_chat_folder_path,
            basename=self.username,
            num_lines=config.sections["logging"]["readprivatelines"]
        )

        if not log_lines:
            return

        self.chat_view.prepend_log_lines(log_lines, login_username=config.sections["server"]["login"])

    def update_sd_status(self, status=None):
        """The name and "Online now" in the header."""

        if self.sd_status_label is None:
            return

        if status is None:
            # Still None while the server hasn't said it: no dot, and only the country beside the name
            status = core.users.statuses.get(self.username)

            if core.users.login_status == UserStatus.OFFLINE:
                status = UserStatus.OFFLINE

        # While you're not connected, "Reconnecting…" instead of a status nobody knows
        from pynicotine.gtkgui.sdstatus import describe_person_status  # pylint: disable=import-outside-toplevel
        text = describe_person_status(status, self.window)

        # "Online now · Spain", the country from their address
        country_code = core.users.countries.get(self.username)
        country = core.network_filter.COUNTRIES.get(country_code) if country_code else None
        country = format_country(country_code, country)  # "🇸🇦 Saudi Arabia"

        if country and core.users.login_status != UserStatus.OFFLINE:
            text = " · ".join(part for part in (text, country) if part)

        self.sd_status_label.set_text(text)
        self.sd_header_avatar.set_status(status)

        if getattr(self, "sd_person_pane", None) is not None:
            # With their card on screen, the line also says their city and when you first wrote to each other
            self.sd_refresh_intro()

    def server_disconnect(self):
        self.offline_message = False
        self.chat_view.update_user_tags()
        # The strip at the top updates it again once it knows "Reconnecting…" or "You're not connected"
        self.update_sd_status()

    def clear(self):
        self.chat_view.clear()

    def destroy(self):

        for menu in self.popup_menus:
            menu.destroy()

        self.chat_view.destroy()
        self.search_bar.destroy()
        self.__dict__.clear()

    def set_label(self, label):
        self.popup_menu_user_tab.set_parent(label)

    def on_reply_message(self, *_args):

        username, message = self.chat_view.get_message_for_current_pos()

        if username:
            self.chats.message_entry.reply_to(username, message)

    def on_popup_menu_chat(self, menu, _widget):

        self.popup_menu_user_tab.toggle_user_items()

        menu.actions[_("Copy")].set_enabled(self.chat_view.get_has_selection())
        menu.actions[_("Copy Link")].set_enabled(bool(self.chat_view.get_url_for_current_pos()))
        menu.actions[_("Reply")].set_enabled(bool(self.chat_view.get_message_for_current_pos()[0]))

    def _sd_add_person_pane(self):
        """The conversation and the user's card on its right take half of the width each."""

        from pynicotine.gtkgui.sdchatperson import CONVERSATION_MAX_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdchatperson import CONVERSATION_MIN_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdchatperson import ChatPersonPane  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import split_in_half  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import side_column  # pylint: disable=import-outside-toplevel

        self.sd_person_pane = ChatPersonPane(self.window, self.username, self.sd_head,
                                             on_full_changed=self.sd_set_person_full)
        # The card doesn't set the window's minimum width: it hides by itself when the conversation would be narrower
        # than CONVERSATION_MIN_WIDTH, also with Profile or Folders open in it
        self.sd_person_holder = side_column(self.sd_person_pane.widget, CONVERSATION_MIN_WIDTH,
                                            on_change=self._sd_on_person_fits_changed)
        # In a narrower window the conversation shrinks first
        self.sd_conversation = self.container.get_first_child()
        self.container.remove(self.sd_conversation)
        self.sd_conversation_half = split_in_half(self.sd_conversation, self.sd_person_holder, CONVERSATION_MAX_WIDTH)
        self.container.append(self.sd_conversation_half)
        self.container.append(self.sd_person_holder)

        # The search field (hidden until Ctrl+F) asked for about 900 px and made the conversation wider
        # than its half; it takes the width it's given
        entry = getattr(self.search_bar, "entry", None)

        if entry is not None:
            entry.set_max_width_chars(24)

        # The card is always there (no button to hide it: without it the conversation got too wide). Only a window too
        # narrow for both hides it

        if hasattr(self.chat_view, "link_callback"):
            self.chat_view.link_callback = self.on_sd_link

        # The choice is the same for every conversation: each one follows it when it's shown
        self.container.connect("map", lambda *_args: self.sd_sync_person_pane())
        self.sd_sync_person_pane()
        self._sd_update_name_link()

    def sd_is_person_beside(self):
        """Their card is on screen beside the chat, not hidden by a window too narrow for both."""

        return self.sd_person_pane is not None and not self.sd_person_holder.sd_hidden_by_width

    def _sd_update_name_link(self):
        """The name in the header opens the card only when it isn't beside the chat."""

        self.sd_head.widget.sd_set_name_link(not self.sd_is_person_beside())

    def sd_sync_person_pane(self):

        chosen = True

        # It hides by itself when the conversation would be too narrow beside it, and comes back when there's room
        self.sd_person_pane.widget.set_visible(chosen)

        if (self.username not in core.users.countries and core.users.login_status != UserStatus.OFFLINE
                and not getattr(self, "sd_country_asked", False)):
            # The country comes from their address, as in the rooms and their profile
            self.sd_country_asked = True
            core.users.request_ip_address(self.username)

        self.sd_refresh_intro()

    def sd_refresh_intro(self):

        if self.sd_person_pane is None or not self.sd_person_pane.widget.get_visible():
            return

        first_moment = next((entry[1] for entry in self.chat_view.entries
                             if entry[0] == "message" and entry[1] is not None), None)
        self.sd_person_pane.refresh(first_moment=first_moment)

    def on_sd_link(self, url):
        """A folder of theirs, from a link in the chat, opens in the card beside it."""

        from pynicotine.gtkgui.sdchatperson import split_soulseek_url  # pylint: disable=import-outside-toplevel

        owner, path = split_soulseek_url(url)
        pane = getattr(self, "sd_person_pane", None)

        if owner != self.username or pane is None:
            return False

        self.sd_show_person("folders", path=path)
        return True

    # The user's card, beside the chat or at full width #

    def sd_show_person(self, mode, path=None, is_full=False, remember=True):
        """Their profile or folders ("profile", "folders") in the card beside the chat. is_full gives the card the whole
        width; so does a window too narrow for both, until there's room for the chat again. remember: Back returns to
        the chat."""

        pane = getattr(self, "sd_person_pane", None)

        if pane is None:
            if mode == "profile":
                core.userinfo.show_user(self.username)
            else:
                core.userbrowse.browse_user(self.username, path=path)
            return

        if is_full:
            self.sd_set_person_full(True, remember=remember)

        elif not self.sd_is_person_full:
            # A chat that has just opened knows whether both fit once it has a width
            self.container.add_tick_callback(self._sd_make_room_for_person, {"frames": 0}, remember)

        pane.show_mode(mode, path)

    def _sd_make_room_for_person(self, container, _clock, state, remember):

        if not self.__dict__:
            # Conversation was closed
            return False

        # The holder looks at the width in the first frame that has one
        if container.get_width() > 0:
            state["frames"] += 1

        if state["frames"] < 2:
            return True

        if self.sd_person_holder.sd_hidden_by_width and not self.sd_is_person_full:
            self.sd_set_person_full(True, remember=remember)
            self.sd_is_full_for_width = True

        return False

    def _sd_on_person_fits_changed(self, is_hidden):

        if not self.__dict__:
            # Conversation was closed
            return

        self._sd_update_name_link()
        self.sd_person_pane.set_hidden(is_hidden)

        if not is_hidden and self.sd_is_full_for_width:
            self.sd_set_person_full(False)
            return

        self.sd_sync_person_pane()

    def sd_set_person_full(self, is_full, remember=True):
        """The card takes the place of the chat too, or goes back beside it. remember: Back returns to the chat."""

        self.sd_is_full_for_width = False

        if is_full == self.sd_is_person_full:
            return

        chrome = getattr(self.window, "sd_chrome", None)

        if is_full and remember and chrome is not None and self.sd_is_current():
            chrome.remember_current_place()

        self.sd_is_person_full = is_full
        self.sd_person_holder.sd_is_alone = is_full
        self.sd_conversation_half.set_visible(not is_full)
        # The chat gave the row its height
        self.sd_person_holder.set_vexpand(is_full or self.sd_person_pane.widget.get_vexpand())
        self.sd_person_holder.set_visible(is_full or not self.sd_person_holder.sd_hidden_by_width)
        self.sd_person_pane.set_full(is_full)

        if is_full:
            return

        if self.sd_is_current():
            if chrome is not None:
                chrome.forget_current_place()

            # What arrived while the chat was hidden has now been seen
            self.chats.remove_tab_changed(self.container)
            self.on_focus()

    def sd_is_current(self):
        """This conversation is the one on screen (its card may be at full width)."""

        return (self.chats.get_current_page() == self.container
                and self.window.current_page_id == self.window.private_page.id)

    def _sd_add_header_actions(self, header):
        """··· on the right of the header. No Profile and Folders buttons here: with the card open they would repeat
        it. In a window too narrow for the card, the name and ··· › Profile open it at full width."""

        more_button = Gtk.Button(icon_name="sd-more-symbolic", tooltip_text=_("More"), valign=Gtk.Align.CENTER)
        add_css_class(more_button, "flat")
        add_css_class(more_button, "sd-icon-button")
        more_button.connect("clicked", self._sd_on_header_more_clicked)
        header.append(more_button)

    def _sd_on_header_more_clicked(self, button):

        self.popup_menu_user_tab.update_model()
        self.popup_menu_user_tab.toggle_user_items()

        popover = Gtk.PopoverMenu(menu_model=self.popup_menu_user_tab.model, has_arrow=False,
                                  halign=Gtk.Align.END)
        popover.set_parent(button)
        popover.connect("closed", lambda popover: idle_add(popover.unparent))
        popover.popup()

    def on_popup_menu_user(self, _menu, _widget):
        self.popup_menu_user_tab.toggle_user_items()

    def toggle_chat_buttons(self):
        self.log_toggle.set_visible(not config.sections["logging"]["privatechat"])

    def on_log_toggled(self, *_args):

        if not self.log_toggle.get_active():
            if self.username in config.sections["logging"]["private_chats"]:
                config.sections["logging"]["private_chats"].remove(self.username)
            return

        if self.username not in config.sections["logging"]["private_chats"]:
            config.sections["logging"]["private_chats"].append(self.username)

    def on_find_chat_log(self, *_args):
        self.search_bar.set_visible(True)

    def on_view_chat_log(self, *_args):
        log.open_log(log.private_chat_folder_path, self.username)

    def on_delete_chat_log_response(self, *_args):

        if not self.__dict__:
            # Tab was closed
            return

        log.delete_log(log.private_chat_folder_path, self.username)
        self.chats.window.application.chat_history.remove_user(self.username)
        self.chats.username_combobox.remove_id(self.username)
        self.chat_view.clear()

    def on_delete_chat_log(self, *_args):

        OptionDialog(
            application=self.window.application,
            title=_("Delete Logged Messages?"),
            message=_("What this computer has saved from this conversation is deleted. It can't be undone."),
            buttons=[
                ("cancel", _("_Cancel")),
                ("ok", _("Delete"))
            ],
            destructive_response_id="ok",
            callback=self.on_delete_chat_log_response
        ).present()

    def _show_notification(self, text, mention_type, mention_keyword):

        if core.privatechat.is_chat_request(self.username):
            # Message requests wait quietly in their own row, with no count, flashing or notifications
            return

        is_buddy = (self.username in core.buddies.users)

        self.chats.request_tab_changed(self.container, is_important=is_buddy or mention_type != MentionType.NONE)

        if mention_type == MentionType.SELF:
            log.add(_("%(user)s mentioned you in a private message") % {"user": self.username})

        elif mention_type == MentionType.KEYWORD:
            log.add(_("Keyword %(keyword)s mentioned by %(user)s in private") % {
                "keyword": mention_keyword,
                "user": self.username
            })

        if self.chats.is_page_on_screen(self.container):
            # Don't show notifications if the chat is open and the window is in use
            return

        # Update tray icon and show urgency hint
        self.chats.highlight_user(self.username, mention_type, mention_keyword)

        if config.sections["notifications"]["notification_popup_private_mention"]:
            if mention_type == MentionType.SELF:
                core.notifications.show_private_chat_notification(
                    self.username, text,
                    title=_("Mentioned by %(user)s in Private") % {"user": self.username}
                )
                return

            if mention_type == MentionType.KEYWORD:
                core.notifications.show_private_chat_notification(
                    self.username, text,
                    title=_("Keyword %(keyword)s Mentioned by %(user)s in Private") % {
                        "keyword": mention_keyword,
                        "user": self.username
                    }
                )
                return

        if config.sections["notifications"]["notification_popup_private_message"]:
            core.notifications.show_private_chat_notification(
                self.username, text,
                title=_("Private Message from %(user)s") % {"user": self.username}
            )

    def message_user(self, msg):

        is_outgoing_message = (msg.message_id is None)
        is_new_message = msg.is_new_message
        message_type = msg.message_type
        mention_type = msg.mention_type
        mention_keyword = msg.mention_keyword

        username = msg.username
        tag_username = (core.users.login_username if is_outgoing_message else username)

        timestamp = msg.timestamp if not is_new_message else None
        timestamp_format = config.sections["logging"]["private_timestamp"]
        message = msg.message

        if not is_outgoing_message and self.sd_is_person_full and not self.sd_is_current():
            # When you come back you see what they wrote, not their card on top of it
            self.sd_set_person_full(False)

        if not is_outgoing_message:
            self._show_notification(message, mention_type, mention_keyword)

        # Also what arrives while you're away, under a While you were away line
        is_away = core.users.login_status == UserStatus.AWAY

        if not is_outgoing_message and (not is_new_message or is_away):
            if not self.offline_message:
                if self.chat_view.sd_columns:
                    self.chat_view.add_divider(_("While you were away"))
                else:
                    self.chat_view.add_line(
                        _("* Messages sent while you were offline"), message_type=MessageType.HILITE,
                        timestamp_format=timestamp_format
                    )
                self.offline_message = True

        else:
            self.offline_message = False

        if mention_type != MentionType.NONE:
            message_type = MessageType.HILITE

        self.chat_view.add_line(
            message, message_type=message_type, timestamp=timestamp, timestamp_format=timestamp_format,
            username=tag_username
        )
        self.chats.window.application.chat_history.update_user(username, message)
        self.chats.username_combobox.append(username)

    def echo_private_message(self, message, message_type):

        if message_type != MessageType.COMMAND:
            timestamp_format = config.sections["logging"]["private_timestamp"]
        else:
            timestamp_format = None

        self.chat_view.add_line(message, message_type=message_type, timestamp_format=timestamp_format)

    def username_event(self, pos_x, pos_y, username):

        self.popup_menu_user_chat.update_model()
        self.popup_menu_user_chat.set_user(username)
        self.popup_menu_user_chat.toggle_user_items()
        self.popup_menu_user_chat.popup(pos_x, pos_y)

    def update_tags(self):
        self.chat_view.update_tags()

    def on_focus(self, *_args):

        if self.window.current_page_id == self.window.private_page.id and not self.sd_is_person_full:
            widget = self.chats.message_entry if self.chats.message_entry.get_sensitive() else self.chat_view
            widget.grab_focus()

        return True

    def on_close(self, *_args):
        core.privatechat.remove_user(self.username)

    def on_close_all_tabs(self, *_args):
        self.chats.remove_all_pages()

    def update_room_user_completions(self):
        self.update_completions(core.privatechat.completions.copy())

    def update_completions(self, completions):

        # Tab-complete the recipient username
        completions.add(self.username)

        self.chats.message_entry.set_completions(completions)
