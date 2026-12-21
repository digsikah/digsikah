# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: Chat in three columns, as in the mockup W-Xat (D-295).

Left: one list with the rooms and the private conversations, a field to find or open
either, every room of the server below yours (D-356) and «New Private Room». Middle and right: the room or conversation
itself (the room's people on the right), from Nicotine+'s own pages with their tabs hidden.
The same list is moved between the «Private Messages» and «Rooms» pages, so both look like
one screen."""

import random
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
from pynicotine.gtkgui.sdlayout import add_header_line
from pynicotine.gtkgui.sdlayout import add_header_reference
from pynicotine.gtkgui.sdlayout import nav_list
from pynicotine.gtkgui.sdlayout import shrinkable
from pynicotine.gtkgui.sdlayout import side_column
from pynicotine.gtkgui.sdlistdetail import two_line_row
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.textview import AUTOMATIC_MESSAGE_PREFIX
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize


# D-775: the list's box has a real 1 px edge on each side (as .sd-card): 360 counts them, as the other panels
CARD_BORDERS = 2

# D-538: the rooms while you're in none
ROOM_TILE_WIDTH = 280
MAX_ROOM_TILES = 6
MAX_BUSY_TILES = 9


def _icon_label(icon_name, label):

    content = Gtk.Box(spacing=8, visible=True)
    content.append(Gtk.Image(icon_name=icon_name, visible=True))
    content.append(Gtk.Label(label=label, visible=True))
    return content


def _conversation_time(moment):
    """The hour today, else «Yesterday», the day of the week or the date: the time of a conversation in the list."""

    if time.localtime(moment)[:3] == time.localtime()[:3]:
        return time.strftime("%H:%M", time.localtime(moment))

    return ChatView.sd_day_text(moment)


def _menu_item(label):
    """Coherència 17-12 (15): an item of the menu of a conversation with its icon (D-679), as Folders, Profile,
    Follow and Ban above it: a menu doesn't mix rows with an icon and rows without."""

    from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon  # pylint: disable=import-outside-toplevel

    item = Gio.MenuItem.new(label, None)
    icon_name = get_menu_icon(label)

    if icon_name is not None:
        item.set_icon(Gio.ThemedIcon.new(icon_name))

    return item


class ChatSidebar:

    # D-748: Social, one list on the left for the three pages of the section
    PAGE_IDS = ("private", "chatrooms", "userbrowse")
    INBOX_WIDTH = 360  # D-751: a side list is 360 everywhere (Discover, Following, Locks), it was 380 (D-520)
    EXPLORE_WIDTH = 280
    # D-761: the narrowest window (effective px) where every page of Social fits beside a 360 px list (the widest,
    # Following and someone's page, need about 1175)
    ROOMY_WINDOW_WIDTH = 1200

    def __init__(self, window):

        self.window = window
        self._rows = {}             # (kind, name): (row, count label)
        self._refresh_timer_id = None
        self.person_menu = None
        self.suggestions = None        # D-777: the page of rooms (list + chosen room) while you look at Rooms
        self.rooms_card = None         # D-777: the list of rooms (sdlistdetail.ListCard)
        self.room_detail = None        # D-777: the chosen room
        self._refill_id = None
        self._suggestions_wanted = False
        self.suggestions_text = None
        self.suggestions_chips = None
        self.server_rooms = []         # [(num_users, name, is_private)], busiest first
        self._room_list_requested = 0
        self._room_list_since = None   # D-596: since when the list is on its way (None: not waiting)
        self._room_list_timer_id = None
        self._filter_text = ""
        self._summaries = {"private": "", "chatrooms": ""}
        self._requests_expanded = False
        self._request_names = set()
        self._found_text = None        # D-656: what the search found inside the conversations, for this text
        self._found = []
        self._text_search_timer_id = None
        self._auto_archive_checked = 0
        self.is_compact = False     # D-697: the list as a strip of pictures, so the user's card fits beside
        self.active_page_id = "private"
        self.rooms_directory_shown = False  # D-748: «Rooms» on the left: the directory of rooms in the middle
        self._open_rows = {}             # D-748: «Open», the people whose profile or folders you opened
        self.nav_rows = {}

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        add_css_class(self.widget, "sd-chat-sidebar")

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

        self.side_buttons = {}
        self.switcher = self._create_switcher()
        self.room_tabs = RoomTabs(self)

        # D-520: «Messages · 2 unread · 6 conversations» or «Explore rooms · 959 rooms open now» on top,
        # as the title of the list in the Mail and Teams apps
        title_row = Gtk.Box(spacing=8, visible=True)
        add_css_class(title_row, "sd-chat-title-row")
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                         visible=True)
        self.title_label = Gtk.Label(xalign=0, ellipsize=3, visible=True)
        add_css_class(self.title_label, "sd-chat-title")
        titles.append(self.title_label)
        self.summary_label = Gtk.Label(xalign=0, ellipsize=3, visible=True)
        add_css_class(self.summary_label, "sd-chat-summary")
        titles.append(self.summary_label)
        title_row.append(titles)
        self.titles_box = titles

        # D-656 (replaces the button of D-496): the conversations you archived are in the row «Archived» at the
        # end of the list, not behind a clock

        # D-416 (U-12): ✎ «New message», next to the title on the Messages side
        self.new_message_button = Gtk.Button(icon_name="sd-edit-symbolic", valign=Gtk.Align.CENTER,
                                             tooltip_text=_("New message"), visible=True)
        add_css_class(self.new_message_button, "sd-chat-new-message")
        # D-562: the same style as the button beside it, without a border, as a command bar
        add_css_class(self.new_message_button, "flat")
        add_css_class(self.new_message_button, "sd-icon-button")
        self.new_message_button.connect("clicked", self.on_new_message)
        title_row.append(self.new_message_button)

        # D-697: on the Rooms side as a strip, the list of rooms comes back from here
        self.explore_button = Gtk.Button(icon_name="sd-search-symbolic", valign=Gtk.Align.CENTER, hexpand=True,
                                         halign=Gtk.Align.CENTER, tooltip_text=_("Explore rooms"), visible=False)
        add_css_class(self.explore_button, "flat")
        add_css_class(self.explore_button, "sd-icon-button")
        add_css_class(self.explore_button, "sd-chat-new-message")
        self.explore_button.connect("clicked", self.on_explore_clicked)
        title_row.append(self.explore_button)
        self.widget.append(title_row)

        # D-546: the list's header ends on the same line as the conversation's header beside it
        self.header_line = add_header_line(self.widget, title_row)

        # D-748: no title on the list of Social: it starts with Following · Discover · Rooms · Message requests.
        # ✎ «New message» goes to the first row of the page, beside the field
        title_row.set_visible(False)
        self.header_line.set_visible(False)
        title_row.remove(self.new_message_button)
        self.new_message_button.set_child(_icon_label("sd-edit-symbolic", _("New message")))
        remove_css_class(self.new_message_button, "flat")
        remove_css_class(self.new_message_button, "sd-icon-button")
        self.new_message_button.set_tooltip_text(None)

        self.search_entry = Gtk.SearchEntry(visible=True)
        self.search_entry.add_css_class("sd-panel-search")
        add_css_class(self.search_entry, "sd-chat-search")
        self.search_entry.connect("activate", self.on_search_activate)
        self.search_entry.connect("search-changed", self.on_search_changed)

        search_row = Gtk.Box(spacing=8, visible=False)
        self.search_row = search_row

        # D-748: one field for the whole section, in the first row of the page, as wide as the list under it
        # (D-518: always open). Beside it, «New message»; on someone's profile, their Profile · Folders and bar
        self.first_row = Gtk.Box(spacing=GAP, visible=True, hexpand=True)
        add_css_class(self.first_row, "sd-social-first-row")
        self.search_entry.set_hexpand(False)
        self.search_entry.set_placeholder_text(_("Search for a user, a conversation or a room"))
        self.search_field_strut = Gtk.Box(visible=True, hexpand=False)
        self.search_field_strut.append(self.search_entry)
        self.search_entry.set_hexpand(True)
        self.first_row.append(self.search_field_strut)
        self.search_field_strut.set_hexpand(False)
        self.first_row.append(self.new_message_button)
        self.page_bar = Gtk.Box(spacing=8, visible=True, hexpand=True)
        self.first_row.append(self.page_bar)
        # An empty strut with the selector's sizes (28 px buttons inside 2 px of padding), so the row is as tall
        # as the selector rows also at 125 % and 175 %, where each size is rounded on its own
        row_strut = Gtk.Box(can_target=False, visible=True)
        add_css_class(row_strut, "sd-social-row-strut")
        self.search_field_strut.prepend(row_strut)
        # As tall as the selector of the first row of every section (the box below starts at the same height,
        # D-622), and it never sets the window's minimum width (D-401)
        self.first_row_holder = shrinkable(self.first_row)

        # D-520: All · Unread · Following, on the Messages side
        self.list_filter = "all"
        self.filter_row = Gtk.Box(spacing=6, visible=True)
        add_css_class(self.filter_row, "sd-chat-filters")
        self.filter_buttons = {}
        group = None

        # D-673 (replaces the row «Archived» at the end of the list, D-656): Archived is one more of them
        for filter_id, label in (("all", _("All conversations")), ("unread", _("Unread")),
                                 ("following", _("Following")), ("archived", _("Archived"))):
            content = Gtk.Box(spacing=6, visible=True)
            content.append(Gtk.Label(label=label, visible=True))
            count_label = Gtk.Label(visible=False)
            add_css_class(count_label, "sd-t2")
            content.append(count_label)
            button = Gtk.ToggleButton(child=content, active=(filter_id == "all"), visible=True)

            if group is None:
                group = button
            else:
                button.set_group(group)

            add_css_class(button, "sd-chip")
            add_css_class(button, "sd-view-chip")
            button.connect("toggled", self.on_filter_toggled, filter_id)

            if filter_id == "archived":
                button.set_tooltip_text(_("Conversations you archived. One comes back by itself when that person "
                                          "writes to you"))

            self.filter_row.append(button)
            self.filter_buttons[filter_id] = (button, count_label)

        # D-673: four chips can be wider than the list in a narrow window: they scroll sideways there instead of
        # making the window wider (test_sd_layout)
        self.filter_scroll = Gtk.ScrolledWindow(child=self.filter_row, propagate_natural_width=True,
                                                propagate_natural_height=True,
                                                vscrollbar_policy=Gtk.PolicyType.NEVER, visible=True)
        # D-748: the chips go; «Unread» is beside «Conversations» and «Archived» is a row under them
        self.filter_scroll.set_visible(False)

        # D-697: only the side on screen sets the width (the strip of pictures is narrower than the rooms)
        self.side_stack = Gtk.Stack(vexpand=True, visible=True, hhomogeneous=False)
        self.widget.append(self.side_stack)

        # D-520, D-751: the inbox is 360 px wide and the list of rooms 280 when there's room, but neither sets the
        # window's minimum width (D-401: in a narrow window they get narrower)
        self.width_strut = Gtk.Box(visible=True)
        self.widget.append(shrinkable(self.width_strut))
        self._is_roomy = True
        self.widget.add_tick_callback(self._on_width_tick)

        # Rooms you're in (D-315)
        lists = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        header = Gtk.Box(visible=False)
        add_css_class(header, "sd-chat-section")
        header.append(Gtk.Label(label=_("Rooms you're in"), xalign=0, hexpand=True, visible=True))
        lists.append(header)
        self.joined_header = header

        # D-520: the rooms you're in are the tabs on top of the conversation; this list only keeps their
        # rows (their state is read from it), hidden
        self.rooms_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=False)
        add_css_class(self.rooms_list, "sd-chat-list")
        self.rooms_list.connect("row-activated", self.on_row_activated)
        lists.append(self.rooms_list)

        # D-356: every room of the server below the ones you're in, filtered by the field above.
        # One click enters the room, and it shows big on the right
        header = Gtk.Box(visible=False)    # D-520: the title of the column says it («Explore rooms»)
        add_css_class(header, "sd-chat-section")
        add_css_class(header, "sd-chat-all-rooms")
        header.append(Gtk.Label(label=_("All Rooms"), xalign=0, hexpand=True, visible=True))
        self.directory_count = Gtk.Label(visible=True)
        add_css_class(self.directory_count, "sd-t2")
        header.append(self.directory_count)
        lists.append(header)

        self.directory_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=True)
        add_css_class(self.directory_list, "sd-chat-list")
        self.directory_list.set_filter_func(self._directory_filter)
        self.directory_list.connect("row-activated", self.on_directory_row_activated)

        for gesture in (Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY), Gtk.GestureLongPress(touch_only=True)):
            gesture.connect("pressed", self.on_directory_row_menu)
            self.directory_list.add_controller(gesture)

        lists.append(self.directory_list)

        # The line under the list: why it's empty, and while it's on its way, the progress ring beside it (D-596)
        self.directory_hint_box = Gtk.Box(spacing=8, visible=False, margin_start=16, margin_end=12, margin_top=4)
        self.directory_spinner = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.directory_spinner, "sd-inline-spinner")
        self.directory_hint_box.append(self.directory_spinner)
        self.directory_hint = Gtk.Label(xalign=0, wrap=True, hexpand=True, visible=True)
        add_css_class(self.directory_hint, "sd-t2")
        add_css_class(self.directory_hint, "sd-small")
        self.directory_hint_box.append(self.directory_hint)
        lists.append(self.directory_hint_box)
        self.directory_retry = Gtk.Button(label=_("Try again"), halign=Gtk.Align.START, visible=False,
                                          margin_start=8, margin_top=2)
        with_icon(self.directory_retry, "sd-retry-symbolic")  # D-521
        add_css_class(self.directory_retry, "flat")
        add_css_class(self.directory_retry, "sd-link")
        self.directory_retry.connect("clicked", lambda *_args: self.request_room_list(force=True))
        lists.append(self.directory_retry)

        # D-748: the list of every room goes to the middle, under «Rooms» (the directory of D-538); the rooms
        # you're in stay on the left, under «Rooms you're in»
        lists.remove(self.joined_header)
        lists.remove(self.rooms_list)
        self.directory_box = lists
        self.rooms_scrolled = Gtk.Box(visible=False)

        new_room = Gtk.Button(visible=True)
        new_room_content = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, visible=True)
        new_room_content.append(Gtk.Image(icon_name="sd-add-symbolic", visible=True))
        self.new_room_label = Gtk.Label(label=_("New room"), visible=True)  # D-661
        new_room_content.append(self.new_room_label)
        self.new_room_button = new_room
        new_room.set_child(new_room_content)
        add_css_class(new_room, "sd-chat-new-room")
        new_room.connect("clicked", self.on_new_room)
        self.new_room_button.set_valign(Gtk.Align.CENTER)

        # Private messages: the inbox (D-520), «Unread» first and then «Earlier», the newest on top
        lists = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        self.private_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=True)
        add_css_class(self.private_list, "sd-chat-list")
        add_css_class(self.private_list, "sd-inbox-list")
        self.private_list.set_header_func(self._private_list_header)
        self.private_list.connect("row-activated", self.on_row_activated)
        lists.append(self.private_list)

        self.private_hint = Gtk.Label(xalign=0, wrap=True, visible=False, margin_start=16, margin_end=16,
                                      margin_top=8)
        add_css_class(self.private_hint, "sd-t2")
        lists.append(self.private_hint)

        # D-656/D-748: «Archived», a row at the end of your conversations
        self.archived_button = Gtk.Button(visible=True)
        archived_content = Gtk.Box(spacing=12, visible=True)
        archived_content.append(Gtk.Image(icon_name="sd-fl-archive-symbolic", visible=True))
        self.archived_label = Gtk.Label(label=_("Archived"), xalign=0, hexpand=True, visible=True)
        archived_content.append(self.archived_label)
        self.archived_count = Gtk.Label(visible=True)
        add_css_class(self.archived_count, "sd-t2")
        archived_content.append(self.archived_count)
        self.archived_button.set_child(archived_content)
        add_css_class(self.archived_button, "flat")
        add_css_class(self.archived_button, "sd-social-nav-button")
        self.archived_button.connect("clicked", self.on_archived_clicked)
        lists.append(self.archived_button)

        self.side_stack.add_named(self._build_social_list(lists), "social")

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

            # D-407: the first row of the page, above both cards, with the same air as the first row of
            # Transfers (the toolbar of the conversation stays hidden)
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

        # D-579: in a narrow window the list and the conversation take turns
        from pynicotine.gtkgui.sdchatnarrow import ChatNarrow  # pylint: disable=import-outside-toplevel
        self.narrow = ChatNarrow(self)

        # D-697: on a small screen (1280×720 or 1366×768 at 125 %) the list becomes a strip of pictures, so the
        # user's card stays beside the conversation
        from pynicotine.gtkgui.sdchatcompact import ChatCompact  # pylint: disable=import-outside-toplevel
        self.compact = ChatCompact(self)

        self.widget.connect("map", self.on_map)
        events.connect("room-list", self.on_room_list)
        events.connect("server-login", self.on_server_login)
        events.connect("server-disconnect", self.on_server_disconnect)

        # D-792: the red ⊘ of a banned person comes and goes at once
        for event_name in ("ban-user", "unban-user", "ignore-user", "unignore-user"):
            events.connect(event_name, self.on_ban_changed)
        self.widget.connect("unmap", self.on_unmap)

    def _create_switcher(self):

        # D-317/D-407: «Messages | Rooms» in the first row of the page, above both cards, exactly where
        # Transfers has «Downloads | Uploads» (it used to go inside the column)
        switcher = Gtk.Box(visible=True, halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        add_css_class(switcher, "sd-subtabs")
        add_css_class(switcher, "sd-chat-switcher")
        add_css_class(switcher, "sd-selector-bar")

        for page_id, label in (("private", _("Messages")), ("chatrooms", _("Rooms"))):
            content = Gtk.Box(spacing=6, visible=True)
            content.append(Gtk.Label(label=label, visible=True))

            if page_id == "private":
                marker = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
                add_css_class(marker, "sd-badge")
            else:
                marker = Gtk.Box(visible=False, valign=Gtk.Align.CENTER)
                add_css_class(marker, "sd-dot")
                add_css_class(marker, "sd-new")

            content.append(marker)
            button = Gtk.ToggleButton(child=content, visible=True)
            add_css_class(button, "sd-view-tab")
            button.connect("clicked", self.on_side_clicked, page_id)
            switcher.append(button)
            self.side_buttons[page_id] = (button, marker)

        return switcher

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

        # The whole toolbar goes: an empty one still took 12 px and pushed the right card below the
        # left one (Víctor, 12-12). The field of the section goes in the first row of the page instead (D-748)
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

        if page_id != "chatrooms":
            self.rooms_directory_shown = False

        self.width_strut.set_size_request(self._get_list_width(True) - CARD_BORDERS, -1)
        self.search_field_strut.set_size_request(self._get_list_width(True), -1)
        self.filter_scroll.set_visible(False)
        self.explore_button.set_visible(False)

        for css_class, enabled in (("sd-chat-inbox", True), ("sd-chat-explore", False)):
            if enabled:
                add_css_class(self.widget, css_class)
            else:
                remove_css_class(self.widget, css_class)

        self._show_summary()

        # Social opens where you were last (D-317, D-748)
        config.sections["souldigger"]["chat_side"] = page_id
        self.refresh()
        self.narrow.apply()

    def _show_page_bar(self, page_id):
        """D-748: in Users' page (someone's Profile · Folders), their selector and bar after «New message»."""

        bar = self.page_bar

        while (child := bar.get_first_child()) is not None:
            bar.remove(child)

        users_view = getattr(self.window, "sd_users", None)
        more_button = getattr(users_view, "more_button", None)

        if more_button is not None and more_button.get_parent() is not self.first_row:
            # Coherència 17-12 (11): ··· (banned users, a saved list, recent names) is about people in general, so it
            # stays in the first row of Social beside «New message» in every view, not only in Following
            if more_button.get_parent() is not None:
                more_button.get_parent().remove(more_button)

            self.first_row.insert_child_after(more_button, self.new_message_button)

        if page_id != "userbrowse":
            return

        userbrowses = self.window.userbrowse

        if users_view is not None:
            # Following · Discover are rows of the list on the left now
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

    # The list of Social (D-748) #

    def _build_social_list(self, conversations):
        """Following · Discover · Rooms · Message requests on top (where to find people and rooms), then what you
        have going: the people you opened, your conversations and the rooms you're in. As Discord and Teams, and as
        Windows' NavigationView with its group headers."""

        # D-831: the navigation stays on top and only what you have going scrolls under it, as Windows'
        # NavigationView, Outlook and Teams (the navigation used to scroll away with the conversations). The same
        # split as Shared folders, where Requests · Users · Groups stay and only the tree scrolls (D-751)
        fixed = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        add_css_class(fixed, "sd-social-list")
        add_css_class(fixed, "sd-social-fixed")
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        add_css_class(column, "sd-social-list")
        add_css_class(column, "sd-social-scrolling")

        # D-782: while you type in the field, the first row says what Return does with a name you have no
        # conversation with: «Open the profile of “name”» (D-750), as the first row of Discord's or Slack's
        # switcher. The same piece as the rows under it (D-751), with the icon of «Profile» (D-756)
        self.profile_list, profile_rows = nav_list((
            ("profile", "sd-person-symbolic", ""),
        ), self.on_profile_row_activated)
        self.profile_row = profile_rows["profile"]
        self.profile_list.set_visible(False)
        fixed.append(self.profile_list)
        self.profile_separator = self._section_separator()
        self.profile_separator.set_visible(False)
        fixed.append(self.profile_separator)

        # D-751: the same piece as Requests · Users · Groups in Shared folders (sdlayout.nav_list)
        self.nav_list, rows = nav_list((
            ("following", "sd-users-symbolic", _("Following")),
            ("discover", "sd-fl-people-search-symbolic", _("Discover")),  # D-756
            ("rooms", "sd-fl-chat-multiple-symbolic", _("Rooms")),
            ("requests", "sd-fl-mail-inbox-arrow-down-symbolic", _("Message requests"))
        ), self.on_nav_row_activated)

        for nav_id, row in rows.items():
            row.sd_nav = nav_id
            self._set_row_compact(row, row.sd_texts.get_label())
            self.nav_rows[nav_id] = row

        fixed.append(self.nav_list)
        fixed.append(self._section_separator())

        # «Open»: the people whose profile or folders you have open, as vertical tabs (they were tabs of Users,
        # D-472): ✕ closes one, Ctrl+Tab goes through them, and each remembers where you were
        self.open_header = self._section_header(_("Opened"))
        column.append(self.open_header)
        self.open_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=True)
        add_css_class(self.open_list, "sd-chat-list")
        self.open_list.connect("row-activated", self.on_open_row_activated)
        column.append(self.open_list)

        # Your conversations: the pinned ones first, with a pin, and no title of their own (Víctor, 16-12)
        self.unread_button = Gtk.ToggleButton(valign=Gtk.Align.CENTER, visible=True,
                                              tooltip_text=_("Show only the conversations with unread messages"))
        unread_content = Gtk.Box(spacing=6, visible=True)
        unread_content.append(Gtk.Label(label=_("Unread"), visible=True))
        self.unread_count = Gtk.Label(visible=False)
        unread_content.append(self.unread_count)
        self.unread_button.set_child(unread_content)
        add_css_class(self.unread_button, "sd-chip")
        add_css_class(self.unread_button, "sd-view-chip")
        self.unread_button.connect("toggled", self.on_unread_toggled)
        self.conversations_header = self._section_header(_("Conversations"), self.unread_button)
        column.append(self.conversations_header)
        column.append(conversations)
        column.append(self._section_separator())

        self.joined_header = self._section_header(_("Rooms you're in"))
        column.append(self.joined_header)
        self.rooms_list.set_visible(True)
        column.append(self.rooms_list)

        self.social_scrolled = Gtk.ScrolledWindow(child=column, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                  vexpand=True, visible=True)
        social = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        social.append(fixed)
        social.append(self.social_scrolled)
        return social

    @staticmethod
    def _section_header(title, end_widget=None):

        header = Gtk.Box(spacing=8, visible=True)
        add_css_class(header, "sd-social-section")
        label = Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3, visible=True)
        header.append(label)
        header.sd_texts = label

        if end_widget is not None:
            header.append(end_widget)

        return header

    @staticmethod
    def _section_separator():

        separator = Gtk.Separator(visible=True)
        add_css_class(separator, "sd-social-separator")
        return separator

    def on_nav_row_activated(self, _list_box, row):

        nav_id = row.sd_nav
        window = self.window
        users_view = getattr(window, "sd_users", None)

        if nav_id in {"following", "discover"} and users_view is not None:
            users_view.hide_own_profile()
            window.userbrowse.sd_show_home()
            users_view.view_buttons[nav_id].set_active(True)

        elif nav_id == "rooms":
            self.show_directory()
            return

        elif nav_id == "requests":
            self._requests_expanded = not self._requests_expanded
            window.change_main_page(window.private_page)

        self.refresh()
        self.narrow.show_detail()

    def on_open_row_activated(self, _list_box, row):

        userbrowses = self.window.userbrowse
        page = userbrowses.pages.get(row.sd_username)

        if page is None:
            return

        userbrowses.set_current_page(page.container)
        self.window.change_main_page(self.window.userbrowse_page)
        self.narrow.show_detail()

    def on_open_row_close(self, _button, username):

        page = self.window.userbrowse.pages.get(username)

        if page is not None:
            page.on_close()

    def on_unread_toggled(self, button):
        self.filter_buttons["unread" if button.get_active() else "all"][0].set_active(True)

    def on_archived_clicked(self, *_args):

        is_archived = (self.list_filter == "archived")
        self.filter_buttons["all" if is_archived else "archived"][0].set_active(True)
        self.window.change_main_page(self.window.private_page)

    def _create_open_row(self, username):

        row = Gtk.ListBoxRow(visible=True)
        row.sd_username = username
        # D-830: the picture and the name on the columns of the conversations under it (12 px into the pill, the
        # name 20 px after the picture); they were 4 px to the right and 4 to the left
        add_css_class(row, "sd-open-row")
        box = Gtk.Box(spacing=12, visible=True)
        avatar = PersonAvatar(username, status=core.users.statuses.get(username, UserStatus.OFFLINE))
        avatar.widget.set_margin_end(8)
        box.append(avatar.widget)
        row.sd_dot = avatar.dot
        row.sd_texts = Gtk.Label(label=username, xalign=0, hexpand=True, ellipsize=3, visible=True)
        box.append(row.sd_texts)
        # D-792: a red ⊘ after the name of someone you banned, as in the conversations
        from pynicotine.gtkgui.sdusers import banned_mark  # pylint: disable=import-outside-toplevel
        row.sd_ban_icon = banned_mark(row.sd_texts)
        row.sd_texts = row.sd_ban_icon.get_parent()  # the strip hides the name and its ⊘ together
        row.sd_icon = Gtk.Image(visible=True)
        add_css_class(row.sd_icon, "sd-t2")
        box.append(row.sd_icon)
        close_button = Gtk.Button(icon_name="window-close-symbolic", visible=True, valign=Gtk.Align.CENTER,
                                  tooltip_text=_("Close"))
        add_css_class(close_button, "flat")
        add_css_class(close_button, "sd-row-close")
        close_button.connect("clicked", self.on_open_row_close, username)
        box.append(close_button)
        row.set_child(box)
        self._set_row_compact(row, username)
        return row

    def _refresh_social(self, current):
        """The rows of Social that aren't conversations or rooms: the nav rows and «Open»."""

        window = self.window
        userbrowses = getattr(window, "userbrowse", None)
        names = []

        if userbrowses is not None and getattr(userbrowses, "widget", None) is not None:
            for username, page in userbrowses.pages.items():
                if getattr(page, "sd_from_chat", False):
                    # D-771: lent to the card beside a chat, not opened by you
                    continue

                names.append(username)

        existing = list(self._open_rows)

        if existing != names:
            for username in existing:
                self.open_list.remove(self._open_rows.pop(username))

            for username in names:
                row = self._open_rows[username] = self._create_open_row(username)
                self.open_list.append(row)

        for username, row in self._open_rows.items():
            page = userbrowses.pages.get(username)
            subpage = getattr(page, "sd_subpage", "profile")
            row.sd_icon.set_from_icon_name("sd-folder-symbolic" if subpage == "folders" else "sd-person-symbolic")
            from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel
            update_banned_mark(row.sd_ban_icon, username)
            status = core.users.statuses.get(username, UserStatus.OFFLINE)

            for css_class, css_status in (("sd-online", UserStatus.ONLINE), ("sd-absent", UserStatus.AWAY),
                                          ("sd-offline", UserStatus.OFFLINE)):
                if status == css_status:
                    add_css_class(row.sd_dot, css_class)
                else:
                    remove_css_class(row.sd_dot, css_class)

            if current == ("person", username):
                add_css_class(row, "sd-current")
            else:
                remove_css_class(row, "sd-current")

        self.open_header.set_visible(bool(names))
        self.open_list.set_visible(bool(names))

        for nav_id, row in self.nav_rows.items():
            if current == ("nav", nav_id):
                add_css_class(row, "sd-current")
            else:
                remove_css_class(row, "sd-current")

    # A strip of pictures on a small screen (D-697) #

    def _get_list_width(self, is_private):

        if self.is_compact:
            # The same strip on both sides (D-623)
            from pynicotine.gtkgui.sdchatcompact import ChatCompact  # pylint: disable=import-outside-toplevel
            return ChatCompact.RAIL_WIDTH

        if is_private and not self._is_roomy:
            # D-761: one narrower width for every page of Social, not whatever each page leaves (it went 450,
            # 423, 350 physical px between Following, Discover and someone's page at 125 % on 1366×768)
            return self.EXPLORE_WIDTH

        return self.INBOX_WIDTH if is_private else self.EXPLORE_WIDTH

    def _on_width_tick(self, widget, _clock):
        """D-761: the list is 360 when the window has room for every page of Social beside it, 280 when not."""

        root = widget.get_root()

        if root is None or root.get_width() <= 0:
            return True

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        is_roomy = root.get_width() >= round(self.ROOMY_WINDOW_WIDTH * get_ui_scale())

        if is_roomy != self._is_roomy:
            self._is_roomy = is_roomy
            self.width_strut.set_size_request(self._get_list_width(True) - CARD_BORDERS, -1)
            self.search_field_strut.set_size_request(self._get_list_width(True), -1)

        return True

    def _set_row_compact(self, row, name):

        texts = getattr(row, "sd_texts", None)

        if texts is None:
            return

        texts.set_visible(not self.is_compact)
        room_count = getattr(row, "sd_room_count", None)

        if room_count is not None:
            # D-760: in the strip a number beside a room's icon would read as unread messages, as the badge of a
            # conversation; it's how many people are in it, so it goes with the name
            room_count.set_visible(room_count.sd_shown and not room_count.sd_hovered and not self.is_compact)

        # Without the name beside the picture, it says who it is when the pointer is over it
        row.set_tooltip_text(name if self.is_compact else None)

    def on_explore_clicked(self, *_args):
        """D-697: the whole list of rooms, until you choose one (or there's room for it anyway)."""

        self.compact.keep_expanded()
        self.set_compact(False)

    def set_compact(self, is_compact):
        """D-697: the list of conversations as a strip of their pictures (with the unread count), as Windows'
        NavigationView in «compact» mode: the search, the filters and the names go, and come back with room. On
        the Rooms side, the list of all rooms goes behind a 🔍, so the people in the room fit beside it."""

        if is_compact == self.is_compact:
            return

        self.is_compact = is_compact
        is_private = (self.get_active_page_id() == "private")

        if is_compact:
            add_css_class(self.widget, "sd-chat-compact")
        else:
            remove_css_class(self.widget, "sd-chat-compact")

        for widget in (self.titles_box, self.search_row):
            widget.set_visible(not is_compact)

        # D-748: «New message» is in the first row now, after the field: it stays where it is

        self.filter_scroll.set_visible(is_private and not is_compact)
        self.width_strut.set_size_request(self._get_list_width(is_private) - CARD_BORDERS, -1)

        # Rooms: the list of all rooms goes (🔍 brings it back) and «New room» keeps only its ＋
        self.explore_button.set_visible(not is_private and is_compact)
        self.rooms_scrolled.set_visible(not is_compact)
        self.new_room_label.set_visible(not is_compact)
        self.new_room_button.set_vexpand(is_compact)  # still at the bottom, where it was
        self.new_room_button.set_valign(Gtk.Align.END if is_compact else Gtk.Align.FILL)
        self.new_room_button.set_tooltip_text(_("New room") if is_compact else None)

        for (_kind, name), (row, _labels) in self._rows.items():
            self._set_row_compact(row, name)

        self.private_hint.set_visible(bool(self.private_hint.get_text()) and not is_compact)
        self._update_profile_row()  # D-782: the strip has no field, so no row for it either

        # D-748: the rows on top and «Open» keep only their icon or picture; the titles go
        for row in self.nav_rows.values():
            self._set_row_compact(row, row.sd_texts.get_label())

        for username, row in self._open_rows.items():
            self._set_row_compact(row, username)

        for header in (self.open_header, self.conversations_header):
            header.sd_texts.set_visible(not is_compact)

        self.unread_button.set_visible(not is_compact)
        self.joined_header.sd_texts.set_visible(not is_compact)
        self.archived_label.set_visible(not is_compact)
        self.archived_count.set_visible(not is_compact)

    # For the narrow window (D-579) #

    def get_current_key(self):
        return self._current()

    def get_active_page_id(self):
        return self.active_page_id

    def get_rows_boxes(self):
        return self._rows_boxes

    def on_side_clicked(self, button, page_id):

        window = self.window
        button.set_active(window.current_page_id == page_id)

        if window.current_page_id != page_id:
            window.change_main_page(window.tabs[page_id].page)

    def on_pages_changed(self, notebook, *_args):

        if notebook is getattr(self.window.chatrooms, "widget", None) and self.rooms_directory_shown:
            # A room was chosen (or entered): its conversation instead of the directory (D-748)
            self.show_room_conversation()

        GLib.idle_add(self._refresh_idle)
        GLib.idle_add(self.update_directory)

    # All Rooms, on the left (D-356) #

    def request_room_list(self, force=False):

        now = time.monotonic()

        if not force and now - self._room_list_requested < 60:
            return

        if core.users.login_status == UserStatus.OFFLINE:
            return

        self._room_list_requested = now
        core.chatrooms.request_room_list()
        self._wait_for_room_list()

    # D-596: the server sends the list when you log in. Until it comes, «Getting…» with the progress ring, not
    # «when you're connected»; if it doesn't come, say so, with «Try again»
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
        self._fill_suggestions()
        return False

    def _is_waiting_for_room_list(self):

        return (self._room_list_since is not None
                and time.monotonic() - self._room_list_since < self.ROOM_LIST_TIMEOUT)

    def on_server_login(self, msg):

        if getattr(msg, "success", True):
            self._wait_for_room_list()
            self._fill_suggestions()

    def on_room_list(self, msg):

        self._stop_waiting_for_room_list()

        rooms = {}

        for room_list, is_private in ((msg.rooms, False), (msg.rooms_owner, True), (msg.rooms_member, True)):
            for room_stats in room_list:
                rooms[room_stats.name] = (room_stats.num_users, room_stats.name, is_private)

        self.server_rooms = sorted(rooms.values(), key=lambda item: (-item[0], item[1].lower()))
        self._fill_directory()
        self._fill_suggestions()

    def on_ban_changed(self, *_args):
        self.refresh()

    def on_server_disconnect(self, *_args):

        self._room_list_requested = 0
        self._stop_waiting_for_room_list()

        # The list says «open now»: it isn't known while you're not connected, and comes again when you are
        self.server_rooms = []
        self._fill_directory()
        self._fill_suggestions()

    def _fill_directory(self):
        """D-777: one list of every room, in the box of 360 px on the left. The rooms you pinned on top (D-668), with
        the pin and no title of their own, as conversations (D-748); under each name, in grey, its users and why it
        may interest you."""

        list_box = self.directory_list
        selected = list_box.get_selected_row()
        selected_name = selected.sd_room[0] if selected is not None and hasattr(selected, "sd_room") else None

        while (row := list_box.get_first_child()) is not None:
            list_box.remove(row)

        pinned_rooms = config.sections["souldigger"]["pinned_rooms"]
        listed = {room_name: (num_users, is_private) for num_users, room_name, is_private in self.server_rooms}
        pinned = [(listed.get(name, (None, name in core.chatrooms.private_rooms))[0], name,
                   listed.get(name, (None, name in core.chatrooms.private_rooms))[1]) for name in pinned_rooms]
        others = [item for item in self.server_rooms if item[1] not in pinned_rooms]
        reasons, groups, order = self._room_reasons(pinned_rooms)
        counts = {"all": 0, "visited": 0, "similar": 0}

        for index, (num_users, room_name, is_private) in enumerate(pinned + others):
            group = groups.get(room_name)
            counts["all"] += 1

            if group:
                counts[group] += 1

            joined_tag = Gtk.Label(label=_("You're in"), valign=Gtk.Align.CENTER,
                                   visible=room_name in self.window.chatrooms.pages)
            add_css_class(joined_tag, "sd-chat-tag")
            tags = [joined_tag]

            if room_name in pinned_rooms:
                pin_icon = Gtk.Image(icon_name="sd-fl-pin-symbolic", tooltip_text=_("Pinned"), visible=True)
                add_css_class(pin_icon, "sd-pin-icon")
                tags.append(pin_icon)

            reason = reasons.get(room_name)
            users = (ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}
                     if num_users is not None else None)
            row, _title, _line = two_line_row(
                "sd-myshares-symbolic" if is_private else "sd-chat-symbolic", room_name,
                " · ".join(part for part in (users, reason) if part))
            row.sd_room = (room_name, is_private)
            row.sd_num_users = num_users
            row.sd_reason = reason
            row.sd_group = group
            row.sd_index = index
            row.sd_order = order.get(room_name, 0)
            row.sd_search = room_name.lower()
            row.sd_joined_tag = joined_tag
            top = row.get_child().get_last_child().get_first_child()

            for tag in tags:
                top.append(tag)

            list_box.append(row)

        if self.rooms_card is not None:
            for key, count in counts.items():
                self.rooms_card.set_chip_count(key, count)

        list_box.invalidate_sort()
        self._update_directory_state()
        self._select_room(selected_name)

    def _room_reasons(self, pinned_rooms):
        """Why each room may interest you (D-538, D-541, D-547), and its chip: «Been there» for the rooms you pinned,
        are in or were in (newest first), «Similar» for the ones whose name is in what you share (more of your
        folders first). Returns (reasons, groups, order)."""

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
            reasons.pop(room_name, None)    # «You're in» says it

        public_rooms = [item for item in self.server_rooms if not item[2]]

        for rank, (room_name, word, num_folders) in enumerate(rooms_like_your_shares(public_rooms, set(groups))):
            groups[room_name] = "similar"
            order[room_name] = rank
            reasons[room_name] = ngettext("You have %(num)s folder with “%(word)s”",
                                          "You have %(num)s folders with “%(word)s”",
                                          num_folders) % {"num": humanize(num_folders), "word": word}

        return reasons, groups, order

    def _sort_rooms(self, row_a, row_b):

        chip = self.rooms_card.current_chip if self.rooms_card is not None else "all"

        if chip != "all":
            key_a, key_b = row_a.sd_order, row_b.sd_order
        else:
            key_a, key_b = row_a.sd_index, row_b.sd_index

        return (key_a > key_b) - (key_a < key_b)

    def _on_rooms_chip(self, _key):

        self.directory_list.invalidate_sort()
        self._update_directory_state()
        self._select_room(None)

    def _select_room(self, room_name):
        """Keeps the room you had chosen; else the first one shown, as Discover does with people."""

        if self.rooms_card is None:
            return

        first = None
        row = self.directory_list.get_row_at_index(0)
        index = 0

        while row is not None:
            if self._directory_filter(row):
                if row.sd_room[0] == room_name:
                    self.directory_list.select_row(row)
                    return

                if first is None:
                    first = row

            index += 1
            row = self.directory_list.get_row_at_index(index)

        if first is not None:
            self.directory_list.select_row(first)
        else:
            self.directory_list.unselect_all()
            self._show_room_detail(None)

    def _on_room_selected(self, _list_box, row):
        self._show_room_detail(row)

    ROOM_PREVIEW_LINES = 40

    def _show_room_detail(self, row):
        """D-777: the chosen room on the right, as the short head of Discover and Following (D-776): the room's
        circle, its name, a grey line with what we know and Join · Pin under it. Soulseek says nothing of a room
        until you join it: under the head, what you saw there last time, if it's in your logs (what the room shows
        when you join), else the line that says so, under the head and not in the middle of an empty box."""

        detail = self.room_detail

        if detail is None:
            return

        if row is None or not hasattr(row, "sd_room"):
            self._detail_room = None
            # When the list on the left shows why it's empty, this box says nothing more
            list_state_shown = self.rooms_card is not None and self.rooms_card.state.widget.get_visible()
            detail.show_nothing("" if list_state_shown else _("Pick a room from the list."))
            return

        room_name, is_private = row.sd_room
        self._detail_room = row.sd_room
        is_in = room_name in self.window.chatrooms.pages and room_name not in core.chatrooms.sd_revoked_rooms
        is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        detail.icon.set_from_icon_name("sd-myshares-symbolic" if is_private else "sd-chat-symbolic")
        self.room_pin_label.set_text(_("Unpin") if is_pinned else _("Pin to top"))
        self.room_join_label.set_text(_("Open") if is_in else _("Join"))

        facts = []

        if is_private:
            facts.append(_("Private room"))

        if row.sd_num_users is not None:
            facts.append(ngettext("%(num)s user", "%(num)s users", row.sd_num_users)
                         % {"num": humanize(row.sd_num_users)})

        if is_in:
            facts.append(_("You're in"))
        elif row.sd_reason:
            facts.append(row.sd_reason)

        log_lines = None if is_in else self._read_room_preview(room_name)
        followed = self._followed_in_log(log_lines)

        if followed:
            facts.append(_("You saw %s there, whom you follow") % ", ".join(followed))

        line = " · ".join(facts)

        if is_in:
            detail.show_item(room_name, line, _("You're in this room"),
                             _("Its conversation is under “Rooms you're in”, on the left."))
            return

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
            # D-751: the bubbles of a room, with the names, read only (no box to write in)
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
        """D-668: a pinned room stays on top of the list of rooms, and you're in it again when you open
        Digsikah, even if you left it."""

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
        self._fill_directory()
        return False

    def _directory_filter(self, row):
        # D-755: the field at the top of Social filters the rooms too (there's no second field for them); D-777: and
        # within the chip that's chosen
        chip = self.rooms_card.current_chip if self.rooms_card is not None else "all"

        if chip != "all" and getattr(row, "sd_group", None) != chip:
            return False

        return not self._filter_text or self._filter_text in row.sd_search

    def _update_directory_state(self):

        self.directory_list.invalidate_filter()
        joined = self.window.chatrooms.pages
        filter_text = self._filter_text
        num_shown = sum(1 for _num_users, room_name, _is_private in self.server_rooms
                        if not filter_text or filter_text in room_name.lower())

        self.directory_count.set_text(humanize(num_shown) if num_shown else "")
        num_rooms = len(self.server_rooms)
        self._summaries["chatrooms"] = ngettext(
            "%(num)s room open now", "%(num)s rooms open now", num_rooms) % {"num": humanize(num_rooms)} \
            if num_rooms else ""
        self._show_summary()

        # «You're in» on the rooms you're in: one click takes you to their tab
        row = self.directory_list.get_first_child()
        num_visible = 0

        while row is not None:
            if hasattr(row, "sd_joined_tag"):
                row.sd_joined_tag.set_visible(row.sd_room[0] in joined
                                              and row.sd_room[0] not in core.chatrooms.sd_revoked_rooms)

                if self._directory_filter(row):
                    num_visible += 1

            row = row.get_next_sibling()

        if not self.server_rooms and core.users.login_status != UserStatus.OFFLINE and self._room_list_since is None:
            # Connected before this list was built: the list is on its way
            self._wait_for_room_list(update=False)

        card = self.rooms_card

        if card is None:
            return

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
        self._show_room_detail(None)

    def on_directory_row_activated(self, _list_box, row):

        room_name, is_private = row.sd_room
        self.rooms_directory_shown = False
        self.search_entry.set_text("")

        if room_name in self.window.chatrooms.pages:
            self.window.chatrooms.set_current_page(self.window.chatrooms.pages[room_name].container)
            self.update_directory()

        core.chatrooms.show_room(room_name, is_private=is_private)

    def show_directory(self):
        """«Rooms» on the left (D-748), or «All Rooms» from elsewhere (a menu): the directory in the middle, with
        its field ready."""

        self.rooms_directory_shown = True
        self.window.change_main_page(self.window.chatrooms_page)
        self.rooms_directory_shown = True
        self.request_room_list(force=True)
        self.update_directory()
        self.refresh()

        self.search_entry.grab_focus()  # D-755: the field at the top finds the rooms

    def show_room_conversation(self):
        """A room chosen on the left: its conversation instead of the directory."""

        if self.rooms_directory_shown:
            self.rooms_directory_shown = False
            self.update_directory()

    # Busy rooms, on the right while you're in none (D-356) #

    def _ensure_suggestions(self):
        """D-777 (replaces the tiles of D-538/D-547): the same layout as Discover. On the left, a box of 360 px with
        «Rooms», «New room», the chips All · Been there · Similar and the list of rooms; on the right, the chosen
        room. When the window has no room for both, the list stays and one click joins (D-572)."""

        if self.suggestions is not None:
            return

        from pynicotine.gtkgui.sdlistdetail import DetailCard  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlistdetail import ListCard  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlistdetail import LIST_WIDTH  # pylint: disable=import-outside-toplevel

        self.suggestions = Gtk.Box(spacing=GAP, hexpand=True, vexpand=True, visible=False, margin_start=GAP,
                                   margin_end=PAGE_MARGIN, margin_bottom=PAGE_MARGIN)
        add_css_class(self.suggestions, "sd-rooms-page")

        if self.new_room_button.get_parent() is not None:
            self.new_room_button.get_parent().remove(self.new_room_button)

        self.rooms_card = card = ListCard(
            _("Rooms"), trailing=self.new_room_button, on_chip=self._on_rooms_chip,
            chips=[("all", _("All rooms"), None),
                   ("visited", _("Been there"), _("Rooms you pinned, are in or have been in")),
                   ("similar", _("Similar"), _("Like what you share"))])
        self.directory_box.remove(self.directory_list)
        card.body.remove(card.list)
        card.body.prepend(self.directory_list)
        card.list = self.directory_list
        self.directory_list.remove_css_class("sd-chat-list")
        add_css_class(self.directory_list, "sd-discover-people")
        add_css_class(self.directory_list, "sd-template-rows")
        self.directory_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.directory_list.set_activate_on_single_click(False)
        self.directory_list.set_sort_func(self._sort_rooms)
        self.directory_list.connect("row-selected", self._on_room_selected)
        self.suggestions.append(card.widget)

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
        self.room_join_label = Gtk.Label(visible=True)
        join_content.append(self.room_join_label)
        join_button.set_child(join_content)
        add_css_class(join_button, "suggested-action")  # D-400: the thing to do here
        join_button.connect("clicked", self.on_room_join_clicked)
        detail.actions.append(join_button)
        detail.actions.append(pin_button)
        self._detail_room = None
        self._room_preview = None

        # D-572: the chosen room is a side column: on a narrow window it goes, and one click on a room joins it
        self.room_detail_holder = side_column(detail.widget, LIST_WIDTH, on_change=self._on_room_detail_hidden)
        self.suggestions.append(self.room_detail_holder)
        self._rows_boxes["chatrooms"].append(self.suggestions)
        self._fill_directory()

    def _on_room_detail_hidden(self, is_hidden):
        self.directory_list.set_activate_on_single_click(is_hidden)

    def _fill_suggestions(self):
        """The reasons change (a room you've just left, your shares, the list): the list again, once."""

        if self.suggestions is None or self._refill_id is not None:
            return

        self._refill_id = GLib.idle_add(self._refill_idle)

    def _refill_idle(self):
        self._refill_id = None
        self._fill_directory()
        return False

    def update_directory(self):

        if getattr(self.window.chatrooms, "widget", None) is None:
            # Closing: the notebook is already gone (PC log, 12-12)
            return False

        no_rooms = self.window.chatrooms.get_n_pages() <= 0 or self.rooms_directory_shown
        self._ensure_suggestions()

        # D-579: in a narrow window, hidden while the list is shown instead
        shows_detail = self.narrow.shows_detail("chatrooms")

        if self.suggestions is not None:
            if no_rooms and not self._suggestions_wanted:
                # D-538: the room you've just left is now one of «Your rooms»
                self._fill_suggestions()

            self._suggestions_wanted = no_rooms
            self.suggestions.set_visible(no_rooms and shows_detail)

        self.window.chatrooms_paned.set_visible(not no_rooms and shows_detail)
        self._update_directory_state()
        return False

    def _update_rooms_directory_visible(self):
        """D-777: the number of rooms is on the chip «All rooms»."""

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
        self.refresh()
        return True

    def _current(self):

        window = self.window
        # The page being shown: the window sets its current_page_id only after the chrome has moved this list
        # into the new page and refreshed it, so in that refresh it still named the page before (PC, 16-12:
        # «Following» stayed marked after opening a conversation from the list)
        chrome = getattr(window, "sd_chrome", None)
        page_id = getattr(chrome, "current_page_id", None) or window.current_page_id

        if page_id not in self.PAGE_IDS:
            return None

        notebook = window.tabs[page_id]

        if getattr(notebook, "widget", None) is None:
            # Closing: the notebook is already gone (PC log, 12-12)
            return None

        current_page = notebook.get_current_page()

        if page_id == "chatrooms" and (self.rooms_directory_shown or notebook.get_n_pages() <= 0):
            return ("nav", "rooms")

        if page_id == "userbrowse":
            if current_page is not None and current_page is notebook.sd_home_page:
                users_view = getattr(window, "sd_users", None)
                view_id = getattr(users_view, "view_id", "following")
                return ("nav", "discover" if view_id == "discover" else "following")

            for name, page in notebook.pages.items():
                if page.container is current_page:
                    return ("person", name)

            return None

        for name, page in notebook.pages.items():
            if page.container is current_page:
                return ("room" if page_id == "chatrooms" else "user", name)

        return None

    def refresh(self):

        window = self.window
        current = self._current()
        filter_text = self._filter_text
        muted_rooms = config.sections["souldigger"]["muted_rooms"]
        unread_rooms = window.chatrooms.unread_pages
        has_mention = False

        rooms = []
        for room_name, page in window.chatrooms.pages.items():
            # D-315: bold with new messages you haven't seen; the accent dot if someone wrote your name
            state = (room_name in muted_rooms, page.container in unread_rooms,
                     bool(unread_rooms.get(page.container)))
            has_mention = has_mention or state[2]

            if filter_text and filter_text not in room_name.lower():
                continue

            joined_room = core.chatrooms.joined_rooms.get(room_name)
            num_users = len(joined_room.users) if joined_room is not None else 0
            rooms.append(("room", room_name, (num_users, state), page))

        num_unread_users = 0
        num_conversations = 0
        list_filter = self.list_filter
        archive_view = (list_filter == "archived")
        pinned_chats = config.sections["souldigger"]["pinned_chats"]
        users = []
        requests = []
        open_names = set(window.privatechat.pages)
        self._auto_archive()

        for username, page in window.privatechat.pages.items():
            if core.privatechat.is_chat_request(username):
                # D-319: in their own row, in grey, without counts
                if list_filter == "all" and (not filter_text or filter_text in username.lower()):
                    requests.append(("user", username, False, page))
                continue

            unread = page.container in window.privatechat.unread_pages
            is_following = username in core.buddies.users
            num_unread_users += unread
            num_conversations += 1

            if filter_text and filter_text not in username.lower():
                continue

            if (list_filter == "unread" and not unread) or (list_filter == "following" and not is_following):
                continue

            users.append(("user", username, unread, page))

        # D-656 (replaces the order «unread first» of D-520): Pinned on top, then every conversation by its last
        # message, the newest first; the unread ones stand out in bold with their number, in their place
        users.sort(key=lambda item: (item[1] not in pinned_chats, -self._get_last_moment(item[3])))

        # D-748: «Message requests» is a row on top of the list; its requests show first, when it's open
        if requests and self._requests_expanded:
            users[0:0] = requests

        archived = self._get_archived(open_names)

        if archive_view:
            # D-656, D-673: the archived conversations, newest first; one opens and comes back to the list
            users = [("archived", name, value, None) for name, value in archived
                     if not filter_text or filter_text in name.lower()]
            requests = []

        elif filter_text:
            # Looking for someone: the archived ones with that name show too, under their own title
            users += [("archived", name, value, None) for name, value in archived if filter_text in name.lower()]

            if self._found_text == filter_text:
                # D-656: and the messages that say it, in every conversation (also the archived ones)
                users += [("found", name, value, None) for name, value in self._found]

        self._fill(self.rooms_list, ("room",), rooms, current)
        self._fill(self.private_list, ("user", "requests", "archived", "found"),
                   users, current)
        self._request_names = {name for _kind, name, _value, _page in requests}
        request_names = {name for _kind, name, _value, _page in requests}

        groups = set()

        for kind, name, _unread, _page in users:
            row = self._rows[(kind, name)][0]

            if kind == "archived":
                row.sd_group = "archived" if not archive_view else None
            elif kind == "found":
                row.sd_group = "found"
            elif kind != "user" or name in request_names:
                row.sd_group = None
            else:
                row.sd_group = "pinned" if name in pinned_chats else "other"

            groups.add(row.sd_group)

        # D-656: «Pinned» and «Conversations» only when something is pinned; «Archived» over the archived ones
        # found by name
        self._show_group_headers = False  # D-748: «Conversations» is the title; a pin marks the pinned ones
        self._show_archived_header = "archived" in groups or "found" in groups

        self.private_list.invalidate_headers()
        self.room_tabs.update(rooms, current)
        self._refresh_social(current)

        requests_row = self.nav_rows.get("requests")

        if requests_row is not None:
            requests_row.sd_count.set_text(humanize(len(requests)) if requests else "")
            requests_row.sd_count.set_visible(bool(requests) and not self.is_compact)
            requests_row.set_visible(bool(requests) or self._requests_expanded)

        self.joined_header.set_visible(bool(rooms))
        self.rooms_list.set_visible(bool(rooms))
        num_archived = len(archived)
        self.archived_count.set_text(humanize(num_archived) if num_archived else "")
        self.archived_button.set_visible(bool(num_archived) or archive_view)
        self.archived_label.set_text(_("Back to your conversations") if archive_view else _("Archived"))
        self.unread_count.set_text(humanize(num_unread_users))
        self.unread_count.set_visible(bool(num_unread_users))

        summary = []

        if num_unread_users:
            summary.append(_("%s unread") % humanize(num_unread_users))

        summary.append(ngettext("%(num)s conversation", "%(num)s conversations", num_conversations)
                       % {"num": humanize(num_conversations)})
        self._summaries["private"] = " · ".join(summary)
        self._show_summary()

        # D-562: only «Unread» has a number; on «Following» it looked like unread messages too
        count_label = self.filter_buttons["unread"][1]
        count_label.set_text(humanize(num_unread_users))
        count_label.set_visible(bool(num_unread_users))

        if archive_view:
            hint = "" if users else (_("No archived conversation with that name.") if filter_text
                                     else _("No archived conversations."))
        elif users:
            hint = ""
        elif filter_text:
            # D-755: with the rooms open, Return enters a room (the directory says so), not a conversation.
            # D-782: otherwise the row on top says what Return does (the profile; it used to promise a conversation
            # here, which D-750 had stopped opening)
            hint = _("No conversation with that name.")
        elif list_filter == "unread":
            hint = _("You've read everything.")
        elif list_filter == "following":
            hint = _("You have no conversations with the people you follow.")
        else:
            hint = _("No conversations yet. Write to someone with “New message”.")

        self._update_profile_row()
        self.private_hint.set_text(hint)
        # Recorregut 16-12: in the strip of pictures (D-697) the sentence was squeezed into a column a few words
        # wide; the strip only shows pictures, and the sentence comes back with the list
        self.private_hint.set_visible(bool(hint) and not self.is_compact)

        _button, badge = self.side_buttons["private"]
        badge.set_text(str(num_unread_users))
        badge.set_visible(bool(num_unread_users))
        self.side_buttons["chatrooms"][1].set_visible(has_mention)
        self._update_rooms_directory_visible()

    @staticmethod
    def _get_last_moment(page):

        last_message = getattr(getattr(page, "chat_view", None), "sd_last_message", None)

        if last_message is None or last_message[0] is None:
            return 0

        return last_message[0]

    def _show_summary(self):

        page_id = self.active_page_id or "private"
        text = self._summaries.get(page_id, "")
        self.summary_label.set_text(text)
        self.summary_label.set_visible(bool(text))

    def _private_list_header(self, row, before):
        """«Pinned» and «Conversations» (D-656, replace «Unread» and «Already read» of D-520/D-562), and
        «Archived» over the archived conversations found by name."""

        group = getattr(row, "sd_group", None)

        if group in {"pinned", "other"} and not getattr(self, "_show_group_headers", False):
            group = None

        if group in {"archived", "found"} and not getattr(self, "_show_archived_header", False):
            group = None

        before_group = getattr(before, "sd_group", None) if before is not None else None

        if group is None or group == before_group:
            if row.get_header() is not None:
                row.set_header(None)
            return

        header = row.get_header()

        if header is not None and getattr(header, "sd_group", None) == group:
            return

        label = {"pinned": _("Pinned"), "other": _("Conversations"), "archived": _("Archived"),
                 "found": _("In messages")}[group]
        header = Gtk.Label(label=label, xalign=0, visible=True)
        header.sd_group = group
        add_css_class(header, "sd-chat-group")
        row.set_header(header)

    def on_filter_toggled(self, button, filter_id):

        if not button.get_active() or self.list_filter == filter_id:
            return

        self.list_filter = filter_id
        self.refresh()

    def _fill(self, list_box, list_kinds, items, current):

        wanted = [(kind, name) for kind, name, _value, _page in items]
        existing = [key for key in self._rows if key[0] in list_kinds]

        if existing != wanted:
            for key in existing:
                row, _labels = self._rows.pop(key)
                list_box.remove(row)

            for kind, name, _value, page in items:
                self._rows[(kind, name)] = self._create_row(list_box, kind, name, page)

        for kind, name, value, page in items:
            row, (count_label, dot) = self._rows[(kind, name)]

            if kind == "requests":
                count_label.set_text(humanize(value))
                count_label.sd_shown = True
                dot.set_from_icon_name("sd-chevron-down-symbolic" if self._requests_expanded
                                       else "sd-chevron-right-symbolic")

            elif kind == "archived":
                count_label.sd_shown = False
                timestamp, message = value
                self._set_preview(row, timestamp, message, name)

            elif kind == "found":
                count_label.sd_shown = False
                moment, username, message = value
                self._set_preview(row, moment, message, None, username=username)

            elif kind == "room":
                num_users, (is_muted, is_unread, is_mentioned) = value
                # Repàs 70331ee (D-787): «2 users», as the list of rooms says it. A bare grey number at the end of a row
                # of the list on the left reads as messages waiting, as the unread count of a conversation
                text = ngettext("%(num)s user", "%(num)s users", num_users) % {
                    "num": humanize(num_users)} if num_users else ""
                if count_label.get_text() != text:
                    count_label.set_text(text)
                count_label.sd_shown = not is_mentioned
                dot.set_visible(is_mentioned)
                row.sd_mute_icon.set_visible(is_muted)

                for css_class, enabled in (("sd-unread", is_unread and not is_muted), ("sd-muted", is_muted)):
                    if enabled:
                        add_css_class(row, css_class)
                    else:
                        remove_css_class(row, css_class)
            else:
                count_label.sd_shown = bool(value)
                self._update_preview(row, page)
                row.sd_pin_icon.set_visible(name in config.sections["souldigger"]["pinned_chats"])

                if getattr(row, "sd_ban_icon", None) is not None:
                    from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel
                    update_banned_mark(row.sd_ban_icon, name)

                if value:
                    add_css_class(row, "sd-unread")
                else:
                    remove_css_class(row, "sd-unread")

                if name in self._request_names:
                    add_css_class(row, "sd-muted")
                    add_css_class(row, "sd-request")
                else:
                    remove_css_class(row, "sd-muted")
                    remove_css_class(row, "sd-request")

            count_label.set_visible(count_label.sd_shown and not count_label.sd_hovered
                                    and not (kind == "room" and self.is_compact))

            if kind in {"user", "archived", "found"}:
                status = core.users.statuses.get(name, UserStatus.OFFLINE)

                for css_class, css_status in (("sd-online", UserStatus.ONLINE), ("sd-absent", UserStatus.AWAY),
                                              ("sd-offline", UserStatus.OFFLINE)):
                    if status == css_status:
                        add_css_class(dot, css_class)
                    else:
                        remove_css_class(dot, css_class)

            if current == (kind, name):
                add_css_class(row, "sd-current")
            else:
                remove_css_class(row, "sd-current")

    def _create_row(self, list_box, kind, name, page):

        row = Gtk.ListBoxRow(visible=True)
        row.sd_key = (kind, name)
        box = Gtk.Box(spacing=8, visible=True)
        row.set_child(box)

        if kind == "requests":
            # «Message Requests · 3» (D-319): opens and closes the list of requests below it
            dot = Gtk.Image(icon_name="sd-chevron-right-symbolic", visible=True)
            box.append(dot)
            row.sd_texts = Gtk.Label(label=_("Message requests"), xalign=0, hexpand=True, ellipsize=3, visible=True)
            box.append(row.sd_texts)
            self._set_row_compact(row, _("Message requests"))
            count_label = Gtk.Label(visible=True)
            add_css_class(count_label, "sd-chat-count")
            box.append(count_label)
            add_css_class(row, "sd-muted")
            count_label.sd_shown = True
            count_label.sd_hovered = False
            list_box.append(row)
            return row, (count_label, dot)

        if kind == "room":
            is_private = getattr(page, "is_private", False)
            icon = Gtk.Image(icon_name="sd-myshares-symbolic" if is_private else "sd-chat-symbolic", visible=True)
            # D-830: the icon and the name on the columns of Following · Discover · Rooms above (18 px icon, the
            # text 12 px after it); the name started 6 px before theirs
            add_css_class(icon, "sd-room-row-icon")
            box.set_spacing(12)
            box.append(icon)
            if name == core.chatrooms.GLOBAL_ROOM_NAME:
                # D-315: the feed of all public rooms says what it is
                icon.set_from_icon_name("sd-globe-symbolic")
                label = _("All public rooms")
            else:
                label = name

            # D-760: the name goes in the strip too (D-697), as the conversations' names: it was cut to «…»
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
            row.sd_room_count = count_label
            count_label.sd_shown = True
            count_label.sd_hovered = False
            self._set_row_compact(row, label)
        else:
            # As the conversations of Windows 11 chats (D-354): the name and the hour of the last message,
            # and below it, the last message
            # D-520: their picture (the initial on their colour) with the status dot, as Teams and WhatsApp
            avatar = PersonAvatar(name, status=UserStatus.OFFLINE)
            box.append(avatar.widget)
            dot = avatar.dot
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                            visible=True)
            top = Gtk.Box(spacing=8, visible=True)
            name_label = Gtk.Label(label=name, xalign=0, hexpand=True, ellipsize=3, visible=True)
            add_css_class(name_label, "sd-inbox-name")
            top.append(name_label)
            # D-792: a red ⊘ after the name of someone you banned
            from pynicotine.gtkgui.sdusers import banned_mark  # pylint: disable=import-outside-toplevel
            row.sd_ban_icon = banned_mark(name_label)
            # D-656: a pinned conversation says it beside the hour, as in WhatsApp
            row.sd_pin_icon = Gtk.Image(icon_name="sd-fl-pin-symbolic", visible=False, tooltip_text=_("Pinned"))
            add_css_class(row.sd_pin_icon, "sd-pin-icon")
            top.append(row.sd_pin_icon)
            row.sd_time_label = Gtk.Label(visible=True)
            add_css_class(row.sd_time_label, "sd-inbox-time")
            add_css_class(row.sd_time_label, "sd-t2")
            add_css_class(row.sd_time_label, "sd-small")
            top.append(row.sd_time_label)
            texts.append(top)
            row.sd_preview_label = Gtk.Label(xalign=0, ellipsize=3, visible=False)
            add_css_class(row.sd_preview_label, "sd-inbox-preview")
            add_css_class(row.sd_preview_label, "sd-t2")
            add_css_class(row.sd_preview_label, "sd-small")
            texts.append(row.sd_preview_label)
            box.append(texts)
            row.sd_texts = texts
            self._set_row_compact(row, name)
            count_label = Gtk.Label(label="1", visible=False, valign=Gtk.Align.CENTER)
            add_css_class(count_label, "sd-badge")
            box.append(count_label)

        count_label.sd_shown = count_label.get_visible()
        count_label.sd_hovered = False

        close_button = Gtk.Button(icon_name="window-close-symbolic", visible=False, valign=Gtk.Align.CENTER)
        add_css_class(close_button, "flat")
        add_css_class(close_button, "sd-row-close")

        if kind in {"archived", "found"}:
            # Already archived, or a message found: nothing to close
            close_button.set_sensitive(False)

        if kind == "room":
            close_button.set_tooltip_text(_("Leave room"))
            close_button.set_action_name("sdchat.leave-room")
        else:
            # D-656: «Close» becomes «Archive»: it was the same thing (it comes back when they write)
            close_button.set_icon_name("sd-fl-archive-symbolic")
            close_button.set_tooltip_text(_("Archive conversation"))
            close_button.set_action_name("sdchat.close-chat")

        close_button.set_action_target_value(GLib.Variant("s", name))
        box.append(close_button)

        # The ✕ takes the place of the count while the pointer is over the row
        if kind not in {"archived", "found"}:
            motion = Gtk.EventControllerMotion()
            motion.connect("enter", self.on_row_enter, count_label, close_button)
            motion.connect("leave", self.on_row_leave, count_label, close_button)
            row.add_controller(motion)

        right_click = Gtk.GestureClick(button=3)
        right_click.connect("pressed", self.on_row_right_click, row)
        row.add_controller(right_click)

        list_box.append(row)
        return row, (count_label, dot)

    @staticmethod
    def _update_preview(row, page):
        """«You: see you later» and «22:56», from the last message of the conversation."""

        chat_view = getattr(page, "chat_view", None)
        last_message = getattr(chat_view, "sd_last_message", None)

        if not hasattr(row, "sd_preview_label"):
            return

        if last_message is None:
            # Coherència 17-12 (22): a conversation you opened and nobody wrote in yet has the same two lines as the
            # rest, with a grey «No messages yet», instead of a taller row with only the name
            ChatSidebar._set_preview(row, None, "", None)
            return

        moment, username, message, _message_type = last_message
        ChatSidebar._set_preview(row, moment, message, None, username=username)

    @staticmethod
    def _set_preview(row, moment, message, name, username=None):
        """The preview of a row; for an archived one (D-656), from the line of its log
        («2026-12-14 20:38:01 [name] text»)."""

        if name is not None and message:
            start = message.find(" [")
            end = message.find("] ", start + 2) if start >= 0 else -1

            if start >= 0 and end > start:
                username = message[start + 2:end]
                message = message[end + 2:]

        message = " ".join((message or "").replace(AUTOMATIC_MESSAGE_PREFIX, "").split())

        if message.startswith("> "):
            # A reply: the answer, not the quote
            message = message.partition(" ")[2] if "\n" not in message else message

        if username and username == core.users.login_username:
            message = _("You: %s") % message

        if not message:
            message = _("No messages yet")

        row.sd_preview_label.set_text(message)
        row.sd_preview_label.set_tooltip_text(message if len(message) > 40 else None)
        row.sd_preview_label.set_visible(True)

        row.sd_time_label.set_text(_conversation_time(moment) if moment is not None else "")

    def on_row_enter(self, _controller, _x, _y, count_label, close_button):

        if self.is_compact:
            # A strip of pictures: no room for «Archive», the right click has it
            return

        count_label.sd_hovered = True
        count_label.set_visible(False)
        close_button.set_visible(True)

    def on_row_leave(self, _controller, count_label, close_button):
        count_label.sd_hovered = False
        close_button.set_visible(False)
        # D-760: a room's count stays hidden in the strip
        count_label.set_visible(count_label.sd_shown and not (self.is_compact and count_label in self._room_counts()))

    def _room_counts(self):
        return {getattr(row, "sd_room_count", None) for row, _labels in self._rows.values()}

    def _show_person_in_chat(self, username, mode):
        """D-693: right-click › Profile or Folders on a conversation opens it, with that in the card beside it
        (D-530), instead of taking you to Users. Without room for the card, sd_show_person goes to Users."""

        core.privatechat.show_user(username)
        page = self.window.privatechat.pages.get(username)

        if page is not None:
            GLib.idle_add(lambda: page.sd_show_person(mode) and False)

    def on_row_right_click(self, gesture, _num_press, x, y, row):

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        kind, name = row.sd_key

        if kind not in {"room", "user", "archived", "found"}:
            return

        if kind == "room":
            menu = create_room_menu(name)
        else:
            # The person's menu, the same everywhere (D-332), and «Close Conversation»
            if self.person_menu is None:
                from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu  # pylint: disable=import-outside-toplevel
                self.person_menu = UserPopupMenu(self.window.application, tab_name="privatechat")
                self.person_menu.sd_show_in_chat = self._show_person_in_chat

            self.person_menu.update_model()
            self.person_menu.set_user(name)
            self.person_menu.toggle_user_items()

            menu = Gio.Menu()
            menu.append_section(None, self.person_menu.model)

            if kind == "user":
                # D-656: Pin to top and Archive, as in WhatsApp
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
        """D-656: archive a conversation (it was «Close»: the same thing). It's not deleted: it's under
        «Archived», and comes back by itself when that person writes to you."""

        username = parameter.get_string()
        pinned_chats = config.sections["souldigger"]["pinned_chats"]

        if username in pinned_chats:
            pinned_chats.remove(username)

        core.privatechat.remove_user(username)

    def on_toggle_pin_action(self, _action, parameter):
        """D-656: pinned conversations stay on top, in the order you pinned them is not kept: by last message."""

        username = parameter.get_string()
        pinned_chats = config.sections["souldigger"]["pinned_chats"]

        if username in pinned_chats:
            pinned_chats.remove(username)
        else:
            pinned_chats.append(username)

        config.write_configuration()
        self.refresh()

    def _get_archived(self, open_names):
        """D-656: the conversations with a saved log that aren't in the list: [(name, (time, last line))],
        newest first. They come from the same place as the old «Closed conversations» window."""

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
        """D-656: a conversation where there's only your automatic message to someone who doesn't share
        (D-042), and no answer for «chat_auto_archive_days» days, archives itself. Checked every 10 minutes."""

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
        """D-845: search only among the people in this room (it was «In a room» in the scope of Search)."""
        self.window.search.search_in_room(parameter.get_string())

    def on_toggle_mute_action(self, _action, parameter):
        """D-316: you stay in a muted room, but it only tells you when someone writes your name."""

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

        if kind == "archived" and self.list_filter == "archived":
            # Opening one brings it back to your conversations
            self.filter_buttons["all"][0].set_active(True)

        if kind == "room":
            self.show_room_conversation()
            core.chatrooms.show_room(name)
            self.window.change_main_page(self.window.chatrooms_page)
            self.refresh()
        else:
            core.privatechat.show_user(name)

        # D-579: in a narrow window, the one chosen shows instead of the list (also the one already open)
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
            # D-486: on Following, what you write filters the people you follow too
            users_view.on_query_changed()

        if len(self._filter_text) >= 3:
            # D-656: inside the messages too, once you stop typing for a moment
            self._text_search_timer_id = GLib.timeout_add(350, self._search_messages)

    MAX_FOUND = 20
    SEARCH_LINES = 5000

    def _search_messages(self):
        """D-656: the newest message that says the text, in each conversation with a saved log (also the archived
        ones), newest first; at most MAX_FOUND conversations and the last SEARCH_LINES lines of each."""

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
        return self.rooms_directory_shown and self.active_page_id == "chatrooms"

    def _update_profile_row(self):
        """D-782: «Open the profile of “name”» on top while you type a name you have no conversation with
        (Return opens the conversation when you have one, and its row is already in the list)."""

        text = self.search_entry.get_text().strip()
        shown = bool(text) and not self.is_compact and not self._return_opens_room() \
            and text not in self.window.privatechat.pages

        if shown:
            self.profile_row.sd_username = text
            self.profile_row.sd_texts.set_text(_("Open the profile of “%s”") % text)

        self.profile_list.set_visible(shown)
        self.profile_separator.set_visible(shown)
        return shown

    def on_profile_row_activated(self, _list_box, row):

        username = getattr(row, "sd_username", None)

        if not username:
            return

        self.search_entry.set_text("")
        self.window.userbrowse.sd_open_person(username)

    def on_search_activate(self, entry):
        """Opens the conversation with the name in the field, or their profile (D-750)."""

        text = entry.get_text().strip()

        if not text:
            return

        if self._return_opens_room():
            # D-755: with the rooms open, Return enters the room with that name (or creates it), as the field of
            # the rooms did
            self.rooms_directory_shown = False
            entry.set_text("")
            core.chatrooms.show_room(text)
            return

        # D-750: the field finds, «New message» writes. Return does the same wherever you are: the conversation
        # with that user if you have one, otherwise their profile in «Opened» (no empty conversation only to
        # look at someone). It used to open the conversation, or the profile on Following (a hidden mode)
        if text in self.window.privatechat.pages:
            core.privatechat.show_user(text)
        else:
            self.window.userbrowse.sd_open_person(text)

        entry.set_text("")

    def on_new_room(self, *_args):
        """D-661: public or private, as SoulseekQt. A public room exists as soon as someone enters it, so
        anyone can find it in the list; a private one, only the people you add."""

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


