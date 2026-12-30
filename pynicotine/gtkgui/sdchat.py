# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Social: its two parts in the first row, Chat and Users, and the lists of Chat (your conversations and the rooms) with
the conversation beside them. The lists of Users (who you follow and Discover) are in sdfollowing and sddiscover.

The room and conversation pages are Nicotine+'s own, with their tabs hidden."""

import time

from functools import cmp_to_key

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
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import nav_list
from pynicotine.gtkgui.sdlayout import selector_bar
from pynicotine.gtkgui.sdlayout import shrinkable
from pynicotine.gtkgui.sdlayout import side_column
from pynicotine.gtkgui.sdlayout import beside_name
from pynicotine.gtkgui.sdlayout import digsikah_mark
from pynicotine.gtkgui.sdlayout import stand_on_line
from pynicotine.gtkgui.sdlistdetail import ListCard
from pynicotine.gtkgui.sdlistdetail import TitleViews
from pynicotine.gtkgui.sdlistdetail import PICTURE_GAP
from pynicotine.gtkgui.sdlistdetail import fill_two_line_row
from pynicotine.gtkgui.sdlistdetail import group_header
from pynicotine.gtkgui.sdlistdetail import picture_row_box
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.sdaddicon import AddIcon
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdavatar import refresh_bans
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.sdidle import on_new_width
from pynicotine.gtkgui.widgets.sdkeyboard import clear_on_escape
from pynicotine.gtkgui.widgets.sdmotion import when_still
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.textview import AUTOMATIC_MESSAGE_PREFIX
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log
from pynicotine.sddates import format_clock
from pynicotine.sddates import format_when
from pynicotine.sddates import format_date_ago
from pynicotine.sddates import format_day_heading
from pynicotine.sddates import format_long_day_month
from pynicotine.sddates import format_month_year
from pynicotine.sddates import get_days_ago
from pynicotine.sdfind import fold
from pynicotine.sdfind import strip_accents
from pynicotine.sdreplies import get_unanswered
from pynicotine.sdreplies import is_only_automatic
from pynicotine.slskmessages import SERVER_USERNAME
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize
from pynicotine.utils import split_reply


def _conversation_time(moment):
    """The hour today, else "Yesterday", the day of the week or the short date ("Dec 14"): the time of a conversation in
    the list."""

    days_ago = get_days_ago(moment)

    if days_ago == 0:
        return format_clock(moment)

    return format_day_heading(moment) if 0 < days_ago < 7 else format_date_ago(moment)


def _conversation_group(moment):
    """The title a conversation goes under, by its last message."""

    days_ago = get_days_ago(moment)

    if days_ago <= 0:
        return _("Today")

    return _("Last 7 days") if days_ago < 7 else _("Older")


