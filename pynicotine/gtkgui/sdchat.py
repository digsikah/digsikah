# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Social: its views in the first row, the list of each one (your users with their chats, or the rooms) and the
conversation beside it.

The room and conversation pages are Nicotine+'s own, with their tabs hidden. The same list widget is moved between
the Private Messages and Chat Rooms pages, so both look like one screen."""

import time

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import PAGE_MARGIN
from pynicotine.gtkgui.sdlayout import add_header_reference
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import nav_list
from pynicotine.gtkgui.sdlayout import selector_bar
from pynicotine.gtkgui.sdlayout import shrinkable
from pynicotine.gtkgui.sdlayout import side_column
from pynicotine.gtkgui.sdlistdetail import ListCard
from pynicotine.gtkgui.sdlistdetail import two_line_row
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.textview import AUTOMATIC_MESSAGE_PREFIX
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize


def _conversation_time(moment):
    """The hour today, else "Yesterday", the day of the week or the date: the time of a conversation in the list."""

    if time.localtime(moment)[:3] == time.localtime()[:3]:
        return time.strftime("%H:%M", time.localtime(moment))

    return ChatView.sd_day_text(moment)


def _menu_item(label):
    """A menu item with its icon, as Folders, Profile, Follow and Ban above it: a menu doesn't mix rows with and without
    icons."""

    from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon  # pylint: disable=import-outside-toplevel

    item = Gio.MenuItem.new(label, None)
    icon_name = get_menu_icon(label)

    if icon_name is not None:
        item.set_icon(Gio.ThemedIcon.new(icon_name))

    return item


class ChatSidebar:

    # Social: the list of your users is on the left of their conversations ("private") and of the profiles you opened
    # ("userbrowse"); the rooms ("chatrooms") have a list of their own, the same piece
    PAGE_IDS = ("private", "chatrooms", "userbrowse")
    INBOX_WIDTH = 360  # a side list is 360 px everywhere (Discover, Locks)
    EXPLORE_WIDTH = 280
    # The narrowest window (effective px) where every page of Social fits beside a 360 px list (the widest, someone's
    # page, needs about 1175)
    ROOMY_WINDOW_WIDTH = 1200
    # Under this, the field gets as narrow as it goes, so the first row fits
    FIELD_WINDOW_WIDTH = 1000
    FIELD_MIN_WIDTH = 180

    def __init__(self, window):

        self.window = window
        self._rows = {}             # (kind, name): (row, count label)
        self._refresh_timer_id = None
        self.person_menu = None
        self._filling_rooms = False  # the list picks a room by itself: nothing opens
        self.room_detail = None  # the chosen room
        self._refill_id = None
        self.server_rooms = []         # [(num_users, name, is_private)], busiest first
        self._room_list_requested = 0
        self._room_list_since = None  # since when the list has been on its way (None: not waiting)
        self._room_list_timer_id = None
        self._filter_text = ""
        self._requests_expanded = False
        self._request_names = set()
        self._archive_view = False      # the archived conversations in place of your users
        self._found_text = None  # what the search found inside the conversations, for this text
        self._found = []
        self._text_search_timer_id = None
        self._auto_archive_checked = 0
        self.is_compact = False  # the list as a strip of pictures, so the user's card fits beside it
        self.active_page_id = "private"
        self.rooms_directory_shown = False  # a room you aren't in is chosen, with what we know about it
        self._last_chat = None  # what Users goes back to: (kind, name)
        self._opened_at = {}  # username: when you opened their profile
        self._peeked_username = None  # someone without messages you're just looking at
        self._has_results = False
        self._field_width = None

        # Leave a room or close a conversation from its row (right click or ✕), like Windows 11 tabs
        actions = Gio.SimpleActionGroup()
        for action_name, callback in (("leave-room", self.on_leave_room_action),
                                      ("close-chat", self.on_close_chat_action),
                                      ("toggle-pin", self.on_toggle_pin_action),
                                      ("toggle-room-pin", self.on_toggle_room_pin_action),
                                      ("toggle-mute", self.on_toggle_mute_action),
                                      ("search-room", self.on_search_room_action)):
            action = Gio.SimpleAction(name=action_name, parameter_type=GLib.VariantType("s"))
            action.connect("activate", callback)
            actions.add_action(action)
        window.widget.insert_action_group("sdchat", actions)
        _ACTIONS[:] = [actions]

        # The views of the section start the first row, as in Transfers and Shared folders
        self.view_selector, self.view_buttons = selector_bar((
            ("users", _("Users")),
            ("discover", _("Discover")),
            ("rooms", _("Rooms"))
        ), self.on_view_clicked)
        # Someone wrote your name in a room: a dot, as in the tab of Social
        self.mention_dot = Gtk.Box(visible=False, valign=Gtk.Align.CENTER)
        add_css_class(self.mention_dot, "sd-dot")
        add_css_class(self.mention_dot, "sd-new")
        self.view_buttons["rooms"].get_child().append(self.mention_dot)

        # "New message" goes in the first row of the page, beside the field: an icon, as ··· next to it
        self.new_message_button = Gtk.Button(icon_name="sd-fl-chat-add-symbolic", valign=Gtk.Align.CENTER,
                                             tooltip_text=_("New message"), visible=True)
        add_css_class(self.new_message_button, "flat")
        add_css_class(self.new_message_button, "sd-icon-button")
        self.new_message_button.connect("clicked", self.on_new_message)
        self.new_message_button.update_property([Gtk.AccessibleProperty.LABEL], [_("New message")])

        self.search_entry = Gtk.SearchEntry(visible=True)
        self.search_entry.add_css_class("sd-panel-search")
        add_css_class(self.search_entry, "sd-chat-search")
        self.search_entry.connect("activate", self.on_search_activate)
        self.search_entry.connect("search-changed", self.on_search_changed)

        # One field for the whole section, in the first row of the page, always open, with "New message" beside it.
        # Where you are goes on the left of the row (on someone's page, with their Profile and Folders) and what you can
        # do on the right, as in every section
        self.first_row = Gtk.Box(spacing=GAP, visible=True, hexpand=True)
        add_css_class(self.first_row, "sd-social-first-row")
        self.search_entry.set_hexpand(False)
        self.search_entry.set_placeholder_text(_("Search for a user, a conversation or a room"))
        self.search_field_strut = Gtk.Box(visible=True, hexpand=False)
        self.search_field_strut.append(self.search_entry)
        self.search_entry.set_hexpand(True)
        self.first_row.append(self.view_selector)
        self.page_bar = Gtk.Box(spacing=8, visible=True, hexpand=True)
        self.first_row.append(self.page_bar)
        self.first_row.append(self.search_field_strut)
        self.search_field_strut.set_hexpand(False)
        self.first_row.append(self.new_message_button)
        # An empty strut with the selector's sizes (28 px buttons inside 2 px of padding), so the row is as tall
        # as the selector rows also at 125 % and 175 %, where each size is rounded on its own
        row_strut = Gtk.Box(can_target=False, visible=True)
        add_css_class(row_strut, "sd-social-row-strut")
        self.search_field_strut.prepend(row_strut)
        # As tall as the first row of every section (so the box below starts at the same height), and it never sets the
        # window's minimum width
        self.first_row_holder = shrinkable(self.first_row)

        self._is_roomy = True
        self.first_row_holder.add_tick_callback(self._on_width_tick)

        self._build_users_card()
        self._build_rooms_card()
        self.widget.set_hexpand(False)
        self._rows_boxes = {}
        self._switcher_rows = {}

        for page_id in self.PAGE_IDS:
            tab = window.tabs[page_id]
            tab.sd_hide_tabs = True
            tab.widget.set_show_tabs(False)

            # The main notebook shows and hides the first child of each page, so the list goes in a
            # box that takes the place of that child
            content = next(iter(tab.page))
            page_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=content.get_visible(), hexpand=True)
            row_box = Gtk.Box(hexpand=True, vexpand=True, visible=True)
            tab.page.remove(content)
            row_box.append(content)
            content.set_visible(True)

            # The first row of the page, above both cards, with the same spacing as the first row of Transfers (the
            # conversation's own toolbar stays hidden)
            switcher_row = Gtk.Box(margin_start=PAGE_MARGIN, margin_end=PAGE_MARGIN, margin_bottom=GAP,
                                   visible=True, spacing=GAP)
            add_css_class(switcher_row, "sd-chat-first-row")
            page_box.append(switcher_row)
            page_box.append(row_box)
            tab.page.prepend(page_box)
            page_box.connect("show", tab.on_show_parent_page)
            self._rows_boxes[page_id] = row_box
            self._switcher_rows[page_id] = switcher_row

            for signal_name in ("page-added", "page-removed", "switch-page"):
                tab.widget.connect(signal_name, self.on_pages_changed)

        # In a narrow window the list and the conversation take turns
        from pynicotine.gtkgui.sdchatnarrow import ChatNarrow  # pylint: disable=import-outside-toplevel
        self.narrow = ChatNarrow(self)

        self._add_rooms()

        # On a small screen (1280×720, or 1366×768 at 125 %) the list becomes a strip of pictures, so the user's card
        # stays beside the conversation
        from pynicotine.gtkgui.sdchatcompact import ChatCompact  # pylint: disable=import-outside-toplevel
        self.compact = ChatCompact(self)

        self.first_row_holder.connect("map", self.on_map)
        events.connect("room-list", self.on_room_list)
        events.connect("server-login", self.on_server_login)
        events.connect("server-disconnect", self.on_server_disconnect)

        # The red ⊘ of a banned user comes and goes at once
        for event_name in ("ban-user", "unban-user", "ignore-user", "unignore-user"):
            events.connect(event_name, self.on_ban_changed)
        self.first_row_holder.connect("unmap", self.on_unmap)

    # Placement #

    def set_active_page(self, page_id):
        """Moves the list into the page that is shown, and hides that page's own toolbar content."""

        if page_id not in self.PAGE_IDS:
            return

        self.active_page_id = page_id
        page = self._rows_boxes[page_id]
        parent = self.widget.get_parent()

        if parent is not page:
            if parent is not None:
                parent.remove(self.widget)

            page.prepend(self.widget)

        # The whole toolbar goes: an empty one still took 12 px and pushed the right card below the left one. The
        # section's field goes in the first row of the page instead
        self.window.tabs[page_id].toolbar.set_visible(False)
        switcher_row = self._switcher_rows[page_id]

        if self.first_row_holder.get_parent() is not switcher_row:
            if self.first_row_holder.get_parent() is not None:
                self.first_row_holder.get_parent().remove(self.first_row_holder)

            switcher_row.append(self.first_row_holder)

        self.narrow.place_back_button(switcher_row)
        self._show_page_bar(page_id)

        if page_id == "chatrooms":
            self.update_directory()
            self.request_room_list()

        self._update_list_width()
        self._update_field()

        # Social opens where you were last
        config.sections["souldigger"]["chat_side"] = "chatrooms" if page_id == "chatrooms" else "private"
        self.refresh()
        self.narrow.apply()

    def _show_page_bar(self, page_id):
        """On a user's page (their Profile and Folders), their selector and bar after the section's."""

        bar = self.page_bar

        while (child := bar.get_first_child()) is not None:
            bar.remove(child)

        users_view = getattr(self.window, "sd_users", None)
        more_button = getattr(users_view, "more_button", None)

        if more_button is not None and more_button.get_parent() is not self.first_row:
            # ··· (banned users, a saved list, recent names) is about people in general, so it stays in Social's first
            # row beside "New message" in every view
            if more_button.get_parent() is not None:
                more_button.get_parent().remove(more_button)

            self.first_row.insert_child_after(more_button, self.new_message_button)

        if page_id != "userbrowse":
            return

        userbrowses = self.window.userbrowse

        if users_view is not None:
            # Discover is in the section's selector
            users_view.view_tabs.set_visible(False)

        for holder in (userbrowses.sd_selector_holder, userbrowses.sd_after_field_holder,
                       userbrowses.sd_tab_bar_holder):
            if holder is None:
                continue

            if holder.get_parent() is not None:
                holder.get_parent().remove(holder)

            bar.append(holder)

        if userbrowses.sd_tab_bar_holder is not None:
            userbrowses.sd_tab_bar_holder.set_hexpand(True)
            userbrowses.sd_tab_bar_holder.set_halign(Gtk.Align.END)

    # The list of your users #

    def _build_users_card(self):
        """The users you follow, the ones you write to and the profiles you opened, in the list box of every page of
        Social. The archived conversations take its place, with ← to come back."""

        self.users_card = card = ListCard(
            _("Users"), on_chip=self.on_users_chip,
            chips=[("all", _("All users"), None),
                   ("following", _("Following"), None),
                   ("news", _("With news"), _("They added folders in the last 30 days"))])
        self.widget = card.widget
        add_css_class(self.widget, "sd-social-users")

        self.archived_back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", visible=False,
                                               valign=Gtk.Align.CENTER, tooltip_text=_("Back to your users"))
        self.archived_back_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Back to your users")])
        add_css_class(self.archived_back_button, "sd-back-arrow")  # the arrow narrows while pressed
        add_css_class(self.archived_back_button, "flat")
        add_css_class(self.archived_back_button, "sd-icon-button")
        self.archived_back_button.connect("clicked", self.on_archived_clicked)
        card.header.prepend(self.archived_back_button)

        body = card.body
        body.remove(card.list)

        # While you type in the field, the first row says what Return does with a name you have no conversation with
        # ("Open the profile of “name”"), as the first row of Discord's or Slack's switcher
        self.profile_list, profile_rows = nav_list((
            ("profile", "sd-person-symbolic", ""),
        ), self.on_profile_row_activated)
        self.profile_row = profile_rows["profile"]
        self.profile_list.set_visible(False)

        # The rooms you're in are in Rooms; here, only the ones with what you type
        self.joined_header = self._section_header(_("Rooms you're in"))
        self.rooms_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=True)
        add_css_class(self.rooms_list, "sd-chat-list")
        self.rooms_list.connect("row-activated", self.on_row_activated)

        self.users_header = self._section_header(_("Users"))

        self.private_list = card.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=True)
        add_css_class(self.private_list, "sd-chat-list")
        add_css_class(self.private_list, "sd-inbox-list")
        self.private_list.set_header_func(self._private_list_header)
        self.private_list.set_sort_func(lambda row_a, row_b: row_a.sd_order - row_b.sd_order)
        self.private_list.connect("row-activated", self.on_row_activated)

        for widget in (self.private_list, self.users_header, self.rooms_list, self.joined_header, self.profile_list):
            body.prepend(widget)

        # "Archived", a row at the end of the list
        self.archived_button = Gtk.Button(visible=False)
        archived_content = Gtk.Box(spacing=12, visible=True)
        archived_content.append(Gtk.Image(icon_name="sd-fl-archive-symbolic", visible=True))
        self.archived_label = Gtk.Label(label=_("Archived"), xalign=0, hexpand=True, visible=True)
        archived_content.append(self.archived_label)
        self.archived_count = Gtk.Label(visible=True)
        add_css_class(self.archived_count, "sd-t2")
        archived_content.append(self.archived_count)
        self.archived_button.set_child(archived_content)
        self.archived_button.set_tooltip_text(
            _("Conversations you archived. One comes back by itself when that person writes to you"))
        add_css_class(self.archived_button, "flat")
        add_css_class(self.archived_button, "sd-social-nav-button")
        self.archived_button.connect("clicked", self.on_archived_clicked)
        body.append(self.archived_button)

    @staticmethod
    def _section_header(title):

        header = Gtk.Box(spacing=8, visible=False)
        add_css_class(header, "sd-social-section")
        header.append(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3, visible=True))
        return header

    # The views of the section #

    def get_view(self):
        """What the first row has chosen: a conversation and someone's page are in "users"."""

        current = self._current()

        if current is not None and (current[0] == "room" or current == ("nav", "rooms")):
            return "rooms"

        return "discover" if current == ("nav", "discover") else "users"

    def has_own_list(self):
        """Discover, Rooms and Banned users: the page has a list of its own in the place of your users."""
        return self.get_view() != "users" or self._current() == ("nav", "banned")

    def shows_results(self):
        """In Discover and Banned users the list of your users is away, but the field looks in it: while you type, what
        it finds comes back in its place. Rooms filters its own list."""

        return (self.has_own_list() and self.get_view() != "rooms" and bool(self._filter_text)
                and self._has_results)

    def has_room_for_results(self):
        return self._is_roomy

    def _mark_view(self):

        view_id = self.get_view()

        for button_id, button in self.view_buttons.items():
            button.set_active(button_id == view_id)

    def on_view_clicked(self, _button, view_id):

        window = self.window
        users_view = getattr(window, "sd_users", None)

        if view_id == "users":
            self.show_users()

        elif view_id == "rooms":
            # The room you were in, or the one you had chosen in the list
            window.change_main_page(window.chatrooms_page)
            self.narrow.show_list()

        elif users_view is not None:
            users_view.hide_own_profile()
            window.userbrowse.sd_show_home()
            users_view.view_buttons[view_id].set_active(True)

        self.refresh()  # also a click on the chosen one, which doesn't turn it off
        self.narrow.apply()

    def show_users(self, chip=None):
        """Back to the conversation or person you had open. In a narrow window, to the list to choose one."""

        window = self.window

        if chip is not None:
            self._archive_view = False
            self.users_card.chips[chip].set_active(True)

        if self.get_view() != "users" or self._current() in {("nav", "banned"), ("nav", "following")}:
            kind, name = self._last_chat or (None, None)

            if kind == "person" and name in window.userbrowse.pages:
                window.userbrowse.set_current_page(window.userbrowse.pages[name].container)
                window.change_main_page(window.userbrowse_page)
            else:
                window.change_main_page(window.private_page)

            # Neither Discover nor Banned users is what's behind them any more
            window.sd_users.view_buttons["following"].set_active(True)

        self.narrow.show_list()
        self.refresh()

    def _leave_empty_home(self):
        """The first page of the profiles has Discover and Banned users. When it comes up with neither (you closed the
        last profile), your conversations show instead."""

        if self._current() == ("nav", "following") and self.active_page_id == "userbrowse":
            self.window.sd_chrome.replace_main_page(self.window.private_page)

    def on_open_row_close(self, _button, username):

        page = self.window.userbrowse.pages.get(username)

        if page is not None:
            page.on_close()

    def on_archived_clicked(self, *_args):

        self._archive_view = not self._archive_view

        if self._archive_view:
            self.users_card.scrolled.get_vadjustment().set_value(0)

        self.refresh()

    def _show_user(self, username):
        """Someone in the list: their conversation, with their profile beside it. Looking at someone you haven't
        written to doesn't leave an empty conversation behind: it goes when you move on to someone else."""

        page = self.window.privatechat.pages.get(username)
        previous, self._peeked_username = self._peeked_username, username if page is None else None
        core.privatechat.show_user(username)

        if previous is None or previous == username:
            return

        page = self.window.privatechat.pages.get(previous)

        if (page is not None and not page.chat_view.entries
                and not self.window.privatechat.message_entry.unsent_messages.get(previous)):
            core.privatechat.remove_user(previous)

    # A strip of pictures on a small screen #

    def _get_list_width(self):

        if self.is_compact:
            from pynicotine.gtkgui.sdchatcompact import ChatCompact  # pylint: disable=import-outside-toplevel
            return ChatCompact.RAIL_WIDTH

        # One narrower width for every page of Social, instead of whatever each page happens to leave
        # The margin on its left is part of what a widget asks for
        return (self.INBOX_WIDTH if self._is_roomy else self.EXPLORE_WIDTH) + PAGE_MARGIN

    def _update_list_width(self):

        for card in (self.users_card, self.rooms_card):
            card.widget.set_size_request(self._get_list_width(), -1)

    def _on_width_tick(self, widget, _clock):
        """The list is 360 px when the window has room for every page of Social beside it, 280 when not."""

        root = widget.get_root()

        if root is None or root.get_width() <= 0:
            return True

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        is_roomy = root.get_width() >= round(self.ROOMY_WINDOW_WIDTH * get_ui_scale())

        if is_roomy != self._is_roomy:
            self._is_roomy = is_roomy
            self._update_list_width()
            self.narrow.apply()

        self._update_field()
        return True

    def _update_field(self):
        """The field gives its width to what's beside it: 360 px as the list, 280, or 180 in a narrow window. There, on
        someone's page, their Profile and Folders take its place."""

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        window_width = self.window.widget.get_width()
        width = self.INBOX_WIDTH

        if not self._is_roomy:
            is_wide = window_width >= round(self.FIELD_WINDOW_WIDTH * get_ui_scale())
            width = self.EXPLORE_WIDTH if is_wide else self.FIELD_MIN_WIDTH

        if width != self._field_width:
            self._field_width = width
            self.search_field_strut.set_size_request(width, -1)

        current = self._current()
        is_visible = not (self.narrow.is_collapsed and current is not None and current[0] == "person")

        if is_visible != self.search_entry.get_visible():
            self.search_entry.set_visible(is_visible)

    def _set_row_compact(self, row, name):

        row.sd_texts.set_visible(not self.is_compact)
        # Without the name beside the picture, it says who it is when the pointer is over it
        row.set_tooltip_text(name if self.is_compact else None)

    def set_compact(self, is_compact):
        """The lists as a strip of pictures (with the unread count), as Windows' NavigationView in compact mode: the
        titles, the chips and the names go, and come back when there's room."""

        if is_compact == self.is_compact:
            return

        self.is_compact = is_compact

        for card in (self.users_card, self.rooms_card):
            card.set_compact(is_compact)

        self._update_list_width()

        for (_kind, name), (row, _labels) in self._rows.items():
            self._set_row_compact(row, name)

        index = 0

        while (row := self.directory_list.get_row_at_index(index)) is not None:
            self._set_row_compact(row, row.sd_room[0])
            index += 1

        self.new_room_button.set_visible(not is_compact)
        self.archived_label.set_visible(not is_compact)
        self.archived_count.set_visible(not is_compact)
        self._update_directory_state()
        self.refresh()

    # For the narrow window #

    def get_current_key(self):
        return self._current()

    def get_active_page_id(self):
        return self.active_page_id

    def get_rows_boxes(self):
        return self._rows_boxes

    def on_pages_changed(self, notebook, *_args):

        if notebook is getattr(self.window.chatrooms, "widget", None):
            if self.rooms_directory_shown:
                # A room was chosen (or entered): its conversation
                self.show_room_conversation()

            self._queue_fill_directory()

        GLib.idle_add(self._refresh_idle)
        GLib.idle_add(self.update_directory)

    # All Rooms, on the left #

    def request_room_list(self, force=False):

        now = time.monotonic()

        if not force and now - self._room_list_requested < 60:
            return

        if core.users.login_status == UserStatus.OFFLINE:
            return

        self._room_list_requested = now
        core.chatrooms.request_room_list()
        self._wait_for_room_list()

    # The server sends the list when you log in. Until it comes, "Getting…" with a progress ring; if it doesn't come,
    # say so, with "Try again"
    ROOM_LIST_TIMEOUT = 20

    def _wait_for_room_list(self, update=True):

        if self.server_rooms:
            return

        self._room_list_since = time.monotonic()

        if self._room_list_timer_id is not None:
            GLib.source_remove(self._room_list_timer_id)

        self._room_list_timer_id = GLib.timeout_add_seconds(self.ROOM_LIST_TIMEOUT, self._on_room_list_timeout)

        if update:
            self._update_directory_state()

    def _stop_waiting_for_room_list(self):

        self._room_list_since = None

        if self._room_list_timer_id is not None:
            GLib.source_remove(self._room_list_timer_id)
            self._room_list_timer_id = None

    def _on_room_list_timeout(self):

        self._room_list_timer_id = None
        self._update_directory_state()
        self._queue_fill_directory()
        return False

    def _is_waiting_for_room_list(self):

        return (self._room_list_since is not None
                and time.monotonic() - self._room_list_since < self.ROOM_LIST_TIMEOUT)

    def on_server_login(self, msg):

        if getattr(msg, "success", True):
            self._wait_for_room_list()
            self._queue_fill_directory()

    def on_room_list(self, msg):

        self._stop_waiting_for_room_list()

        rooms = {}

        for room_list, is_private in ((msg.rooms, False), (msg.rooms_owner, True), (msg.rooms_member, True)):
            for room_stats in room_list:
                rooms[room_stats.name] = (room_stats.num_users, room_stats.name, is_private)

        self.server_rooms = sorted(rooms.values(), key=lambda item: (-item[0], item[1].lower()))
        self._fill_directory()
        self._queue_fill_directory()

    def on_ban_changed(self, *_args):
        self.refresh()

    def on_server_disconnect(self, *_args):

        self._room_list_requested = 0
        self._stop_waiting_for_room_list()

        # The list says "open now": it isn't known while you're not connected, and comes again when you are
        self.server_rooms = []
        self._fill_directory()
        self._queue_fill_directory()

    def _queue_fill_directory(self):
        """The reasons change (a room you've just left, your shares, the list): the list again, once."""

        if self._refill_id is None:
            self._refill_id = GLib.idle_add(self._fill_directory_idle)

    def _fill_directory(self):
        """One list of every room, in the 360 px box on the left. On top, under their own title, the rooms you're in;
        then the ones you pinned, with a pin. Under each name, in grey, its users and why it may interest you."""

        list_box = self.directory_list
        selected = list_box.get_selected_row()
        selected_name = selected.sd_room[0] if selected is not None else None
        self._filling_rooms = True

        while (row := list_box.get_row_at_index(0)) is not None:
            list_box.remove(row)

        pinned_rooms = config.sections["souldigger"]["pinned_rooms"]
        listed = {room_name: (num_users, is_private) for num_users, room_name, is_private in self.server_rooms}
        joined_rooms = list(self.window.chatrooms.pages)
        first_names = joined_rooms + [name for name in pinned_rooms if name not in joined_rooms]
        first_rooms = []

        for room_name in first_names:
            num_users, is_private = listed.get(room_name, (None, room_name in core.chatrooms.private_rooms))
            first_rooms.append((num_users, room_name, is_private))

        others = [item for item in self.server_rooms if item[1] not in first_names]
        reasons, groups, order = self._room_reasons(pinned_rooms)
        counts = {"all": 0, "visited": 0, "similar": 0}

        for index, (num_users, room_name, is_private) in enumerate(first_rooms + others):
            group = groups.get(room_name)
            counts["all"] += 1

            if group:
                counts[group] += 1

            row = self._create_directory_row(room_name, num_users, is_private, reasons.get(room_name))
            row.sd_is_joined = room_name in joined_rooms
            row.sd_group = group
            row.sd_index = index
            row.sd_order = order.get(room_name, 0)
            list_box.append(row)

        for key, count in counts.items():
            self.rooms_card.set_chip_count(key, count)

        list_box.invalidate_sort()
        self._filling_rooms = False
        self._update_directory_state()
        self._select_room(selected_name)
        self._update_joined_rows()

    def _create_directory_row(self, room_name, num_users, is_private, reason):

        muted_icon = Gtk.Image(icon_name="sd-alert-off-symbolic", visible=False, tooltip_text=_("Muted room"))
        add_css_class(muted_icon, "sd-pin-icon")
        mention_dot = Gtk.Box(valign=Gtk.Align.CENTER, visible=False, tooltip_text=_("Someone wrote your name"))
        add_css_class(mention_dot, "sd-dot")
        add_css_class(mention_dot, "sd-new")
        tags = [muted_icon, mention_dot]

        if room_name in config.sections["souldigger"]["pinned_rooms"]:
            pin_icon = Gtk.Image(icon_name="sd-fl-pin-symbolic", tooltip_text=_("Pinned"), visible=True)
            add_css_class(pin_icon, "sd-pin-icon")
            tags.insert(0, pin_icon)

        users = (ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}
                 if num_users is not None else None)
        title = _("All public rooms") if room_name == core.chatrooms.GLOBAL_ROOM_NAME else room_name
        row, _title, line_label = two_line_row(
            get_room_icon_name(room_name, is_private), title,
            " · ".join(part for part in (users, reason) if part), tags=tags)
        row.sd_room = (room_name, is_private)
        row.sd_num_users = num_users
        row.sd_reason = reason
        row.sd_search = title.lower()
        row.sd_line_label = line_label
        row.sd_muted_icon = muted_icon
        row.sd_mention_dot = mention_dot
        box = row.get_child()
        row.sd_texts = box.get_last_child()
        row.sd_unread_count = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        add_css_class(row.sd_unread_count, "sd-badge")
        box.append(row.sd_unread_count)
        self._set_row_compact(row, title)
        return row

    def _update_joined_rows(self):
        """The rooms you're in: how many people are there, and in semibold with a number the messages you haven't
        seen."""

        chatrooms = self.window.chatrooms
        index = 0

        while (row := self.directory_list.get_row_at_index(index)) is not None:
            index += 1

            if not row.sd_is_joined:
                # The rooms you're in come first
                break

            room_name = row.sd_room[0]
            page = chatrooms.pages.get(room_name)

            if page is None:
                continue

            is_muted = room_name in config.sections["souldigger"]["muted_rooms"]
            is_unread = page.container in chatrooms.unread_pages and not is_muted
            joined_room = core.chatrooms.joined_rooms.get(room_name)
            num_users = len(joined_room.users) if joined_room is not None else 0
            text = page.sd_absence_text() or (ngettext(
                "%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)} if num_users else "")
            row.sd_line_label.set_text(text)
            row.sd_line_label.set_visible(bool(text))
            row.sd_muted_icon.set_visible(is_muted)
            row.sd_mention_dot.set_visible(bool(chatrooms.unread_pages.get(page.container)))
            row.sd_unread_count.set_text(humanize(chatrooms.unread_counts.get(page.container, 0)))
            row.sd_unread_count.set_visible(is_unread)
            (add_css_class if is_unread else remove_css_class)(row, "sd-unread")

    def _room_reasons(self, pinned_rooms):
        """Why each room may interest you, and its chip: "Been there" for the rooms you pinned, are in or were in
        (newest first), "Similar" for the ones whose name is in what you share (more of your folders first). Returns
        (reasons, groups, order)."""

        from pynicotine.gtkgui.sdprofile import format_when  # pylint: disable=import-outside-toplevel

        reasons, groups, order = {}, {}, {}
        history = config.sections["souldigger"].get("room_history") or {}

        for room_name, (moment, _username, _message) in history.items():
            groups[room_name] = "visited"
            order[room_name] = -moment
            reasons[room_name] = _("You were there %s") % format_when(moment)

        for room_name in pinned_rooms:
            groups[room_name] = "visited"
            order[room_name] = -2e10

        for room_name in core.chatrooms.joined_rooms:
            groups[room_name] = "visited"
            order[room_name] = -1e10
            reasons.pop(room_name, None)    # its group says it

        public_rooms = [item for item in self.server_rooms if not item[2]]

        for rank, (room_name, word, num_folders) in enumerate(rooms_like_your_shares(public_rooms, set(groups))):
            groups[room_name] = "similar"
            order[room_name] = rank
            reasons[room_name] = ngettext("You have %(num)s folder with “%(word)s”",
                                          "You have %(num)s folders with “%(word)s”",
                                          num_folders) % {"num": humanize(num_folders), "word": word}

        return reasons, groups, order

    def _sort_rooms(self, row_a, row_b):

        if row_a.sd_is_joined != row_b.sd_is_joined:
            return -1 if row_a.sd_is_joined else 1

        if self.rooms_card.current_chip != "all" and not row_a.sd_is_joined:
            key_a, key_b = row_a.sd_order, row_b.sd_order
        else:
            key_a, key_b = row_a.sd_index, row_b.sd_index

        return (key_a > key_b) - (key_a < key_b)

    def _rooms_header(self, row, before):
        """"Rooms you're in" and "Other rooms", when you're in one."""

        if row.sd_is_joined:
            title = _("Rooms you're in") if before is None else None
        else:
            title = _("Other rooms") if before is not None and before.sd_is_joined else None

        if title is None or self.is_compact:
            row.set_header(None)
            return

        if row.get_header() is None or row.get_header().get_first_child().get_label() != title:
            header = self._section_header(title)
            header.set_visible(True)
            row.set_header(header)

    def _on_rooms_chip(self, _key):

        self.directory_list.invalidate_sort()
        self._update_directory_state()
        self._select_room(None)

    def _select_room(self, room_name):
        """The room you're in, or the one you had chosen; else the first one of the rest, as Discover does with
        people. Nothing opens or closes."""

        current = self._current()
        is_in_room = current is not None and current[0] == "room"

        if is_in_room:
            room_name = current[1]

        first = chosen = None
        index = 0

        while (row := self.directory_list.get_row_at_index(index)) is not None:
            index += 1

            if not self._directory_filter(row) or (row.sd_is_joined and not is_in_room):
                continue

            if row.sd_room[0] == room_name:
                chosen = row
                break

            if first is None:
                first = row

        if chosen is None and not is_in_room:
            chosen = first

        self._filling_rooms = True

        if chosen is not None:
            self.directory_list.select_row(chosen)
        else:
            self.directory_list.unselect_all()

        self._filling_rooms = False

        if not is_in_room:
            self._show_room_detail(chosen)

    def _on_room_selected(self, _list_box, row):

        if self._filling_rooms or row is None:
            return

        if row.sd_is_joined:
            self._show_joined_room(row.sd_room[0])
            return

        if not self.rooms_directory_shown:
            self.rooms_directory_shown = True
            self.update_directory()
            self.refresh()

        self._show_room_detail(row)

    def _show_joined_room(self, room_name):

        self.show_room_conversation()
        core.chatrooms.show_room(room_name)
        self.window.change_main_page(self.window.chatrooms_page)
        self.refresh()
        self.narrow.show_detail()

    ROOM_PREVIEW_LINES = 40

    def _show_room_detail(self, row):
        """The chosen room on the right, with the header of Discover and Following: the room's icon, its name, a grey
        line with what we know, and Join and Pin at the end. Soulseek says nothing about a room until you join it,
        so under the head goes what you saw there last time, if it's in your logs, or else a line that says so."""

        detail = self.room_detail

        if row is None or not hasattr(row, "sd_room"):
            self._detail_room = None
            # When the list on the left shows why it's empty, this box says nothing more
            list_state_shown = self.rooms_card.state.widget.get_visible()
            detail.show_nothing("" if list_state_shown else _("Pick a room from the list."))
            return

        room_name, is_private = row.sd_room
        self._detail_room = row.sd_room
        is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        detail.icon.set_from_icon_name("sd-myshares-symbolic" if is_private else "sd-chat-symbolic")
        self.room_pin_label.set_text(_("Unpin") if is_pinned else _("Pin to top"))

        facts = []

        if is_private:
            facts.append(_("Private room"))

        if row.sd_num_users is not None:
            facts.append(ngettext("%(num)s user", "%(num)s users", row.sd_num_users)
                         % {"num": humanize(row.sd_num_users)})

        if row.sd_reason:
            facts.append(row.sd_reason)

        log_lines = self._read_room_preview(room_name)
        followed = self._followed_in_log(log_lines)

        if followed:
            facts.append(_("You saw %s there, whom you follow") % ", ".join(followed))

        line = " · ".join(facts)

        if log_lines:
            # When you were there is already in the grey line of the head
            detail.show_item(room_name, line, _("What you saw there"),
                             _("The last messages you have saved. Join to see what's being said now."),
                             show_view=True)
            self._fill_room_preview(log_lines)
            return

        detail.show_item(room_name, line, _("Join to see what's being said"),
                         _("Soulseek doesn't say who's in a room or what was said until you join it. "
                           "Double-click a room to join it straight away.")
                         + ("\n" + _("Private room: only its members can join.") if is_private else ""))

    @classmethod
    def _read_room_preview(cls, room_name):
        """The last lines of the room's log, the same ones the room shows when you join it (None: no log)."""

        if not config.sections["logging"]["chatrooms"] and room_name not in config.sections["logging"]["rooms"]:
            return None

        lines = log.read_log(folder_path=log.room_folder_path, basename=room_name, num_lines=cls.ROOM_PREVIEW_LINES)
        return lines or None

    @staticmethod
    def _followed_in_log(log_lines):
        """Up to three people you follow who wrote in those lines, last first."""

        if not log_lines:
            return []

        from pynicotine.gtkgui.sdusers import is_following  # pylint: disable=import-outside-toplevel

        names = []

        for _timestamp, username, _message, _message_type in reversed(list(ChatView.decode_log_lines(log_lines))):
            if username and username not in names and is_following(username):
                names.append(username)

                if len(names) == 3:
                    break

        return names

    def _fill_room_preview(self, log_lines):

        from pynicotine.gtkgui.widgets.sdbubbles import BubbleChatView  # pylint: disable=import-outside-toplevel

        if self._room_preview is None:
            # The bubbles of a room, with the names, read only (no box to write in)
            self._room_preview = BubbleChatView(self.room_detail.view, show_names=True)
            # The pictures start on the line of the title above, 16 px from the card's edge
            self._room_preview._base_right_margin = 0  # pylint: disable=protected-access

        preview = self._room_preview
        preview.clear()
        preview.prepend_log_lines(log_lines, login_username=config.sections["server"]["login"])
        preview.scroll_bottom()

    def on_room_join_clicked(self, *_args):

        if self._detail_room is None:
            return

        row = self.directory_list.get_selected_row()

        if row is not None:
            self.on_directory_row_activated(self.directory_list, row)

    def on_room_pin_clicked(self, *_args):

        if self._detail_room is not None:
            self.on_toggle_room_pin_action(None, GLib.Variant("s", self._detail_room[0]))

    def on_directory_row_menu(self, controller, _num_press, x, y):

        row = self.directory_list.get_row_at_y(int(y))

        if row is None or not hasattr(row, "sd_room"):
            return

        controller.set_state(Gtk.EventSequenceState.CLAIMED)
        room_name = row.sd_room[0]
        menu = Gio.Menu()
        is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        item = _menu_item(_("Unpin") if is_pinned else _("Pin to top"))
        item.set_action_and_target_value("sdchat.toggle-room-pin", GLib.Variant("s", room_name))
        menu.append_item(item)

        # On the row, not on the list: a list box only takes rows, and emptying it (_fill_directory) would loop
        # for ever on a popover in it
        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(row)
        point = self.directory_list.compute_point(row, Graphene.Point().init(x, y))
        row_x, row_y = (point[1].x, point[1].y) if point and point[0] else (x, 0)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(row_x), int(row_y), 1, 1
        popover.set_pointing_to(rectangle)
        popover.connect("closed", self.on_row_menu_closed)
        popover.popup()

    def on_toggle_room_pin_action(self, _action, parameter):
        """A pinned room stays on top of the list of rooms, and you join it again when you open Digsikah, even if you
        left it."""

        room_name = parameter.get_string()
        pinned_rooms = config.sections["souldigger"]["pinned_rooms"]

        if room_name in pinned_rooms:
            pinned_rooms.remove(room_name)
        else:
            pinned_rooms.append(room_name)

        config.write_configuration()
        # After the menu it came from has closed and let go of its row
        GLib.idle_add(self._fill_directory_idle)

    def _fill_directory_idle(self):
        self._refill_id = None
        self._fill_directory()
        return False

    def _directory_filter(self, row):
        # The field at the top of Social filters the rooms too (there's no second field for them), within the chosen
        # chip
        chip = self.rooms_card.current_chip

        if self.is_compact and not row.sd_is_joined:
            # The strip has the rooms you're in, which are the ones with something new to say
            return False

        if chip != "all" and row.sd_group != chip:
            return False

        return not self._filter_text or self._filter_text in row.sd_search

    def _update_directory_state(self):

        self.directory_list.invalidate_filter()
        self.directory_list.invalidate_headers()
        filter_text = self._filter_text
        num_visible = 0
        index = 0

        while (row := self.directory_list.get_row_at_index(index)) is not None:
            num_visible += self._directory_filter(row)
            index += 1

        if not self.server_rooms and core.users.login_status != UserStatus.OFFLINE and self._room_list_since is None:
            # Connected before this list was built: the list is on its way
            self._wait_for_room_list(update=False)

        card = self.rooms_card
        chip = card.current_chip
        state = card.state

        if not self.server_rooms and core.users.login_status == UserStatus.OFFLINE and not num_visible:
            state.show_empty(_("You're not connected"), _("The list of rooms shows up when you're connected."),
                             icon_name="sd-chat-symbolic")
        elif not self.server_rooms and self._is_waiting_for_room_list() and not num_visible:
            state.show_waiting(_("Getting the list of rooms…"), skeleton=True)
        elif not self.server_rooms and not num_visible:
            state.show_error(_("The server didn't send the list of rooms."),
                             retry_callback=lambda: self.request_room_list(force=True))
        elif not num_visible and filter_text:
            state.show_empty(_("There's no room with that name"),
                             _("Press Enter to create “%s”.") % self.search_entry.get_text().strip(),
                             icon_name="sd-chat-symbolic")
        elif not num_visible and chip == "visited":
            state.show_empty(_("You haven't been in any room yet."),
                             _("The rooms you join show up here, with the day you were there."),
                             icon_name="sd-chat-symbolic")
        elif not num_visible and chip == "similar":
            state.show_empty(_("No room looks like what you share."),
                             _("We look for rooms whose name is in the folders you share."),
                             icon_name="sd-chat-symbolic")
        else:
            card.show_state(False)
            return

        card.show_state(True)

        if self.get_view() == "rooms" and self._current()[0] == "nav":
            self._show_room_detail(None)

    def on_directory_row_activated(self, _list_box, row):

        room_name, is_private = row.sd_room
        self.search_entry.set_text("")

        if room_name in self.window.chatrooms.pages:
            self._show_joined_room(room_name)
            return

        self.rooms_directory_shown = False
        core.chatrooms.show_room(room_name, is_private=is_private)
        self.narrow.show_detail()

    def show_directory(self):
        """All Rooms from elsewhere (a menu): the list of rooms, with its field ready."""

        self.rooms_directory_shown = True
        self.window.change_main_page(self.window.chatrooms_page)
        self.request_room_list(force=True)
        self.update_directory()
        self._select_room(None)
        self.refresh()

        self.search_entry.grab_focus()  # the field at the top finds the rooms

    def show_room_conversation(self):
        """A room you're in: its conversation instead of what we know about another one."""

        if self.rooms_directory_shown:
            self.rooms_directory_shown = False
            self.update_directory()

    # The rooms, on the left, and the one you haven't joined, on the right #

    def _build_rooms_card(self):
        """The same layout as Discover. On the left, a 360 px box with Rooms, New room, the chips All, Been there and
        Similar, and the list of rooms, the ones you're in on top; on the right, the conversation of the room you're
        in, or what we know about the chosen one. When the window has no room for that, one click joins."""

        from pynicotine.gtkgui.sdlistdetail import detail_width  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlistdetail import DetailCard  # pylint: disable=import-outside-toplevel

        new_room = self.new_room_button = Gtk.Button(valign=Gtk.Align.CENTER, visible=True)
        new_room_content = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, visible=True)
        new_room_content.append(Gtk.Image(icon_name="sd-add-symbolic", visible=True))
        new_room_content.append(Gtk.Label(label=_("New room"), visible=True))
        new_room.set_child(new_room_content)
        add_css_class(new_room, "sd-chat-new-room")
        new_room.connect("clicked", self.on_new_room)

        self.rooms_card = card = ListCard(
            _("Rooms"), trailing=new_room, on_chip=self._on_rooms_chip,
            chips=[("all", _("All rooms"), None),
                   ("visited", _("Been there"), _("Rooms you pinned, are in or have been in")),
                   ("similar", _("Similar"), _("Like what you share"))])
        add_css_class(card.widget, "sd-social-users")
        self.directory_list = card.list
        self.directory_list.set_filter_func(self._directory_filter)
        self.directory_list.set_sort_func(self._sort_rooms)
        self.directory_list.set_header_func(self._rooms_header)
        self.directory_list.connect("row-activated", self.on_directory_row_activated)
        self.directory_list.connect("row-selected", self._on_room_selected)

        for gesture in (Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY), Gtk.GestureLongPress(touch_only=True)):
            gesture.connect("pressed", self.on_directory_row_menu)
            self.directory_list.add_controller(gesture)

        self.room_detail = detail = DetailCard("sd-chat-symbolic")
        pin_button = Gtk.Button(valign=Gtk.Align.CENTER, visible=True)
        pin_content = Gtk.Box(spacing=8, visible=True)
        pin_content.append(Gtk.Image(icon_name="sd-fl-pin-symbolic", visible=True))
        self.room_pin_label = Gtk.Label(visible=True)
        pin_content.append(self.room_pin_label)
        pin_button.set_child(pin_content)
        pin_button.connect("clicked", self.on_room_pin_clicked)
        join_button = Gtk.Button(valign=Gtk.Align.CENTER, visible=True)
        join_content = Gtk.Box(spacing=8, visible=True)
        join_content.append(Gtk.Image(icon_name="sd-chat-symbolic", visible=True))
        join_content.append(Gtk.Label(label=_("Join"), visible=True))
        join_button.set_child(join_content)
        add_css_class(join_button, "suggested-action")  # the thing to do here
        join_button.connect("clicked", self.on_room_join_clicked)
        detail.actions.append(join_button)
        detail.actions.append(pin_button)
        self._detail_room = None
        self._room_preview = None

        # The chosen room is a side column: in a narrow window it hides, and one click on a room joins it
        self.room_detail_column = detail_width(detail.widget)
        self.room_detail_column.set_margin_start(GAP)
        self.room_detail_column.set_margin_end(PAGE_MARGIN)
        self.room_detail_column.set_margin_bottom(PAGE_MARGIN)
        self.room_detail_holder = side_column(self.room_detail_column, self.EXPLORE_WIDTH,
                                              on_change=lambda _is_hidden: self.update_directory())

    def _add_rooms(self):

        rows_box = self._rows_boxes["chatrooms"]
        rows_box.prepend(self.rooms_card.widget)
        rows_box.append(self.room_detail_holder)
        self.update_directory()
        self._queue_fill_directory()

    def update_directory(self):

        if getattr(self.window.chatrooms, "widget", None) is None:
            # Closing: the notebook is already gone
            return False

        is_choosing = self.window.chatrooms.get_n_pages() <= 0 or self.rooms_directory_shown
        # In a narrow window the list and the conversation take turns
        shows_list = self.narrow.shows_rooms_list(is_choosing)
        is_collapsed = shows_list and self.narrow.is_collapsed
        is_alone = is_collapsed or (is_choosing and self.room_detail_holder.sd_hidden_by_width)
        card = self.rooms_card.widget
        card.set_visible(shows_list)
        card.set_hexpand(is_alone)
        card.set_margin_end(PAGE_MARGIN if is_alone else 0)
        self.room_detail_column.set_visible(is_choosing and not is_collapsed)
        self.window.chatrooms_paned.set_visible(not is_choosing and not is_collapsed)
        self.directory_list.set_activate_on_single_click(is_alone)
        self._update_directory_state()
        return False

    def _refresh_idle(self):
        self.refresh()
        self._leave_empty_home()
        return False

    def on_map(self, *_args):

        if self._refresh_timer_id is None:
            # People counts and statuses change without a page change
            self._refresh_timer_id = GLib.timeout_add_seconds(2, self._refresh_timeout)

    def on_unmap(self, *_args):

        if self._refresh_timer_id is not None:
            GLib.source_remove(self._refresh_timer_id)
            self._refresh_timer_id = None

    def _refresh_timeout(self):
        self.refresh()
        return True

    def _current(self):

        window = self.window
        # The page being shown: the window sets its current_page_id only after the chrome has moved this list into the
        # new page and refreshed it, so during that refresh it still names the previous page
        chrome = getattr(window, "sd_chrome", None)
        page_id = getattr(chrome, "current_page_id", None) or window.current_page_id

        if page_id not in self.PAGE_IDS:
            return None

        notebook = window.tabs[page_id]

        if getattr(notebook, "widget", None) is None:
            # Closing: the notebook is already gone
            return None

        current_page = notebook.get_current_page()

        if page_id == "chatrooms" and (self.rooms_directory_shown or notebook.get_n_pages() <= 0):
            return ("nav", "rooms")

        if page_id == "userbrowse":
            if current_page is not None and current_page is notebook.sd_home_page:
                users_view = getattr(window, "sd_users", None)
                return ("nav", getattr(users_view, "view_id", "following"))

            for name, page in notebook.pages.items():
                if page.container is current_page:
                    return ("person", name)

            return None

        for name, page in notebook.pages.items():
            if page.container is current_page:
                return ("room" if page_id == "chatrooms" else "user", name)

        return None

    def on_users_chip(self, _key):
        self.refresh()

    def _get_people(self, filter_text):
        """The users of the list: [(kind, username, (line, moment, number of new folders, is unread), page)], and the
        number of each chip. Everyone is there once: whom you follow, whom you write to and whose profile you opened.
        The pinned ones first, then by the last thing that happened: a message or the folders they added."""

        from pynicotine.gtkgui.sdpersonfolders import get_person_line  # pylint: disable=import-outside-toplevel

        window = self.window
        users_view = getattr(window, "sd_users", None)
        following = set(users_view.get_following()) if users_view is not None else set()
        news = users_view.get_news() if users_view is not None else {}
        chats = {username: page for username, page in window.privatechat.pages.items()
                 if not core.privatechat.is_chat_request(username)}
        opened = {}

        for username, page in window.userbrowse.pages.items() if users_view is not None else ():
            # Not the ones lent to the card beside a chat, which you didn't open
            if not getattr(page, "sd_from_chat", False) and username not in chats and username not in following:
                opened[username] = self._opened_at.setdefault(username, time.time())

        for username in set(self._opened_at).difference(opened):
            del self._opened_at[username]

        names = following.union(chats, opened)
        with_news = {username for username in following if news.get(username)}
        counts = {"all": len(names), "following": len(following), "news": len(with_news)}
        chip = self.users_card.current_chip
        shown = names if filter_text else {"following": following, "news": with_news}.get(chip, names)
        pinned_chats = config.sections["souldigger"]["pinned_chats"]
        people = []

        for username in shown:
            if filter_text and filter_text not in username.lower():
                continue

            if username in opened:
                people.append(("open", username, (_("Profile open"), opened[username], 0, False), None))
                continue

            page = chats.get(username)
            is_unread = page is not None and page.container in window.privatechat.unread_pages
            message_at, message = self._get_last_message(page)
            num_news = len(news.get(username, ())) if username in following else 0
            news_at = news[username][0][2] if num_news else 0

            if message is not None and (is_unread or message_at >= news_at):
                line, moment = message, message_at
            else:
                line, moment = get_person_line(users_view, username, num_news), news_at
                num_news = 0  # the line says it

                if page is not None and not line and username not in following:
                    line = _("No messages yet")

            people.append(("user", username, (line, moment, num_news, is_unread), page))

        people.sort(key=lambda item: (item[1] not in pinned_chats, -(item[2][1] or 0), item[1].lower()))
        return people, counts

    def _update_empty_conversation(self, num_people):
        """What the box on the right says with no conversation open: pick someone, when there's someone to pick."""

        chrome = getattr(self.window, "sd_chrome", None)
        title_label = chrome.empty_title_labels.get("private") if chrome is not None else None
        text_label = chrome.empty_text_labels.get("private") if chrome is not None else None

        if title_label is None or text_label is None:
            return

        if num_people:
            title = _("Pick someone on the left")
            text = _("Your conversation with them and their profile open here.")
        else:
            title = _("No private conversations")
            text = _("Start one from a search result, someone's profile or the people you follow.")

        if title_label.get_text() != title:
            title_label.set_text(title)
            text_label.set_text(text)

    def refresh(self):

        window = self.window
        current = self._current()
        filter_text = self._filter_text
        muted_rooms = config.sections["souldigger"]["muted_rooms"]
        unread_rooms = window.chatrooms.unread_pages
        has_mention = any(unread_rooms.values())
        rooms = []

        for room_name, page in window.chatrooms.pages.items():
            if filter_text and filter_text in room_name.lower() and self.get_view() != "rooms":
                joined_room = core.chatrooms.joined_rooms.get(room_name)
                num_users = len(joined_room.users) if joined_room is not None else 0
                # Bold with new messages you haven't seen; the accent dot if someone wrote your name
                state = (room_name in muted_rooms, page.container in unread_rooms,
                         bool(unread_rooms.get(page.container)))
                rooms.append(("room", room_name, (num_users, state), page))

        open_names = set(window.privatechat.pages)
        self._auto_archive()
        requests = [("user", username,
                     self._get_last_message(page) + (page.container in window.privatechat.unread_pages,), page)
                    for username, page in window.privatechat.pages.items()
                    if core.privatechat.is_chat_request(username)
                    and (not filter_text or filter_text in username.lower())]
        requests = [(kind, name, (line, moment, 0, is_unread), page)
                    for kind, name, (moment, line, is_unread), page in requests]
        num_unread_users = sum(1 for page in window.privatechat.pages.values()
                               if page.container in window.privatechat.unread_pages)
        archived = self._get_archived(open_names)
        users, counts = self._get_people(filter_text)
        self._update_empty_conversation(counts["all"])
        num_found = len(users) + len(requests)

        if self._archive_view and not archived and not filter_text:
            self._archive_view = False

        archive_view = self._archive_view

        if archive_view:
            # The archived conversations, newest first; opening one brings it back to the list
            users = [("archived", name, value, None) for name, value in archived
                     if not filter_text or filter_text in name.lower()]

        else:
            if requests:
                # A row on top opens and closes them
                rows = [("requests", "", len(requests), None)]
                users[0:0] = rows + (requests if self._requests_expanded or filter_text else [])

            if filter_text:
                # Looking for someone: the archived ones with that name show too, under their own title, and the
                # messages that contain it, in every conversation (archived ones too)
                users += [("archived", name, value, None) for name, value in archived
                          if filter_text in name.lower() and ("user", name) not in {item[:2] for item in users}]

                if self._found_text == filter_text:
                    users += [("found", name, value, None) for name, value in self._found]

        self._request_names = {name for _kind, name, _value, _page in requests}
        self._show_archived_header = not archive_view
        self._fill(self.rooms_list, ("room",), rooms, current)
        self._fill(self.private_list, ("requests", "user", "open", "archived", "found"), users, current)
        self.private_list.invalidate_headers()

        for header in (self.joined_header, self.users_header):
            header.set_visible(bool(rooms) and bool(users if header is self.users_header else rooms)
                               and not self.is_compact)

        self._has_results = bool(rooms or users)

        if current is not None and current[0] in {"user", "person"}:
            self._last_chat = current

        card = self.users_card
        card.title.set_text(_("Archived") if archive_view else _("Users"))
        self.archived_back_button.set_visible(archive_view)
        card.set_chips_allowed(not archive_view and not filter_text and not self.is_compact)

        for key, count in counts.items() if not filter_text else ():
            card.set_chip_count(key, count)

        self.archived_count.set_text(humanize(len(archived)))
        self.archived_button.set_visible(bool(archived) and not archive_view and not filter_text)
        self._update_profile_row()
        self._update_users_state(bool(users or rooms), num_found)

        badge = self.view_buttons["users"].sd_count
        badge.set_text(str(num_unread_users))
        badge.set_visible(bool(num_unread_users))
        self.mention_dot.set_visible(has_mention)
        self._update_joined_rows()
        self._mark_view()
        self.narrow.update_list()

    def _update_users_state(self, has_rows, _num_found):

        card = self.users_card
        state = card.state

        if has_rows or self.is_compact:
            card.show_state(False)
            return

        card.show_state(True)
        chip = card.current_chip

        if self._filter_text:
            state.show_empty(_("Nobody matches “%s”") % self.search_entry.get_text().strip(),
                             _("Press Enter to open their profile."), icon_name="sd-search-symbolic")

        elif chip == "news":
            state.show_empty(_("Nothing new"),
                             _("Once a day, while they're online, we check the list of each person you follow and "
                               "show the folders they add here."), icon_name="sd-folder-symbolic")
        else:
            users_view = getattr(self.window, "sd_users", None)
            state.show_empty(_("You don't follow anyone yet") if chip == "following" else _("Nobody here yet"),
                             _("The users you follow and the ones you write to show up here. Discover shows users with "
                               "tastes like yours, and who downloads a lot from you."),
                             icon_name="sd-users-symbolic", button_label=_("Discover"),
                             callback=users_view.show_discover if users_view is not None else None, primary=True)

    @staticmethod
    def _get_last_message(page):
        """(when, "You: see you later") of a conversation, or (0, None)."""

        last_message = getattr(getattr(page, "chat_view", None), "sd_last_message", None)

        if last_message is None:
            return 0, None

        moment, username, message, _message_type = last_message
        return moment or 0, ChatSidebar._get_preview(message, username)

    @staticmethod
    def _get_preview(message, username=None):
        """The line of a message in the list."""

        message = " ".join((message or "").replace(AUTOMATIC_MESSAGE_PREFIX, "").split())

        if message.startswith("> "):
            # A reply: the answer, not the quote
            message = message.partition(" ")[2] if "\n" not in message else message

        if username and username == core.users.login_username:
            message = _("You: %s") % message

        return message or _("No messages yet")

    @staticmethod
    def _get_log_preview(line):
        """The same, from a line of a log ("2026-12-14 20:38:01 [name] text")."""

        line = line or ""
        start = line.find(" [")
        end = line.find("] ", start + 2) if start >= 0 else -1

        if start >= 0 and end > start:
            return ChatSidebar._get_preview(line[end + 2:], line[start + 2:end])

        return ChatSidebar._get_preview(line)

    def _private_list_header(self, row, before):
        """Titles over the archived conversations found by name and the messages found."""

        kind = row.sd_key[0]

        if (kind not in {"archived", "found"} or not self._show_archived_header
                or (before is not None and before.sd_key[0] == kind)):
            row.set_header(None)
            return

        if row.get_header() is None:
            header = Gtk.Label(label=_("Archived") if kind == "archived" else _("In messages"), xalign=0, visible=True)
            add_css_class(header, "sd-chat-group")
            row.set_header(header)

    def _fill(self, list_box, list_kinds, items, current):

        wanted = {(kind, name) for kind, name, _value, _page in items}

        for key in [key for key in self._rows if key[0] in list_kinds and key not in wanted]:
            list_box.remove(self._rows.pop(key)[0])

        is_sorted = True

        for order, (kind, name, value, page) in enumerate(items):
            if (kind, name) not in self._rows:
                row = self._create_row(kind, name, page)
                row[0].sd_order = order
                self._rows[(kind, name)] = row
                list_box.append(row[0])

            row, (count_label, dot) = self._rows[(kind, name)]

            if row.sd_order != order:
                row.sd_order = order
                is_sorted = False

            self._update_row(row, count_label, dot, kind, name, value, page)

            # Someone's row stands for their conversation and for the profile you opened
            is_current = current == (kind, name) or (kind in {"user", "open"} and current == ("person", name))
            (add_css_class if is_current else remove_css_class)(row, "sd-current")

        if not is_sorted:
            list_box.invalidate_sort()

    def _update_row(self, row, count_label, dot, kind, name, value, page):

        if kind == "requests":
            count_label.set_text(humanize(value))
            row.sd_preview_label.set_text(ngettext("%(num)s user you don't know", "%(num)s users you don't know",
                                                   value) % {"num": humanize(value)})
            row.sd_chevron.set_from_icon_name("sd-chevron-down-symbolic" if self._requests_expanded
                                              else "sd-chevron-right-symbolic")
            return

        if kind == "room":
            num_users, (is_muted, is_unread, is_mentioned) = value
            # "2 users", as the list of rooms says it. A bare grey number at the end of a row on the left would read as
            # messages waiting
            count_label.set_text(ngettext("%(num)s user", "%(num)s users", num_users) % {
                "num": humanize(num_users)} if num_users else "")
            count_label.sd_shown = not is_mentioned
            dot.set_visible(is_mentioned)
            row.sd_mute_icon.set_visible(is_muted)
            (add_css_class if is_unread and not is_muted else remove_css_class)(row, "sd-unread")
            (add_css_class if is_muted else remove_css_class)(row, "sd-muted")
            count_label.set_visible(count_label.sd_shown and not count_label.sd_hovered)
            return

        if kind == "archived":
            moment, message = value
            line, num_news, is_unread = self._get_log_preview(message), 0, False

        elif kind == "found":
            moment, username, message = value
            line, num_news, is_unread = self._get_preview(message, username), 0, False
        else:
            line, moment, num_news, is_unread = value

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        row.sd_preview_label.set_text(line or "")
        row.sd_line.set_visible(bool(line))
        row.sd_time_label.set_text(_conversation_time(moment) if moment and kind != "open" else "")
        row.sd_news_box.set_visible(bool(num_news))
        row.sd_news_count.set_text(humanize(num_news))
        row.sd_pin_icon.set_visible(kind == "user" and name in config.sections["souldigger"]["pinned_chats"])
        update_banned_mark(row.sd_ban_icon, name)

        if is_unread:
            count_label.set_text(humanize(self.window.privatechat.unread_counts.get(page.container, 1)))

        count_label.sd_shown = is_unread
        count_label.set_visible(is_unread and not count_label.sd_hovered)
        (add_css_class if is_unread else remove_css_class)(row, "sd-unread")
        (add_css_class if kind == "user" and name in self._request_names else remove_css_class)(row, "sd-request")
        status = core.users.statuses.get(name, UserStatus.OFFLINE)

        for css_class, css_status in (("sd-online", UserStatus.ONLINE), ("sd-absent", UserStatus.AWAY),
                                      ("sd-offline", UserStatus.OFFLINE)):
            (add_css_class if status == css_status else remove_css_class)(dot, css_class)

    def _create_row(self, kind, name, page):

        row = Gtk.ListBoxRow(visible=True)
        row.sd_key = (kind, name)
        box = Gtk.Box(spacing=8, visible=True)
        row.set_child(box)

        if kind == "requests":
            # "Message requests · 1 user you don't know": opens and closes the requests under it
            icon = Gtk.Image(icon_name="sd-fl-mail-inbox-arrow-down-symbolic", valign=Gtk.Align.CENTER, visible=True)
            add_css_class(icon, "sd-template-row-icon")
            box.append(icon)
            row.sd_texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True,
                                   valign=Gtk.Align.CENTER, visible=True)
            name_label = Gtk.Label(label=_("Message requests"), xalign=0, ellipsize=3, visible=True)
            add_css_class(name_label, "sd-inbox-name")
            row.sd_texts.append(name_label)
            row.sd_preview_label = full_text_when_cut(Gtk.Label(xalign=0, ellipsize=3, visible=True))
            add_css_class(row.sd_preview_label, "sd-inbox-preview")
            add_css_class(row.sd_preview_label, "sd-t2")
            add_css_class(row.sd_preview_label, "sd-small")
            row.sd_texts.append(row.sd_preview_label)
            box.append(row.sd_texts)
            count_label = Gtk.Label(visible=True, valign=Gtk.Align.CENTER)
            add_css_class(count_label, "sd-badge")
            box.append(count_label)
            row.sd_chevron = Gtk.Image(visible=True, valign=Gtk.Align.CENTER)
            box.append(row.sd_chevron)
            add_css_class(row, "sd-unread")
            self._set_row_compact(row, _("Message requests"))
            return row, (count_label, None)

        if kind == "room":
            icon = Gtk.Image(icon_name=get_room_icon_name(name, getattr(page, "is_private", False)), visible=True)
            add_css_class(icon, "sd-room-row-icon")
            box.set_spacing(12)
            box.append(icon)
            label = _("All public rooms") if name == core.chatrooms.GLOBAL_ROOM_NAME else name
            row.sd_texts = Gtk.Label(label=label, xalign=0, hexpand=True, ellipsize=3, visible=True)
            box.append(row.sd_texts)
            row.sd_mute_icon = Gtk.Image(icon_name="sd-alert-off-symbolic", visible=False,
                                         tooltip_text=_("Muted room"))
            add_css_class(row.sd_mute_icon, "sd-mute-icon")
            box.append(row.sd_mute_icon)
            dot = Gtk.Box(valign=Gtk.Align.CENTER, visible=False, tooltip_text=_("Someone wrote your name"))
            add_css_class(dot, "sd-dot")
            add_css_class(dot, "sd-new")
            box.append(dot)
            count_label = Gtk.Label(visible=True)
            add_css_class(count_label, "sd-chat-count")
            add_css_class(count_label, "sd-room-users")
            box.append(count_label)
            self._set_row_compact(row, label)
        else:
            # As the conversations of Windows 11 chat apps: the name and the time of the last thing that happened, and
            # below it, the last message. Their picture with the status dot, as in Teams and WhatsApp
            avatar = PersonAvatar(name, size="small", status=UserStatus.OFFLINE)
            box.set_spacing(2)  # with the 12 px of the style, the name starts where the other lists' names do
            box.append(avatar.widget)
            dot = avatar.dot
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                            visible=True)
            top = Gtk.Box(spacing=8, visible=True)
            name_label = full_text_when_cut(Gtk.Label(label=name, xalign=0, hexpand=True, ellipsize=3, visible=True))
            add_css_class(name_label, "sd-inbox-name")
            top.append(name_label)
            # A red ⊘ after the name of someone you banned
            from pynicotine.gtkgui.sdusers import banned_mark  # pylint: disable=import-outside-toplevel
            row.sd_ban_icon = banned_mark(name_label)

            if core.souldigger is not None and core.souldigger.uses_souldigger(name):
                top.append(Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"), visible=True))

            # A pinned conversation says so beside the time, as in WhatsApp
            row.sd_pin_icon = Gtk.Image(icon_name="sd-fl-pin-symbolic", visible=False, tooltip_text=_("Pinned"))
            add_css_class(row.sd_pin_icon, "sd-pin-icon")
            top.append(row.sd_pin_icon)
            row.sd_time_label = Gtk.Label(visible=True)

            for css_class in ("sd-inbox-time", "sd-t2", "sd-small"):
                add_css_class(row.sd_time_label, css_class)

            top.append(row.sd_time_label)
            texts.append(top)

            # At the end of a message, the folders they've added
            row.sd_line = Gtk.Box(spacing=8, visible=False)
            row.sd_preview_label = full_text_when_cut(Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=True))
            row.sd_line.append(row.sd_preview_label)
            row.sd_news_box = Gtk.Box(spacing=4, visible=False, tooltip_text=_("New folders"))
            news_icon = Gtk.Image(icon_name="sd-folder-symbolic", visible=True)
            add_css_class(news_icon, "sd-pin-icon")
            row.sd_news_box.append(news_icon)
            row.sd_news_count = Gtk.Label(visible=True)
            row.sd_news_box.append(row.sd_news_count)
            row.sd_line.append(row.sd_news_box)

            for label in (row.sd_preview_label, row.sd_news_count):
                for css_class in ("sd-inbox-preview", "sd-t2", "sd-small"):
                    add_css_class(label, css_class)

            texts.append(row.sd_line)
            box.append(texts)
            row.sd_texts = texts
            self._set_row_compact(row, name)
            count_label = Gtk.Label(label="1", visible=False, valign=Gtk.Align.CENTER)
            add_css_class(count_label, "sd-badge")
            box.append(count_label)

        count_label.sd_shown = count_label.get_visible()
        count_label.sd_hovered = False

        if kind in {"room", "open"} or (kind == "user" and page is not None):
            self._add_close_button(row, box, kind, name, count_label)

        right_click = Gtk.GestureClick(button=3)
        right_click.connect("pressed", self.on_row_right_click, row)
        row.add_controller(right_click)
        return row, (count_label, dot)

    def _add_close_button(self, row, box, kind, name, count_label):
        """At the end of the row while the pointer is over it, in the place of the count."""

        close_button = Gtk.Button(icon_name="window-close-symbolic", visible=(kind == "open"),
                                  valign=Gtk.Align.CENTER)
        add_css_class(close_button, "flat")
        add_css_class(close_button, "sd-row-close")
        box.append(close_button)

        if kind == "open":
            # A profile you opened is there only until you close it: its ✕ is always in sight
            close_button.set_tooltip_text(_("Close"))
            close_button.connect("clicked", self.on_open_row_close, name)
            return

        if kind == "room":
            close_button.set_tooltip_text(_("Leave room"))
            close_button.set_action_name("sdchat.leave-room")
        else:
            # "Close" is called "Archive": the conversation comes back when they write
            close_button.set_icon_name("sd-fl-archive-symbolic")
            close_button.set_tooltip_text(_("Archive conversation"))
            close_button.set_action_name("sdchat.close-chat")

        close_button.set_action_target_value(GLib.Variant("s", name))
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self.on_row_enter, count_label, close_button)
        motion.connect("leave", self.on_row_leave, count_label, close_button)
        row.add_controller(motion)

    def on_row_enter(self, _controller, _x, _y, count_label, close_button):

        if self.is_compact:
            # A strip of pictures: no room for "Archive", the right click has it
            return

        count_label.sd_hovered = True
        count_label.set_visible(False)
        close_button.set_visible(True)

    def on_row_leave(self, _controller, count_label, close_button):
        count_label.sd_hovered = False
        close_button.set_visible(False)
        count_label.set_visible(count_label.sd_shown)

    def _show_person_in_chat(self, username, mode):
        """Right click › Profile or Folders on a conversation opens it, with that in the card beside it. Without room
        for the card, sd_show_person goes to their full page."""

        core.privatechat.show_user(username)
        page = self.window.privatechat.pages.get(username)

        if page is not None:
            GLib.idle_add(lambda: page.sd_show_person(mode) and False)

    def on_row_right_click(self, gesture, _num_press, x, y, row):

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        kind, name = row.sd_key

        if kind == "requests":
            return

        if kind == "room":
            menu = create_room_menu(name)
        else:
            # The person's menu, the same everywhere, and "Close Conversation"
            if self.person_menu is None:
                from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu  # pylint: disable=import-outside-toplevel
                self.person_menu = UserPopupMenu(self.window.application, tab_name="privatechat")
                self.person_menu.sd_show_in_chat = self._show_person_in_chat

            self.person_menu.update_model()
            self.person_menu.set_user(name)
            self.person_menu.toggle_user_items()

            menu = Gio.Menu()
            menu.append_section(None, self.person_menu.model)

            if kind == "user" and name in self.window.privatechat.pages:
                # Pin to top and Archive, as in WhatsApp
                close_section = Gio.Menu()
                is_pinned = name in config.sections["souldigger"]["pinned_chats"]
                item = _menu_item(_("Unpin") if is_pinned else _("Pin to top"))
                item.set_action_and_target_value("sdchat.toggle-pin", GLib.Variant("s", name))
                close_section.append_item(item)
                item = _menu_item(_("Archive conversation"))
                item.set_action_and_target_value("sdchat.close-chat", GLib.Variant("s", name))
                close_section.append_item(item)
                menu.append_section(None, close_section)

        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(row)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(x), int(y), 1, 1
        popover.set_pointing_to(rectangle)
        popover.connect("closed", self.on_row_menu_closed)
        popover.popup()

    @staticmethod
    def on_row_menu_closed(popover):
        GLib.idle_add(popover.unparent)

    @staticmethod
    def on_leave_room_action(_action, parameter):
        core.chatrooms.remove_room(parameter.get_string())

    @staticmethod
    def on_close_chat_action(_action, parameter):
        """Archive a conversation. It isn't deleted: it's under "Archived", and comes back by itself when that person
        writes to you."""

        username = parameter.get_string()
        pinned_chats = config.sections["souldigger"]["pinned_chats"]

        if username in pinned_chats:
            pinned_chats.remove(username)

        core.privatechat.remove_user(username)

    def on_toggle_pin_action(self, _action, parameter):
        """Pinned conversations stay on top, sorted by last message (the order you pinned them in isn't kept)."""

        username = parameter.get_string()
        pinned_chats = config.sections["souldigger"]["pinned_chats"]

        if username in pinned_chats:
            pinned_chats.remove(username)
        else:
            pinned_chats.append(username)

        config.write_configuration()
        self.refresh()

    def _get_archived(self, open_names):
        """The conversations with a saved log that aren't in the list: [(name, (time, last line))], newest first. They
        come from the same place as Nicotine+'s "Closed conversations"."""

        chat_history = getattr(self.window.application, "chat_history", None)
        list_view = getattr(chat_history, "list_view", None)

        if list_view is None:
            return []

        archived = []

        for username, iterator in list_view.iterators.items():
            if username in open_names:
                continue

            message = list_view.get_row_value(iterator, "latest_message")
            timestamp = list_view.get_row_value(iterator, "timestamp_data")
            archived.append((username, (timestamp, message)))

        archived.sort(key=lambda item: -(item[1][0] or 0))
        return archived

    def _auto_archive(self):
        """A conversation where there's only your automatic message to someone who doesn't share, with no answer for
        chat_auto_archive_days days, archives itself. Checked every 10 minutes."""

        now = time.time()

        if now - self._auto_archive_checked < 600:
            return

        self._auto_archive_checked = now
        days = config.sections["souldigger"]["chat_auto_archive_days"]

        if not days or core.users.login_username is None:
            return

        messaged_leechers = config.sections["souldigger"]["messaged_leechers"]
        pinned_chats = config.sections["souldigger"]["pinned_chats"]
        login_username = core.users.login_username

        for username, page in list(self.window.privatechat.pages.items()):
            if username not in messaged_leechers or username in pinned_chats:
                continue

            if page.container in self.window.privatechat.unread_pages:
                continue

            entries = [entry for entry in getattr(page.chat_view, "entries", ()) if entry[0] == "message"]

            if not entries or any(entry[2] != login_username for entry in entries):
                # They answered (or something else is there): it stays
                continue

            last_moment = self._get_last_moment(page)

            if last_moment and now - last_moment > days * 86400:
                core.privatechat.remove_user(username)

    def on_search_room_action(self, _action, parameter):
        """Search only among the people in this room."""
        self.window.search.search_in_room(parameter.get_string())

    def on_toggle_mute_action(self, _action, parameter):
        """You stay in a muted room, but it only notifies you when someone writes your name."""

        room_name = parameter.get_string()
        muted_rooms = config.sections["souldigger"]["muted_rooms"]

        if room_name in muted_rooms:
            muted_rooms.remove(room_name)
        else:
            muted_rooms.append(room_name)
            page = self.window.chatrooms.pages.get(room_name)

            if page is not None and not self.window.chatrooms.unread_pages.get(page.container):
                self.window.chatrooms.remove_tab_changed(page.container)

        config.write_configuration()
        self.refresh()

    def on_row_activated(self, _list_box, row):

        kind, name = row.sd_key

        if kind == "requests":
            self._requests_expanded = not self._requests_expanded
            self.refresh()
            return

        if kind == "archived":
            # Opening one brings it back to your conversations
            self._archive_view = False

        if kind == "room":
            self._show_joined_room(name)
            return

        if kind == "open":
            page = self.window.userbrowse.pages.get(name)

            if page is not None:
                self.window.userbrowse.set_current_page(page.container)
                self.window.change_main_page(self.window.userbrowse_page)
        else:
            self._show_user(name)

        # In a narrow window the chosen one shows instead of the list (also the one already open)
        self.narrow.show_detail()

    # Search and new room #

    def on_search_changed(self, entry):
        self._filter_text = entry.get_text().strip().lower()
        self.refresh()
        self._update_directory_state()

        if self._text_search_timer_id is not None:
            GLib.source_remove(self._text_search_timer_id)
            self._text_search_timer_id = None

        users_view = getattr(self.window, "sd_users", None)

        if users_view is not None and self.active_page_id == "userbrowse":
            # In Banned users, what you write filters them too
            users_view.on_query_changed()

        if len(self._filter_text) >= 3:
            # Inside the messages too, once you stop typing for a moment
            self._text_search_timer_id = GLib.timeout_add(350, self._search_messages)

    MAX_FOUND = 20
    SEARCH_LINES = 5000

    def _search_messages(self):
        """The newest message containing the text, in each conversation with a saved log (archived ones too), newest
        first; at most MAX_FOUND conversations and the last SEARCH_LINES lines of each."""

        self._text_search_timer_id = None
        text = self._filter_text
        login_username = config.sections["server"]["login"]
        chat_history = getattr(self.window.application, "chat_history", None)
        list_view = getattr(chat_history, "list_view", None)
        names = set(list_view.iterators) if list_view is not None else set()
        names.update(self.window.privatechat.pages)
        found = []

        for username in names:
            lines = log.read_log(log.private_chat_folder_path, username, self.SEARCH_LINES) or []

            for timestamp_string, line_username, message, _message_type in ChatView.decode_log_lines(
                    reversed(lines), login_username=login_username):
                if message and text in message.lower():
                    moment = ChatView._sd_get_time(None, timestamp_string)  # pylint: disable=protected-access
                    found.append((username, (moment, line_username, message)))
                    break

        found.sort(key=lambda item: -(item[1][0] or 0))
        self._found = found[:self.MAX_FOUND]
        self._found_text = text
        self.refresh()
        return False

    def _return_opens_room(self):
        return self.get_view() == "rooms"

    def _update_profile_row(self):
        """While you type a name you have no conversation with, a row on top offers to open their profile (when you have
        one, its row is already in the list)."""

        text = self.search_entry.get_text().strip()
        shown = bool(text) and not self.is_compact and not self._return_opens_room() \
            and text not in self.window.privatechat.pages

        if shown:
            self.profile_row.sd_username = text
            self.profile_row.sd_texts.set_text(_("Open the profile of “%s”") % text)

        self.profile_list.set_visible(shown)
        return shown

    def on_profile_row_activated(self, _list_box, row):

        username = getattr(row, "sd_username", None)

        if not username:
            return

        self.search_entry.set_text("")
        self.window.userbrowse.sd_open_person(username)

    def on_search_activate(self, entry):
        """Opens the conversation with the name in the field, or their profile."""

        text = entry.get_text().strip()

        if not text:
            return

        if self._return_opens_room():
            # With the rooms open, Return enters the room with that name (or creates it)
            self.rooms_directory_shown = False
            entry.set_text("")
            core.chatrooms.show_room(text)
            return

        # The field finds, "New message" writes. Return does the same wherever you are: the conversation with that user
        # if you have one, otherwise their profile under Open (no empty conversation just to look at someone)
        if text in self.window.privatechat.pages:
            core.privatechat.show_user(text)
        else:
            self.window.userbrowse.sd_open_person(text)

        entry.set_text("")

    def on_new_room(self, *_args):
        """Public or private, as in SoulseekQt. A public room exists as soon as someone enters it, so anyone can find it
        in the list; a private one, only the people you add."""

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog

        EntryDialog(
            application=self.window.application,
            title=_("New room"),
            message=_("Give it a name:"),
            option_label=_("Private: only the people you add can enter"),
            option_value=False,
            action_button_label=_("_Create"),
            callback=self.on_new_room_response
        ).present()

    def on_new_message(self, *_args):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog

        EntryDialog(
            application=self.window.application,
            title=_("New message"),
            message=_("Who do you want to write to? Type their Soulseek username:"),
            action_button_label=_("_Write"),
            droplist=sorted(core.buddies.users),
            callback=self.on_new_message_response
        ).present()

    @staticmethod
    def on_new_message_response(dialog, *_args):

        username = dialog.get_entry_value().strip()

        if username:
            core.privatechat.show_user(username)

    @staticmethod
    def on_new_room_response(dialog, *_args):

        room_name = dialog.get_entry_value().strip()

        if room_name:
            core.chatrooms.show_room(room_name, is_private=bool(dialog.get_option_value()))


