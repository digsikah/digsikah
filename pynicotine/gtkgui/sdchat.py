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
# MAQUETA (no ajuntar): «A» = una llista amb xips, «B» = una llista amb grups
import os as _os
ROOMS_VARIANT = _os.environ.get("SD_ROOMS_VARIANT", "")


def _icon_label(icon_name, label):

    content = Gtk.Box(spacing=8, visible=True)
    content.append(Gtk.Image(icon_name=icon_name, visible=True))
    content.append(Gtk.Label(label=label, visible=True))
    return content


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
        self.suggestions = None        # Busy rooms, on the right while you're in none (D-356)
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
                                      ("toggle-mute", self.on_toggle_mute_action)):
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
        # D-668: «Pinned» and «All rooms» over the two groups, when you pinned any
        self.directory_list.set_header_func(self._directory_header)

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
        rooms_side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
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

        if page_id != "userbrowse":
            return

        userbrowses = self.window.userbrowse
        users_view = getattr(self.window, "sd_users", None)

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

        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        add_css_class(column, "sd-social-list")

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

        column.append(self.nav_list)
        column.append(self._section_separator())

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
        return self.social_scrolled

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
        box = Gtk.Box(spacing=12, visible=True)
        avatar = PersonAvatar(username, status=core.users.statuses.get(username, UserStatus.OFFLINE))
        box.append(avatar.widget)
        row.sd_dot = avatar.dot
        row.sd_texts = Gtk.Label(label=username, xalign=0, hexpand=True, ellipsize=3, visible=True)
        box.append(row.sd_texts)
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

    def on_server_disconnect(self, *_args):

        self._room_list_requested = 0
        self._stop_waiting_for_room_list()

        # The list says «open now»: it isn't known while you're not connected, and comes again when you are
        self.server_rooms = []
        self._fill_directory()
        self._fill_suggestions()

    def _fill_directory(self):

        list_box = self.directory_list

        while (row := list_box.get_first_child()) is not None:
            list_box.remove(row)

        # D-668: the rooms you pinned on top, in the order you pinned them, also while the server doesn't list
        # them (nobody in it, or not connected)
        pinned_rooms = config.sections["souldigger"]["pinned_rooms"]
        listed = {room_name: (num_users, is_private) for num_users, room_name, is_private in self.server_rooms}
        pinned = [(listed.get(name, (None, name in core.chatrooms.private_rooms))[0], name,
                   listed.get(name, (None, name in core.chatrooms.private_rooms))[1]) for name in pinned_rooms]
        others = [item for item in self.server_rooms if item[1] not in pinned_rooms]
        reasons, groups, recency = self._mock_reasons(pinned_rooms) if ROOMS_VARIANT else ({}, {}, {})

        if ROOMS_VARIANT == "B":
            order = {"yours": 0, "like": 1, "other": 2}
            items = pinned + others
            items = sorted(items, key=lambda item: (order[groups.get(item[1], "other")],
                                                    -recency.get(item[1], 0) if groups.get(item[1]) != "other" else 0))
        else:
            items = pinned + others

        for index, (num_users, room_name, is_private) in enumerate(items):
            row = Gtk.ListBoxRow(visible=True)
            row.sd_room = (room_name, is_private)
            row.sd_group = ("pinned" if room_name in pinned_rooms else "other") if pinned_rooms else None
            if ROOMS_VARIANT:
                row.sd_group = groups.get(room_name, "other") if ROOMS_VARIANT == "B" else None
                row.sd_mock_group = groups.get(room_name, "other")
                row.sd_index = index
                row.sd_recency = recency.get(room_name, 0)
            row.sd_search = room_name.lower()
            box = Gtk.Box(spacing=8, visible=True)
            box.append(Gtk.Image(icon_name="sd-myshares-symbolic" if is_private else "sd-chat-symbolic",
                                 visible=True))
            if ROOMS_VARIANT == "C":
                self._mock_row_c(row, box, room_name, is_private, num_users, reasons.get(room_name), pinned_rooms)
                list_box.append(row)
                continue
            box.append(Gtk.Label(label=room_name, xalign=0, hexpand=not ROOMS_VARIANT, ellipsize=3, visible=True))
            if ROOMS_VARIANT:
                reason = Gtk.Label(label=reasons.get(room_name, ""), xalign=0, hexpand=True, ellipsize=3,
                                   margin_start=8, visible=True)
                add_css_class(reason, "sd-t2")
                box.append(reason)
            row.sd_joined_tag = Gtk.Label(label=_("You're in"), valign=Gtk.Align.CENTER,
                                          visible=room_name in self.window.chatrooms.pages)
            add_css_class(row.sd_joined_tag, "sd-chat-tag")
            box.append(row.sd_joined_tag)

            if room_name in pinned_rooms:
                pin_icon = Gtk.Image(icon_name="sd-fl-pin-symbolic", tooltip_text=_("Pinned"), visible=True)
                add_css_class(pin_icon, "sd-pin-icon")
                box.append(pin_icon)

            count_label = Gtk.Label(label=humanize(num_users) if num_users is not None else "",
                                    visible=num_users is not None,
                                    tooltip_text=_("%s people") % humanize(num_users or 0))
            add_css_class(count_label, "sd-chat-count")
            box.append(count_label)
            row.set_child(box)
            list_box.append(row)

        if ROOMS_VARIANT:
            self._mock_counts = {key: sum(1 for item in items if key == "all" or groups.get(item[1]) == key)
                                 for key in ("all", "yours", "like")}
            self._mock_update_chips()
            list_box.invalidate_sort()
            if ROOMS_VARIANT == "C" and list_box.get_row_at_index(0) is not None:
                list_box.select_row(list_box.get_row_at_index(0))

        self._update_directory_state()

    def _mock_reasons(self, pinned_rooms):
        from pynicotine.gtkgui.sdprofile import format_when  # pylint: disable=import-outside-toplevel

        reasons, groups, recency = {}, {}, {}
        history = config.sections["souldigger"].get("room_history") or {}

        for room_name in pinned_rooms:
            groups[room_name] = "yours"
            recency[room_name] = 2e10

        for room_name, (moment, _username, _message) in history.items():
            groups[room_name] = "yours"
            recency.setdefault(room_name, moment)
            reasons[room_name] = _("You were there %s") % format_when(moment)

        for room_name in core.chatrooms.joined_rooms:
            groups[room_name] = "yours"
            recency[room_name] = 1e10
            reasons.pop(room_name, None)  # «You're in» already says it

        public_rooms = [item for item in self.server_rooms if not item[2]]
        limit = 5 if ROOMS_VARIANT == "B" else None
        for rank, (room_name, word, num_folders) in enumerate(rooms_like_your_shares(public_rooms, set(groups))[:limit]):
            groups[room_name] = "like"
            recency[room_name] = -rank  # more of your folders first
            reasons[room_name] = ngettext("You have %(num)s folder with “%(word)s”",
                                          "You have %(num)s folders with “%(word)s”",
                                          num_folders) % {"num": humanize(num_folders), "word": word}

        if ROOMS_VARIANT == "B":
            # B: «Your rooms» shows the newest 5; the rest go back to «All the others»
            yours = sorted((name for name, group in groups.items() if group == "yours"), key=lambda n: -recency[n])
            for room_name in yours[6:]:
                groups[room_name] = "other"

        return reasons, groups, recency

    def _mock_row_c(self, row, box, room_name, is_private, num_users, reason, pinned_rooms):
        """C: the two-line row of Discover (name over a grey line), with the room's icon as the avatar."""
        row.sd_reason = reason
        row.sd_num_users = num_users
        box.remove(box.get_first_child())  # the small icon of the one-line row
        icon = Gtk.Image(icon_name="sd-myshares-symbolic" if is_private else "sd-chat-symbolic",
                         valign=Gtk.Align.CENTER, visible=True)
        add_css_class(icon, "sd-room-row-icon")
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                        visible=True)
        top = Gtk.Box(spacing=6, visible=True)
        name = Gtk.Label(label=room_name, xalign=0, hexpand=True, ellipsize=3, visible=True)
        add_css_class(name, "sd-person-name")
        top.append(name)
        row.sd_joined_tag = Gtk.Label(label=_("You're in"), valign=Gtk.Align.CENTER,
                                      visible=room_name in self.window.chatrooms.pages)
        add_css_class(row.sd_joined_tag, "sd-chat-tag")
        top.append(row.sd_joined_tag)
        if room_name in pinned_rooms:
            pin_icon = Gtk.Image(icon_name="sd-fl-pin-symbolic", tooltip_text=_("Pinned"), visible=True)
            add_css_class(pin_icon, "sd-pin-icon")
            top.append(pin_icon)
        texts.append(top)
        users = ngettext("%(num)s user", "%(num)s users", num_users or 0) % {"num": humanize(num_users or 0)}
        line = Gtk.Label(label=" · ".join(part for part in (users, reason) if part), xalign=0, ellipsize=3,
                         visible=True)
        add_css_class(line, "sd-t2")
        texts.append(line)
        box.set_spacing(10)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.append(icon)
        box.append(texts)
        row.set_child(box)

    def _ensure_suggestions_c(self):
        """C: the same layout as Discover: a list of 360 px on the left, the chosen room on the right."""
        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel

        self.suggestions = Gtk.Box(spacing=GAP, hexpand=True, vexpand=True, visible=False, margin_start=GAP,
                                   margin_end=PAGE_MARGIN, margin_bottom=PAGE_MARGIN)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False, visible=True)
        add_css_class(left, "sd-card")
        left.set_size_request(360, -1)
        header = Gtk.Box(spacing=8, visible=True)
        add_css_class(header, "sd-card-header")
        add_css_class(header, "sd-rooms-header")
        title = Gtk.Label(label=_("Rooms"), xalign=0, hexpand=True, visible=True)
        add_css_class(title, "sd-box-title")
        header.append(title)
        self.rooms_header_count = Gtk.Label(visible=False)
        if self.new_room_button.get_parent():
            self.new_room_button.get_parent().remove(self.new_room_button)
        header.append(self.new_room_button)
        left.append(header)
        line = Gtk.Box(can_target=False, visible=True)
        add_css_class(line, "sd-header-line")
        left.append(line)

        chips = Gtk.Box(spacing=8, visible=True, margin_start=16, margin_end=16, margin_top=12, margin_bottom=4)
        self._mock_chips = {}
        group = None
        for key, label in (("all", "Totes"), ("yours", "On has estat"), ("like", "Semblants")):
            content = Gtk.Box(spacing=6, visible=True)
            content.append(Gtk.Label(label=label, visible=True))
            count = Gtk.Label(visible=True)
            add_css_class(count, "sd-t2")
            content.append(count)
            chip = Gtk.ToggleButton(child=content, valign=Gtk.Align.CENTER, active=key == "all", visible=True)
            if key == "like":
                chip.set_tooltip_text(_("Like what you share"))
            add_css_class(chip, "sd-chip")
            add_css_class(chip, "sd-view-chip")
            if group is None:
                group = chip
            else:
                chip.set_group(group)
            chip.connect("toggled", self._on_mock_chip, key)
            chips.append(chip)
            self._mock_chips[key] = (chip, count)
        left.append(chips)

        self.suggestions_content = Gtk.Box(visible=False)
        self.rooms_all_title = Gtk.Label(visible=False)
        self.directory_list.set_sort_func(self._mock_sort)
        self.directory_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.directory_list.set_activate_on_single_click(False)
        self.directory_list.remove_css_class("sd-chat-list")
        add_css_class(self.directory_list, "sd-discover-people")
        self.directory_list.connect("row-selected", self._on_mock_room_selected)
        self.directory_box.set_margin_top(4)
        left.append(Gtk.ScrolledWindow(child=self.directory_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                       vexpand=True, visible=True))
        self.suggestions.append(left)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, visible=True)
        add_css_class(right, "sd-card")
        header = Gtk.Box(spacing=8, visible=True)
        add_css_class(header, "sd-card-header")
        add_css_class(header, "sd-rooms-header")
        self._mock_room_title = Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=True)
        add_css_class(self._mock_room_title, "sd-box-title")
        header.append(self._mock_room_title)
        self._mock_pin = with_icon(Gtk.Button(label=_("Pin to top"), valign=Gtk.Align.CENTER, visible=True),
                                   "sd-fl-pin-symbolic")
        self._mock_pin.connect("clicked", lambda *_a: self._mock_room and self.on_toggle_room_pin_action(
            None, GLib.Variant("s", self._mock_room[0])))
        header.append(self._mock_pin)
        self._mock_join = with_icon(Gtk.Button(label=_("Join"), valign=Gtk.Align.CENTER, visible=True),
                                    "sd-chat-symbolic")
        add_css_class(self._mock_join, "suggested-action")
        self._mock_join.connect("clicked", lambda *_a: self._mock_room and core.chatrooms.show_room(
            self._mock_room[0], is_private=self._mock_room[1]))
        header.append(self._mock_join)
        right.append(header)
        line = Gtk.Box(can_target=False, visible=True)
        add_css_class(line, "sd-header-line")
        right.append(line)

        self._mock_facts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=16,
                                   margin_end=16, margin_top=16, visible=True)
        right.append(self._mock_facts)
        self._mock_state = StateView("sd-chat-symbolic")
        self._mock_state.widget.set_visible(True)
        right.append(self._mock_state.widget)
        self._mock_room = None
        self.suggestions.append(right)
        self._rows_boxes["chatrooms"].append(self.suggestions)

    def _on_mock_room_selected(self, _list_box, row):
        from pynicotine.gtkgui.sdprofile import format_when  # pylint: disable=import-outside-toplevel

        if row is None or not hasattr(row, "sd_room"):
            return
        room_name, is_private = row.sd_room
        self._mock_room = row.sd_room
        self._mock_room_title.set_text(room_name)
        is_in = room_name in self.window.chatrooms.pages
        self._mock_join.set_label(_("Join") if not is_in else "Obre-la")
        pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        self._mock_pin.set_label(_("Unpin") if pinned else _("Pin to top"))
        while (child := self._mock_facts.get_first_child()) is not None:
            self._mock_facts.remove(child)
        lines = []
        if row.sd_num_users is not None:
            lines.append(ngettext("%(num)s user", "%(num)s users", row.sd_num_users)
                         % {"num": humanize(row.sd_num_users)} + " ara")
        if row.sd_reason:
            lines.append(row.sd_reason)
        history = (config.sections["souldigger"].get("room_history") or {}).get(room_name)
        if history and history[1] and history[2]:
            lines.append("L'últim que hi vas veure: %s: %s" % (history[1], history[2]))
        if is_private:
            lines.append("Sala privada: només hi entren els membres.")
        for text in lines:
            label = Gtk.Label(label=text, xalign=0, wrap=True, visible=True)
            add_css_class(label, "sd-t2")
            self._mock_facts.append(label)
        if is_in:
            self._mock_state.show_empty("Ja hi ets", "La conversa és a «Sales on ets», a l'esquerra.")
        else:
            self._mock_state.show_empty(
                "Entra per veure què s'hi diu",
                "Soulseek no diu qui hi ha ni què s'hi ha dit fins que hi entres. Fes doble clic en una sala per "
                "entrar-hi directament.")

    def _mock_update_chips(self):
        for key, (chip, count) in getattr(self, "_mock_chips", {}).items():
            count.set_text(humanize(self._mock_counts.get(key, 0)))

    def _mock_sort(self, row_a, row_b):
        if getattr(self, "_mock_chip", "all") in ("yours", "like") and not self._filter_text:
            return (row_b.sd_recency > row_a.sd_recency) - (row_b.sd_recency < row_a.sd_recency)
        return (row_a.sd_index > row_b.sd_index) - (row_a.sd_index < row_b.sd_index)

    def _on_mock_chip(self, chip, key):
        if chip.get_active():
            self._mock_chip = key
            self.directory_list.invalidate_sort()
            self._update_directory_state()
            if ROOMS_VARIANT == "C":
                row = self.directory_list.get_first_child()
                while row is not None and not (row.get_child_visible() and self._directory_filter(row)):
                    row = row.get_next_sibling()
                if row is not None:
                    self.directory_list.select_row(row)

    def _directory_header(self, row, before):

        group = getattr(row, "sd_group", None)

        if ROOMS_VARIANT == "B" and self._filter_text:
            group = None

        if group is None or group == getattr(before, "sd_group", None):
            if row.get_header() is not None:
                row.set_header(None)
            return

        if ROOMS_VARIANT == "B":
            label = {"yours": _("Your rooms"), "like": _("Like what you share"), "other": "Totes les altres"}[group]
        else:
            label = _("Pinned") if group == "pinned" else _("All Rooms")
        header = Gtk.Label(label=label, xalign=0, visible=True)
        add_css_class(header, "sd-chat-group")
        row.set_header(header)

    def on_directory_row_menu(self, controller, _num_press, x, y):

        row = self.directory_list.get_row_at_y(int(y))

        if row is None or not hasattr(row, "sd_room"):
            return

        controller.set_state(Gtk.EventSequenceState.CLAIMED)
        room_name = row.sd_room[0]
        menu = Gio.Menu()
        is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        item = Gio.MenuItem.new(_("Unpin") if is_pinned else _("Pin to top"), None)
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
        # D-755: the field at the top of Social filters the rooms too (there's no second field for them)
        if ROOMS_VARIANT in ("A", "C") and not self._filter_text:
            chip = getattr(self, "_mock_chip", "all")
            if chip != "all" and getattr(row, "sd_mock_group", None) != chip:
                return False
        return not self._filter_text or self._filter_text in row.sd_search

    def _update_directory_state(self):

        self.directory_list.invalidate_filter()
        joined = self.window.chatrooms.pages
        filter_text = self._filter_text

        if getattr(self, "suggestions_content", None) is not None:
            # D-755: while you look for a room by name, only the list of every room, as a search does
            self.suggestions_content.set_visible(not filter_text and not ROOMS_VARIANT)
            # then the title takes the 16 px that the tiles' padding gave it (D-624)
            self.rooms_all_title.set_margin_top(16 if filter_text else 0)
            if ROOMS_VARIANT:
                self.rooms_all_title.set_visible(False)
                self.directory_list.invalidate_headers()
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

        while row is not None:
            if hasattr(row, "sd_joined_tag"):
                row.sd_joined_tag.set_visible(row.sd_room[0] in joined
                                              and row.sd_room[0] not in core.chatrooms.sd_revoked_rooms)

            row = row.get_next_sibling()

        is_waiting = failed = False

        if not self.server_rooms and core.users.login_status != UserStatus.OFFLINE and self._room_list_since is None:
            # Connected before this list was built: the list is on its way
            self._wait_for_room_list(update=False)

        if not self.server_rooms and core.users.login_status == UserStatus.OFFLINE:
            hint = _("The list of rooms shows up when you're connected.")
        elif not self.server_rooms and self._is_waiting_for_room_list():
            hint = _("Getting the list of rooms…")
            is_waiting = True
        elif not self.server_rooms:
            hint = _("The server didn't send the list of rooms.")
            failed = True
        elif not num_shown and filter_text:
            hint = _("There's no room with that name. Press Enter to create “%s”.") % (
                self.search_entry.get_text().strip())
        else:
            hint = ""

        self.directory_hint.set_text(hint)
        self.directory_hint_box.set_visible(bool(hint))
        self.directory_spinner.set_visible(is_waiting)
        self.directory_spinner.set_spinning(is_waiting)
        self.directory_retry.set_visible(failed)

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
        """D-538 (replaces the centred box of D-356/D-515): while you're in no room, the box takes the whole
        width beside the list, 12 px from it (D-519), with your rooms, rooms like what you share and the
        busiest ones."""

        if self.suggestions is not None:
            return

        if ROOMS_VARIANT == "C":
            self._ensure_suggestions_c()
            return

        self.suggestions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=False,
                                   margin_start=GAP, margin_end=PAGE_MARGIN, margin_bottom=PAGE_MARGIN)
        add_css_class(self.suggestions, "sd-card")
        add_css_class(self.suggestions, "sd-room-suggestions")

        # D-748: «Rooms · 1,240 open now», the field to find one and «New room», in a 48 px header (D-716)
        header = Gtk.Box(spacing=8, visible=True)
        add_css_class(header, "sd-card-header")
        add_css_class(header, "sd-rooms-header")
        title = Gtk.Label(label=_("Rooms"), xalign=0, visible=True)
        add_css_class(title, "sd-box-title")  # D-751: the title of a box, as everywhere
        header.append(title)
        self.rooms_header_count = Gtk.Label(xalign=0, hexpand=True, visible=True)
        add_css_class(self.rooms_header_count, "sd-t2")
        header.append(self.rooms_header_count)
        # D-755 (Víctor's card «Un sol camp, el de dalt»): no field of its own; the one at the top of Social finds
        # the rooms while this directory is open
        self.new_room_button.get_parent().remove(self.new_room_button) if self.new_room_button.get_parent() else None
        header.append(self.new_room_button)
        if ROOMS_VARIANT == "A":
            self.rooms_header_count.set_visible(False)
            separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER,
                                      margin_start=4)
            add_css_class(separator, "sd-bar-sep")
            chips = Gtk.Box(spacing=8, hexpand=True, valign=Gtk.Align.CENTER, visible=True)
            chips.append(separator)
            self._mock_chips = {}
            group = None
            for key, label in (("all", "Totes"), ("yours", _("Your rooms")), ("like", _("Like what you share"))):
                content = Gtk.Box(spacing=6, visible=True)
                content.append(Gtk.Label(label=label, visible=True))
                count = Gtk.Label(visible=True)
                add_css_class(count, "sd-t2")
                content.append(count)
                chip = Gtk.ToggleButton(child=content, valign=Gtk.Align.CENTER, active=key == "all", visible=True)
                add_css_class(chip, "sd-chip")
                add_css_class(chip, "sd-view-chip")
                if group is None:
                    group = chip
                else:
                    chip.set_group(group)
                chip.connect("toggled", self._on_mock_chip, key)
                chips.append(chip)
                self._mock_chips[key] = (chip, count)
            header.insert_child_after(chips, self.rooms_header_count)
        if ROOMS_VARIANT:
            self.new_room_button.set_margin_top(0)  # centred in the 48 px header, as the chips
        header_holder = shrinkable(header)
        header_holder.set_vexpand(False)    # the field mustn't make the header take the card's free height
        self.suggestions.append(header_holder)
        header_line = Gtk.Box(can_target=False, visible=True)
        add_css_class(header_line, "sd-header-line")
        self.suggestions.append(header_line)

        self.suggestions_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, visible=True)
        add_css_class(self.suggestions_content, "sd-room-directory")
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, visible=True)
        body.append(self.suggestions_content)

        # Every room of the server, under the tiles, filtered by the field above (D-356)
        all_title = Gtk.Label(label=_("All Rooms"), xalign=0, visible=True)
        add_css_class(all_title, "sd-body-strong")
        add_css_class(all_title, "sd-rooms-all-title")
        body.append(all_title)
        self.rooms_all_title = all_title
        body.append(self.directory_box)
        if ROOMS_VARIANT:
            self.suggestions_content.set_visible(False)
            all_title.set_visible(False)
            body.set_spacing(0)
            body.set_margin_top(4)
            body.set_margin_bottom(4)
            self.directory_list.set_sort_func(self._mock_sort)
        self.suggestions.append(Gtk.ScrolledWindow(child=body, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                   vexpand=True, visible=True))
        self._rows_boxes["chatrooms"].append(self.suggestions)
        self._fill_suggestions()

    @staticmethod
    def _room_tile(room_name, subtitle, detail=None):

        tile = Gtk.Box(spacing=12, visible=True)
        add_css_class(tile, "sd-room-resource")
        tile.set_size_request(ROOM_TILE_WIDTH, -1)

        icon = Gtk.Image(icon_name="sd-chat-symbolic", valign=Gtk.Align.CENTER, visible=True)
        add_css_class(icon, "sd-room-card-icon")
        tile.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                        visible=True)
        name_label = Gtk.Label(label=room_name, xalign=0, ellipsize=3, visible=True)
        add_css_class(name_label, "sd-bubble-transfer-title")
        texts.append(name_label)

        for text in (subtitle, detail):
            if text:
                label = Gtk.Label(label=text, xalign=0, ellipsize=3, visible=True, tooltip_text=text)
                add_css_class(label, "sd-t2")
                texts.append(label)

        tile.append(texts)

        button = Gtk.Button(label=_("Join"), valign=Gtk.Align.CENTER, visible=True,
                            tooltip_text=_("Join the room"))
        button.connect("clicked", ChatSidebar.on_suggestion_clicked, room_name)
        tile.append(button)
        return tile

    @staticmethod
    def _tiles(title, tiles):

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=True)
        # D-547: a group title above tiles is Body Strong (14 px semibold, D-531), above the room names
        title_label = Gtk.Label(label=title, xalign=0, visible=True)
        add_css_class(title_label, "sd-body-strong")
        section.append(title_label)

        flow_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1,
                               max_children_per_line=3, column_spacing=12, row_spacing=12, visible=True)

        for tile in tiles:
            flow_box.append(tile)

            # Tiles aren't chosen as rows: only their «Join» button does something
            child = tile.get_parent()
            child.set_focusable(False)
            add_css_class(child, "sd-room-tile-child")

        section.append(flow_box)
        return section

    def _fill_suggestions(self):

        if self.suggestions is None:
            return

        from pynicotine.gtkgui.sdprofile import format_when  # pylint: disable=import-outside-toplevel

        content = self.suggestions_content

        while (child := content.get_first_child()) is not None:
            content.remove(child)

        public_rooms = [item for item in self.server_rooms if not item[2]]
        num_users = {name: users for users, name, _is_private in self.server_rooms}

        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, visible=True)
        # D-748: «Rooms» on the header of the box already says it
        subtitle = Gtk.Label(xalign=0, wrap=True, visible=True)
        add_css_class(subtitle, "sd-t2")
        header.append(subtitle)
        content.append(header)

        # D-547: «N rooms open now» is already said by «Explore rooms» on top
        if core.users.login_status == UserStatus.OFFLINE:
            # The list on the left is empty until you connect: don't send people there (D-571)
            if config.sections["souldigger"].get("room_history"):
                subtitle.set_text(_("The rooms open now show up when you're connected. You can already pick one "
                                    "of yours: you'll be in as soon as you connect."))
            else:
                subtitle.set_text(_("The rooms open now show up when you're connected."))
            subtitle.set_visible(True)
        else:
            subtitle.set_text(_("Pick one from the list below, or create your own with “New room”."))
            subtitle.set_visible(not public_rooms)

        def users_text(room_name):
            users = num_users.get(room_name)

            if users is None:
                return None

            return ngettext("%(num)s user", "%(num)s users", users) % {"num": humanize(users)}

        shown = set(core.chatrooms.joined_rooms)  # D-751: the rooms you are in are on the left, not here

        # Your rooms: most people go back to the same two or three
        history = config.sections["souldigger"].get("room_history") or {}
        tiles = []

        for room_name, (moment, username, message) in sorted(history.items(), key=lambda item: -item[1][0]):
            if len(tiles) >= MAX_ROOM_TILES:
                break

            if room_name in core.chatrooms.joined_rooms:
                # D-751: a room you're in is already on the left («Rooms you're in»), not here with «Join»
                shown.add(room_name)
                continue

            parts = [part for part in (users_text(room_name), _("You were there %s") % format_when(moment)) if part]
            detail = f"{username}: {message}" if username and message else None
            tiles.append(self._room_tile(room_name, " · ".join(parts), detail))
            shown.add(room_name)

        if tiles:
            content.append(self._tiles(_("Your rooms"), tiles))

        # Rooms whose name is in what you share: «Jazz» if you have folders with jazz
        tiles = []

        for room_name, word, num_folders in rooms_like_your_shares(public_rooms, shown)[:MAX_ROOM_TILES]:
            detail = ngettext("You have %(num)s folder with “%(word)s”", "You have %(num)s folders with “%(word)s”",
                              num_folders) % {"num": humanize(num_folders), "word": word}
            tiles.append(self._room_tile(room_name, users_text(room_name), detail))
            shown.add(room_name)

        if tiles:
            content.append(self._tiles(_("Like what you share"), tiles))

        tiles = [self._room_tile(room_name, users_text(room_name))
                 for _users, room_name, _is_private in public_rooms if room_name not in shown][:MAX_BUSY_TILES]

        if tiles:
            content.append(self._tiles(_("Busiest right now"), tiles))

    @staticmethod
    def on_suggestion_clicked(_button, room_name):
        core.chatrooms.show_room(room_name)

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

        if self.suggestions is not None and getattr(self, "rooms_header_count", None) is not None:
            num_rooms = len(self.server_rooms)
            self.rooms_header_count.set_text(
                "· " + ngettext("%(num)s room open now", "%(num)s rooms open now", num_rooms) % {
                    "num": humanize(num_rooms)} if num_rooms else "")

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
        elif filter_text and self.rooms_directory_shown and self.active_page_id == "chatrooms":
            # D-755: with the rooms open, Return enters a room (the directory says so), not a conversation
            hint = _("No conversation with that name.")
        elif filter_text:
            hint = _("No conversation with that name. Press Enter to write to “%s”.") % (
                self.search_entry.get_text().strip())
        elif list_filter == "unread":
            hint = _("You've read everything.")
        elif list_filter == "following":
            hint = _("You have no conversations with the people you follow.")
        else:
            hint = _("No conversations yet. Write to someone with “New message”.")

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
                text = humanize(num_users) if num_users else ""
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

        if last_message is None or not hasattr(row, "sd_preview_label"):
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

        row.sd_preview_label.set_text(message)
        row.sd_preview_label.set_tooltip_text(message if len(message) > 40 else None)
        row.sd_preview_label.set_visible(bool(message))

        when = ""

        if moment is not None:
            if time.localtime(moment)[:3] == time.localtime()[:3]:
                when = time.strftime("%H:%M", time.localtime(moment))
            else:
                when = ChatView.sd_day_text(moment)

        row.sd_time_label.set_text(when)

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
                item = Gio.MenuItem.new(_("Unpin") if is_pinned else _("Pin to top"), None)
                item.set_action_and_target_value("sdchat.toggle-pin", GLib.Variant("s", name))
                close_section.append_item(item)
                item = Gio.MenuItem.new(_("Archive conversation"), None)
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

    def on_search_activate(self, entry):
        """Opens the conversation with the name in the field, or their profile (D-750)."""

        text = entry.get_text().strip()

        if not text:
            return

        if self.rooms_directory_shown and self.active_page_id == "chatrooms":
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
        is_muted = room_name in config.sections["souldigger"]["muted_rooms"]
        item = Gio.MenuItem.new(_("Unmute room") if is_muted else _("Mute room"), None)
        item.set_action_and_target_value("sdchat.toggle-mute", target)
        menu.append_item(item)

        # D-668: pinned rooms are on top of the list of rooms and always joined at startup
        is_pinned = room_name in config.sections["souldigger"]["pinned_rooms"]
        item = Gio.MenuItem.new(_("Unpin") if is_pinned else _("Pin to top"), None)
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
    half of the words of their name, both when there are two (leaving out «room», «lovers»…) are in the paths of at least
    MIN_FOLDERS_FOR_ROOM of your folders; of names that differ only in capitals, the busiest one.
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