def _last_visit(moment):
    """When you were last in a room."""

    if get_days_ago(moment) < 7:
        return _("You were there %s") % format_when(moment)

    day = time.localtime(moment)

    if day.tm_year == time.localtime().tm_year:
        return _("You were there on %s") % format_long_day_month(day.tm_mday, day.tm_mon - 1)

    return _("You were there in %s") % format_month_year(day.tm_mon - 1, day.tm_year)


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

    # The pages of Social: Chat has the conversations and the rooms; Users ("userbrowse"), who you follow, Discover, the
    # banned users and someone's folders
    PAGE_IDS = ("private", "chatrooms", "userbrowse")
    CHAT_VIEWS = ("chats", "rooms")
    INBOX_WIDTH = 360  # a side list is 360 px everywhere (Discover, Locks)
    EXPLORE_WIDTH = 280
    # The narrowest window (effective px) where every page of Social fits beside a 360 px list (the widest, someone's
    # page, needs about 1175)
    ROOMY_WINDOW_WIDTH = 1200

    def __init__(self, window):

        self.window = window
        self._rows = {}             # (kind, name): (row, count label)
        self._refresh_timer_id = None
        self.person_menu = None
        self._filling_rooms = False  # the list picks a room by itself: nothing opens
        self.room_detail = None  # the chosen room
        self._refill_id = None
        self.server_rooms = []         # [(num_users, name, is_private)], busiest first
        self._directory_rows = {}      # room name: its row in the list
        self._directory_version = 0    # goes up when a row comes, goes or changes places
        self._directory_filtered = None  # what the list was last filtered for
        self._directory_found = []     # the rows of the chosen chip or what's searched, in order
        self._room_list_requested = 0
        self._room_list_since = None  # since when the list has been on its way (None: not waiting)
        self._room_list_timer_id = None
        self._filter_text = ""
        self._requests_expanded = False
        self._counts_id = None
        self._unread_requests = set()
        self._unanswered = {}            # username: when they wrote what you haven't answered
        self._request_names = set()
        self.chat_views = {}            # the titles of the two lists, by the page they're on
        self._archive_view = False      # the archived conversations in place of your users
        self._found_text = None  # what the search found inside the conversations, for this text
        self._found = []
        self._text_search_timer_id = None
        self._auto_archive_checked = 0
        self.is_compact = False  # the list as a strip of pictures, so the user's card fits beside it
        self.active_page_id = "private"
        self.rooms_directory_shown = False  # a room you aren't in is chosen, with what we know about it
        self._groups = {}  # username: the title over their row
        self.last_chat_view = "rooms" if config.sections["souldigger"]["chat_side"] == "chatrooms" else "chats"

        # Leave a room or close a conversation from its row (right click or ✕), like Windows 11 tabs
        actions = Gio.SimpleActionGroup()
        for action_name, callback in (("leave-room", self.on_leave_room_action),
                                      ("close-chat", self.on_close_chat_action),
                                      ("toggle-pin", self.on_toggle_pin_action),
                                      ("no-reply", self.on_no_reply_action),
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
            ("chat", _("Chat")),
            ("users", _("Users"))
        ), self.on_section_clicked)
        # Someone wrote your name in a room: a dot, as in the tab of Social
        self.mention_dot = Gtk.Box(visible=False, valign=Gtk.Align.CENTER)
        add_css_class(self.mention_dot, "sd-dot")
        add_css_class(self.mention_dot, "sd-new")
        self.view_buttons["chat"].get_child().append(self.mention_dot)

        for signal_name in ("map", "unmap"):
            self.view_selector.connect(signal_name, self.queue_update_counts)

        self.search_entry = Gtk.SearchEntry(visible=True)
        self.search_entry.add_css_class("sd-panel-search")
        self.search_entry.connect("activate", self.on_search_activate)
        self.search_entry.connect("search-changed", self.on_search_changed)
        clear_on_escape(self.search_entry)

        # Each list has the field on top of what it filters, below its title; there's one field, which goes to the list
        # on screen. Where you are goes on the left of the first row (on someone's page, with their Profile and Folders)
        # and what you can do with them on the right, as in every section
        self._field_card = None  # the list that has the field now
        self._is_searching = False  # a strip of pictures opened to look for someone in it
        self.first_row = Gtk.Box(spacing=GAP, visible=True, hexpand=True)
        add_css_class(self.first_row, "sd-social-first-row")
        first_row_start = Gtk.Box(visible=True)
        self.first_row.append(first_row_start)
        self.page_bar = Gtk.Box(spacing=8, visible=True, hexpand=True)
        self.first_row.append(self.page_bar)
        # An empty strut with the selector's sizes (28 px buttons inside 2 px of padding), so the row is as tall
        # as the selector rows also at 125 % and 175 %, where each size is rounded on its own
        row_strut = Gtk.Box(can_target=False, visible=True)
        add_css_class(row_strut, "sd-social-row-strut")
        first_row_start.append(row_strut)
        first_row_start.append(self.view_selector)
        # As tall as the first row of every section (so the box below starts at the same height), and it never sets the
        # window's minimum width
        self.first_row_holder = shrinkable(self.first_row)

        self._is_roomy = True
        on_every_frame(self.first_row_holder, self._on_width_tick)
        on_new_width(self.first_row_holder, lambda: self._on_width_tick(self.first_row_holder, None))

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

            if page_id == "private":
                row_box.prepend(self.widget)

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

        # The mark of a banned user comes and goes at once
        for event_name in ("ban-user", "unban-user", "ignore-user", "unignore-user"):
            events.connect(event_name, self.on_ban_changed)
        self.first_row_holder.connect("unmap", self.on_unmap)

    # Placement #

    def set_active_page(self, page_id):
        """Moves the first row into the page that is shown, and hides that page's own toolbar content."""

        if page_id not in self.PAGE_IDS:
            return

        self.active_page_id = page_id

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
            if self._num_near_rooms > 3 * self.NEAR_ROOMS:
                # You went a long way down the last time: not all of that again, if you came back up
                self._directory_filtered = None

            self.update_directory()
            self.request_room_list()

        self._update_list_width()
        self._place_field()

        # Social opens where you were last
        config.sections["souldigger"]["chat_side"] = page_id

        if page_id != "userbrowse":
            self.last_chat_view = "rooms" if page_id == "chatrooms" else "chats"

        self.refresh()
        self.narrow.apply()

    def _show_page_bar(self, page_id):
        """On someone's folders, their bar after the section's selector."""

        bar = self.page_bar

        while (child := bar.get_first_child()) is not None:
            bar.remove(child)

        holder = self.window.userbrowse.sd_tab_bar_holder

        if page_id != "userbrowse" or holder is None:
            return

        if holder.get_parent() is not None:
            holder.get_parent().remove(holder)

        bar.append(holder)
        holder.set_hexpand(True)
        holder.set_halign(Gtk.Align.END)

    def _create_chat_views(self, current):

        views = self.chat_views[current] = TitleViews((
            ("chats", "sd-chat-symbolic", _("Conversations"), None),
            ("rooms", "sd-fl-chat-multiple-symbolic", _("Rooms"), None)
        ), current, self.show_view)
        return views

    def slide_chat_view(self, previous_page_id, page_id):
        """From one of the two lists to the other, their pages look like one that changes."""

        views = {"private": "chats", "chatrooms": "rooms"}

        if previous_page_id == page_id or previous_page_id not in views or page_id not in views:
            return

        self.chat_views[views[page_id]].slide_from(views[previous_page_id])

        # The buttons of the two pages are in the same place too
        button = self.new_room_button if page_id == "chatrooms" else self.new_message_button
        button.get_child().come_from_the_other()

    # The list of your conversations #
    def _build_users_card(self):
        """Whom you've written with. The archived conversations take their place, with ← to come back."""

        # Only its icon: the two views are the title, and its name doesn't fit beside them
        new_message = self.new_message_button = Gtk.Button(
            child=AddIcon(has_bubble=True), tooltip_text=_("New message"), valign=Gtk.Align.CENTER, visible=True)
        new_message.update_property([Gtk.AccessibleProperty.LABEL], [_("New message")])
        add_css_class(new_message, "flat")
        add_css_class(new_message, "sd-icon-button")
        new_message.connect("clicked", self.on_new_message)
        self.users_card = card = ListCard(
            None, trailing=new_message, views=self._create_chat_views("chats"),
            chips=[("all", _("All conversations"), None),
                   ("unanswered", _("Unanswered"), _("You've read them but haven't written back"))],
            on_chip=lambda _key: self.refresh())
        self.widget = card.widget
        add_css_class(self.widget, "sd-social-users")

        self.archived_back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", visible=False,
                                               valign=Gtk.Align.CENTER, tooltip_text=_("Back to the list"))
        self.archived_back_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Back to the list")])
        add_css_class(self.archived_back_button, "sd-back-arrow")  # the arrow narrows while pressed
        add_css_class(self.archived_back_button, "flat")
        add_css_class(self.archived_back_button, "sd-icon-button")
        self.archived_back_button.connect("clicked", self.on_archived_clicked)
        card.header.prepend(self.archived_back_button)
        self._add_search_button(card)

        body = card.body
        body.remove(card.list)

        # While you type in the field, the first row says what Return does with a name you have no conversation with
        # ("Open the profile of “name”"), as the first row of Discord's or Slack's switcher
        self.profile_list, profile_rows = nav_list((
            ("profile", "sd-person-symbolic", ""),
        ), self.on_profile_row_activated)
        self.profile_row = profile_rows["profile"]
        self.profile_list.set_visible(False)

        self.private_list = card.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=True)
        add_css_class(self.private_list, "sd-chat-list")
        add_css_class(self.private_list, "sd-inbox-list")
        self.private_list.set_header_func(self._private_list_header)
        self.private_list.set_sort_func(lambda row_a, row_b: row_a.sd_order - row_b.sd_order)
        self.private_list.connect("row-activated", self.on_row_activated)

        for widget in (self.private_list, self.profile_list):
            body.prepend(widget)

        # "Archived", a row at the end of the list, under a line. Its icon and its text are in line with the pictures
        # and the names of the rows
        self.archived_line = Gtk.Separator(visible=False)
        add_css_class(self.archived_line, "sd-archived-line")
        body.append(self.archived_line)
        self.archived_button = Gtk.Button(visible=False)
        archived_content = Gtk.Box(spacing=PICTURE_GAP, visible=True)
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
        add_css_class(self.archived_button, "sd-archived-button")
        self.archived_button.connect("clicked", self.on_archived_clicked)
        body.append(self.archived_button)

    def _add_search_button(self, card):
        """In a strip of pictures the field is a magnifier, as in Windows' NavigationView: it opens the list with the
        field ready."""

        button = card.search_button = Gtk.Button(icon_name="sd-search-symbolic", tooltip_text=_("Search"),
                                                 valign=Gtk.Align.CENTER, visible=False)
        button.update_property([Gtk.AccessibleProperty.LABEL], [_("Search")])
        add_css_class(button, "flat")
        add_css_class(button, "sd-icon-button")
        button.connect("clicked", self.open_search)
        card.header.append(button)

    def _update_users_header(self):

        card = self.users_card
        has_views = not self.is_compact and not self._archive_view
        self.new_message_button.set_visible(has_views)
        card.views.widget.set_visible(has_views)
        card.title.set_text(_("Archived") if self._archive_view else "")

    # The field on top of the list #

    def _place_field(self):
        """The field goes to the list on screen, empty when it comes from another. Discover has nothing to look in."""

        users_view = getattr(self.window, "sd_users", None)
        view = self.get_view()
        card, placeholder = self.users_card, _("Search for a user or a message")

        if view == "rooms":
            card, placeholder = self.rooms_card, _("Search for a room")

        elif users_view is not None and view == "following":
            card, placeholder = users_view.following_page.list_card, _("Search for a user")

        elif users_view is not None and view == "banned":
            card, placeholder = users_view.banned_page.list_card, _("Search for a user")

        if card is not self._field_card:
            if self._field_card is not None:
                self._field_card.set_field(None)

            self._field_card = card
            card.set_field(self.search_entry)
            self.search_entry.set_placeholder_text(placeholder)
            self.search_entry.set_text("")
            self._filter_text = ""
            self._is_searching = False

        card.show_field(not self.is_compact)

    def open_search(self, *_args):
        """From the strip of pictures: the whole list, until you choose someone or leave the field empty."""

        self._is_searching = True
        self.set_compact(False)
        self.search_entry.grab_focus()

    def is_searching(self):
        """The whole list stays while there's something in the field, or while you're in the field."""

        if self.search_entry.get_text():
            return True

        if self._is_searching:
            focus_widget = self.window.widget.get_focus()
            self._is_searching = focus_widget is not None and focus_widget.is_ancestor(self.search_entry)

            if not self._is_searching:
                idle_add(self._refresh_idle)

        return self._is_searching

    def _end_search(self):

        # In a small window the list makes room for what you chose
        if self._is_searching or not self._is_roomy:
            self._is_searching = False
            self.search_entry.set_text("")

    # The parts of the section and their views #

    def get_view(self):
        """What's on screen: "chats", "rooms", "following", "discover", "banned" or, with someone's, "folders"."""

        kind, name = self._current() or ("nav", self.last_chat_view)

        if kind == "nav":
            return name

        return {"room": "rooms", "person": "folders"}.get(kind, "chats")

    def has_own_list(self):
        """Every view has a list of its own, and someone's folders have the whole window: only Conversations shows
        the one of this widget."""
        return self.get_view() != "chats"

    def _mark_view(self):

        section_id = "chat" if self.get_view() in self.CHAT_VIEWS else "users"

        for button_id, button in self.view_buttons.items():
            button.set_active(button_id == section_id)

    def on_section_clicked(self, _button, section_id):
        """Each part opens in the view where you left it. A click on the one you're in goes to its list from someone's
        folders, from the banned users or from Users like you."""

        if section_id == "chat":
            view = self.last_chat_view
        elif self.get_view() in self.CHAT_VIEWS and self.window.sd_users.view_id == "discover":
            view = "discover"
        else:
            view = "following"

        self.show_view(view)

    def show_view(self, view):
        """In a narrow window, its list, to choose someone."""

        window = self.window

        if view == "chats":
            window.change_main_page(window.private_page)

        elif view == "rooms":
            # The room you were in, or the one you had chosen in the list
            window.change_main_page(window.chatrooms_page)

        else:
            window.sd_users.hide_own_profile()
            window.sd_users.show_view(view)

        self.narrow.show_list()
        self.refresh()  # also a click on the chosen one, which doesn't turn it off
        self.narrow.apply()

    def on_archived_clicked(self, *_args):

        self._archive_view = not self._archive_view

        if self._archive_view:
            self.users_card.scrolled.get_vadjustment().set_value(0)

        self.refresh()

    def leave_subview(self, stay=False):
        """What the ← of the list and the one of a narrow window do, for Esc, Alt+Left and the mouse's back button.
        In a narrow window, someone opened from another section goes back there instead, unless you stay (Esc)."""

        if self.archived_back_button.get_mapped():
            self.on_archived_clicked()
            return True

        if self.narrow.back_button.get_mapped() and (stay or not self.window.sd_chrome.back_stack):
            self.narrow.on_back()
            return True

        return False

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

        return True

    def _set_row_compact(self, row, name):

        row.sd_texts.set_visible(not self.is_compact)
        # Without the name beside the picture, it says who it is when the pointer is over it
        # (and that you banned them, for the grey picture has no words beside it)
        avatar = getattr(row, "sd_avatar", None)
        ban_text = _("Banned by you") if avatar is not None and avatar.is_banned else None
        row.set_tooltip_text(" · ".join(filter(None, (name, ban_text))) if self.is_compact else None)

    def set_compact(self, is_compact):
        """The lists as a strip of pictures (with the unread count), as Windows' NavigationView in compact mode: the
        titles, the chips and the names go, and come back when there's room."""

        if is_compact == self.is_compact:
            return

        self.is_compact = is_compact

        for card in (self.users_card, self.rooms_card):
            card.set_compact(is_compact)
            card.search_button.set_visible(is_compact)

        self._update_list_width()

        for (_kind, name), (row, _label) in self._rows.items():
            self._set_row_compact(row, name)

        for row in self._directory_rows.values():
            if row.get_child() is not None:
                self._set_row_compact(row, row.sd_title)

        self.new_room_button.set_visible(not is_compact)
        self._update_users_header()
        self._place_field()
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

        idle_add(self._refresh_idle)
        idle_add(self.update_directory)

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

    def on_ban_changed(self, username, *_args):

        refresh_bans(username)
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
            self._refill_id = idle_add(self._fill_directory_idle)

    def _fill_directory(self):
        """One list of every room, in the 360 px box on the left. On top, under their own title, the rooms you're in;
        then the ones you pinned, with a pin. Under each name, in grey, its users and why it may interest you."""

        list_box = self.directory_list
        selected = list_box.get_selected_row()
        selected_name = selected.sd_room[0] if selected is not None else None
        self._filling_rooms = True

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

        # There are hundreds of rooms, and this runs every time Rooms opens: the rows that are already there stay, and
        # only what's different in them changes
        old_rows = self._directory_rows
        rows = self._directory_rows = {}
        new_rows = []
        has_changed = False

        for index, (num_users, room_name, is_private) in enumerate(first_rooms + others):
            group = groups.get(room_name)
            counts["all"] += 1

            if group:
                counts[group] += 1

            is_joined = room_name in joined_rooms
            look = (is_private, is_joined, room_name in pinned_rooms)
            row = old_rows.get(room_name)

            if row is not None and row.sd_look == look:
                del old_rows[room_name]
                self._update_directory_row(row, num_users, reasons.get(room_name))
            else:
                row = self._create_directory_row(room_name, num_users, is_private, reasons.get(room_name))
                row.sd_look = look
                row.sd_is_joined = is_joined
                new_rows.append(row)

            rows[room_name] = row
            place = (group, index, order.get(room_name, 0))

            if row.sd_place != place:
                row.sd_place = place
                row.sd_group, row.sd_index, row.sd_order = place
                has_changed = True

        for row in old_rows.values():
            list_box.remove(row)
            has_changed = True

        for row in new_rows:
            list_box.append(row)

        for key, count in counts.items():
            self.rooms_card.set_chip_count(key, count)

        if has_changed:
            self._directory_version += 1
            list_box.invalidate_sort()

        self._filling_rooms = False
        self._update_directory_state()
        self._select_room(selected_name)
        self._update_joined_rows()

    @staticmethod
    def _get_directory_line(num_users, reason):
        """The grey line of a room: its users and why it may interest you."""

        users = (ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}
                 if num_users is not None else None)
        return " · ".join(part for part in (users, reason) if part)

    def _update_directory_row(self, row, num_users, reason):

        if row.sd_num_users == num_users and row.sd_reason == reason:
            return

        row.sd_num_users = num_users
        row.sd_reason = reason

        if not row.sd_is_joined and row.get_child() is not None:
            # The line of a room you're in comes from the room itself (_update_joined_rows)
            line = self._get_directory_line(num_users, reason)
            row.sd_line_label.set_text(line)
            row.sd_line_label.set_visible(bool(line))

    @staticmethod
    def _create_directory_row(room_name, num_users, is_private, reason):
        """An empty row, which _build_directory_row fills when it's about to be seen."""

        row = Gtk.ListBoxRow(visible=True)
        row.sd_room = (room_name, is_private)
        row.sd_title = room_name
        row.sd_num_users = num_users
        row.sd_reason = reason
        row.sd_search = fold(room_name)[0]
        row.sd_place = None
        row.sd_is_near = False
        return row

    def _build_directory_row(self, row):

        if row.get_child() is not None:
            return

        room_name, is_private = row.sd_room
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

        _title, row.sd_line_label = fill_two_line_row(
            row, None, row.sd_title, self._get_directory_line(row.sd_num_users, row.sd_reason), tags=tags,
            picture=RoomPicture(room_name, is_private).widget)
        row.sd_muted_icon = muted_icon
        row.sd_mention_dot = mention_dot
        box = row.get_child()
        row.sd_texts = box.get_last_child()
        row.sd_unread_count = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        add_css_class(row.sd_unread_count, "sd-badge")
        box.append(row.sd_unread_count)
        self._set_row_compact(row, row.sd_title)

    def update_joined_rooms(self):
        """You've just entered a room: its row says so now, not when the list is next looked at."""
        self._update_joined_rows()

    def _update_joined_rows(self):
        """The rooms you're in: how many people are there, and in semibold with a number the messages you haven't
        seen."""

        chatrooms = self.window.chatrooms

        for room_name, page in chatrooms.pages.items():
            row = self._directory_rows.get(room_name)

            if row is None or not row.sd_is_joined:
                # The list is about to be filled again
                continue

            self._build_directory_row(row)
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

        reasons, groups, order = {}, {}, {}
        history = config.sections["souldigger"].get("room_history") or {}

        for room_name, (moment, _username, _message) in history.items():
            groups[room_name] = "visited"
            order[room_name] = -moment
            reasons[room_name] = _last_visit(moment)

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
            row.set_header(group_header(title))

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

        rows = [row for row in self._directory_found if is_in_room or not row.sd_is_joined]
        chosen = next((row for row in rows if row.sd_room[0] == room_name), None)

        if chosen is None and rows and not is_in_room:
            chosen = rows[0]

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

        self._end_search()
        self.show_room_conversation()
        core.chatrooms.show_room(room_name)
        self.window.change_main_page(self.window.chatrooms_page)
        self.refresh()
        self.narrow.show_detail()

    def _show_room_detail(self, row):
        """The chosen room on the right, with the header it will have once you're in: its icon, its name and a grey
        line with what we know. Soulseek says nothing about a room until you join it, so under the head goes an empty
        page with Join in the middle. Join is the only thing to do here: Pin to top is in the right
        click on the list, and in the ··· of a room you're in."""

        detail = self.room_detail

        if row is None or not hasattr(row, "sd_room"):
            self._detail_room = None
            # When the list on the left shows why it's empty, this box says nothing more
            list_state_shown = self.rooms_card.state.widget.get_visible()
            detail.show_nothing("" if list_state_shown else _("Pick a room from the list."))
            return

        room_name, is_private = row.sd_room
        self._detail_room = row.sd_room
        detail.picture.set_room(room_name, is_private)

        facts = []

        if is_private:
            facts.append(_("Private room"))

        if row.sd_num_users is not None:
            facts.append(ngettext("%(num)s user", "%(num)s users", row.sd_num_users)
                         % {"num": humanize(row.sd_num_users)})

        if row.sd_reason:
            facts.append(row.sd_reason)

        text = _("Soulseek doesn't say who's in a room or what was said until you join it.")

        if is_private:
            text += "\n" + _("Private room: only its members can join.")

        detail.show_item(room_name, " · ".join(facts), _("Join to see what's being said"), text, _("Join"),
                         self.on_room_join_clicked)

    def on_room_join_clicked(self, *_args):

        if self._detail_room is None:
            return

        row = self.directory_list.get_selected_row()

        if row is not None:
            self.on_directory_row_activated(self.directory_list, row)

    def on_directory_row_menu(self, controller, _num_press, x, y):

        row = self.directory_list.get_row_at_y(int(y))

        if row is None or not hasattr(row, "sd_room"):
            return

        controller.set_state(Gtk.EventSequenceState.CLAIMED)
        # The menu goes on the row, not on the list: a list box only takes rows, and emptying it (_fill_directory)
        # would loop for ever on a popover in it
        point = self.directory_list.compute_point(row, Graphene.Point().init(x, y))
        self._show_room_menu(row, *((point[1].x, point[1].y) if point and point[0] else (x, 0)))

    def on_directory_menu_accelerator(self, *_args):
        """Shift+F10 or the menu key: the menu of the room with the focus."""

        row = self.directory_list.get_focus_child()

        if row is None or not hasattr(row, "sd_room"):
            return False

        self._show_room_menu(row, 0, row.get_height() / 2)
        return True

    def _show_room_menu(self, row, x, y):

        room_name = row.sd_room[0]

        if room_name in self.window.chatrooms.pages:
            # A room you're in has the same menu as in the conversations
            menu = create_room_menu(room_name)
        else:
            menu = Gio.Menu()
            is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
            item = _menu_item(_("Unpin") if is_pinned else _("Pin to top"))
            item.set_action_and_target_value("sdchat.toggle-room-pin", GLib.Variant("s", room_name))
            menu.append_item(item)

        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(row)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(x), int(y), 1, 1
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
        idle_add(self._fill_directory_idle)

    def _fill_directory_idle(self):
        self._refill_id = None
        self._fill_directory()
        return False

    def _directory_filter(self, row):
        # The field looks within the chosen chip
        chip = self.rooms_card.current_chip

        if self.is_compact and not row.sd_is_joined:
            # The strip has the rooms you're in, which are the ones with something new to say
            return False

        if self._filter_text:
            # In every room, whichever chip is on, as with users
            return self._filter_text in row.sd_search

        return chip in {"all", row.sd_group}

    # Only the rooms near the part of the list you see are in it: with the 700 of the server, opening Rooms and every
    # frame drawn there took several times longer. The room for the rest is empty, so the scrollbar is as if they were
    NEAR_ROOMS = 40

    def _show_near_rooms(self, show_all=False):

        filtered_for = (self._directory_version, self.rooms_card.current_chip, self._filter_text, self.is_compact)
        is_same = self._directory_filtered == filtered_for

        if not is_same:
            self._directory_filtered = filtered_for
            self._directory_found = sorted(
                (row for row in self._directory_rows.values() if self._directory_filter(row)),
                key=cmp_to_key(self._sort_rooms))

        found = self._directory_found

        if not found:
            num_near = 0
        elif show_all:
            num_near = len(found)
        else:
            # Down to a whole screen below the one you see, by blocks so it isn't done at every step of the wheel
            adjustment = self.rooms_card.scrolled.get_vadjustment()
            bottom = adjustment.get_value() + 2 * adjustment.get_page_size()
            num_near = (int(bottom / self._get_room_row_height()) // self.NEAR_ROOMS + 1) * self.NEAR_ROOMS
            num_near = min(num_near, len(found))

        if is_same and num_near <= self._num_near_rooms:
            return

        self._num_near_rooms = num_near

        for row in self._directory_rows.values():
            row.sd_is_near = False

        for row in found[:num_near]:
            row.sd_is_near = True
            self._build_directory_row(row)

        self.directory_list.invalidate_filter()
        self.directory_list.invalidate_headers()

        num_left = len(found) - num_near
        self.rooms_left.set_size_request(-1, num_left * self._get_room_row_height() if num_left else -1)
        self.rooms_left.set_visible(bool(num_left))

    def _get_room_row_height(self):

        row = self._directory_found[-1]     # not one you're in: those may have no grey line, or a title above
        self._build_directory_row(row)
        return max(1, row.measure(Gtk.Orientation.VERTICAL, -1)[1])

    def _on_rooms_scrolled(self, *_args):

        if self._num_near_rooms < len(self._directory_found):
            self._show_near_rooms()

    def _on_rooms_cursor_moved(self, list_box, step, count, *args):

        if (step != Gtk.MovementStep.BUFFER_ENDS or count <= 0
                or self._num_near_rooms >= len(self._directory_found)):
            return

        # The End key goes to the last one there is, once it has its place
        self._show_near_rooms(show_all=True)
        list_box.stop_emission_by_name("move-cursor")
        after_first_frame(list_box, lambda: list_box.emit("move-cursor", step, count, *args), key=(self, "end"))

    def _update_directory_state(self):

        filter_text = self._filter_text
        self._show_near_rooms()
        num_visible = len(self._directory_found)

        if not self.server_rooms and core.users.login_status != UserStatus.OFFLINE and self._room_list_since is None:
            # Connected before this list was built: the list is on its way
            self._wait_for_room_list(update=False)

        card = self.rooms_card
        chip = card.current_chip
        state = card.state

        if not self.server_rooms and core.users.login_status == UserStatus.OFFLINE and not num_visible:
            state.show_empty(_("You're not connected"), _("The list of rooms shows up when you're connected."),
                             icon_name="sd-globe-symbolic")
        elif not self.server_rooms and self._is_waiting_for_room_list() and not num_visible:
            state.show_waiting(_("Getting the list of rooms…"), skeleton=True)
        elif not self.server_rooms and not num_visible:
            state.show_error(_("The server didn't send the list of rooms."),
                             retry_callback=lambda: self.request_room_list(force=True))
        elif not num_visible and filter_text:
            state.show_empty(_("There's no room with that name"),
                             _("Press Enter to create “%s”.") % self.search_entry.get_text().strip(),
                             icon_name="sd-search-symbolic")
        elif not num_visible and chip == "visited":
            state.show_empty(_("You haven't been in any room yet"), icon_name="sd-history-symbolic")
        elif not num_visible and chip == "similar":
            state.show_empty(_("No room looks like what you share"),
                             _("We look for rooms whose name is in the folders you share."),
                             icon_name="sd-fl-chat-multiple-symbolic")
        else:
            card.show_state(False)
            return

        card.show_state(True)

        if self._current() == ("nav", "rooms"):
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

        self.search_entry.grab_focus()

    def show_room_conversation(self):
        """A room you're in: its conversation instead of what we know about another one."""

        if self.rooms_directory_shown:
            self.rooms_directory_shown = False
            self.update_directory()

    # The rooms, on the left, and the one you haven't joined, on the right #

    def _build_rooms_card(self):
        """The same layout as Discover. On the left, a 360 px box with its title, New room, the chips All, Been there
        and Similar, and the list of rooms, the ones you're in on top; on the right, the conversation of the room you're
        in, or what we know about the chosen one. When the window has no room for that, one click joins."""

        from pynicotine.gtkgui.sdlistdetail import DetailCard  # pylint: disable=import-outside-toplevel

        new_room = self.new_room_button = Gtk.Button(
            child=AddIcon(has_bubble=False), tooltip_text=_("New room"), valign=Gtk.Align.CENTER, visible=True)
        new_room.update_property([Gtk.AccessibleProperty.LABEL], [_("New room")])
        add_css_class(new_room, "flat")
        add_css_class(new_room, "sd-icon-button")
        new_room.connect("clicked", self.on_new_room)
        self.rooms_card = card = ListCard(
            None, trailing=new_room, views=self._create_chat_views("rooms"), on_chip=self._on_rooms_chip,
            has_square_pictures=True,
            chips=[("all", _("All rooms"), None),
                   ("visited", _("Been there"), _("Rooms you pinned, are in or have been in")),
                   ("similar", _("Similar"), _("Like what you share"))])
        add_css_class(card.widget, "sd-social-users")
        self._add_search_button(card)
        self.directory_list = card.list
        self.directory_list.set_filter_func(lambda row: row.sd_is_near)
        self.directory_list.set_sort_func(self._sort_rooms)
        self.directory_list.set_header_func(self._rooms_header)
        self.directory_list.connect("move-cursor", self._on_rooms_cursor_moved)
        self.directory_list.connect("row-activated", self.on_directory_row_activated)
        self.directory_list.connect("row-selected", self._on_room_selected)

        for gesture in (Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY), Gtk.GestureLongPress(touch_only=True)):
            gesture.connect("pressed", self.on_directory_row_menu)
            self.directory_list.add_controller(gesture)

        for accelerator in ("<Shift>F10", "Menu"):
            Accelerator(accelerator, self.directory_list, self.on_directory_menu_accelerator)

        self._num_near_rooms = 0
        self.rooms_left = Gtk.Box(visible=False)  # the height of the rooms that aren't near
        card.body.insert_child_after(self.rooms_left, card.list)
        adjustment = card.scrolled.get_vadjustment()
        adjustment.connect("value-changed", self._on_rooms_scrolled)
        adjustment.connect("value-changed", self.queue_update_counts)
        adjustment.connect("notify::page-size", lambda *_args: idle_add(self._on_rooms_scrolled))

        self.room_detail = detail = DetailCard("sd-fl-chat-multiple-symbolic")
        self._detail_room = None

        # The chosen room is a side column: in a narrow window it hides, and one click on a room joins it
        # In the place of the conversation and the people of a room: the box keeps its edges when you join
        self.room_detail_column = Gtk.Box(hexpand=True, visible=True)
        self.room_detail_column.append(detail.widget)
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
        when_still(self.refresh)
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

    def _is_only_automatic(self, username, page):
        """Whether all there is with them is what the program sent by itself."""

        return is_only_automatic(
            [(entry[1] or 0, entry[2], entry[3]) for entry in getattr(page.chat_view, "entries", ())
             if entry[0] == "message" and entry[2]],
            core.users.login_username or config.sections["server"]["login"], AUTOMATIC_MESSAGE_PREFIX,
            username in config.sections["souldigger"]["messaged_leechers"],
            config.sections["souldigger"]["leecher_message"])

    def _is_conversation(self, username, page):
        """Whether it's in the list: whom you've talked to. An empty one or an automatic message without an answer only
        shows while it's open, pinned, or with something of yours still to send. A search finds them all."""

        window = self.window

        if (self._current() == ("user", username) or page.container in window.privatechat.unread_pages
                or username in config.sections["souldigger"]["pinned_chats"]
                or window.privatechat.message_entry.unsent_messages.get(username)):
            return True

        return bool(self._get_last_message(page)[1]) and not self._is_only_automatic(username, page)

    def get_latest_conversation(self):
        """Whom you talked to last, without the ones with something new, or None: what Chat opens when the last one you
        had open isn't a conversation."""

        conversations = [
            (self._get_last_message(page)[0], username)
            for username, page in self.window.privatechat.pages.items()
            if self._get_last_message(page)[1] and not self._is_only_automatic(username, page)
            and not core.privatechat.is_chat_request(username) and not core.network_filter.is_user_banned(username)
            and username not in config.sections["souldigger"]["unread_chats"]]

        return max(conversations)[1] if conversations else None

    def is_empty_conversation(self, username):
        """There's nothing of yours or theirs in it."""

        page = self.window.privatechat.pages.get(username)
        return page is None or not self._get_last_message(page)[1] or self._is_only_automatic(username, page)

    def _get_people(self, filter_text):
        """[(kind, username, (line, moment, is unread), page)]: your conversations, the pinned ones first, then by their
        last message. A search finds whom you follow too, to write to them. self._groups has the title over them:
        Pinned, Today, Last 7 days and Older, or what a search found."""

        window = self.window
        pinned_chats = config.sections["souldigger"]["pinned_chats"]
        chats = []
        self._groups = {}

        for username, page in window.privatechat.pages.items():
            if core.privatechat.is_chat_request(username) or (filter_text and filter_text not in fold(username)[0]):
                continue

            if not filter_text and not self._is_conversation(username, page):
                continue

            moment, message = self._get_last_message(page)
            is_unread = page.container in window.privatechat.unread_pages
            chats.append(("user", username, (message or _("No messages yet"), moment, is_unread), page))

        # Someone you're about to write to for the first time goes on top, where you can see who's open
        chats.sort(key=lambda item: (bool(item[2][1]) or item[1] in pinned_chats, item[1] not in pinned_chats,
                                     -(item[2][1] or 0), item[1].lower()))
        users_view = getattr(window, "sd_users", None)

        if not filter_text:
            for _kind, username, (_line, moment, _is_unread), _page in chats:
                if username in pinned_chats:
                    self._groups[username] = _("Pinned")
                elif moment:
                    self._groups[username] = _conversation_group(moment)

        if not filter_text or users_view is None:
            return chats

        followed = [("user", username, (users_view.following_page.get_line(username), 0, False), None)
                    for username in users_view.get_following()
                    if username not in window.privatechat.pages and filter_text in fold(username)[0]]
        self._groups.update((item[1], _("Conversations")) for item in chats)
        self._groups.update((item[1], _("Following")) for item in followed)
        return chats + followed

    def refresh(self):

        window = self.window
        self._place_field()
        self._mark_view()
        self.queue_update_counts()
        view = self.get_view()
        current = self._current()

        if view == "chats" and current is not None and not self.is_empty_conversation(current[1]):
            # Chat opens here the next time
            config.sections["souldigger"]["last_chat"] = current[1]

        if view == "rooms":
            # Not while the strip of pictures is open to search: they'd come and go, and the list with them
            self.rooms_card.set_chips_allowed(not self.is_compact and not self._is_searching)
            self._update_joined_rows()

        elif view == "following":
            window.sd_users.following_page.refresh_list()

        if view != "chats":
            return

        filter_text = self._filter_text
        open_names = set(window.privatechat.pages)
        self._auto_archive()
        requests = [("user", username,
                     self._get_last_message(page) + (page.container in window.privatechat.unread_pages,), page)
                    for username, page in window.privatechat.pages.items()
                    if core.privatechat.is_chat_request(username)
                    and (not filter_text or filter_text in fold(username)[0])]
        requests = [(kind, name, (line, moment, is_unread), page)
                    for kind, name, (moment, line, is_unread), page in requests]
        unread_requests = {name for _kind, name, value, _page in requests if value[2]}

        if unread_requests - self._unread_requests:
            # Someone new wrote: the row opens, so you see who without looking for it
            self._requests_expanded = True

        self._unread_requests = unread_requests
        archived = self._get_archived(open_names)
        users = self._get_people(filter_text)
        self._unanswered = self._get_unanswered()
        chips = self.users_card.view_chips
        chips.set_count("all", len(requests) + len(users))
        chips.set_count("unanswered", len(self._unanswered))
        self.users_card.set_chips_allowed(not self.is_compact and not self._archive_view and not filter_text)

        if chips.current == "unanswered" and not self._unanswered:
            chips.chips["all"].set_active(True)  # refreshes the list
            return

        if self._archive_view and not archived and not filter_text:
            self._archive_view = False

        archive_view = self._archive_view

        if archive_view:
            # The archived conversations, newest first; opening one brings it back to the list
            users = [("archived", name, value, None) for name, value in archived
                     if not filter_text or filter_text in fold(name)[0]]

        elif chips.current == "unanswered" and not filter_text and not self.is_compact:
            users = [item for item in requests + users if item[1] in self._unanswered]

        else:
            if requests:
                # A row on top opens and closes them
                rows = [("requests", "", (len(requests), len(unread_requests)), None)]
                users[0:0] = rows + (requests if self._requests_expanded or filter_text else [])

            if filter_text:
                # Looking for someone: the archived ones with that name show too, under their own title, and the
                # messages that contain it, in every conversation (archived ones too)
                found = {item[:2] for item in users}
                users += [("archived", name, value, None) for name, value in archived
                          if filter_text in fold(name)[0] and ("user", name) not in found]

                if self._found_text == filter_text:
                    users += [("found", name, value, None) for name, value in self._found]

        if not filter_text and len({self._groups.get(name) for _kind, name, _value, _page in users}) < 2:
            # All of them under the same title: it would separate nothing
            self._groups.clear()

        self._request_names = {name for _kind, name, _value, _page in requests}
        self._show_archived_header = not archive_view
        self._fill(self.private_list, ("requests", "user", "archived", "found"), users, current)
        self.private_list.invalidate_headers()
        self.archived_back_button.set_visible(archive_view)
        self._update_users_header()
        self.archived_count.set_text(humanize(len(archived)))
        self.archived_button.set_visible(bool(archived) and not archive_view and not filter_text)
        self.archived_line.set_visible(self.archived_button.get_visible() and bool(users))
        self._update_profile_row()
        self._update_users_state(bool(users))

    def _is_row_in_sight(self, card, row):
        """Whether the row is on screen, not scrolled away, filtered out or in a list that's hidden."""

        if row is None or not row.get_mapped():
            return False

        is_known, bounds = row.compute_bounds(card.scrolled)
        middle = bounds.get_y() + bounds.get_height() / 2 if is_known else -1

        return 0 <= middle <= card.scrolled.get_height()

    def _get_news_place(self, view, is_in_sight):
        """Where to say that a list, "chats" or "rooms", has something new: only at the next click on the way to it.
        "tab" (Social), "section" (Chat), "view" (the name of the list), or None when the row itself is in sight."""

        if not self.view_selector.get_mapped():
            return "tab"

        current_view = self.get_view()

        if current_view not in self.CHAT_VIEWS:
            return "section"

        card = self.users_card if current_view == "chats" else self.rooms_card

        if current_view == view and is_in_sight(card):
            return None

        return "view" if card.views.widget.get_mapped() else "section"

    def _are_chats_in_sight(self, card):

        requests_row, _label = self._rows.get(("requests", ""), (None, None))

        for page in self.window.privatechat.unread_pages:
            name = next((name for name, chat in self.window.privatechat.pages.items() if chat.container == page), None)
            row, _label = self._rows.get(("user", name), (None, None))

            if row is None and requests_row is not None and core.privatechat.is_chat_request(name or ""):
                row = requests_row

            if not self._is_row_in_sight(card, row):
                return False

        return True

    def _are_mentions_in_sight(self, card):

        chatrooms = self.window.chatrooms
        return all(self._is_row_in_sight(card, self._directory_rows.get(room_name))
                   for room_name, page in chatrooms.pages.items() if chatrooms.unread_pages.get(page.container))

    def update_counts(self):
        """The conversations with something new, and whether someone wrote your name in a room. Each is said once, at
        the next click on the way to it. Returns whether the tab of Social has to say them."""

        num_unread = len(self.window.privatechat.unread_pages)
        has_mention = any(self.window.chatrooms.unread_pages.values())
        chats_place = self._get_news_place("chats", self._are_chats_in_sight) if num_unread else None
        rooms_place = self._get_news_place("rooms", self._are_mentions_in_sight) if has_mention else None

        badge = self.view_buttons["chat"].sd_count
        badge.set_text(humanize(num_unread))
        badge.set_visible(chats_place == "section")
        self.mention_dot.set_visible(rooms_place == "section")

        for card in (self.users_card, self.rooms_card):
            card.views.set_count("chats", num_unread if chats_place == "view" else 0)
            card.views.dots["rooms"].set_visible(rooms_place == "view")

        return chats_place == "tab", rooms_place == "tab"

    def queue_update_counts(self, *_args):
        """Once the lists have their place on screen."""

        if self._counts_id is None:
            self._counts_id = idle_add(self._update_counts_idle)

    def _update_counts_idle(self):

        self._counts_id = None
        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_counts()

        return False

    def _update_users_state(self, has_rows):

        card = self.users_card
        state = card.state

        if has_rows or self.is_compact:
            card.show_state(False)
            return

        card.show_state(True)

        if self._filter_text:
            state.show_empty(_("Nobody matches “%s”") % self.search_entry.get_text().strip(),
                             _("Press Enter to open their profile."), icon_name="sd-search-symbolic")
        else:
            state.show_empty(_("You haven't talked to anyone yet"), icon_name="sd-chat-symbolic")

    UNANSWERED_DAYS = 30  # older than that, it's not waiting any more

    def _get_unanswered(self):
        """{username: when they wrote what you haven't answered}, in your open conversations. Unread ones aren't here:
        they have their number."""

        own_username = core.users.login_username or config.sections["server"]["login"]
        no_reply_chats = config.sections["souldigger"]["no_reply_chats"]
        oldest = time.time() - self.UNANSWERED_DAYS * 86400
        unanswered = {}

        for username, page in self.window.privatechat.pages.items():
            if (username == SERVER_USERNAME or page.container in self.window.privatechat.unread_pages
                    or core.network_filter.is_user_banned(username)):
                continue

            moment = get_unanswered(
                ((entry[1] or 0, entry[2], entry[3]) for entry in reversed(getattr(page.chat_view, "entries", ()))
                 if entry[0] == "message" and entry[2]),
                own_username, AUTOMATIC_MESSAGE_PREFIX)

            if moment is not None and moment > oldest and int(moment) > no_reply_chats.get(username, 0):
                unanswered[username] = moment

        return unanswered

    def get_unread(self):
        """[(username, when, the last one, how many)] of the conversations with messages you haven't read, the ones of
        people you don't know too."""

        window = self.window
        return [(username, *self._get_last_message(page), window.privatechat.unread_counts.get(page.container, 1))
                for username, page in window.privatechat.pages.items()
                if page.container in window.privatechat.unread_pages]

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

        if (reply := split_reply(message)) is not None:
            # The answer, not the quote
            message = reply[2]

        if username and username == (core.users.login_username or config.sections["server"]["login"]):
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
        """Titles over each group of conversations and each kind of thing a search finds. In a strip of pictures, a line
        between the groups."""

        title = self._get_group(row)

        if title is None or (before is not None and self._get_group(before) == title):
            row.set_header(None)

        elif not self.is_compact:
            row.set_header(group_header(title))

        elif before is not None:
            header = Gtk.Separator(visible=True)
            add_css_class(header, "sd-chat-group-line")
            row.set_header(header)

        else:
            row.set_header(None)

    def _get_group(self, row):

        kind, name = row.sd_key

        if kind == "user":
            return self._groups.get(name)

        if kind == "archived" and self._show_archived_header:
            return _("Archived")

        return _("In messages") if kind == "found" else None

    def _fill(self, list_box, list_kinds, items, current):

        wanted = {(kind, name) for kind, name, _value, _page in items}

        for key in [key for key in self._rows if key[0] in list_kinds and key not in wanted]:
            list_box.remove(self._rows.pop(key)[0])

        is_sorted = True

        for order, (kind, name, value, page) in enumerate(items):
            if (kind, name) not in self._rows:
                row = self._create_row(kind, name)
                row[0].sd_order = order
                self._rows[(kind, name)] = row
                list_box.append(row[0])

            row, count_label = self._rows[(kind, name)]

            if row.sd_order != order:
                row.sd_order = order
                is_sorted = False

            self._update_row(row, count_label, kind, name, value, page)

            (add_css_class if current == (kind, name) else remove_css_class)(row, "sd-current")

        if not is_sorted:
            list_box.invalidate_sort()

    def _update_row(self, row, count_label, kind, name, value, page):

        if kind == "requests":
            num_requests, num_unread = value
            # Open, each one below has its own number
            says_unread = bool(num_unread) and not (self._requests_expanded or self._filter_text)
            count_label.set_text(humanize(num_unread))
            count_label.set_visible(says_unread)
            (add_css_class if says_unread else remove_css_class)(row, "sd-unread")
            row.sd_preview_label.set_text(ngettext("%(num)s user you don't know", "%(num)s users you don't know",
                                                   num_requests) % {"num": humanize(num_requests)})
            row.sd_chevron.set_from_icon_name("sd-chevron-down-symbolic" if self._requests_expanded
                                              else "sd-chevron-right-symbolic")
            return

        if kind == "archived":
            moment, message = value
            line, is_unread = self._get_log_preview(message), False

        elif kind == "found":
            moment, username, message = value
            line, is_unread = self._get_preview(message, username), False
        else:
            line, moment, is_unread = value

        from pynicotine.gtkgui.sdusers import update_banned_name  # pylint: disable=import-outside-toplevel

        # Someone you banned steps back: grey, and the word in the place of their last message and its time. With a
        # message you haven't read, or the one you're looking for, only their picture says it
        row.sd_avatar.refresh_ban()
        is_banned = row.sd_avatar.is_banned

        if self.is_compact:
            self._set_row_compact(row, name)

        says_ban = is_banned and not is_unread and kind != "found"

        if says_ban:
            line, moment = _("Banned by you"), 0

        update_banned_name(row.sd_name_label, name, is_grey=says_ban)
        (add_css_class if says_ban else remove_css_class)(row.sd_preview_label, "sd-banned-line")
        row.sd_preview_label.set_text(line or "")
        row.sd_preview_label.set_visible(bool(line))
        row.sd_time_label.set_text(_conversation_time(moment) if moment else "")
        row.sd_pin_icon.set_visible(kind == "user" and page is not None
                                    and name in config.sections["souldigger"]["pinned_chats"])

        if is_unread:
            count_label.set_text(humanize(self.window.privatechat.unread_counts.get(page.container, 1)))

        count_label.set_visible(is_unread)
        row.sd_reply_icon.set_visible(kind == "user" and not is_unread and not says_ban and not self.is_compact
                                      and name in self._unanswered)
        (add_css_class if is_unread else remove_css_class)(row, "sd-unread")
        (add_css_class if kind == "user" and name in self._request_names else remove_css_class)(row, "sd-request")
        # No dot while the server hasn't said it
        status = core.users.statuses.get(name)

        if core.users.login_status == UserStatus.OFFLINE:
            status = UserStatus.OFFLINE

        row.sd_avatar.set_status(status)

    def _create_row(self, kind, name):

        row = Gtk.ListBoxRow(visible=True)
        row.sd_key = (kind, name)

        if kind == "requests":
            # "Message requests · 1 user you don't know": opens and closes the requests under it
            icon = Gtk.Image(icon_name="sd-fl-mail-inbox-arrow-down-symbolic", visible=True)
            add_css_class(icon, "sd-template-row-icon")
            box, row.sd_texts, top = picture_row_box(icon)
            row.set_child(box)
            name_label = Gtk.Label(label=_("Message requests"), xalign=0, ellipsize=3, visible=True)
            add_css_class(name_label, "sd-inbox-name")
            top.append(name_label)
            row.sd_preview_label = full_text_when_cut(Gtk.Label(xalign=0, ellipsize=3, visible=True))
            add_css_class(row.sd_preview_label, "sd-inbox-preview")
            add_css_class(row.sd_preview_label, "sd-t2")
            add_css_class(row.sd_preview_label, "sd-small")
            row.sd_texts.append(row.sd_preview_label)
            count_label = Gtk.Label(visible=True, valign=Gtk.Align.CENTER)
            add_css_class(count_label, "sd-badge")
            box.append(count_label)
            row.sd_chevron = Gtk.Image(visible=True, valign=Gtk.Align.CENTER)
            box.append(row.sd_chevron)
            self._set_row_compact(row, _("Message requests"))
            return row, count_label

        # As the conversations of Windows 11 chat apps: the name and the time of the last thing that happened, and
        # below it, the last message. Their picture with the status dot, as in Teams and WhatsApp
        row.sd_avatar = PersonAvatar(name, size="small", status=UserStatus.OFFLINE)
        box, texts, top = picture_row_box(row.sd_avatar.widget)
        row.set_child(box)
        name_label = full_text_when_cut(Gtk.Label(label=name, xalign=0, hexpand=True, ellipsize=3, visible=True))
        add_css_class(name_label, "sd-inbox-name")
        row.sd_name_label = name_label

        if core.souldigger is not None and core.souldigger.uses_souldigger(name):
            top.append(beside_name(name_label, digsikah_mark()))
        else:
            top.append(name_label)

        # A pinned conversation says so beside the time, as in WhatsApp
        row.sd_pin_icon = Gtk.Image(icon_name="sd-fl-pin-symbolic", visible=False, tooltip_text=_("Pinned"))
        add_css_class(row.sd_pin_icon, "sd-pin-icon")
        top.append(row.sd_pin_icon)
        row.sd_time_label = Gtk.Label(visible=True)

        for css_class in ("sd-inbox-time", "sd-t2", "sd-small"):
            add_css_class(row.sd_time_label, css_class)

        top.append(row.sd_time_label)
        stand_on_line(top)

        row.sd_preview_label = full_text_when_cut(Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=False))

        for css_class in ("sd-inbox-preview", "sd-t2", "sd-small"):
            add_css_class(row.sd_preview_label, css_class)

        texts.append(row.sd_preview_label)
        row.sd_texts = texts
        self._set_row_compact(row, name)
        # Read but not answered: quieter than the number, as nothing new has come
        row.sd_reply_icon = Gtk.Image(icon_name="sd-arrow-reply-symbolic", visible=False, valign=Gtk.Align.CENTER,
                                      tooltip_text=_("You haven't written back"))
        row.sd_reply_icon.update_property([Gtk.AccessibleProperty.LABEL], [_("You haven't written back")])
        add_css_class(row.sd_reply_icon, "sd-t2")
        box.append(row.sd_reply_icon)
        count_label = Gtk.Label(label="1", visible=False, valign=Gtk.Align.CENTER)
        add_css_class(count_label, "sd-badge")
        box.append(count_label)

        right_click = Gtk.GestureClick(button=3)
        right_click.connect("pressed", self.on_row_right_click, row)
        row.add_controller(right_click)

        for accelerator in ("<Shift>F10", "Menu"):
            Accelerator(accelerator, row, self.on_row_menu_accelerator, row)
        return row, count_label

    def on_row_right_click(self, gesture, _num_press, x, y, row):

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._show_row_menu(row, x, y)

    def on_row_menu_accelerator(self, _widget, _args, row):
        """Shift+F10 or the menu key: the same menu, under the name."""

        self._show_row_menu(row, 0, row.get_height() / 2)
        return True

    def create_conversation_section(self, username):
        """What a menu says about the conversation itself, not the person: pin to top and archive, as in WhatsApp."""

        section = Gio.Menu()

        if username in self._unanswered:
            item = _menu_item(_("No reply needed"))
            item.set_action_and_target_value("sdchat.no-reply", GLib.Variant("s", username))
            section.append_item(item)

        is_pinned = username in config.sections["souldigger"]["pinned_chats"]
        item = _menu_item(_("Unpin") if is_pinned else _("Pin to top"))
        item.set_action_and_target_value("sdchat.toggle-pin", GLib.Variant("s", username))
        section.append_item(item)
        item = _menu_item(_("Archive conversation"))
        item.set_action_and_target_value("sdchat.close-chat", GLib.Variant("s", username))
        section.append_item(item)
        return section

    def _show_row_menu(self, row, x, y):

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

            self.person_menu.update_model()
            self.person_menu.set_user(name)
            self.person_menu.toggle_user_items()

            menu = Gio.Menu()
            menu.append_section(None, self.person_menu.model)

            if kind == "user" and name in self.window.privatechat.pages:
                menu.append_section(None, self.create_conversation_section(name))

        popover = Gtk.PopoverMenu(menu_model=menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(row)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(x), int(y), 1, 1
        popover.set_pointing_to(rectangle)
        popover.connect("closed", self.on_row_menu_closed)
        popover.popup()

    @staticmethod
    def on_row_menu_closed(popover):
        idle_add(popover.unparent)

    @staticmethod
    def on_leave_room_action(_action, parameter):
        core.chatrooms.remove_room(parameter.get_string())

    def on_close_chat_action(self, _action, parameter):
        """Archive a conversation. It isn't deleted: it's under "Archived", and comes back by itself when that person
        writes to you."""

        username = parameter.get_string()
        lists = [config.sections["privatechat"]["users"], config.sections["souldigger"]["pinned_chats"],
                 config.sections["souldigger"]["chat_requests"]]
        places = [names.index(username) if username in names else None for names in lists]
        message_entry = self.window.privatechat.message_entry
        unsent_message = (message_entry.get_text() if message_entry.entity == username
                          else message_entry.unsent_messages.get(username))

        if places[1] is not None:
            lists[1].remove(username)

        core.privatechat.remove_user(username)

        def undo():
            for names, place in zip(lists, places):
                if place is not None and username not in names:
                    names.insert(place, username)

            if unsent_message:
                message_entry.unsent_messages.setdefault(username, unsent_message)

            core.privatechat.show_user(username, switch_page=False)
            self.refresh()

        show_note(_("Conversation archived"), undo=undo)

    def on_no_reply_action(self, _action, parameter):
        """Until they write again."""

        username = parameter.get_string()

        if username in self._unanswered:
            config.sections["souldigger"]["no_reply_chats"][username] = int(self._unanswered[username])
            config.write_configuration()
            self.refresh()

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

            last_moment, _preview = self._get_last_message(page)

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

        core.privatechat.show_user(name)
        self._end_search()
        # In a narrow window the chosen one shows instead of the list (also the one already open)
        self.narrow.show_detail()

    # Search and new room #

    def on_search_changed(self, entry):
        self._filter_text = fold(entry.get_text().strip())[0]
        self.refresh()
        self._update_directory_state()

        if self._text_search_timer_id is not None:
            GLib.source_remove(self._text_search_timer_id)
            self._text_search_timer_id = None

        users_view = getattr(self.window, "sd_users", None)

        if users_view is not None and self.active_page_id == "userbrowse":
            # In Following and in Banned users, what you write filters them too
            users_view.on_query_changed()

        elif len(self._filter_text) >= 3 and self.get_view() == "chats":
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
                if message and text in strip_accents(message).casefold():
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
            self._activate_room(text)
            return

        # The field finds, "New message" writes: the conversation with that user if you have one, else their profile
        if text in self.window.privatechat.pages and self.get_view() == "chats":
            core.privatechat.show_user(text)
        else:
            self.window.userbrowse.sd_open_person(text)

        entry.set_text("")

    def _activate_room(self, text):
        """Return with the rooms open: the room with that name, whatever its case. With only part of a name, it goes to
        the first room found, where Return again enters; when there's none, it's created."""

        rooms = {name: False for name in self.window.chatrooms.pages}
        # From the one with most users to the one with least
        rooms.update((name, is_private) for _num_users, name, is_private in self.server_rooms)
        room_name = text if text in rooms else next((name for name in rooms if name.lower() == text.lower()), None)

        if room_name is None:
            # Typed and entered fast, the list isn't filtered yet
            self.on_search_changed(self.search_entry)

            if self._directory_found:
                row = self._directory_found[0]
                self.directory_list.select_row(row)
                row.grab_focus()
                return

        is_private = rooms.get(room_name, False)
        self.rooms_directory_shown = False
        self.search_entry.set_text("")
        core.chatrooms.show_room(room_name or text, is_private=is_private)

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
            message=_("Who do you want to write to?\nType their Soulseek username."),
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
    return "sd-lock-symbolic" if is_private else "sd-fl-chat-multiple-symbolic"


class RoomPicture:
    """A room in the lists and headers: the speech bubbles in a square of the accent colour, the same for all of them; a
    private room has a lock. People have a letter in a circle of their own colour, so a room isn't taken for one."""

    def __init__(self, room_name="", is_private=False):

        self.widget = Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, visible=True)
        add_css_class(self.widget, "sd-room-picture")
        self.widget.set_hexpand(False)  # or the icon, which does expand, would push the name away
        self.icon = Gtk.Image(hexpand=True, visible=True)
        self.widget.append(self.icon)
        self.set_room(room_name, is_private)

    def set_room(self, room_name, is_private=False):
        self.icon.set_from_icon_name(get_room_icon_name(room_name, is_private))