def get_room_icon_name(room_name, is_private=False):

    if room_name == core.chatrooms.GLOBAL_ROOM_NAME:
        # The feed of all public rooms says what it is
        return "sd-globe-symbolic"

    return "sd-myshares-symbolic" if is_private else "sd-chat-symbolic"


def create_chat_header(name, username=None, on_name_clicked=None, icon_name=None):
    """The same header for a conversation and a room: a round picture, the name and a grey line below it ("Online now ·
    Spain", "7 users"). In a conversation, the name is a link to the person's profile; a room has an icon in place of
    the picture. Returns (header, grey line)."""

    header = Gtk.Box(spacing=8, visible=True)
    add_css_class(header, "sd-chat-header")
    add_css_class(header, "sd-chat-header-person")
    # The line under it is the line of the whole screen (the list and the card beside it follow it)
    add_header_reference(header)

    name_label = Gtk.Label(label=name, xalign=0, ellipsize=3, visible=True)
    add_css_class(name_label, "sd-chat-header-name")

    info_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=True)
    add_css_class(info_label, "sd-chat-header-info")

    # Name and status fit in the 48 px header, beside a 32 px picture
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER, visible=True)

    if username is None:
        header.sd_icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER, visible=True)
        add_css_class(header.sd_icon, "sd-template-row-icon")
        header.append(header.sd_icon)
        texts.append(full_text_when_cut(name_label))
    else:
        header.sd_avatar = PersonAvatar(username, size="small", status=UserStatus.OFFLINE)
        header.append(header.sd_avatar.widget)

        name_button = Gtk.Button(child=name_label, has_frame=False, halign=Gtk.Align.START, visible=True,
                                 tooltip_text=_("View profile"))
        add_css_class(name_button, "sd-chat-header-link")
        name_button.connect("clicked", lambda *_args: (on_name_clicked() if on_name_clicked is not None
                                                       else core.userinfo.show_user(username)))
        header.sd_name_row = Gtk.Box(spacing=8, visible=True)
        header.sd_name_row.append(name_button)
        texts.append(header.sd_name_row)

    header.sd_name_label = name_label
    texts.append(info_label)
    header.append(texts)

    return header, info_label