def create_chat_header(name, username=None, on_name_clicked=None):
    """«indie  7 people» at the top of a room or a conversation. In a conversation, the
    name is a link to the person's profile."""

    header = Gtk.Box(spacing=8, visible=True)
    add_css_class(header, "sd-chat-header")
    # D-546: the line under it is the line of the whole screen (the list and the card beside it follow it)
    add_header_reference(header)

    name_label = Gtk.Label(label=name, xalign=0, ellipsize=3, visible=True)
    add_css_class(name_label, "sd-chat-header-name")

    count_label = Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=True)
    add_css_class(count_label, "sd-chat-header-info")

    if username is None:
        header.append(name_label)
        header.append(count_label)
        return header, count_label

    # D-520: in a conversation, their picture and, below the name, «Online now · Spain»
    add_css_class(header, "sd-chat-header-person")
    header.sd_avatar = PersonAvatar(username, size="small", status=UserStatus.OFFLINE)
    header.append(header.sd_avatar.widget)

    # D-625: name and status fit in the 48 px header, beside a 32 px picture
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER, visible=True)
    name_button = Gtk.Button(child=name_label, has_frame=False, halign=Gtk.Align.START, visible=True,
                             tooltip_text=_("View profile"))
    add_css_class(name_button, "sd-chat-header-link")
    name_button.connect("clicked", lambda *_args: (on_name_clicked() if on_name_clicked is not None
                                                   else core.userinfo.show_user(username)))
    texts.append(name_button)
    texts.append(count_label)
    header.append(texts)

    return header, count_label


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
    """«Mute Room» and «Leave Room», for the right click on a room and the ··· of its header."""

    menu = Gio.Menu()
    target = GLib.Variant("s", room_name)

    if room_name != core.chatrooms.GLOBAL_ROOM_NAME:
        # D-845: search only among the people in this room (useful in the rooms of a genre)
        search_section = Gio.Menu()
        item = _menu_item(_("Search in this room"))
        item.set_action_and_target_value("sdchat.search-room", target)
        search_section.append_item(item)
        menu.append_section(None, search_section)

        is_muted = room_name in config.sections["souldigger"]["muted_rooms"]
        item = Gio.MenuItem.new(_("Unmute room") if is_muted else _("Mute room"), None)
        item.set_action_and_target_value("sdchat.toggle-mute", target)
        menu.append_item(item)

        # D-668: pinned rooms are on top of the list of rooms and always joined at startup
        is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        item = _menu_item(_("Unpin") if is_pinned else _("Pin to top"))
        item.set_action_and_target_value("sdchat.toggle-room-pin", target)
        menu.append_item(item)

        # D-321: a check box. The action is made again for the room of each menu (a pinned room always is)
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