def create_chat_header(name, username=None, on_name_clicked=None, is_private=False):
    """The same header for a conversation and a room: a round picture, the name and a grey line below it ("Online now ·
    Spain", "7 users"). For a person, the name is a link to their profile (header.sd_set_name_link makes it plain
    text); for a room, name is its name on the server (header.sd_picture). Returns (header, grey line)."""

    header = Gtk.Box(spacing=8, visible=True)
    add_css_class(header, "sd-chat-header")
    add_css_class(header, "sd-chat-header-person")
    # The line under it is the line of the whole screen (the list and the card beside it follow it)
    add_header_reference(header)

    name_label = Gtk.Label(label=name, xalign=0, ellipsize=3, visible=True)
    add_css_class(name_label, "sd-chat-header-name")

    info_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=True)
    add_css_class(info_label, "sd-chat-header-info")

    # Name and status fit in the 48 px header, beside a 32 px picture and 12 px from it, as in the lists. The extra
    # 4 px belong to the picture, so without it (the profile is already beside the chat) the name starts at the edge
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER, visible=True)

    if username is None:
        header.sd_picture = RoomPicture(name, is_private)
        header.sd_picture.widget.set_margin_end(4)
        header.append(header.sd_picture.widget)

        texts.append(full_text_when_cut(name_label))
    else:
        header.sd_avatar = PersonAvatar(username, size="small", status=UserStatus.OFFLINE)
        header.sd_avatar.widget.set_margin_end(4)
        header.append(header.sd_avatar.widget)

        name_button = Gtk.Button(child=name_label, has_frame=False, halign=Gtk.Align.START, visible=True,
                                 tooltip_text=_("View profile"))
        add_css_class(name_button, "sd-chat-header-link")
        name_button.connect("clicked", lambda *_args: (on_name_clicked() if on_name_clicked is not None
                                                       else core.userinfo.show_user(username)))
        header.sd_name_row = Gtk.Box(spacing=8, visible=True)
        header.sd_name_row.append(name_button)
        texts.append(header.sd_name_row)
        full_text_when_cut(name_label)

        def set_name_link(is_link):
            """Plain text while the profile it opens is already on screen."""

            if is_link == (name_label.get_parent() is name_button):
                return

            if is_link:
                header.sd_name_row.remove(name_label)
                name_button.set_child(name_label)
            else:
                name_button.set_child(None)
                header.sd_name_row.prepend(name_label)

            name_button.set_visible(is_link)

        header.sd_name_button = name_button
        header.sd_set_name_link = set_name_link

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

    item = _menu_item(_("Leave room"))
    item.set_action_and_target_value("sdchat.leave-room", target)
    menu.append_item(item)
    return menu