_ACTIONS = []


def _on_rejoin_changed(action, value, room_name):

    action.set_state(value)
    autojoin = config.sections["server"]["autojoin"]

    if value.get_boolean():
        if room_name not in autojoin:
            autojoin.append(room_name)

    elif room_name in autojoin:
        autojoin.remove(room_name)

    config.write_configuration()


def create_room_menu(room_name):
    """"Mute Room" and "Leave Room", for the right click on a room and the ··· of its header."""

    menu = Gio.Menu()
    target = GLib.Variant("s", room_name)

    if room_name != core.chatrooms.GLOBAL_ROOM_NAME:
        # Search only among the people in this room (useful in rooms about a genre)
        search_section = Gio.Menu()
        item = _menu_item(_("Search in this room"))
        item.set_action_and_target_value("sdchat.search-room", target)
        search_section.append_item(item)
        menu.append_section(None, search_section)

        is_muted = room_name in config.sections["souldigger"]["muted_rooms"]
        item = Gio.MenuItem.new(_("Unmute room") if is_muted else _("Mute room"), None)
        item.set_action_and_target_value("sdchat.toggle-mute", target)
        menu.append_item(item)

        # Pinned rooms are on top of the list of rooms and always joined at startup
        is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        item = _menu_item(_("Unpin") if is_pinned else _("Pin to top"))
        item.set_action_and_target_value("sdchat.toggle-room-pin", target)
        menu.append_item(item)

        # A check box. The action is created again for the room of each menu (a pinned room always is)
        if _ACTIONS and not is_pinned:
            action = Gio.SimpleAction.new_stateful(
                "rejoin", None, GLib.Variant("b", room_name in config.sections["server"]["autojoin"]))
            action.connect("change-state", _on_rejoin_changed, room_name)
            _ACTIONS[0].add_action(action)
            menu.append(_("Rejoin at startup"), "sdchat.rejoin")

    item = Gio.MenuItem.new(_("Leave room"), None)
    item.set_action_and_target_value("sdchat.leave-room", target)
    menu.append_item(item)
    return menu