class RoomTabs:
    """D-520: the rooms you're in, as tabs on top of the conversation (as Windows Terminal and the browsers).
    The ✕ of each tab leaves the room; + finds another one."""

    def __init__(self, sidebar):

        self.sidebar = sidebar
        self.widget = Gtk.Box(visible=True)
        add_css_class(self.widget, "sd-room-tabs")

        # D-737: the tabs sit on the line again, as the TabView of Windows 11 (Terminal, Edge): the strip is a
        # shade apart and the chosen tab opens into the conversation, with no line under it. The line and the
        # shade are drawn by each piece of the strip (the start, the tabs that aren't chosen, the empty end and
        # the ···), not by the whole bar, so the chosen tab can leave them out: with Mica the box is see-through
        # and a tab painted on top couldn't hide them
        lead = Gtk.Box(visible=True)
        add_css_class(lead, "sd-room-tabs-fill")
        add_css_class(lead, "sd-room-tabs-start")
        self.widget.append(lead)

        self.tabs_box = Gtk.Box(visible=True)
        self.filler = Gtk.Box(hexpand=True, visible=True)
        add_css_class(self.filler, "sd-room-tabs-fill")
        self.tabs_box.append(self.filler)
        scrolled = Gtk.ScrolledWindow(child=self.tabs_box, hexpand=True, visible=True,
                                      hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                      vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        self.widget.append(scrolled)

        # D-663: the tabs ARE the header of the room (one row, as the header of a conversation): the room's
        # own row with its name again under the tabs is hidden, and its ··· comes here. D-667: no «149 users»
        # (it's in «In the room · 149» beside it, and why you aren't in it is on the room's card) and no «+»
        # (the list of rooms on the left is where you join one; in a narrow window, ← goes back to it)
        self.more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                          valign=Gtk.Align.START, has_frame=False, visible=True)
        add_css_class(self.more_button, "sd-chat-more")
        self.more_button.set_create_popup_func(
            lambda button: button.set_menu_model(create_room_menu(self._current_name)) if self._current_name
            else None)
        end = Gtk.Box(visible=True)
        add_css_class(end, "sd-room-tabs-fill")
        add_css_class(end, "sd-room-tabs-end")
        end.append(self.more_button)
        self.widget.append(end)
        self._current_name = None
        add_header_reference(self.widget)

        self._tabs = {}
        self._order = []

    def update(self, rooms, current):

        names = [name for _kind, name, _value, _page in rooms]

        if names != self._order:
            while (tab := self.tabs_box.get_first_child()) is not None:
                self.tabs_box.remove(tab)

            self._tabs.clear()

            for _kind, name, _value, page in rooms:
                tab = self._create_tab(name, page)
                self._tabs[name] = tab
                self.tabs_box.append(tab)

            self.tabs_box.append(self.filler)

            self._order = names

        current_page = None

        current_name = None

        for _kind, name, (_num_users, (is_muted, is_unread, is_mentioned)), page in rooms:
            tab = self._tabs[name]
            is_current = (current == ("room", name))

            if is_current:
                current_name = name

            for css_class, enabled in (("sd-current", is_current), ("sd-unread", is_unread and not is_muted),
                                       ("sd-muted", is_muted)):
                if enabled:
                    add_css_class(tab, css_class)
                else:
                    remove_css_class(tab, css_class)

            tab.sd_dot.set_visible(is_mentioned)

            if is_current:
                current_page = page

        self._current_name = current_name
        self.more_button.set_visible(current_name is not None)

        if current_page is not None:
            self.place(current_page)

    def place(self, page):
        """The tabs go on top of the card of the room that is shown."""

        container = getattr(page, "chat_container", None)

        if container is None or self.widget.get_parent() is container:
            return

        if self.widget.get_parent() is not None:
            self.widget.get_parent().remove(self.widget)

        container.prepend(self.widget)

    def _create_tab(self, name, page):

        tab = Gtk.Box(spacing=8, visible=True, tooltip_text=name)
        tab.sd_key = ("room", name)
        add_css_class(tab, "sd-room-tab")

        is_global = (name == core.chatrooms.GLOBAL_ROOM_NAME)
        icon_name = "sd-globe-symbolic" if is_global else (
            "sd-myshares-symbolic" if getattr(page, "is_private", False) else "sd-chat-symbolic")
        tab.append(Gtk.Image(icon_name=icon_name, visible=True))
        label = Gtk.Label(label=_("All public rooms") if is_global else name, ellipsize=3, max_width_chars=24,
                          visible=True)
        add_css_class(label, "sd-room-tab-name")
        tab.append(label)

        tab.sd_dot = Gtk.Box(valign=Gtk.Align.CENTER, visible=False, tooltip_text=_("Someone wrote your name"))
        add_css_class(tab.sd_dot, "sd-dot")
        add_css_class(tab.sd_dot, "sd-new")
        tab.append(tab.sd_dot)

        close_button = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER, visible=True,
                                  tooltip_text=_("Leave room"), action_name="sdchat.leave-room",
                                  action_target=GLib.Variant("s", name))
        add_css_class(close_button, "flat")
        add_css_class(close_button, "sd-room-tab-close")
        tab.append(close_button)

        click = Gtk.GestureClick(button=0)
        click.connect("released", self.on_tab_released, tab)
        tab.add_controller(click)
        return tab

    def on_tab_released(self, gesture, _num_press, pos_x, pos_y, tab):

        _kind, name = tab.sd_key
        button = gesture.get_current_button()

        if button == 2:
            # The middle click closes a tab, as in the browsers
            core.chatrooms.remove_room(name)

        elif button == 3:
            self.sidebar.on_row_right_click(gesture, 1, pos_x, pos_y, tab)

        elif button == 1:
            picked = tab.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

            if picked is not None and (isinstance(picked, Gtk.Button) or picked.get_ancestor(Gtk.Button)):
                return

            core.chatrooms.show_room(name)


