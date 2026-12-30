# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2008-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2007 gallows <g4ll0ws@gmail.com>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gio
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
from pynicotine.i18n import elide_before_name
from pynicotine.logfacility import log
from pynicotine.slskmessages import MentionType
from pynicotine.slskmessages import MessageType
from pynicotine.slskmessages import UserStatus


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
        self._closing_username = None

        for event_name, callback in (
            ("clear-private-messages", self.clear_messages),
            ("echo-private-message", self.echo_private_message),
            ("private-messages-in-doubt", self.private_messages_in_doubt),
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
        username = config.sections["souldigger"]["last_chat"]
        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is not None and chrome.chat_sidebar.is_empty_conversation(username):
            # You opened it and never wrote to them
            username = chrome.chat_sidebar.get_latest_conversation() or username

        last_page = self.pages.get(username)

        if last_page is not None:
            # Chat opens the conversation you had open, not the first of the list
            self.set_current_page(last_page.container)

        self._restore_unread()

        for username in self.window.application.chat_history.list_view.iterators:
            self.username_combobox.append(username)

    def _restore_unread(self):
        """What you hadn't seen when the program was closed is still new, if its text was saved."""

        unread_chats = config.sections["souldigger"]["unread_chats"]

        for username, count in list(unread_chats.items()):
            page = self.pages.get(username)

            if page is None or not (config.sections["logging"]["privatechat"]
                                    or username in config.sections["logging"]["private_chats"]):
                del unread_chats[username]
                continue

            self.request_tab_changed(page.container)

            if page.container in self.unread_pages:
                self.unread_counts[page.container] = unread_chats[username] = count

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
        """What arrives with the window in the tray or behind another one isn't being read: it's new."""
        return super().is_page_on_screen(page) and self.window.is_active()

    def _get_username(self, page):
        return next((username for username, tab in self.pages.items() if tab.container == page), None)

    def _append_unread_page(self, page, is_important=False):

        has_tab_changed = super()._append_unread_page(page, is_important)
        config.sections["souldigger"]["unread_chats"][self._get_username(page)] = self.unread_counts[page]
        idle_add(self._sd_update_counts)
        return has_tab_changed

    def _remove_unread_page(self, page):
        """The tray icon and the window title forget a message together with the badge of its conversation."""

        super()._remove_unread_page(page)
        username = self._get_username(page)

        if username is None:
            return

        self.unhighlight_user(username)

        if username != self._closing_username:
            config.sections["souldigger"]["unread_chats"].pop(username, None)
            idle_add(self._sd_update_counts)

    def _sd_update_counts(self):
        """The numbers in the list and up top follow at once."""

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is not None and self.widget is not None:
            chrome.update_counts()
            chrome.chat_sidebar.refresh()
            chrome.bell.on_chats_changed()

        return False

    # Back, and where you were #

    def sd_get_place_state(self):
        """Who the conversation is with, for the text of the back button."""

        page = self.get_current_page()
        return next((username for username, tab in self.pages.items() if tab.container == page), None)

    def sd_leave_subview(self, stay=False):
        """Out of the archived conversations; in a narrow window, then to the list."""
        return self.window.sd_chrome.chat_sidebar.leave_subview(stay)

    def sd_go_to_start(self):
        """The list of conversations, with the one you had chosen."""
        self.sd_leave_subview(stay=True)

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

        # Closed with the program, not by you: what you haven't seen is still new the next time
        self._closing_username = username if username in config.sections["privatechat"]["users"] else None
        self.remove_page(page.container, page_args=(username,))
        self._closing_username = None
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

    def private_messages_in_doubt(self, username, num_messages):

        page = self.pages.get(username)

        if page is not None:
            page.show_messages_in_doubt(num_messages)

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
            # The messages with the picture, name and time of each person (sdbubbles)
            from pynicotine.gtkgui.widgets.sdbubbles import BubbleChatView  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.sdbubbles import BubbleSearchBar  # pylint: disable=import-outside-toplevel

            self.chat_view = BubbleChatView(
                self.chat_view_container, message_entry=self.chats.message_entry,
                username_event=self.username_event
            )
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
        self.sd_person_pane = None

        if SOULDIGGER_THEME_ENABLED:
            # A header with the person, the conversation in a card
            from pynicotine.gtkgui.sddiscover import PersonHead

            self.sd_head = PersonHead(lambda *_args: self.sd_show_profile())
            self.sd_head.name_label.set_text(username)
            self.sd_head.avatar.set_username(username)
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

        self.popup_menu_user_chat = UserPopupMenu(
            self.window.application, parent=self.chat_view.widget, connect_events=False,
            username=username, tab_name="privatechat"
        )
        self.popup_menu_user_tab = UserPopupMenu(
            self.window.application, callback=self.on_popup_menu_user, username=username,
            tab_name="privatechat"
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

        if SOULDIGGER_THEME_ENABLED:
            self._sd_show_start(num_lines=len(log_lines or ()))

        if not log_lines:
            return

        self.chat_view.prepend_log_lines(log_lines, login_username=config.sections["server"]["login"])

    def _sd_show_start(self, num_lines):
        """Before the first message, that the conversation begins there. Not when the log has older messages than the
        ones shown, nor when nothing is saved: then nobody knows."""

        is_logged = (config.sections["logging"]["privatechat"]
                     or self.username in config.sections["logging"]["private_chats"])

        if not is_logged:
            self.chat_view.set_empty_state(_("You haven't written to each other yet"))
            return

        if num_lines and num_lines >= config.sections["logging"]["readprivatelines"]:
            return

        from pynicotine.gtkgui.sdchatstart import ChatStart  # pylint: disable=import-outside-toplevel
        self.chat_view.set_start(ChatStart(self.username).widget)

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
        """The user's card on the right of the conversation, which takes the rest of the width."""

        from pynicotine.gtkgui.sdchatperson import CONVERSATION_MIN_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdchatperson import ChatPersonPane  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import side_column  # pylint: disable=import-outside-toplevel

        self.sd_person_pane = ChatPersonPane(self.window, self.username, self.sd_head)
        # The card doesn't set the window's minimum width: it hides by itself when the conversation would be narrower
        # than CONVERSATION_MIN_WIDTH
        self.sd_person_holder = side_column(self.sd_person_pane.widget, CONVERSATION_MIN_WIDTH,
                                            on_change=self._sd_on_person_fits_changed, fixed_width=True)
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
        """The name in the header opens their profile, and has its buttons, only when it isn't beside the chat."""

        self.sd_head.widget.sd_set_name_link(not self.sd_is_person_beside())
        self.sd_head_buttons.set_visible(not self.sd_is_person_beside())

    def sd_sync_person_pane(self):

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
        """A folder of theirs, from a link in the chat."""

        from pynicotine.gtkgui.sdchatperson import split_soulseek_url  # pylint: disable=import-outside-toplevel

        owner, path = split_soulseek_url(url)

        if owner != self.username:
            return False

        core.userbrowse.browse_user(owner, path=path)
        return True

    def sd_show_profile(self):
        """Their whole profile, in Users."""
        self.window.userbrowse.sd_open_person(self.username)

    def _sd_on_person_fits_changed(self, is_hidden):

        if not self.__dict__:
            # Conversation was closed
            return

        self._sd_update_name_link()
        self.sd_person_pane.set_hidden(is_hidden)
        self.sd_sync_person_pane()

    def _sd_add_header_actions(self, header):
        """··· on the right of the header. Before it, Folders and Profile while the card, that has them, doesn't fit."""

        self.sd_head_buttons = Gtk.Box(spacing=8, visible=False, valign=Gtk.Align.CENTER)

        for icon_name, tooltip, callback in (
            ("sd-folder-symbolic", _("Folders"), lambda *_args: core.userbrowse.browse_user(self.username)),
            ("sd-person-symbolic", _("Profile"), lambda *_args: self.sd_show_profile())
        ):
            button = Gtk.Button(icon_name=icon_name, tooltip_text=tooltip)
            button.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
            add_css_class(button, "flat")
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", callback)
            self.sd_head_buttons.append(button)

        header.append(self.sd_head_buttons)

        more_button = Gtk.Button(icon_name="sd-more-symbolic", tooltip_text=_("More"), valign=Gtk.Align.CENTER)
        add_css_class(more_button, "flat")
        add_css_class(more_button, "sd-icon-button")
        more_button.connect("clicked", self._sd_on_header_more_clicked)
        header.append(more_button)

    def _sd_on_header_more_clicked(self, button):

        menu = Gio.Menu()

        if not self.sd_is_person_beside():
            # What their card has, with its own ···, while it isn't on screen: the same menu as in the list
            self.popup_menu_user_tab.update_model()
            self.popup_menu_user_tab.toggle_user_items()
            menu.append_section(None, self.popup_menu_user_tab.model)

        menu.append_section(None, self.window.sd_chrome.chat_sidebar.create_conversation_section(self.username))

        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False,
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
            # Message requests wait in their own row, with their count but no flashing or notifications
            self.chats.request_tab_changed(self.container)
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
                title=elide_before_name(
                    _("Private Message from %(user)s") % {"user": self.username}, self.username)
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

    def show_messages_in_doubt(self, num_messages):
        """The connection died right after you wrote: a line under your messages says that they may not have arrived."""

        text = ngettext(
            "The connection was lost. Your last message may not have arrived.",
            "The connection was lost. Your last %(num)s messages may not have arrived.",
            num_messages
        ) % {"num": num_messages}

        if SOULDIGGER_THEME_ENABLED:
            self.chat_view.add_event(text)
        else:
            self.echo_private_message(text, MessageType.LOCAL)

    def username_event(self, pos_x, pos_y, username):

        self.popup_menu_user_chat.update_model()
        self.popup_menu_user_chat.set_user(username)
        self.popup_menu_user_chat.toggle_user_items()
        self.popup_menu_user_chat.popup(pos_x, pos_y)

    def update_tags(self):
        self.chat_view.update_tags()

    def on_focus(self, *_args):

        if self.window.current_page_id == self.window.private_page.id:
            widget = self.chats.message_entry if self.chats.message_entry.get_sensitive() else self.chat_view
            widget.grab_focus()

        return True

    def on_close(self, *_args):
        core.privatechat.remove_user(self.username)

    def update_room_user_completions(self):
        self.update_completions(core.privatechat.completions.copy())

    def update_completions(self, completions):

        # Tab-complete the recipient username
        completions.add(self.username)

        self.chats.message_entry.set_completions(completions)