ROOM_GREETINGS = (
    "Hi everyone! 👋",
    "Hey all, what are you listening to today?",
    "Hello! Happy to be here 👋",
    "Hi all! Any recommendations lately?",
    "Hey everyone, nice to meet you! 🎶"
)


# In a room, someone's Profile and Folders in the column on the right #

WALL_STOP_WORDS = {
    # Words that say nothing about what someone is looking for, in the languages of the rooms
    "the", "and", "for", "with", "any", "anyone", "someone", "looking", "need", "needs", "have", "has", "please",
    "thanks", "thank", "help", "want", "wanted", "share", "shares", "sharing", "trade", "swap", "only", "all",
    "full", "from", "this", "that", "who", "got", "get", "here", "more", "some", "lots", "many", "also",
    "album", "albums", "music", "discography", "rip", "rips", "set", "sets", "live", "vinyl", "flac", "mp3",
    "lossless", "320", "busco", "buscant", "tinc", "tengo", "molts", "muchos", "per", "para", "por", "que", "del",
    "les", "los", "las", "una", "uns", "unes", "amb", "con", "canviar", "cambiar", "discografia", "discografía",
    "vinil", "vinilo", "cerco", "suche", "cherche", "recherche", "bon", "rotllo"
}
MIN_WORD_LENGTH = 3