ROOM_GREETINGS = (
    "Hi everyone! 👋",
    "Hey all, what are you listening to today?",
    "Hello! Happy to be here 👋",
    "Hi all! Any recommendations lately?",
    "Hey everyone, nice to meet you! 🎶"
)


class RoomIntro:
    """D-528 (replaces the card on top of the conversation of D-526): the room's card on top of the people in it,
    in the column on the right: who's there, «Wall» and «Say hello», whom you know among them and its wall.
    Soulseek doesn't keep what was said in a room, so this is what a room you've just joined shows."""

    MAX_WALL_LINES = 3
    MAX_KNOWN = 5

    def __init__(self, room_page):

        self.room_page = room_page
        self.room_name = room_page.room_name
        self._queued = False

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        add_css_class(self.widget, "sd-room-card")

        top = Gtk.Box(spacing=12)
        icon = Gtk.Image(icon_name="sd-chat-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-room-card-icon")
        top.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        name_label = Gtk.Label(label=self.room_name, xalign=0, ellipsize=3)
        add_css_class(name_label, "sd-room-card-name")
        texts.append(name_label)
        self.summary_label = Gtk.Label(xalign=0, wrap=True)
        add_css_class(self.summary_label, "sd-t2")
        texts.append(self.summary_label)
        top.append(texts)
        self.widget.append(top)

        note = Gtk.Label(label=_("Soulseek doesn't keep what was said in a room: you'll see the messages from now "
                                 "on."), xalign=0, wrap=True)
        add_css_class(note, "sd-t2")
        self.widget.append(note)

        buttons = Gtk.Box(spacing=8, homogeneous=True)
        self.buttons = buttons

        for label, callback in ((_("Wall"), self.on_wall), (_("Say hello"), self.on_say_hello)):
            button = Gtk.Button(label=label)
            button.connect("clicked", callback)
            buttons.append(button)

        self.widget.append(buttons)

        self.columns = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.widget.append(self.columns)
        self.widget.connect("map", lambda *_args: self.refresh())

    def queue_refresh(self):

        if self._queued or not self.widget.get_mapped():
            return

        self._queued = True
        GLib.timeout_add(300, self.refresh)

    @staticmethod
    def _column(title, children):

        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        title_label = Gtk.Label(label=title, xalign=0)
        add_css_class(title_label, "sd-chat-person-title")
        column.append(title_label)

        for child in children:
            column.append(child)

        return column

    def _get_known(self, joined_room):
        """[(username, why)] of the people here you follow or have exchanged music with."""

        from pynicotine.gtkgui.sdprofile import _get_database  # pylint: disable=import-outside-toplevel

        database = _get_database()
        exchanged = database.summarize_people() if database is not None else {}
        login_username = core.users.login_username
        known = []

        for username in joined_room.users:
            if username == login_username:
                continue

            num_albums, num_files_up = exchanged.get(username, (0, 0))
            follows = username in core.buddies.users

            if not (follows or num_albums or num_files_up):
                continue

            if follows:
                why = _("You follow them")
            elif num_albums:
                why = ngettext("You downloaded %(num)s album from them", "You downloaded %(num)s albums from them",
                               num_albums) % {"num": humanize(num_albums)}
            else:
                why = ngettext("Has downloaded %s file from you", "Has downloaded %s files from you",
                               num_files_up) % humanize(num_files_up)

            known.append((not follows, -(num_albums + num_files_up), username.lower(), username, why))

        known.sort()
        return [(username, why) for *_order, username, why in known[:self.MAX_KNOWN]]

    def refresh(self):

        self._queued = False
        joined_room = core.chatrooms.joined_rooms.get(self.room_name)

        if joined_room is None or self.widget is None:
            return False

        # «39 users · 32 online · Sharing 11,212,000 files»
        num_users = len(joined_room.users)
        num_online = num_files = 0

        for username in joined_room.users:
            if core.users.statuses.get(username, UserStatus.OFFLINE) != UserStatus.OFFLINE:
                num_online += 1

            watched_user = core.users.watched.get(username)

            if watched_user is not None and watched_user.stats is not None:
                num_files += watched_user.stats.num_files or 0

        parts = [ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)},
                 _("%s online") % humanize(num_online)]

        if num_files:
            parts.append(ngettext("Sharing %s file", "Sharing %s files", num_files) % humanize(num_files))

        # Not «0 users · 0 online» while you aren't in it: why you aren't, and nothing to press
        absence = self.room_page.sd_absence_text(long=True)
        self.summary_label.set_text(absence or " · ".join(parts))
        self.buttons.set_sensitive(absence is None)

        columns = self.columns

        while (child := columns.get_first_child()) is not None:
            columns.remove(child)

        known = self._get_known(joined_room)

        if known:
            rows = []

            for username, why in known:
                row = Gtk.Box(spacing=10)
                row.append(PersonAvatar(username, size="small",
                                        status=core.users.statuses.get(username, UserStatus.OFFLINE)).widget)
                texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
                texts.append(Gtk.Label(label=username, xalign=0, ellipsize=3))
                why_label = Gtk.Label(label=why, xalign=0, ellipsize=3)
                add_css_class(why_label, "sd-t2")
                texts.append(why_label)
                row.append(texts)
                rows.append(row)

            columns.append(self._column(_("Users you know"), rows))

        tickers = [(username, message) for username, message in joined_room.tickers.items() if message.strip()]

        if tickers:
            from pynicotine.gtkgui.widgets.sdavatar import get_colour_index  # pylint: disable=import-outside-toplevel

            lines = []

            for username, message in tickers[-self.MAX_WALL_LINES:]:
                line = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                name_label = Gtk.Label(label=username, xalign=0, ellipsize=3)
                add_css_class(name_label, "sd-bubble-name")
                add_css_class(name_label, f"sd-person-name-colour-{get_colour_index(username)}")
                line.append(name_label)
                text_label = Gtk.Label(label=" ".join(message.split()), xalign=0, wrap=True, lines=2, ellipsize=3)
                add_css_class(text_label, "sd-t2")
                line.append(text_label)
                lines.append(line)

            columns.append(self._column(_("From the room wall"), lines))

        columns.set_visible(bool(known or tickers))
        return False

    def on_wall(self, *_args):
        self.room_page.room_wall_button.popup()

    def on_say_hello(self, *_args):

        message_entry = self.room_page.chatrooms.message_entry
        # D-662: in English, as the message to leechers (D-042): a room gathers people of any language. One of
        # a few, so it doesn't read as a bot; it stays in the field to change it before sending
        message_entry.set_text(random.choice(ROOM_GREETINGS))
        message_entry.grab_focus()
        message_entry.set_position(-1)


