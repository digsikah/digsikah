# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Social: its views in the first row, the list of each one (your users with their chats, or the rooms) and the
conversation beside it.

The room and conversation pages are Nicotine+'s own, with their tabs hidden. The same list widget is moved between
the Private Messages and Chat Rooms pages, so both look like one screen."""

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
from pynicotine.gtkgui.sdlistdetail import ListCard
from pynicotine.gtkgui.sdlistdetail import fill_two_line_row
from pynicotine.gtkgui.sdlistdetail import picture_row_box
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdavatar import refresh_bans
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.textview import AUTOMATIC_MESSAGE_PREFIX
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log
from pynicotine.sddates import format_clock
from pynicotine.sddates import format_when
from pynicotine.sddates import format_day_heading
from pynicotine.sdfind import fold
from pynicotine.sdfind import strip_accents
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize
from pynicotine.utils import split_reply


def _conversation_time(moment):
    """The hour today, else "Yesterday", the day of the week or the date: the time of a conversation in the list."""

    if time.localtime(moment)[:3] == time.localtime()[:3]:
        return format_clock(moment)

    return format_day_heading(moment)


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
        self._request_names = set()
        self._archive_view = False      # the archived conversations in place of your users
        self._found_text = None  # what the search found inside the conversations, for this text
        self._found = []
        self._text_search_timer_id = None
        self._auto_archive_checked = 0
        self.more_button = None  # ··· of Users, in the header of the list
        self.is_compact = False  # the list as a strip of pictures, so the user's card fits beside it
        self.active_page_id = "private"
        self.rooms_directory_shown = False  # a room you aren't in is chosen, with what we know about it
        self._last_chat = None  # what Users goes back to: (kind, name)
        self._groups = {}  # username: the title over their row
        self._visited = None  # someone you're just looking at, and how many lines their conversation had
        self._shown_user = None  # whose conversation was on screen the last time the list was drawn
        self.is_picking = False  # nobody chosen: whom you follow on the left, and "Pick someone" on the right
        self._closed_visits = set()  # the ones that closed by themselves when you moved on: Back opens them again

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
            ("rooms", _("Rooms")),
            ("discover", _("Discover"))
        ), self.on_view_clicked)
        # Someone wrote your name in a room: a dot, as in the tab of Social
        self.mention_dot = Gtk.Box(visible=False, valign=Gtk.Align.CENTER)
        add_css_class(self.mention_dot, "sd-dot")
        add_css_class(self.mention_dot, "sd-new")
        self.view_buttons["rooms"].get_child().append(self.mention_dot)

        self.search_entry = Gtk.SearchEntry(visible=True)
        self.search_entry.add_css_class("sd-panel-search")
        self.search_entry.connect("activate", self.on_search_activate)
        self.search_entry.connect("search-changed", self.on_search_changed)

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

            if page_id == "private":
                self._build_pick_card(row_box)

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
        events.connect("private-chat-show-user", self.on_chat_shown)
        events.connect("server-disconnect", self.on_server_disconnect)

        # The mark of a banned user comes and goes at once
        for event_name in ("ban-user", "unban-user", "ignore-user", "unignore-user"):
            events.connect(event_name, self.on_ban_changed)
        self.first_row_holder.connect("unmap", self.on_unmap)

    # Placement #

    def set_active_page(self, page_id):
        """Moves the list into the page that is shown, and hides that page's own toolbar content."""

        if page_id not in self.PAGE_IDS:
            return

        if page_id != "private":
            self.is_picking = False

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
            if self._num_near_rooms > 3 * self.NEAR_ROOMS:
                # You went a long way down the last time: not all of that again, if you came back up
                self._directory_filtered = None

            self.update_directory()
            self.request_room_list()

        self._update_list_width()
        self._place_field()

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

        if more_button is not None and self.more_button is None:
            # ··· (banned users, a saved list, recent names) is about your users, so it's in the header of their list
            self.more_button = more_button
            more_button.get_parent().remove(more_button)
            # Before New message, which ends where the field below it does, as New room in Rooms. After it, the ···
            # (which has no edge) left the header short of that line; the row of the chips has no room for it
            self.users_card.header.insert_child_after(more_button, self.new_message_button.get_prev_sibling())
            self._update_users_header()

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
        """Two lists in one box: Conversations, whom you've written with, and Following, whom you follow. Someone can be
        in both, each with what you look for there. The archived conversations take their place, with ← to come
        back."""

        # Only its icon: the two views are the title, and its name doesn't fit beside them
        new_message = self.new_message_button = Gtk.Button(
            icon_name="sd-fl-chat-add-symbolic", tooltip_text=_("New message"), valign=Gtk.Align.CENTER, visible=True)
        new_message.update_property([Gtk.AccessibleProperty.LABEL], [_("New message")])
        add_css_class(new_message, "flat")
        add_css_class(new_message, "sd-icon-button")
        new_message.connect("clicked", self.on_new_message)
        self.users_card = card = ListCard(
            None, trailing=new_message, on_view=self.on_users_view,
            views=[("chats", _("Conversations")), ("following", _("Following"))])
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
        self._add_search_button(card)
        self._add_view_strip(card)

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
    def _header_button(title, callback):
        """+ and its name, in the header of a list: New message, New room."""

        button = Gtk.Button(valign=Gtk.Align.CENTER, visible=True)
        content = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, visible=True)
        content.append(Gtk.Image(icon_name="sd-add-symbolic", visible=True))
        button.sd_label = Gtk.Label(label=title, visible=True)
        content.append(button.sd_label)
        button.set_child(content)
        button.update_property([Gtk.AccessibleProperty.LABEL], [title])
        add_css_class(button, "sd-chat-new-room")
        button.connect("clicked", callback)
        return button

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

    def _add_view_strip(self, card):
        """In a strip of pictures the names of the two views don't fit: an icon for each, over the pictures."""

        self.view_strip = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.START,
                                  visible=False)
        add_css_class(self.view_strip, "sd-view-strip")
        self.view_strip_buttons = {}
        group = None

        for key, icon_name, label in (("chats", "sd-chat-symbolic", _("Conversations")),
                                      ("following", "sd-users-symbolic", _("Following"))):
            button = Gtk.ToggleButton(icon_name=icon_name, group=group, active=group is None, tooltip_text=label,
                                      visible=True)
            button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            add_css_class(button, "flat")
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", lambda _button, key=key: self.choose_view(key))
            self.view_strip.append(button)
            self.view_strip_buttons[key] = button
            group = group or button

        card.widget.insert_child_after(self.view_strip, card.field_box.get_prev_sibling())

    def _build_pick_card(self, row_box):
        """In the place of the conversation, when you come to see whom you follow and the last one you had open isn't
        one of them."""

        self.pick_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=False)
        add_css_class(self.pick_card, "sd-empty-card")
        state = StateView()
        state.show_empty(_("Pick someone on the left"), _("Your conversation with them and their profile open here."),
                         icon_name="sd-chat-symbolic")
        state.widget.set_visible(True)
        self.pick_card.append(state.widget)
        row_box.append(self.pick_card)

    def _set_picking(self, is_picking):

        if is_picking == self.is_picking:
            return

        self.is_picking = is_picking
        self.narrow.apply()
        self.refresh()

    def _update_users_header(self):

        card = self.users_card
        has_views = not self.is_compact and not self._archive_view
        self.new_message_button.set_visible(has_views)
        card.views_box.set_visible(has_views)
        # What you search for is looked up in both
        (add_css_class if self._filter_text else remove_css_class)(card.views_box, "sd-searching")
        card.title.set_text(_("Archived") if self._archive_view else "")
        self.view_strip.set_visible(self.is_compact)
        self.view_strip_buttons[card.current_view].set_active(True)

        if self.more_button is not None:
            self.more_button.set_visible(not self.is_compact)

    # The field on top of the list #

    def _place_field(self):
        """The field goes to the list on screen, empty when it comes from another. Discover has nothing to look in."""

        users_view = getattr(self.window, "sd_users", None)
        card, placeholder = self.users_card, _("Search for a user or a message")

        if self.get_view() == "rooms":
            card, placeholder = self.rooms_card, _("Search for a room")

        elif users_view is not None and self._current() == ("nav", "banned"):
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

    def show_users(self, view=None):
        """Back to the conversation or person you had open. In a narrow window, to the list to choose one. view: the
        list to show; None, the one there was."""

        window = self.window

        if view is not None:
            self._archive_view = False
            self.users_card.set_view(view)
            self.search_entry.set_text("")  # what was being searched would hide them

        # None: another section is under your profile, and nothing of Social is shown
        if self.get_view() != "users" or self._current() in {None, ("nav", "banned"), ("nav", "following")}:
            kind, name = self._last_chat or (None, None)

            if kind == "person" and name in window.userbrowse.pages:
                window.userbrowse.set_current_page(window.userbrowse.pages[name].container)
                window.change_main_page(window.userbrowse_page)
            else:
                window.change_main_page(window.private_page)

            # Neither Discover nor Banned users is what's behind them any more
            window.sd_users.view_buttons["following"].set_active(True)

        if view is not None:
            # You asked for this list: it stays, although the conversation behind it is with someone who isn't in it
            kind, name = self._current() or (None, None)
            self._shown_user = name if kind in {"user", "person"} else None

            if view == "following":
                following = window.sd_users.get_following()
                self._set_picking(kind == "user" and bool(following) and name not in following)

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
            was_shown = self._current() == ("person", username)
            page.on_close()

            if was_shown:
                self.show_users()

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

    def _show_user(self, username, is_visit=False):
        """Someone in the list: their conversation, with their profile beside it. Looking at someone you haven't
        written to doesn't leave an empty conversation behind: it goes when you move on to someone else. is_visit: you
        opened their profile from somewhere else, so old messages of yours don't bring the conversation back either."""

        pages = self.window.privatechat.pages
        previous, previous_num_entries = self._visited or (None, 0)
        is_new = username not in pages

        if is_new:
            # Before the list is drawn with them, so that it doesn't take them for a conversation
            self._visited = (username, 0)

        core.privatechat.show_user(username)
        self._closed_visits.discard(username)

        if is_new:
            self._visited = (username, len(pages[username].chat_view.entries) if is_visit else 0)
        elif previous != username:
            self._visited = None

        if previous is None or previous == username:
            return

        page = pages.get(previous)

        if (page is not None and len(page.chat_view.entries) <= previous_num_entries
                and not self.window.privatechat.message_entry.unsent_messages.get(previous)):
            core.privatechat.remove_user(previous)
            self._closed_visits.add(previous)

    def open_person(self, username, mode="profile", is_full=False):
        """Someone opened from anywhere: always their conversation with their card beside it, on "profile" or on
        "folders". is_full gives the card the whole width."""

        self._set_picking(False)
        window = self.window
        chrome = window.sd_chrome
        page = window.privatechat.pages.get(username)
        is_shown = page is not None and page.sd_is_current()

        if is_shown and is_full and page.sd_is_person_full:
            return

        if window.current_page_id == window.private_page.id and (not is_shown or is_full):
            chrome.remember_current_place()

        if not is_shown:
            self._show_user(username, is_visit=True)

        window.privatechat.pages[username].sd_show_person(mode, is_full=is_full, remember=False)
        self.narrow.show_detail()

    def reopen_visit(self, username):
        """Back to someone you only looked at. False if you closed their conversation yourself."""

        if username not in self._closed_visits:
            return False

        self._show_user(username, is_visit=True)
        return True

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
            self._update_users_header()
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

        title = _("All public rooms") if room_name == core.chatrooms.GLOBAL_ROOM_NAME else room_name
        row = Gtk.ListBoxRow(visible=True)
        row.sd_room = (room_name, is_private)
        row.sd_title = title
        row.sd_num_users = num_users
        row.sd_reason = reason
        row.sd_search = fold(title)[0]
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
            row, get_room_icon_name(room_name, is_private), row.sd_title,
            self._get_directory_line(row.sd_num_users, row.sd_reason), tags=tags)
        row.sd_muted_icon = muted_icon
        row.sd_mention_dot = mention_dot
        box = row.get_child()
        row.sd_texts = box.get_last_child()
        row.sd_unread_count = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        add_css_class(row.sd_unread_count, "sd-badge")
        box.append(row.sd_unread_count)
        self._set_row_compact(row, row.sd_title)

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
        detail.icon.set_from_icon_name("sd-lock-symbolic" if is_private else "sd-fl-chat-multiple-symbolic")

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

        self.search_entry.grab_focus()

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

        from pynicotine.gtkgui.sdlistdetail import DetailCard  # pylint: disable=import-outside-toplevel

        new_room = self.new_room_button = self._header_button(_("New room"), self.on_new_room)
        self.rooms_card = card = ListCard(
            _("Rooms"), trailing=new_room, on_chip=self._on_rooms_chip,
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

    def on_users_view(self, _key):
        """A click on Conversations or Following, also while you search: it leaves the search."""

        self._archive_view = False
        self.search_entry.set_text("")
        self._filter_text = ""
        self.users_card.scrolled.get_vadjustment().set_value(0)

        if self.users_card.current_view == "chats":
            self._set_picking(False)

        self.refresh()

    def choose_view(self, view):

        self.users_card.set_view(view)
        self.on_users_view(view)

    def on_chat_shown(self, _username, switch_page=True, _remembered=False):

        if switch_page:
            self._set_picking(False)

    def _follow_shown_user(self, current):
        """Someone opened from elsewhere (a search result, a notification) is in the list on screen: if they're only in
        the other one, the list changes. Choosing a view doesn't move the conversation, nor the other way round."""

        if current is None or current[0] not in {"user", "person"} or current[1] == self._shown_user:
            return

        self._shown_user = username = current[1]
        page = self.window.privatechat.pages.get(username)
        users_view = getattr(self.window, "sd_users", None)
        view = self.users_card.current_view

        if users_view is None:
            return

        is_followed = username in users_view.get_following()
        in_chats = not is_followed or self._is_conversation(username, page)

        if (view == "following" and not is_followed) or (view == "chats" and not in_chats):
            self.users_card.set_view("chats" if view == "following" else "following")

    def _is_conversation(self, username, page):
        """Not with someone you're only looking at, from Following or from anywhere else."""

        return (self._get_last_message(page)[1] is not None
                or (page is not None and (self._visited is None or self._visited[0] != username)))

    def _get_people(self, filter_text):
        """The rows of the view: [(kind, username, (line, moment, has new folders, is unread), page)], and how many
        people there are in both. Conversations: the pinned ones first, then by their last message; someone you only
        look at and don't follow is on top until you move on. Following: the ones online first, then the ones who added
        folders. A search looks in both, and finds each one once. self._groups has the title over each of them."""

        users_view = getattr(self.window, "sd_users", None)
        following = users_view.get_following() if users_view is not None else []
        chats = self._get_chat_rows(set(following))
        followed = self._get_followed_rows(following)
        num_people = len({item[1] for item in chats + followed})
        self._groups = {}

        if filter_text:
            chats = [item for item in chats if filter_text in fold(item[1])[0]]
            found = {item[1] for item in chats}
            followed = [item for item in followed if item[1] not in found and filter_text in fold(item[1])[0]]
            self._groups.update(dict.fromkeys(found, _("Conversations")))
            self._groups.update((item[1], _("Following")) for item in followed)
            return chats + followed, num_people

        if self.users_card.current_view == "chats":
            return chats, num_people

        if core.users.login_status != UserStatus.OFFLINE:
            # Without a connection, everyone would be offline
            online = [item[1] for item in followed if self._is_online(item[1])]
            offline = [item[1] for item in followed if not self._is_online(item[1])]
            self._groups.update(dict.fromkeys(online, _("Online · %s") % humanize(len(online))))
            self._groups.update(dict.fromkeys(offline, _("Offline · %s") % humanize(len(offline))))

        return followed, num_people

    @staticmethod
    def _is_online(username):

        return (core.users.login_status != UserStatus.OFFLINE
                and core.users.statuses.get(username) in {UserStatus.ONLINE, UserStatus.AWAY})

    def _get_chat_rows(self, following):

        window = self.window
        rows = []
        own_username = core.users.login_username or config.sections["server"]["login"]

        if own_username in window.userbrowse.pages and own_username not in window.privatechat.pages:
            # Your own list, seen as others do. Everyone else opens as a conversation
            rows.append(("open", own_username, (_("What others see"), 0, False, False), None))

        pinned_chats = config.sections["souldigger"]["pinned_chats"]
        visited = self._visited[0] if self._visited is not None else None
        chats = []

        for username, page in window.privatechat.pages.items():
            if core.privatechat.is_chat_request(username):
                continue

            if username in following and not self._is_conversation(username, page):
                # In Following
                continue

            moment, message = self._get_last_message(page)
            is_unread = page.container in window.privatechat.unread_pages
            chats.append(("user", username, (message or _("No messages yet"), moment, False, is_unread), page))

        chats.sort(key=lambda item: (item[1] != visited or bool(item[2][1]), item[1] not in pinned_chats,
                                     -(item[2][1] or 0), item[1].lower()))
        return rows + chats

    def _get_followed_rows(self, following):

        from pynicotine.gtkgui.sdpersonfolders import get_person_line  # pylint: disable=import-outside-toplevel

        users_view = getattr(self.window, "sd_users", None)
        news = users_view.get_news() if users_view is not None else {}
        rows = []

        for username in following:
            folders = news.get(username, ())
            rows.append(("user", username, (get_person_line(users_view, username, len(folders)),
                                            folders[0][2] if folders else 0, bool(folders), False), None))

        rows.sort(key=lambda item: (not self._is_online(item[1]), -item[2][1], item[1].lower()))
        return rows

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
            text = _("Start one from a user's profile.")

        if title_label.get_text() != title:
            title_label.set_text(title)
            text_label.set_text(text)

    def refresh(self):

        window = self.window
        current = self._current()
        self._place_field()
        self._follow_shown_user(current)

        if self.is_picking:
            current = None

        filter_text = self._filter_text
        has_mention = any(window.chatrooms.unread_pages.values())

        open_names = set(window.privatechat.pages)
        self._auto_archive()
        requests = [("user", username,
                     self._get_last_message(page) + (page.container in window.privatechat.unread_pages,), page)
                    for username, page in window.privatechat.pages.items()
                    if core.privatechat.is_chat_request(username)
                    and (not filter_text or filter_text in fold(username)[0])]
        requests = [(kind, name, (line, moment, 0, is_unread), page)
                    for kind, name, (moment, line, is_unread), page in requests]
        num_unread_users = sum(1 for page in window.privatechat.pages.values()
                               if page.container in window.privatechat.unread_pages)
        archived = self._get_archived(open_names)
        users, num_people = self._get_people(filter_text)
        self._update_empty_conversation(num_people)
        shows_chats = bool(filter_text) or self.users_card.current_view == "chats"

        if self._archive_view and not archived and not filter_text:
            self._archive_view = False

        archive_view = self._archive_view

        if archive_view:
            # The archived conversations, newest first; opening one brings it back to the list
            users = [("archived", name, value, None) for name, value in archived
                     if not filter_text or filter_text in fold(name)[0]]

        else:
            if requests and shows_chats:
                # A row on top opens and closes them
                rows = [("requests", "", len(requests), None)]
                users[0:0] = rows + (requests if self._requests_expanded or filter_text else [])

            if filter_text:
                # Looking for someone: the archived ones with that name show too, under their own title, and the
                # messages that contain it, in every conversation (archived ones too)
                users += [("archived", name, value, None) for name, value in archived
                          if filter_text in fold(name)[0] and ("user", name) not in {item[:2] for item in users}]

                if self._found_text == filter_text:
                    users += [("found", name, value, None) for name, value in self._found]

        self._request_names = {name for _kind, name, _value, _page in requests}
        self._show_archived_header = not archive_view
        self._fill(self.private_list, ("requests", "user", "open", "archived", "found"), users, current)
        self.private_list.invalidate_headers()

        if current is not None and current[0] in {"user", "person"}:
            self._last_chat = current

        card = self.users_card
        self.archived_back_button.set_visible(archive_view)
        self._update_users_header()
        # Not while the strip of pictures is open to search: they'd come and go, and the list with them
        self.rooms_card.set_chips_allowed(not self.is_compact and not self._is_searching)

        card.set_view_count("chats", num_unread_users)
        self.archived_count.set_text(humanize(len(archived)))
        self.archived_button.set_visible(bool(archived) and shows_chats and not archive_view and not filter_text)
        self._update_profile_row()
        self._update_users_state(bool(users))

        badge = self.view_buttons["users"].sd_count
        badge.set_text(humanize(num_unread_users))
        badge.set_visible(bool(num_unread_users))
        self.mention_dot.set_visible(has_mention)
        self._update_joined_rows()
        self._mark_view()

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

        elif card.current_view == "chats":
            state.show_empty(_("You haven't talked to anyone yet"), icon_name="sd-chat-symbolic")
        else:
            users_view = getattr(self.window, "sd_users", None)
            state.show_empty(_("You don't follow anyone yet"),
                             _("In Discover you'll find users with tastes like yours."),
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

        if (reply := split_reply(message)) is not None:
            # The answer, not the quote
            message = reply[2]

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
        """Titles over the ones online and offline in Following, and over each kind of thing a search finds. In a strip
        of pictures, a line between the groups."""

        title = self._get_group(row)

        if title is None or (before is not None and self._get_group(before) == title):
            row.set_header(None)

        elif not self.is_compact:
            header = Gtk.Label(label=title, xalign=0, visible=True)
            add_css_class(header, "sd-chat-group")
            row.set_header(header)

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

            # Someone's row stands for their conversation and for the profile you opened
            is_current = current == (kind, name) or (kind in {"user", "open"} and current == ("person", name))
            (add_css_class if is_current else remove_css_class)(row, "sd-current")

        if not is_sorted:
            list_box.invalidate_sort()

    def _update_row(self, row, count_label, kind, name, value, page):

        if kind == "requests":
            count_label.set_text(humanize(value))
            row.sd_preview_label.set_text(ngettext("%(num)s user you don't know", "%(num)s users you don't know",
                                                   value) % {"num": humanize(value)})
            row.sd_chevron.set_from_icon_name("sd-chevron-down-symbolic" if self._requests_expanded
                                              else "sd-chevron-right-symbolic")
            return

        if kind == "archived":
            moment, message = value
            line, has_news, is_unread = self._get_log_preview(message), False, False

        elif kind == "found":
            moment, username, message = value
            line, has_news, is_unread = self._get_preview(message, username), False, False
        else:
            line, moment, has_news, is_unread = value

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
        row.sd_time_label.set_text(_conversation_time(moment) if moment and kind != "open" else "")
        (add_css_class if has_news and not says_ban else remove_css_class)(row, "sd-has-news")
        # What's pinned is the conversation, so in Following it says nothing
        row.sd_pin_icon.set_visible(kind == "user" and page is not None
                                    and name in config.sections["souldigger"]["pinned_chats"])

        if is_unread:
            count_label.set_text(humanize(self.window.privatechat.unread_counts.get(page.container, 1)))

        count_label.set_visible(is_unread)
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
            add_css_class(row, "sd-unread")
            self._set_row_compact(row, _("Message requests"))
            return row, count_label

        # As the conversations of Windows 11 chat apps: the name and the time of the last thing that happened, and
        # below it, the last message. Their picture with the status dot, as in Teams and WhatsApp
        row.sd_avatar = PersonAvatar(name, size="small", status=UserStatus.OFFLINE)
        box, texts, top = picture_row_box(row.sd_avatar.widget)
        row.set_child(box)
        name_label = full_text_when_cut(Gtk.Label(label=name, xalign=0, hexpand=True, ellipsize=3, visible=True))
        add_css_class(name_label, "sd-inbox-name")
        top.append(name_label)
        row.sd_name_label = name_label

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

        row.sd_preview_label = full_text_when_cut(Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=False))

        for css_class in ("sd-inbox-preview", "sd-t2", "sd-small"):
            add_css_class(row.sd_preview_label, css_class)

        texts.append(row.sd_preview_label)
        row.sd_texts = texts
        self._set_row_compact(row, name)
        count_label = Gtk.Label(label="1", visible=False, valign=Gtk.Align.CENTER)
        add_css_class(count_label, "sd-badge")
        box.append(count_label)

        if kind == "open":
            # What you opened is there only until you close it. Archiving a conversation is in its menu
            close_button = Gtk.Button(icon_name="sd-dismiss-symbolic", valign=Gtk.Align.CENTER, visible=True,
                                      tooltip_text=_("Close"))
            add_css_class(close_button, "flat")
            add_css_class(close_button, "sd-row-close")
            close_button.connect("clicked", self.on_open_row_close, name)
            box.append(close_button)

        right_click = Gtk.GestureClick(button=3)
        right_click.connect("pressed", self.on_row_right_click, row)
        row.add_controller(right_click)

        for accelerator in ("<Shift>F10", "Menu"):
            Accelerator(accelerator, row, self.on_row_menu_accelerator, row)
        return row, count_label

    def _show_person_in_chat(self, username, mode):
        """Right click › Profile or Folders on a conversation opens it, with that in the card beside it."""

        self.open_person(username, mode)

    def on_row_right_click(self, gesture, _num_press, x, y, row):

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._show_row_menu(row, x, y)

    def on_row_menu_accelerator(self, _widget, _args, row):
        """Shift+F10 or the menu key: the same menu, under the name."""

        self._show_row_menu(row, 0, row.get_height() / 2)
        return True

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
        idle_add(popover.unparent)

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

        if kind == "open":
            page = self.window.userbrowse.pages.get(name)

            if page is not None:
                self.window.userbrowse.set_current_page(page.container)
                self.window.change_main_page(self.window.userbrowse_page)
        else:
            self._show_user(name)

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

        # The field finds, "New message" writes. Return does the same wherever you are: the conversation with that user
        # if you have one, otherwise their profile under Open (no empty conversation just to look at someone)
        if text in self.window.privatechat.pages:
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

    return "sd-lock-symbolic" if is_private else "sd-fl-chat-multiple-symbolic"


def create_chat_header(name, username=None, on_name_clicked=None, icon_name=None):
    """The same header for a conversation and a room: a round picture, the name and a grey line below it ("Online now ·
    Spain", "7 users"). For a person, the name is a link to their profile (header.sd_set_name_link makes it plain
    text); a room has an icon in place of the picture. Returns (header, grey line)."""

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
            when = format_clock(moment) if moment is not None else _("On the wall")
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