def _words(text):

    import re  # pylint: disable=import-outside-toplevel

    return {word for word in re.findall(r"[^\W_]+", text.lower())
            if len(word) >= MIN_WORD_LENGTH and word not in WALL_STOP_WORDS}


class _OwnFolderWords:
    """The words of the names of your shared folders (the last two parts of each path), kept until your
    shares change."""

    num_folders = None
    folders = []

    @classmethod
    def get(cls):

        shares = core.shares
        share_dbs = shares.share_dbs if shares is not None else {}
        paths = []

        for destination in ("public_streams", "buddy_streams", "trusted_streams"):
            paths.extend(share_dbs.get(destination) or ())

        if len(paths) != cls.num_folders:
            cls.num_folders = len(paths)
            cls.folders = []

            for path in paths:
                parts = [part for part in path.split("\\") if part][-2:]
                cls.folders.append((path, _words(" ".join(parts))))

        return cls.folders


# Words in room names that say nothing about their music
ROOM_STOP_WORDS = {"room", "rooms", "chat", "lovers", "lover", "mixes", "mix", "tunes", "friends", "club", "official",
                   "zone", "place", "world", "fans", "sala", "salon"}
MIN_FOLDERS_FOR_ROOM = 3
MIN_USERS_FOR_ROOM = 5  # a room of one or two users is practically empty