# D-530: in a room, someone's Profile and Folders in the column on the right, and «Users · Resources» #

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
MIN_USERS_FOR_ROOM = 5  # D-541: a room of one or two users is practically empty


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
    """D-538, D-541, D-547: rooms with at least MIN_USERS_FOR_ROOM users whose name is in what you share: at least
    half of the words of their name, both when there are two (leaving out «room», «lovers»…) are in the paths of at
    least MIN_FOLDERS_FOR_ROOM of your folders; of names that differ only in capitals, the busiest one.
    rooms: [(users, name, is_private)]. Returns [(name, word, number of folders)], more of your folders first."""

    counts = _OwnShareWords.get()

    if not counts:
        return []

    found = []
    seen = {name.lower() for name in skip}

    # The busiest first: of «Dance» and «dance», only the one with more users stays (D-541)
    for users, room_name, _is_private in sorted(rooms, key=lambda item: -item[0]):
        if users < MIN_USERS_FOR_ROOM or room_name.lower() in seen:
            continue

        seen.add(room_name.lower())

        words = {word for word in _words(room_name) if word not in ROOM_STOP_WORDS and not word.isdigit()}
        matched = [(counts[word], word) for word in words if counts.get(word, 0) >= MIN_FOLDERS_FOR_ROOM]

        if not words or len(matched) * 2 < len(words):
            continue

        if len(words) == 2 and len(matched) < 2:
            # D-547: a name of two words needs both («Hip Hop» and «Trip-Hop» came out only for «hop»)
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