# In a room, someone's Profile and Folders in the column on the right #

SHARE_STOP_WORDS = {
    # Words in the names of rooms and folders that say nothing about their music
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
            if len(word) >= MIN_WORD_LENGTH and word not in SHARE_STOP_WORDS}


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
    """"Resources" of a room: the folders shared in the room, and who shares most. What makes a room useful on
    Soulseek is finding music and people, not only talking."""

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

        link_rows = []

        for moment, url in self._get_shared_links(joined_room):
            owner, path = split_soulseek_url(url)
            title = next((part for part in reversed((path or "").split("\\")) if part), owner)
            when = format_clock(moment) if moment is not None else _("On the wall")
            link_rows.append(_resource_row(
                _resource_icon("sd-folder-symbolic"), title, f"{owner} · {when}", _("Open"),
                lambda _button, owner=owner, path=path: core.userbrowse.browse_user(owner, path=path)))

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

        if not (link_rows or sharer_rows):
            hint = Gtk.Label(label=_("No folders shared here yet"), xalign=0, wrap=True)
            add_css_class(hint, "sd-t2")
            content.append(readable_text(hint))

        return False


class RoomMemberView:
    """Someone in the room, in the column on the right: the same card as beside a private chat, with ← to go back to the
    room's users."""

    def __init__(self, room_page):

        self.room_page = room_page
        self.window = room_page.window
        self.username = None
        self.pane = None
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, visible=False)

    def show(self, username):

        from pynicotine.gtkgui.sdchatperson import ChatPersonPane  # pylint: disable=import-outside-toplevel

        if username != self.username:
            if self.pane is not None:
                self.widget.remove(self.pane.widget)

            self.username = username
            self.pane = ChatPersonPane(self.window, username, on_back=self.on_back)
            self.widget.append(self.pane.widget)

        self.room_page.sd_show_room_view("member")

    def on_back(self, *_args):
        self.room_page.sd_show_room_view(None)