class _OwnShareWords:
    """How many of your shared folders have each word anywhere in their path (genre folders are usually
    higher up than the albums), kept until your shares change."""

    num_folders = None
    counts = {}

    @classmethod
    def get(cls):

        shares = core.shares
        share_dbs = shares.share_dbs if shares is not None else {}
        paths = []

        for destination in ("public_streams", "buddy_streams", "trusted_streams"):
            paths.extend(share_dbs.get(destination) or ())

        if len(paths) != cls.num_folders:
            cls.num_folders = len(paths)
            counts = {}

            for path in paths:
                for word in _words(path.replace("\\", " ")):
                    counts[word] = counts.get(word, 0) + 1

            cls.counts = counts

        return cls.counts


def rooms_like_your_shares(rooms, skip=()):
    """Rooms with at least MIN_USERS_FOR_ROOM users whose name is in what you share: at least half of the words of their
    name (both when there are two, leaving out "room", "lovers"…) are in the paths of at least MIN_FOLDERS_FOR_ROOM
    of your folders. Of names that differ only in capitals, the busiest one. rooms: [(users, name, is_private)].
    Returns [(name, word, number of folders)], most of your folders first."""

    counts = _OwnShareWords.get()

    if not counts:
        return []

    found = []
    seen = {name.lower() for name in skip}

    # The busiest first: of "Dance" and "dance", only the one with more users stays
    for users, room_name, _is_private in sorted(rooms, key=lambda item: -item[0]):
        if users < MIN_USERS_FOR_ROOM or room_name.lower() in seen:
            continue

        seen.add(room_name.lower())

        words = {word for word in _words(room_name) if word not in ROOM_STOP_WORDS and not word.isdigit()}
        matched = [(counts[word], word) for word in words if counts.get(word, 0) >= MIN_FOLDERS_FOR_ROOM]

        if not words or len(matched) * 2 < len(words):
            continue

        if len(words) == 2 and len(matched) < 2:
            # A two-word name needs both words ("Hip Hop" and "Trip-Hop" would otherwise match on "hop" alone)
            continue

        num_folders, word = max(matched)
        found.append((num_folders, room_name, word))

    found.sort(key=lambda item: (-item[0], item[1].lower()))
    return [(room_name, word, num_folders) for num_folders, room_name, word in found]