def _resource_icon(icon_name):

    icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
    add_css_class(icon, "sd-chat-intro-icon")
    return icon


class RoomResources:
    """«Resources» of a room: what the wall asks for that you have, the folders shared in the room, and who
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
            sharers.append((values[6], username, values[3]))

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
            content.append(RoomIntro._column(  # pylint: disable=protected-access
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
            content.append(RoomIntro._column(_("Folders shared here"), link_rows))  # pylint: disable=protected-access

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
            content.append(RoomIntro._column(_("Who shares most"), sharer_rows))  # pylint: disable=protected-access

        if not (wall_rows or link_rows or sharer_rows):
            hint = Gtk.Label(label=_("Nothing yet. When someone shares a folder here, or asks on the wall for "
                                     "something you have, you'll see it here."), xalign=0, wrap=True)
            add_css_class(hint, "sd-t2")
            content.append(hint)

        return False


class RoomMemberView:
    """Someone in the room, with «← · their name · Profile | Folders», in the column on the right: you can look
    at what they share and download it while you follow the room."""

    def __init__(self, room_page):

        from pynicotine.gtkgui.sdchatperson import PersonViews  # pylint: disable=import-outside-toplevel

        self.room_page = room_page
        self.window = room_page.window
        self.username = None
        self.mode = "card"
        self._path = None

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True, visible=False)
        add_css_class(self.widget, "sd-room-member")

        top = Gtk.Box(spacing=8)
        add_css_class(top, "sd-room-member-bar")
        back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", valign=Gtk.Align.CENTER,
                                 tooltip_text=_("Back to the room's users"))
        add_css_class(back_button, "sd-back-arrow")  # D-825: the arrow narrows while pressed
        add_css_class(back_button, "flat")
        back_button.connect("clicked", lambda *_args: self.show_mode("card"))
        top.append(back_button)

        self.avatar_holder = Gtk.Box(valign=Gtk.Align.CENTER)
        top.append(self.avatar_holder)
        self.name_label = Gtk.Label(xalign=0, ellipsize=3, hexpand=True)
        add_css_class(self.name_label, "sd-room-card-name")
        top.append(self.name_label)

        bar = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(bar, "sd-segmented")
        self.mode_buttons = {}
        group_button = None

        for mode, title in (("profile", _("Profile")), ("folders", _("Folders"))):
            button = Gtk.ToggleButton(label=title, group=group_button)
            button.connect("toggled", self.on_mode_toggled, mode)
            bar.append(button)
            self.mode_buttons[mode] = button
            group_button = group_button or button

        top.append(bar)
        self.widget.append(top)

        self.person_views = PersonViews(self.window, self)
        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        self.stack.add_named(self.person_views.profile_holder, "profile")
        self.stack.add_named(self.person_views.folders_holder, "folders")
        self.widget.append(self.stack)

        self.widget.connect("map", self.on_map)
        self.widget.connect("unmap", lambda *_args: self.person_views.return_folders())

    def show(self, username, mode="profile", path=None):

        if username != self.username:
            self.person_views.return_folders()
            self.username = username

            while (child := self.avatar_holder.get_first_child()) is not None:
                self.avatar_holder.remove(child)

            self.avatar_holder.append(PersonAvatar(
                username, size="small", status=core.users.statuses.get(username, UserStatus.OFFLINE)).widget)
            self.name_label.set_text(username)

        self.show_mode(mode, path)

    def show_mode(self, mode, path=None):

        if mode == "card":
            # ← and Esc: back to the users of the room
            self.mode = "card"
            self.person_views.return_folders()
            self.room_page.sd_show_room_view(None)
            return

        self.room_page.sd_show_room_view("member")
        button = self.mode_buttons[mode]

        if not button.get_active():
            self._path = path
            button.set_active(True)
            return

        self.mode = mode

        if mode == "profile":
            self.person_views.return_folders()
            self.person_views.take_profile(self.username)
        else:
            self.person_views.take_folders(self.username, path)

        self.stack.set_visible_child_name(mode)

    def on_mode_toggled(self, button, mode):

        if button.get_active() and self.username:
            path, self._path = self._path, None
            self.show_mode(mode, path)

    def on_map(self, *_args):

        if self.mode != "card" and self.username:
            self.show_mode(self.mode)