def find_own_folders_for(text):
    """Your shared folders that have what a message on the wall asks for: at least two of its words, or its only
    word. Returns their paths."""

    words = _words(text)

    if not words:
        return []

    needed = min(2, len(words))
    return [path for path, folder_words in _OwnFolderWords.get() if len(words & folder_words) >= needed]


def _resource_row(child_before, title, subtitle, button_label=None, callback=None):

    row = Gtk.Box(spacing=10)
    add_css_class(row, "sd-room-resource")
    row.append(child_before)

    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
    title_label = Gtk.Label(label=title, xalign=0, ellipsize=3)
    texts.append(title_label)
    subtitle_label = Gtk.Label(label=subtitle, xalign=0, ellipsize=3)
    add_css_class(subtitle_label, "sd-t2")
    texts.append(subtitle_label)
    row.append(texts)

    if button_label:
        button = Gtk.Button(label=button_label, valign=Gtk.Align.CENTER)
        button.connect("clicked", callback)
        row.append(button)

    return row


def _resource_group(title, children):

    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    title_label = Gtk.Label(label=title, xalign=0)
    add_css_class(title_label, "sd-body-strong")
    column.append(title_label)

    for child in children:
        column.append(child)

    return column


def _resource_icon(icon_name):

    icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
    add_css_class(icon, "sd-chat-intro-icon")
    return icon


class RoomResources:
    """"Resources" of a room: what the wall asks for that you have, the folders shared in the room, and who
    shares most. What makes a room useful on Soulseek is finding music and people, not only talking."""

    MAX_WALL = 3
    MAX_FOLDERS = 5
    MAX_SHARERS = 5

    def __init__(self, room_page):

        self.room_page = room_page
        self.room_name = room_page.room_name
        self._queued = False

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        add_css_class(self.content, "sd-room-resources")
        self.widget = Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                         visible=False)
        self.widget.connect("map", lambda *_args: self.refresh())

    def queue_refresh(self):

        if self._queued or not self.widget.get_mapped():
            return

        self._queued = True
        GLib.timeout_add(300, self.refresh)

    def _get_shared_links(self, joined_room):
        """[(moment or None, owner, url)] of the slsk:// links said in the room and on its wall, newest first."""

        links = []
        seen = set()

        for entry in reversed(getattr(self.room_page.chat_view, "entries", ())):
            if entry[0] != "message":
                continue

            for match in ChatView.URL_REGEX.finditer(entry[3] or ""):
                url = match.group()

                if url.startswith("slsk://") and url not in seen:
                    seen.add(url)
                    links.append((entry[1], url))

        for _username, message in joined_room.tickers.items():
            for match in ChatView.URL_REGEX.finditer(message):
                url = match.group()

                if url.startswith("slsk://") and url not in seen:
                    seen.add(url)
                    links.append((None, url))

        return links[:self.MAX_FOLDERS]

    def _get_top_sharers(self):

        room_page = self.room_page
        users_list_view = room_page.users_list_view
        login_username = core.users.login_username
        sharers = []

        for username, iterator in users_list_view.iterators.items():
            sharers.append((users_list_view.get_row_value(iterator, "files_data"), username,
                            users_list_view.get_row_value(iterator, "country_code")))

        for username, values in room_page.sd_hidden_rows.items():
            sharers.append((values[7], username, values[3]))

        sharers = [sharer for sharer in sharers if sharer[0] and sharer[1] != login_username]
        sharers.sort(key=lambda sharer: (-sharer[0], sharer[1].lower()))
        return sharers[:self.MAX_SHARERS]

    def refresh(self):

        from pynicotine.gtkgui.sdchatperson import split_soulseek_url  # pylint: disable=import-outside-toplevel

        self._queued = False
        joined_room = core.chatrooms.joined_rooms.get(self.room_name)
        content = self.content

        while (child := content.get_first_child()) is not None:
            content.remove(child)

        if joined_room is None:
            return False

        login_username = core.users.login_username
        wall_rows = []

        for username, message in joined_room.tickers.items():
            if username == login_username or len(wall_rows) >= self.MAX_WALL:
                continue

            folders = find_own_folders_for(message)

            if not folders:
                continue

            num_folders = len(folders)
            wall_rows.append(_resource_row(
                _resource_icon("sd-star-symbolic"), f"{username}: «{' '.join(message.split())}»",
                ngettext("You have %s folder that matches", "You have %s folders that match", num_folders)
                % humanize(num_folders),
                _("Reply"), lambda _button, username=username: core.privatechat.show_user(username)))

        if wall_rows:
            content.append(_resource_group(
                _("On the wall they're looking for things you have"), wall_rows))

        link_rows = []

        for moment, url in self._get_shared_links(joined_room):
            owner, path = split_soulseek_url(url)
            title = next((part for part in reversed((path or "").split("\\")) if part), owner)
            when = time.strftime("%H:%M", time.localtime(moment)) if moment is not None else _("On the wall")
            link_rows.append(_resource_row(
                _resource_icon("sd-folder-symbolic"), title, f"{owner} · {when}", _("Open"),
                lambda _button, owner=owner, path=path: self.room_page.sd_show_member(owner, "folders", path)))

        if link_rows:
            content.append(_resource_group(_("Folders shared here"), link_rows))

        sharer_rows = []

        for num_files, username, country_code in self._get_top_sharers():
            country = core.network_filter.COUNTRIES.get(country_code) if country_code else None
            subtitle = ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}

            if country:
                subtitle = f"{subtitle} · {country}"

            avatar = PersonAvatar(username, size="small", status=core.users.statuses.get(username, UserStatus.OFFLINE))
            avatar.widget.set_valign(Gtk.Align.CENTER)
            row = _resource_row(avatar.widget, username, subtitle)
            button = Gtk.Button(child=row)
            add_css_class(button, "flat")
            add_css_class(button, "sd-room-resource-button")
            button.connect("clicked", lambda _button, username=username: self.room_page.sd_show_member(username))
            sharer_rows.append(button)

        if sharer_rows:
            content.append(_resource_group(_("Who shares most"), sharer_rows))

        if not (wall_rows or link_rows or sharer_rows):
            hint = Gtk.Label(label=_("Nothing yet. When someone shares a folder here, or asks on the wall for "
                                     "something you have, you'll see it here."), xalign=0, wrap=True)
            add_css_class(hint, "sd-t2")
            content.append(readable_text(hint))

        return False


class RoomMemberView:
    """Someone in the room, in the column on the right: ← and the header of a conversation (who they are and what you
    can do with them), then the same profile and folders as beside a private chat. You can look at what they share and
    download it while you follow the room."""

    def __init__(self, room_page):

        from pynicotine.gtkgui.sddiscover import PersonHead  # pylint: disable=import-outside-toplevel

        self.room_page = room_page
        self.window = room_page.window
        self.username = None
        self.pane = None

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, visible=False)
        self.head = PersonHead(self.on_open_full)
        self.head.widget.set_visible(True)
        add_css_class(self.head.widget, "sd-room-member-bar")

        back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", valign=Gtk.Align.CENTER,
                                 tooltip_text=_("Back to the room's users"))
        add_css_class(back_button, "sd-back-arrow")  # the arrow narrows while pressed
        add_css_class(back_button, "flat")
        back_button.connect("clicked", self.on_back)
        self.head.widget.prepend(back_button)
        self.widget.append(self.head.widget)

    def show(self, username, mode="profile", path=None):

        from pynicotine.gtkgui.sdchatperson import ChatPersonPane  # pylint: disable=import-outside-toplevel

        if username != self.username:
            if self.pane is not None:
                self.widget.remove(self.pane.widget)

            self.username = username
            self.head.name_label.set_text(username)
            self.pane = ChatPersonPane(self.window, username, self.head, head_buttons=self.head.buttons)
            self.widget.append(self.pane.widget)

        self.room_page.sd_show_room_view("member")

        if mode == "folders":
            self.pane.show_mode(mode, path)

    def on_open_full(self, *_args):
        self.pane.on_open_full()

    def on_back(self, *_args):
        self.room_page.sd_show_room_view(None)
