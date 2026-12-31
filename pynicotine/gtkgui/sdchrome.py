# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The frame of the main window.

- Title bar: logo, "Digsikah", "BETA" and the window buttons.
- A row of top tabs that group Nicotine+'s pages: Search, Transfers (Downloads and Uploads), Social (Users,
Private Chat and Chat Rooms) and Shared folders.
- At the end of the row: the downloads folder, the bell, Settings and your account.
- Each page keeps its own toolbar under the row; pages that share a tab get a switcher at the start of it
("Downloads 7 | Uploads 6").

Nicotine+'s notebook stays underneath, without its own tabs, so that everything that changes pages (notifications,
shortcuts, links) keeps working."""

import os
import sys
import time

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.sdidle import on_new_width
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.transfers import TransferStatus
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdcommon import is_collection_shown
from pynicotine.gtkgui.sdlayout import animated_icon
from pynicotine.gtkgui.sdlayout import with_shortcut
from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets.iconnotebook import IconNotebook
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdownpicture import refresh_own_pictures
from pynicotine.gtkgui.widgets.sdownpicture import round_picture
from pynicotine.gtkgui.widgets.sdownpicture import show_own_picture
from pynicotine.gtkgui.widgets.sdpagestack import PageStack
from pynicotine.gtkgui.widgets.sdpageturn import PageTurn
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.sdslide import SlidingLine
from pynicotine.gtkgui.widgets.sdslide import widget_rect
from pynicotine.gtkgui.widgets.sdwindowhandle import keep_window_menu_off
from pynicotine.gtkgui.widgets.theme import add_colors_listener
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import is_dark_mode
from pynicotine.gtkgui.widgets.theme import set_dark_mode
from pynicotine.gtkgui.widgets.theme import windows_accelerator_text
from pynicotine.utils import humanize
from pynicotine.utils import open_folder_path

# The turn of the gear in style_souldigger.css (600 ms) and a few frames more, so that it isn't cut
GEAR_MS = 650

COLLECTION = "collection"


def migrate_social_config():
    """Chat and Users are one tab, Social. A tab order and start screen saved with the two separate keep working:
    Social takes the place of whichever of the two came first."""

    section = config.sections["souldigger"]
    order = []

    for group_id in section.get("tab_order") or []:
        if group_id in {"chat", "users"}:
            group_id = "social"

        if group_id not in order:
            order.append(group_id)

    if order:
        section["tab_order"] = order

    if section.get("start_page") in {"chat", "users", "browse"}:
        section["start_page"] = "social"


class SouldiggerChrome:

    GROUPS = (
        # group id, label, icon, page ids, sub-labels
        ("search", _("Search"), "sd-search-symbolic", ("search",), ()),
        ("transfers", _("Transfers"), "sd-transfers-symbolic", ("downloads", "uploads"),
         (_("Downloads"), _("Uploads"))),
        # Chat and Users are one section, Social: one list on the left (the people you follow, Discover, rooms, your
        # conversations and the rooms you're in) and what you choose on the right
        ("social", _("Social"), "sd-users-symbolic", ("private", "chatrooms", "userbrowse"), ()),
        ("myshares", _("My shares"), "sd-shared-folder-symbolic", ("myshares",), ()),
        # A page of yours, not of the notebook: it shows over the sections, with their bar (see update_section_bars)
        (COLLECTION, _("Your collection"), "sd-fl-music-note-2-symbolic", (), ())
    )
    # Nicotine+'s Interests and old Users pages are covered by Social
    HIDDEN_PAGES = ("interests", "userinfo", "userlist")

    # With Ctrl, in the page to sign in: writing in its fields, and quitting
    SIGN_IN_KEYS = {Gdk.KEY_a, Gdk.KEY_c, Gdk.KEY_v, Gdk.KEY_x, Gdk.KEY_z, Gdk.KEY_y, Gdk.KEY_q, Gdk.KEY_Left,
                    Gdk.KEY_Right, Gdk.KEY_BackSpace, Gdk.KEY_Delete, Gdk.KEY_Insert, Gdk.KEY_Home, Gdk.KEY_End,
                    Gdk.KEY_Tab, Gdk.KEY_Control_L, Gdk.KEY_Control_R, Gdk.KEY_Shift_L, Gdk.KEY_Shift_R}

    def __init__(self, window):

        self.window = window
        self.snap_layouts = None
        sdlayout.hide_tooltips_under_open_menus()
        self.group_buttons = {}
        self.group_badges = {}
        self._divider_position = None  # of the divider with the focus, when it got it
        self.group_dots = {}
        self.group_labels = {}
        self.is_compact = None
        self.group_of_page = {}
        self.last_page_of_group = {}
        self.sub_buttons = {}   # page_id: {page_id: (button, count label)}
        self.current_page_id = None
        self.status_link_buttons = []  # the pieces of the status bar that open a section
        self._updating = False
        self.me_menu = self.me_button = self.me_initial = self.me_dot = None  # your profile icon
        self.status_popover = None  # the menu of "● Connected" in the status bar
        self.me_header = self.me_header_initial = self.me_header_name = None  # the account card
        self.me_header_avatar = None  # grows as the menu opens
        self.me_picture = self.me_header_picture = None  # your picture, round
        self.me_header_dot = self.me_nobody_icon = None

        self._status_bar_place = (None, None)  # its box and what is under it, while it's in Your collection
        self.collection_state = None  # how you left Your collection, as the other sections remember it

        for group_id, _label, _icon, page_ids, _sub_labels in self.GROUPS:
            if page_ids:
                self.last_page_of_group[group_id] = page_ids[0]

            for page_id in page_ids:
                self.group_of_page[page_id] = group_id

        migrate_social_config()

        # Social opens where you were last
        if config.sections["souldigger"].get("chat_side") in {"private", "chatrooms", "userbrowse"}:
            self.last_page_of_group["social"] = config.sections["souldigger"]["chat_side"]

        self._create_header_bar()
        self._create_tab_row()
        on_every_frame(self.window.widget, self._on_window_tick)
        on_new_width(self.window.widget, self._on_window_tick)
        self._align_toolbars()
        self._create_sub_switchers()
        self._arrange_status_bar()
        self._arrange_empty_states()

        # The small player, above the status bar
        from pynicotine.gtkgui import sdflaccheck
        from pynicotine.gtkgui import sdspectrogramview
        from pynicotine.gtkgui.sdplayer import MiniPlayer
        window.sd_player = MiniPlayer(window, self.status_bar)
        sdspectrogramview.install(window.application)
        sdflaccheck.install()

        # "Copied", "3 files added to Downloads"... after a click that changes nothing else on the screen
        from pynicotine.gtkgui.widgets.sdnote import Note
        self.note = Note(self.status_bar, window.sd_player.player_bar)

        # Ctrl+Shift+P: type what you want to do. Created the first time
        from pynicotine.gtkgui.widgets.accelerator import Accelerator
        self.command_palette = None
        Accelerator("<Primary><Shift>p", window.widget, self.on_command_palette)

        from pynicotine.gtkgui.sdchat import ChatSidebar
        self.chat_sidebar = ChatSidebar(window)

        # Users: following list and the person's card, instead of Nicotine+'s buddy list and profiles
        from pynicotine.gtkgui.sdusers import UsersView
        window.sd_users = UsersView(window)
        window.sd_users.install(window.userbrowse)

        window.notebook.widget.set_show_tabs(False)
        # 8 px more space on both sides of every page, so their 12 px margins become 20; the tab row and the status bar
        # follow in the CSS
        from pynicotine.gtkgui.sdlayout import NOTEBOOK_MARGIN  # pylint: disable=import-outside-toplevel
        window.notebook.widget.set_margin_start(NOTEBOOK_MARGIN)
        window.notebook.widget.set_margin_end(NOTEBOOK_MARGIN)

        # Nothing more at the bottom: the pages' own 12 px, as many as the window leaves under the tabs
        self._create_offline_banner()

        # 12 px in the whole main window. Without it, buttons, fields, drop-downs and trees take the 14 px of the
        # dialogs (about 15 px on Windows at 125 %)
        add_css_class(window.widget, "sd-main")

        for page_id in self.HIDDEN_PAGES:
            tab = window.tabs.get(page_id)

            if tab is not None:
                tab.page.set_visible(False)

        # Followed people are in Social › Users
        config.sections["ui"]["buddylistinchatrooms"] = "tab"

        self._timer_id = GLib.timeout_add_seconds(1, self.update_counts)

    # Not connected #

    def _create_offline_banner(self):
        """A discreet grey strip at the top of every section while you're not connected, with "Connect", and
        "Reconnecting…" while it tries."""

        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import EDGE  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import GAP  # pylint: disable=import-outside-toplevel

        # Without an account yet, nothing is connecting
        self.offline_connecting = bool(config.sections["server"]["auto_connect_startup"]) and not config.need_config()
        self.offline_timer_id = None
        self.is_relogged = False  # Your account was opened somewhere else

        self.offline_banner = banner = Gtk.Box(spacing=12, visible=False, margin_start=EDGE, margin_end=EDGE,
                                               margin_bottom=GAP)
        add_css_class(banner, "sd-offline-banner")
        self.offline_icon = Gtk.Image(icon_name="sd-globe-symbolic", valign=Gtk.Align.CENTER)
        self.offline_spinner = Spinner(valign=Gtk.Align.CENTER, visible=False)
        self.offline_label = Gtk.Label(xalign=0, wrap=True, hexpand=True, valign=Gtk.Align.CENTER)
        self.offline_button = Gtk.Button(label=_("Connect"), valign=Gtk.Align.CENTER)
        self.offline_button.connect("clicked", self.on_offline_connect)

        tie_label_words(self.offline_label)

        for widget in (self.offline_icon, self.offline_spinner, self.offline_label, self.offline_button):
            banner.append(widget)

        notebook = self.window.notebook.widget
        notebook.get_parent().insert_child_after(banner, notebook.get_prev_sibling())

        for event_name in ("server-login", "server-disconnect", "server-reconnect"):
            events.connect(event_name, self.update_offline_banner)

        # The strip also says when another program uses the port
        events.connect("sd-listen-port", self.on_listen_port)
        self.port_notice_dismissed = None

        self.update_offline_banner()

    def on_listen_port(self, wanted_port, actual_port, is_taken_at_home=False):

        from pynicotine import sdport  # pylint: disable=import-outside-toplevel

        sdport.on_listen_port(wanted_port, actual_port, is_taken_at_home)

        if actual_port is None:
            # It won't connect by itself: "Connect" instead of "Reconnecting…" forever
            self.offline_connecting = False

        self.update_offline_banner()

    def start_connecting(self):
        """The first-run assistant signs in."""

        self.offline_connecting = True
        self.update_offline_banner()

    def on_offline_connect(self, *_args):

        from pynicotine import sdport  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

        if core.users is not None and core.users.login_status != UserStatus.OFFLINE:
            # Connected: the button only closes the note about the port
            self.port_notice_dismissed = sdport.get_problem()
            self.update_offline_banner()
            return

        if config.need_config():
            # Opens the assistant, to sign in or create the account
            self.window.application.lookup_action("connect").activate()
            return

        self.offline_connecting = True
        self.update_offline_banner()
        self.window.application.lookup_action("connect").activate()

        # If it doesn't manage to connect, "Connect" comes back
        if self.offline_timer_id is not None:
            GLib.source_remove(self.offline_timer_id)

        self.offline_timer_id = GLib.timeout_add_seconds(20, self._on_offline_timeout)

    def _on_offline_timeout(self):

        self.offline_timer_id = None
        self.offline_connecting = False
        self.update_offline_banner()
        return False

    def update_offline_banner(self, msg=None):

        from pynicotine.slskmessages import ServerDisconnect  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import ServerReconnect  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

        if isinstance(msg, ServerDisconnect):
            # Dropped by itself: it tries again on its own. You disconnected: it waits for you
            self.is_relogged = self.is_relogged or msg.is_relogged
            self.offline_connecting = not msg.manual_disconnect and not msg.is_relogged

        elif isinstance(msg, ServerReconnect):
            self.offline_connecting = True

        from pynicotine import sdport  # pylint: disable=import-outside-toplevel

        is_offline = core.users is None or core.users.login_status == UserStatus.OFFLINE

        if not is_offline:
            self.is_relogged = False

        connecting = is_offline and self.offline_connecting
        port_problem = sdport.get_problem()
        show_port_note = (not is_offline and port_problem is not None and port_problem[0] in {"moved", "taken"}
                          and port_problem != self.port_notice_dismissed)

        self.offline_banner.set_visible(is_offline or show_port_note)
        self.offline_icon.set_visible(not connecting)
        self.offline_spinner.set_visible(connecting)
        self.offline_spinner.set_spinning(connecting)
        self.offline_button.set_visible(not connecting)
        needs_account = is_offline and config.need_config()

        if show_port_note:
            self.offline_button.set_label(_("Got it"))
        else:
            self.offline_button.set_label(_("Sign in") if needs_account else _("Connect"))

        if show_port_note and port_problem[0] == "taken":
            self.offline_label.set_text(
                _("Another computer on your network is using port %(port)s, so Digsikah now uses port %(new_port)s. "
                  "You don't need to do anything.") % {"port": port_problem[1], "new_port": port_problem[2]})

        elif show_port_note:
            self.offline_label.set_text(
                _("Another program (such as SoulseekQt or Nicotine+) is using port %(port)s, so Digsikah "
                  "connected through port %(new_port)s.") % {"port": port_problem[1], "new_port": port_problem[2]})

        elif connecting:
            self.offline_label.set_text(_("Reconnecting…"))

        elif needs_account:
            self.offline_label.set_text(
                _("You're signed out. To search and download, sign in.") if config.sections["server"]["login"]
                else _("You haven't signed in yet. To search and download, sign in or create your Soulseek account."))

        elif self.is_relogged:
            self.offline_label.set_text(
                _("Your account was opened somewhere else, and Soulseek only allows one at a time. If it wasn't you, "
                  "connect and change your password."))

        elif port_problem is not None and port_problem[0] == "busy":
            self.offline_label.set_text(
                _("Another program (such as SoulseekQt or Nicotine+) is using port %s. Close it and connect, "
                  "or choose another port in Settings › Connection.") % port_problem[1])

        else:
            self.offline_label.set_text(
                _("You're not connected. Searches, chats and transfers will continue when you connect."))

        if is_offline:
            # The status bar says the same as the strip: "Reconnecting…" while it tries, not "Disconnected"
            self.window.user_status_label.set_text(_("Reconnecting…") if connecting else _("Disconnected"))

        # Who's online isn't known while you're not connected: the chats say what the strip says
        self._update_connection_texts()

    def _update_connection_texts(self):

        private_chats = getattr(self.window, "privatechat", None)
        chatrooms = getattr(self.window, "chatrooms", None)

        for page in getattr(private_chats, "pages", {}).values():
            page.update_sd_status()

        for page in getattr(chatrooms, "pages", {}).values():
            if hasattr(page, "update_user_count"):
                page.update_user_count()

    def destroy(self):

        if getattr(self, "offline_timer_id", None) is not None:
            GLib.source_remove(self.offline_timer_id)
            self.offline_timer_id = None

        if getattr(self.window, "sd_player", None) is not None:
            self.window.sd_player.destroy()

        if self.sign_in_page is not None:
            self.sign_in_page.destroy()

        if getattr(self, "copied_toast", None) is not None:
            self.copied_toast.destroy()

        if getattr(self, "command_palette", None) is not None:
            self.command_palette.destroy()

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    # Title bar #

    def _create_header_bar(self):

        self.header_bar = Gtk.HeaderBar(show_title_buttons=True)
        self.header_bar.set_title_widget(Gtk.Box())
        add_css_class(self.header_bar, "sd-titlebar")

        brand = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
        logo = Gtk.Image(icon_name="sd-logo-symbolic")
        add_css_class(logo, "sd-logo")
        name_label = Gtk.Label(label="Digsikah")
        add_css_class(name_label, "sd-brand")
        beta_label = Gtk.Label(label="BETA", valign=Gtk.Align.CENTER)
        add_css_class(beta_label, "sd-beta")

        for widget in (logo, name_label, beta_label):
            brand.append(widget)

        # Back from Settings, as Windows 11 apps do when Settings is inside the window. Always there, greyed out until
        # there's somewhere to go back to, so the logo and the name next to it never move
        self.back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", valign=Gtk.Align.CENTER,
                                      tooltip_text=_("Back"), visible=True, sensitive=False)
        add_css_class(self.back_button, "sd-back-arrow")  # the arrow narrows while pressed
        add_css_class(self.back_button, "sd-titlebar-back")
        self.back_button.connect("clicked", lambda *_args: self.go_back())
        # Asked for when it shows: Settings, Help and your profile go back inside first, which changes as you use them
        self.back_button.connect("query-tooltip", self._on_back_tooltip)
        self.header_bar.pack_start(self.back_button)
        keep_window_menu_off(self.header_bar, self.back_button)

        # One way back for the whole program. Each jump from one place to another (a profile from the chat, someone's
        # folders from Search, a transfer from the bell…) is remembered; the back button in the title bar, Alt+Left
        # and the mouse's back button go back to where you were. Esc only closes what is open on top. Choosing
        # a section in the tab bar yourself starts again, as nothing is "behind" it.
        # A place is a section of the tab bar with its tab, its view and, in a narrow Social, if it was the list or who
        # was chosen in it (("main", page, tab, state, narrow_part)), or what takes the
        # place of the content, Settings, Help and your profile, with its section, topic or page (("overlay", name,
        # state)). Settings › Privacy › "Your profile" and back is Settings › Privacy again, not the section that was
        # under Settings
        self.back_stack = []
        self.forward_stack = []  # Alt+Right and the mouse's forward button undo a back
        self._current_main_page = None
        self._navigating_by_tab = False
        self._replacing_page = False
        self._going_back = False
        self._left_overlay = False  # in the middle of a jump out of Settings, Help or your profile
        self.overlay_places = {}  # name of show_settings(): (label, get its state, show it again with a state)
        self._install_back_shortcuts()
        self.header_bar.pack_start(brand)
        self._create_page_turn()
        self._going_forward = False
        self.content_stack = None
        self.overlay_box = None
        self.settings_escape_handlers = {}  # and its own Esc, for when the focus is out of the page
        self.settings_search_handlers = {}  # its Ctrl+F: puts the cursor in its field, and returns whether it has one
        self.settings_back_handlers = {}  # name of a page shown with show_settings(): its own "back"
        self.settings_back_texts = {}  # and what the back button says of it, None if back leaves the page

    # Settings in the main window (B-Config) #

    def show_settings(self, settings_widget, name="settings"):
        """Settings and Help take the place of the content, with a back button in the title bar."""

        if self.content_stack is None:
            main_content = self._get_content()
            self._set_content(None)

            # Not homogeneous, so the section underneath doesn't set the minimum width of Settings or Help, nor they the
            # section's
            self.content_stack = PageStack(hhomogeneous=False)
            self.content_stack.add_named(main_content, "main")
            self.content_stack.set_vexpand(True)
            self.content_stack.connect("notify::visible-child", self.update_section_bars)

            # The page over the sections, and under it the small player
            self.overlay_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.overlay_box.append(self.content_stack)
            self._set_content(self.overlay_box)

        if self.content_stack.get_child_by_name(name) is None:
            self.content_stack.add_named(settings_widget, name)

        previous_name = self.content_stack.get_visible_child_name()

        if previous_name != name:
            self.turn_page()

        self.keep_collection()

        if previous_name != name:
            if previous_name != "main":
                # Settings › Help, Settings › your profile…: back comes here again
                self._push_place(self._overlay_place(previous_name))

            elif not self._left_overlay and self.window.notebook.get_current_page() is not None:
                self._push_place(self._main_place(self.window.notebook.get_current_page()))

        self._take_focus_out_of_popover()
        self.content_stack.set_visible_child_name(name)
        self.update_back_button()

        focus_widget = self.window.widget.get_focus()

        if focus_widget is not None and focus_widget.get_mapped() and focus_widget.is_ancestor(settings_widget):
            # The stack gave the focus back to where it was: one more step each time would end up scrolling the page
            return

        settings_widget.child_focus(Gtk.DirectionType.TAB_FORWARD)

    def is_in_collection(self):
        """Your collection, an album or an artist of it, as a section: with the bar of the sections."""

        users_view = getattr(self.window, "sd_users", None)
        return (is_collection_shown() and users_view is not None and self.is_overlay_shown("own-profile")
                and users_view.own_profile.is_collection_page())

    def update_section_bars(self, *_args):
        """Your collection covers the other sections as the rest of your pages, because they share the widget, but it
        keeps the two bars of the window: the tabs over it and the status bar under it."""

        if self.content_stack is None:
            return

        is_in_collection = self.is_in_collection()
        parent = self.overlay_box if is_in_collection else self.window.content

        if self.tab_row.get_parent() is not parent:
            if is_in_collection:
                self._status_bar_place = (self.status_bar.get_parent(), self.status_bar.get_next_sibling())

            # Without its tab under it, the pointer would light up a button of the page, which isn't in its place yet,
            # until it moved
            self.content_stack.set_can_target(False)
            idle_add(self.content_stack.set_can_target, True)

            for bar in (self.tab_row, self.status_bar):
                bar.get_parent().remove(bar)

            parent.prepend(self.tab_row)

            if is_in_collection:
                parent.append(self.status_bar)
            else:
                self.status_bar.insert_before(*self._status_bar_place)

        self._place_player()

        if self._is_settings_visible() and not is_in_collection:
            # The sections aren't in sight: Settings and the like go back to the one there was
            return

        group_id = COLLECTION if is_in_collection else self.group_of_page.get(self.current_page_id)

        if group_id is not None and group_id != self.active_group_id:
            self._set_active_group(group_id)

            # Where the program opens next time, if it's where you left off
            config.sections["ui"]["last_tab_id"] = COLLECTION if is_in_collection else self.current_page_id

    def _place_player(self):
        """The small player is over the status bar, which Settings, Help and your profile cover: there it goes under the
        page. Without it, a song started from your collection could not be paused from the same page."""

        player = getattr(self.window, "sd_player", None)

        if player is not None:
            has_status_bar = not self._is_settings_visible() or self.is_in_collection()
            player.place(None if has_status_bar else self.overlay_box,
                         has_page_margin=self.content_stack.get_visible_child_name() == "own-profile")

    def _take_focus_out_of_popover(self):
        """The stack remembers which widget had the focus and gives it back when the page shows again. If it was in a
        menu or in the command palette, by then closed, the keys would go to a window that isn't there, and no shortcut
        worked until the next click."""

        focus_widget = self.window.widget.get_focus()

        if focus_widget is not None and focus_widget.get_ancestor(Gtk.Popover) is not None:
            self.window.widget.set_focus(None)

    def hide_settings(self):

        if self.content_stack is None:
            return

        previous_name = self.content_stack.get_visible_child_name()

        if previous_name != "main":
            self.turn_page()

        self.keep_collection()

        if previous_name != "main":
            # Leaving Settings, Help or your profile for somewhere else: back comes here again. When the jump itself
            # changes the section, the section under Settings isn't a place you were, so it isn't remembered
            self._push_place(self._overlay_place(previous_name))

            if not self._going_back and not self._left_overlay:
                self._left_overlay = True
                idle_add(self._end_overlay_jump)

        self.content_stack.set_visible_child_name("main")
        self.update_back_button()

    def keep_collection(self):
        """Before leaving Your collection for another section, or for your profile."""

        if self.is_in_collection():
            self.collection_state = self.window.sd_users.own_profile.get_place_state()

    def _end_overlay_jump(self):
        self._left_overlay = False
        return False

    def register_overlay_place(self, name, label, get_state, show_state):
        """Settings, Help and your profile say how to find their section, topic or page again. label: its name, or a
        function that gives it for a state."""
        self.overlay_places[name] = (label, get_state, show_state)

    # The movement between two pages #

    def _create_page_turn(self):

        content = self.window.widget.get_child()
        self.window.widget.set_child(None)
        self.page_turn = PageTurn()
        self.page_turn.set_content(content)

        # The program, or the page to sign in, which hides all of it
        self.window_stack = Gtk.Stack()
        self.window_stack.add_child(self.page_turn)
        self.window.widget.set_child(self.window_stack)
        self.sign_in_page = None

    # The page to sign in #

    def is_sign_in_shown(self):
        return self.sign_in_page is not None and self.window_stack.get_visible_child() is self.sign_in_page

    def show_sign_in(self, invalid_password=False, invalid_username=False):

        if self.sign_in_page is None:
            from pynicotine.events import events  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.sdsignin import SignInPage  # pylint: disable=import-outside-toplevel
            self.sign_in_page = SignInPage(self.window.application, self.on_continue_offline)
            self.window_stack.add_child(self.sign_in_page)
            events.connect("server-login", self.on_sign_in_login)

            # The shortcuts of the program would move what isn't in sight
            controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
            controller.connect("key-pressed", self.on_sign_in_key)
            self.window.widget.add_controller(controller)

        if not self.is_sign_in_shown():
            player = self.window.sd_player

            if player.is_playing:
                # Its controls go away too
                player.toggle()

            self._take_focus_out_of_popover()
            self.back_button.set_visible(False)
            self.window_stack.set_visible_child(self.sign_in_page)

        self.sign_in_page.start(invalid_password, invalid_username)

    def hide_sign_in(self):

        if not self.is_sign_in_shown():
            return

        self.sign_in_page.stop()
        self.back_button.set_visible(True)
        self.window_stack.set_visible_child(self.page_turn)

    def on_sign_in_login(self, msg):
        if msg.success:
            self.hide_sign_in()

    def on_continue_offline(self):

        if self.sign_in_page.is_connecting:
            core.disconnect()

        self.offline_connecting = False
        self.hide_sign_in()
        self.update_offline_banner()

    def on_sign_in_key(self, _controller, keyval, _keycode, state):

        if not self.is_sign_in_shown():
            return False

        is_control = bool(state & Gdk.ModifierType.CONTROL_MASK)
        is_alt = bool(state & Gdk.ModifierType.ALT_MASK)

        if is_control and is_alt:
            # AltGr writes @, # or €
            return False

        if is_control:
            return Gdk.keyval_to_lower(keyval) not in self.SIGN_IN_KEYS

        return keyval == Gdk.KEY_F1 or (is_alt and (
            keyval in {Gdk.KEY_Left, Gdk.KEY_Right} or Gdk.KEY_1 <= keyval <= Gdk.KEY_9))

    def turn_page(self):
        """Before going to another section, or to or from Settings, Help or a page of yours."""

        old_place = self._get_turn_place()
        # Forward (Alt+Right) also runs inside a "back"
        is_back = self._going_back and not self._going_forward
        self.page_turn.hold(
            lambda: self._get_turn_region(old_place), lambda: self._get_turn_direction(old_place, is_back))

    def turn_part(self, stack, is_forward, is_vertical=False, under=None):
        """Before a stack of pages shows another one. The way of its menu: down for a list of sections, to the right for
        a selector. under: a selector over the pages, which stays."""

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        if not stack.get_mapped():
            return

        if self._going_back and not is_vertical:
            is_forward = self._going_forward

        _is_valid, old_bounds = stack.compute_bounds(self.page_turn)

        def get_region():

            _is_valid, bounds = stack.compute_bounds(self.page_turn)
            left, right = bounds.get_x(), bounds.get_x() + bounds.get_width()
            # A title that only one of the two pages has goes with it
            top, bottom = min(bounds.get_y(), old_bounds.get_y()), bounds.get_y() + bounds.get_height()

            # Over the margins of the window, or its boxes would be cut there on their way
            edge = round(sdlayout.EDGE * get_ui_scale())

            if left <= edge:
                left = 0

            if right >= self.page_turn.get_width() - edge:
                right = self.page_turn.get_width()

            if under is not None and under.get_mapped():
                _is_valid, under_bounds = under.compute_bounds(self.page_turn)
                top = under_bounds.get_y() + under_bounds.get_height()

            return left, top, right - left, bottom - top

        side = 1 if is_forward else -1
        self.page_turn.hold(get_region, lambda: (0, side) if is_vertical else (side, 0))

    def _get_turn_place(self):
        """(section, page, its place from left to right, the edges of the bars that are on screen)."""

        is_in_collection = self.is_in_collection()
        page_id = COLLECTION if is_in_collection else self.current_page_id
        group_id = COLLECTION if is_in_collection else self.group_of_page.get(page_id)
        edges = []

        for bar in (self.tab_row, self.status_bar, self.window.sd_player.player_bar):
            is_valid, bounds = bar.compute_bounds(self.page_turn) if bar.get_mapped() else (False, None)
            edges.append((round(bounds.get_y()), round(bounds.get_y() + bounds.get_height())) if is_valid else None)

        if self._is_settings_visible() and not is_in_collection:
            # Settings, Help and your profile are further in than any section
            return None, self.content_stack.get_visible_child_name(), (len(self.GROUPS), 0), edges

        group_ids = [group[0] for group in self.get_ordered_groups(with_hidden=True)]
        page_ids = [other_id for other_id, other_group_id in self.group_of_page.items() if other_group_id == group_id]
        return group_id, page_id, (
            group_ids.index(group_id) if group_id in group_ids else 0,
            page_ids.index(page_id) if page_id in page_ids else 0), edges

    def _get_turn_region(self, old_place):
        """Everything but the bars that were already there and haven't moved."""

        old_group_id, old_page_id, _old_order, old_edges = old_place
        group_id, page_id, _order, edges = self._get_turn_place()
        left, top, bottom = 0, 0, self.page_turn.get_height()

        if edges[0] is not None and edges[0] == old_edges[0]:
            top = edges[0][1]

            if group_id is not None and group_id == old_group_id and page_id != old_page_id:
                # Two pages of a section: their selector stays, with its piece on the way
                for bar in (self.window.tabs[page_id].toolbar, self.chat_sidebar.view_selector):
                    if bar.get_mapped():
                        _is_valid, bounds = bar.compute_bounds(self.page_turn)
                        top = max(top, round(bounds.get_y() + bounds.get_height()))

                if {page_id, old_page_id} == {"private", "chatrooms"}:
                    # The one of Conversations | Rooms is over the list
                    card = self.chat_sidebar.rooms_card if page_id == "chatrooms" else self.chat_sidebar.users_card
                    _is_valid, bounds = card.widget.compute_bounds(self.page_turn)
                    left = round(bounds.get_x() + bounds.get_width())

        for bar_edges, old_bar_edges in zip(edges[1:], old_edges[1:]):
            if bar_edges is not None and bar_edges == old_bar_edges:
                bottom = min(bottom, bar_edges[0])

        return left, top, self.page_turn.get_width() - left, bottom - top

    def _get_turn_direction(self, old_place, is_back):
        return (-1 if is_back or self._get_turn_place()[2] < old_place[2] else 1), 0

    # Back #

    def _install_back_shortcuts(self):

        window = self.window.widget

        # In the bubble phase: whatever is under the focus answers first (a field's Esc, a menu, the folder
        # history of Alt+Left in Folders), and only what nobody used goes back
        controller = Gtk.ShortcutController(propagation_phase=Gtk.PropagationPhase.BUBBLE)

        for accelerator, callback in (("<Alt>Left", self.on_back_shortcut), ("Escape", self.on_escape_close),
                                      ("<Alt>Right", self.on_forward_shortcut),
                                      ("<Primary>f", self.on_search_shortcut)):
            controller.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string(accelerator),
                                                 action=Gtk.CallbackAction.new(callback)))

        window.add_controller(controller)

        # When what had the focus goes away, GTK can leave it in the divider between two panels, which keeps Esc to undo
        # a resize with the keyboard: the first Esc did nothing. Without a resize to undo, Esc works from there too
        divider_controller = Gtk.ShortcutController(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        divider_controller.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string("Escape"),
                                                     action=Gtk.CallbackAction.new(self.on_escape_in_divider)))
        window.add_controller(divider_controller)
        window.connect("notify::focus-widget", self.on_focus_widget_changed)

        # The back button of the mouse: 8 on Linux, 4 on Windows (GTK gives XBUTTON1 the number 4 there)
        back_buttons = {8, 4} if sys.platform == "win32" else {8}
        forward_buttons = {9, 5} if sys.platform == "win32" else {9}
        click = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self.on_mouse_back, back_buttons)
        click.connect("pressed", self.on_mouse_forward, forward_buttons)
        window.add_controller(click)

    def _is_settings_visible(self):
        return self.content_stack is not None and self.content_stack.get_visible_child_name() != "main"

    def is_overlay_shown(self, name):
        return self.content_stack is not None and self.content_stack.get_visible_child_name() == name

    def _main_place(self, page):

        tab = self.window.tabs.get(page.id)
        secondary_page = tab.get_current_page() if isinstance(tab, IconNotebook) else None
        state = None

        # A section with views of its own (Social, Shared folders) says which one was showing
        if hasattr(tab, "sd_get_place_state"):
            try:
                state = tab.sd_get_place_state()
            except Exception:  # pylint: disable=broad-except
                state = None

        return ("main", page, secondary_page, state, self.chat_sidebar.narrow.get_shown_part(page.id))

    def _overlay_place(self, name):

        _label, get_state, _show_state = self.overlay_places.get(name, (None, None, None))
        state = None

        if get_state is not None:
            try:
                state = get_state()
            except Exception:  # pylint: disable=broad-except
                state = None

        return ("overlay", name, state)

    def _push_place(self, place):

        if self._going_back or self._navigating_by_tab:
            return

        # A new jump: what you had gone back from isn't "forward" any more, as in a browser
        self.forward_stack.clear()

        if self.back_stack and self.back_stack[-1] == place:
            # The same page, as you leave it now: it may be scrolled to somewhere else
            self.back_stack[-1] = place
            return

        self.back_stack.append(place)
        del self.back_stack[:-20]

    def remember_current_place(self):
        """A jump inside the same section (Discover › someone, someone › someone else): the section
        doesn't change, so on_main_page_switched() doesn't see it, and whoever jumps reports it."""

        if self._is_settings_visible() or self._left_overlay or self._replacing_page:
            # From a page of yours to someone: whoever was open under it isn't a place you were
            return

        page = self.window.notebook.get_current_page()

        if page is not None:
            self._push_place(self._main_place(page))
            self.update_back_button()

    def forget_current_place(self):
        """You came back by yourself to the last place you were (someone's card at full width, made small again)."""

        page = self.window.notebook.get_current_page()

        if page is not None and self.back_stack and self.back_stack[-1] == self._main_place(page):
            self.back_stack.pop()
            self.update_back_button()

    def _call_page(self, name, **kwargs):
        """What the section on screen answers with the method of that name. False if it doesn't have it."""

        if self._is_settings_visible():
            return False

        page = self.window.notebook.get_current_page()
        handler = getattr(self.window.tabs.get(page.id), name, None) if page is not None else None

        try:
            return bool(handler is not None and handler(**kwargs))
        except Exception:  # pylint: disable=broad-except
            return False

    def _leave_subview(self, stay=False):
        """What has a ← of its own inside the section (who has access in Shared folders, a member of a room, the
        archived conversations…): Esc, Alt+Left and the mouse's back button do the same as that ←.
        stay: Esc closes it even if it was opened from another section, and doesn't go back there."""
        return self._call_page("sd_leave_subview", stay=stay)

    def _local_back(self):
        """Back inside what you're looking at first: out of what has its own ←, then the folders you came from, as in
        File Explorer."""
        return self._leave_subview() or self._call_page("sd_local_back")

    def before_main_page_change(self):

        if self._is_settings_visible() and not self._going_back:
            self.hide_settings()

    def _on_status_link_clicked(self, button, page):
        button.set_has_tooltip(False)
        self.window.change_main_page(page)

    def _add_status_link(self, button, page):
        """A piece of the status bar that opens a section. They are all plain buttons with the arrow cursor: in Windows
        the hand is only for links in a text."""

        add_css_class(button, "flat")
        add_css_class(button, "sd-status-link")
        button.connect("clicked", self._on_status_link_clicked, page)

        # Its tooltip stayed stuck at the bottom right after going to another section.
        # Off from the click until the pointer leaves the button, as a menu does with its tooltip
        leave = Gtk.EventControllerMotion()
        leave.connect("leave", lambda controller: controller.get_widget().set_has_tooltip(True))
        button.add_controller(leave)
        self.status_link_buttons.append(button)

    def _hide_status_link_tooltips(self):
        """Going to another section hides their tooltip: on Windows it could stay on screen without the
        pointer ("Uploads" stuck at the bottom right in Search)."""

        for button in self.status_link_buttons:
            if button.get_has_tooltip():
                button.set_has_tooltip(False)
                button.set_has_tooltip(True)

    def replace_main_page(self, page):
        """Another page instead of the current one, which had nothing to show: it isn't a place to go back to."""

        self.show_without_remembering(lambda: self.window.change_main_page(page))

    def show_without_remembering(self, show):
        """The page that show() leaves isn't a place to go back to."""

        self._replacing_page = True

        try:
            show()
        finally:
            self._replacing_page = False

    def on_main_page_switched(self, page):

        previous_page = self._current_main_page
        self._current_main_page = page
        self._hide_status_link_tooltips()

        if previous_page is None or previous_page is page:
            return

        if self._is_settings_visible() and not self._going_back:
            # A jump to a section from Settings, Help or your profile (the bell, the palette…): the section takes their
            # place, and back returns to them
            self.hide_settings()

        if self._navigating_by_tab:
            self.back_stack.clear()
            self.forward_stack.clear()

        elif not self._left_overlay and not self._replacing_page:
            # Under Settings, or in the middle of a jump out of it, the section that was under it isn't a place you
            # were: the place to go back to is Settings itself, remembered when it closed
            self._push_place(self._main_place(previous_page))

        self.update_back_button()

    def can_go_back(self):

        if self.is_in_collection() and not self.window.sd_users.own_profile.has_own_back():
            # A section, with nothing under it
            return bool(self.back_stack)

        return self._is_settings_visible() or bool(self.back_stack)

    def _show_place(self, place):
        """Shows a remembered place again. False if it's not there anymore (a closed tab, a hidden section)."""

        if place[0] == "left":
            # What a section had open when you went to its start, which only the section can open again
            _kind, main_place, restore, _label = place

            if not self._show_place(main_place):
                return False

            restore()
            return True

        if place[0] == "overlay":
            _kind, name, state = place
            _label, _get_state, show_state = self.overlay_places.get(name, (None, None, None))

            if show_state is None:
                return False

            show_state(state)
            return True

        _kind, page, secondary_page, state, narrow_part = place

        if not page.get_visible():
            return False

        tab = self.window.tabs.get(page.id)

        if (secondary_page is not None and isinstance(tab, IconNotebook)
                and tab.page_num(secondary_page) < 0):
            # The tab was closed (a search, a conversation): skip it, as the docstring says
            return False

        if self._is_settings_visible():
            self.turn_page()
            self.keep_collection()
            self.content_stack.set_visible_child_name("main")

        self.window.change_main_page(page)

        if secondary_page is not None and isinstance(tab, IconNotebook):
            tab.set_current_page(secondary_page)

        if state is not None and hasattr(tab, "sd_show_place_state"):
            try:
                tab.sd_show_place_state(state)
            except Exception:  # pylint: disable=broad-except
                pass

        self.chat_sidebar.narrow.show_part(narrow_part)
        return True

    def _current_place(self):

        if self._is_settings_visible():
            return self._overlay_place(self.content_stack.get_visible_child_name())

        page = self.window.notebook.get_current_page()
        return self._main_place(page) if page is not None else None

    # The guided tour: it goes through the sections without leaving them as places to go back to #

    def start_visit(self):
        """What end_visit() needs to leave everything as it was."""

        visit = (self._current_place(), list(self.back_stack), list(self.forward_stack))
        self._forget_visit()
        return visit

    def visit_section(self, group_id):
        """The section as its tab shows it, with the first of its pages."""

        self._navigating_by_tab = True

        try:
            if group_id == COLLECTION:
                self.window.sd_users.show_own_profile(COLLECTION)
                self.window.sd_users.own_profile.set_section()
            else:
                if self._is_settings_visible():
                    self.hide_settings()

                pages = {"transfers": "downloads", "social": self.last_page_of_group["social"]}
                self.window.change_main_page(self.window.tabs[pages.get(group_id, group_id)].page)
        finally:
            self._navigating_by_tab = False

        self._forget_visit()

    def _forget_visit(self):

        self.back_stack.clear()
        self.forward_stack.clear()
        self.update_back_button()

    def end_visit(self, visit):
        """Back to where you were before."""

        place, back_stack, forward_stack = visit
        self._going_back = True

        try:
            if place is not None:
                self._show_place(place)
        finally:
            self._going_back = False

        self.back_stack[:] = back_stack
        self.forward_stack[:] = forward_stack
        self.update_back_button()

    def go_forward(self):
        """Undoes a back: the place you went back from. There's no button for it, as in Windows Settings."""

        if not self.forward_stack:
            return False

        current = self._current_place()
        self._going_back = self._going_forward = True

        try:
            while self.forward_stack:
                place = self.forward_stack.pop()

                if self._show_place(place):
                    if (self._is_same_overlay(place, current) and not self._is_from_outside(place)
                            and not self._is_out_of_collection(current)):
                        # Its own back goes there: remembered here too, it would come twice
                        return True

                    if current is not None and (not self.back_stack or self.back_stack[-1] != current):
                        self.back_stack.append(current)
                    return True

            return False

        finally:
            self._going_back = self._going_forward = False
            self.update_back_button()

    @staticmethod
    def _is_same_overlay(place, other):
        return other is not None and place[0] == other[0] == "overlay" and place[1] == other[1]

    def _is_from_outside(self, place):
        """A page of yours that the player opened over another one of yours: back from it isn't its own."""
        users_view = getattr(self.window, "sd_users", None)
        return place[1] == "own-profile" and users_view is not None and users_view.own_profile.is_entry(place[2])

    def _is_out_of_collection(self, place):
        """From that place of Your collection to your profile, which is out of the section: its own back doesn't return
        there."""
        users_view = getattr(self.window, "sd_users", None)
        return (users_view is not None and place[1] == "own-profile" and place[2] is not None
                and users_view.own_profile.is_section_page(place[2][0]) and not self.is_in_collection())

    def _remember_forward(self, place):

        if place is not None:
            self.forward_stack.append(place)
            del self.forward_stack[:-20]

    def forget_forward(self):
        """A new jump inside one of the pages: what you had gone back from isn't "forward" any more."""

        if not self._going_back:
            self.forward_stack.clear()

    def jump_inside(self, show):
        """show() may leave the page of yours you're looking at for another one: back returns to it."""

        place = self._current_place()
        show()

        if self._is_same_overlay(self._current_place(), place) and self._current_place() != place:
            self._push_place(place)
            return True

        return False

    def go_back(self):

        if not self.can_go_back():
            return False

        # Before the page's own back changes it: forward returns here
        current = self._current_place()

        if self._is_settings_visible():
            # A page with pages of its own goes back inside first: History › your profile
            handler = self.settings_back_handlers.get(self.content_stack.get_visible_child_name())
            self._going_back = True

            try:
                has_gone_back = handler is not None and handler()
            finally:
                self._going_back = False

            if has_gone_back:
                self._remember_forward(current)
                self.update_back_button()
                return True

        self._going_back = True

        try:
            while self.back_stack:
                place = self.back_stack.pop()

                if self._show_place(place):
                    if place[0] != "left":
                        self._remember_forward(current)
                    return True

            if self._is_settings_visible():
                # Nothing remembered: back from Settings is the content that was under it
                self._remember_forward(current)
                self.hide_settings()
                return True

            return False

        finally:
            self._going_back = False
            self.update_back_button()

    def _place_label(self, place):

        if place[0] == "left":
            _kind, place, _restore, label = place

            if label and not self._is_settings_visible() and place[1].id == self.current_page_id:
                return label

        if self._is_collection_place(place) and self._is_whole_collection_shown() and place[2][0] == COLLECTION:
            # "Back to Your collection" wouldn't say where: its tab, or what you were searching for
            return self.window.sd_users.own_profile.collection_page.get_view_label(place[2][2])

        if place[0] == "overlay":
            label = self.overlay_places.get(place[1], (None, None, None))[0]
            return label(place[2]) if callable(label) else label

        page_id, state = place[1].id, place[3]
        group = next((group for group in self.GROUPS if group[0] == self.group_of_page.get(page_id)), None)

        if group is None:
            return None

        group_id, group_label, _icon, page_ids, sub_labels = group

        if self._is_settings_visible() or group_id != self.group_of_page.get(self.current_page_id):
            return group_label

        # In the same section, "Back to Social" wouldn't say where: the part of it, or the person
        if sub_labels:
            return dict(zip(page_ids, sub_labels)).get(page_id, group_label)

        if page_id == "search":
            text = next((tab.text for tab in self.window.search.pages.values() if tab.container is place[2]), None)
            return f"“{text}”" if text else group_label

        if page_id == "private":
            return state or _("Chat")

        if page_id == "chatrooms":
            return _("Rooms")

        if page_id == "userbrowse" and state is not None:
            view_id, username, _music_view = state

            # Someone's folders or, in Following, whose profile
            titles = {"discover": _("Users like you"), "banned": _("Banned users")}
            return username or titles.get(view_id, _("Following"))

        return group_label

    def _is_whole_collection_shown(self):
        return self.is_in_collection() and self.window.sd_users.own_profile.is_whole_collection()

    def _get_back_text(self):
        """Where the back button leads, in the same order as go_back(). None if there's nowhere to go."""

        if not self.can_go_back():
            return None

        is_closed_with_escape = self._is_settings_visible() and not (
            self.is_in_collection() and self.window.sd_users.own_profile.is_section_top())
        shortcut = _("Esc") if is_closed_with_escape else _("Alt+Left")
        text = None

        if self._is_settings_visible():
            get_text = self.settings_back_texts.get(self.content_stack.get_visible_child_name())
            text = get_text() if get_text is not None else None

        if text is None and self.back_stack:
            label = self._place_label(self.back_stack[-1])

            if label == _("Your profile"):
                text = _("Back to your profile")
            else:
                text = (_("Back to %s") % label) if label else _("Back")

        if text is None and self._is_settings_visible():
            text = _("Back")

        return with_shortcut(text, shortcut) if text is not None else None

    def _on_back_tooltip(self, _button, _pos_x, _pos_y, _keyboard_mode, tooltip):
        tooltip.set_text(self._get_back_text() or _("Back"))
        return True

    def update_back_button(self):

        text = self._get_back_text()

        if text is None:
            # Always there, and greyed out with nowhere to go back to, as the back button of Windows 11 Settings, so the
            # logo and the name beside it don't move
            self.back_button.set_tooltip_text(_("Back"))
            self.back_button.set_sensitive(False)
            self.back_button.set_visible(True)
            return

        self.back_button.set_tooltip_text(text)
        self.back_button.set_sensitive(True)
        self.back_button.set_visible(True)

    def on_back_shortcut(self, *_args):
        return self._local_back() or self.go_back()

    def on_escape_close(self, *_args):
        """Esc closes what is open on top (Settings, Help, your profile, what has a ← of its own), and does nothing if
        there is nothing to close: it never takes you to another section or tab. Going back is for the ← in the title
        bar, Alt+Left and the mouse's back button."""

        if self._is_settings_visible():
            # Settings, Help and your profile answer Esc themselves when the focus is inside. It can be outside: opening
            # History from your profile leaves it in the title bar
            handler = self.settings_escape_handlers.get(self.content_stack.get_visible_child_name())
            return handler() if handler is not None else self.go_back()

        focus = self.window.widget.get_focus()

        if isinstance(focus, (Gtk.Text, Gtk.TextView)) and focus.get_editable():
            text_buffer = focus.get_buffer()
            num_letters = (text_buffer.get_char_count() if isinstance(focus, Gtk.TextView)
                           else text_buffer.get_length())

            if num_letters:
                # Esc while you write doesn't close what you're writing in. An empty field does: a user's page opens
                # with the cursor in the field of the message
                return False

        return self._leave_subview(stay=True)

    def on_search_shortcut(self, *_args):
        """Ctrl+F in Settings, Help and your own pages. The sections have their own."""

        if not self._is_settings_visible():
            return False

        handler = self.settings_search_handlers.get(self.content_stack.get_visible_child_name())
        return handler() if handler is not None else False

    def on_focus_widget_changed(self, window, *_args):

        focus = window.get_focus()
        self._divider_position = focus.get_position() if isinstance(focus, Gtk.Paned) else None

        if focus is not None and not focus.get_mapped():
            idle_add(self._leave_hidden_focus)

    def _leave_hidden_focus(self):
        """A section can give the focus to a field of a page that isn't on screen in the end, and there no key worked:
        neither Alt+Left nor Esc."""

        focus = self.window.widget.get_focus()

        if (focus is not None and not focus.get_mapped() and self.window.widget.get_mapped()
                and not self._is_in_shown_list(focus)):
            self.window.widget.set_focus(None)

        return False

    @staticmethod
    def _is_in_shown_list(widget):
        """The row that End or Page Down has just made in a list: it's drawn from the next frame on. Without the focus,
        the list no longer answered to any key."""

        while widget is not None and not widget.get_mapped():
            widget = widget.get_parent()

        return isinstance(widget, Gtk.ListBase)

    def on_escape_in_divider(self, *_args):

        focus = self.window.widget.get_focus()

        if not isinstance(focus, Gtk.Paned) or focus.get_position() != self._divider_position:
            return False

        return self.on_escape_close()

    def on_forward_shortcut(self, *_args):
        return self.go_forward()

    def on_mouse_forward(self, gesture, _num_press, _x, _y, forward_buttons):

        if gesture.get_current_button() in forward_buttons and self.forward_stack:
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.go_forward()

    def on_mouse_back(self, gesture, _num_press, _x, _y, back_buttons):

        if gesture.get_current_button() not in back_buttons:
            return

        if self._local_back():
            # The mouse's back button does what Alt+Left does: the folder you came from first
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        elif self.can_go_back():
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.go_back()

    def show_header_bar(self):

        window = self.window.widget

        if window.get_titlebar() is not self.header_bar:
            window.set_titlebar(self.header_bar)
            # GTK names the window buttons in the language of Windows ("Cerrar"): ours instead
            window.connect("notify::maximized", lambda *_args: idle_add(self._translate_window_buttons))
            self.header_bar.connect("map", lambda *_args: idle_add(self._translate_window_buttons))

            # Snap Layouts when you hover the maximize button, as in Windows 11
            from pynicotine.gtkgui.sdsnap import SnapLayouts
            self.snap_layouts = SnapLayouts(window, self.header_bar)

        window.set_show_menubar(False)

    def on_command_palette(self, *_args):

        if self.command_palette is None:
            from pynicotine.gtkgui.sdpalette import CommandPalette  # pylint: disable=import-outside-toplevel
            self.command_palette = CommandPalette(self.window)

        self.command_palette.present()
        return True

    @staticmethod
    def on_open_downloads_folder(*_args):
        open_folder_path(core.downloads.get_default_download_folder(), create_folder=True)

    def _translate_window_buttons(self):

        tooltips = {
            "minimize": _("Minimize"),
            "maximize": _("Restore") if self.window.widget.is_maximized() else _("Maximize"),
            "close": _("Close")
        }

        def walk(widget):
            child = widget.get_first_child()

            while child is not None:
                if isinstance(child, Gtk.Button):
                    for css_class, text in tooltips.items():
                        if child.has_css_class(css_class):
                            child.set_tooltip_text(text)
                else:
                    walk(child)

                child = child.get_next_sibling()

        walk(self.header_bar)
        return False

    # Top tabs #

    def get_ordered_groups(self, with_hidden=False):
        """SoulseekQt's order by default, changed in Settings › Appearance."""

        order = config.sections["souldigger"].get("tab_order") or []
        position = {group_id: index for index, group_id in enumerate(order)}
        groups = [group for group in self.GROUPS
                  if with_hidden or group[0] != COLLECTION or is_collection_shown()]
        return sorted(groups, key=lambda group: position.get(group[0], len(position)))

    def update_tab_order(self):

        child = self.tabs_box.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.tabs_box.remove(child)
            child = next_child

        for index, (group_id, *_rest) in enumerate(self.get_ordered_groups()):
            if index:
                separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
                add_css_class(separator, "sd-tab-sep")
                self.tabs_box.append(separator)

            button = self.group_buttons[group_id]
            self.tabs_box.append(button)

            # The icon of the first tab lines up with the logo and the boxes of the section
            if index:
                button.remove_css_class("sd-first-maintab")
            else:
                button.add_css_class("sd-first-maintab")

        self._update_tab_tooltips()

    is_compact_tabs = False

    def _update_tab_tooltips(self):
        """With its name in sight a tab has no tooltip: it would only say it again, over the field below. In a narrow
        window the tabs are icons, and the tooltip has the name and the shortcut, Ctrl+1, Ctrl+2… in the order you see
        them. The shortcuts are also in Help."""

        for index, (group_id, *_rest) in enumerate(self.get_ordered_groups()):
            button = self.group_buttons.get(group_id)
            label = self.group_labels.get(group_id)

            if button is None or label is None:
                continue

            if not self.is_compact_tabs:
                button.set_tooltip_text(None)
                button.reset_property(Gtk.AccessibleProperty.LABEL)  # Read from its text, with the number beside it
                continue

            shortcut = f"Ctrl+{index + 1}" if index < 9 else None
            button.set_tooltip_text(with_shortcut(label.get_label(), shortcut))
            button.update_property([Gtk.AccessibleProperty.LABEL], [label.get_label()])

    # Narrow window #

    COMPACT_WIDTH = 1008  # Windows' breakpoint between "small" and "medium" windows, in effective px

    def _on_window_tick(self, *_args):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        width = self.window.widget.get_width()

        if width <= 0:
            return True

        is_compact = width < round(self.COMPACT_WIDTH * get_ui_scale())

        if is_compact != self.is_compact:
            self.is_compact = is_compact
            self.apply_compact(is_compact)

        return True

    def apply_compact(self, is_compact):
        """Below 1008 px, as Windows 11 apps: the top tabs keep their icon (the name goes to the tooltip),
        and the card on the right of a private chat hides by itself, without changing your choice."""

        self.is_compact_tabs = is_compact

        for label in self.group_labels.values():
            label.set_visible(not is_compact)

        self._update_tab_tooltips()

        if is_compact:
            add_css_class(self.window.widget, "sd-compact")
        else:
            self.window.widget.remove_css_class("sd-compact")

        for page in getattr(self.window.privatechat, "pages", {}).values():
            if getattr(page, "sd_person_pane", None) is not None:
                page.sd_sync_person_pane()

        sdlayout.emit_compact(is_compact)

    def _create_tab_row(self):

        self.tab_row = Gtk.Box()
        add_css_class(self.tab_row, "sd-tabrow")
        self.tabs_box = Gtk.Box()

        # The tabs don't set the window's minimum width, so it can be made narrow (Snap, half a screen); below 1008 px
        # they keep only their icon (watch_width). The accent line shrinks under the old tab and grows under
        # the new one
        self.tabs_line = SlidingLine(self.tabs_box, self._get_tab_line_rect)
        self.active_group_id = None
        self._is_knocked = False
        tabs_scroller = Gtk.ScrolledWindow(child=self.tabs_line.widget, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                           vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                                           propagate_natural_height=True)
        self.tab_row.append(tabs_scroller)

        for group_id, label, icon_name, _page_ids, _sub_labels in self.GROUPS:
            content = Gtk.Box(spacing=8)
            content.append(Gtk.Image(icon_name=icon_name))
            label_widget = Gtk.Label(label=label)
            # The name of the chosen tab is in semibold, which is wider: each one always has the room of its semibold
            # name, so the tabs don't move when you go from one to another
            room_label = Gtk.Label(label=label, accessible_role=Gtk.AccessibleRole.PRESENTATION)
            add_css_class(room_label, "sd-maintab-room")
            label_overlay = Gtk.Overlay(child=room_label)
            label_overlay.add_overlay(label_widget)
            label_widget.bind_property("visible", label_overlay, "visible")
            content.append(label_overlay)
            self.group_labels[group_id] = label_widget

            # The number of files downloading is enough on the Transfers tab; no progress pie, so the bar moves less

            badge = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
            add_css_class(badge, "sd-badge")
            content.append(badge)

            # A room that mentions you puts a small dot on the tab, instead of painting its name
            dot = Gtk.Box(visible=False, valign=Gtk.Align.CENTER)
            add_css_class(dot, "sd-unseen-dot")
            content.append(dot)
            self.group_dots[group_id] = dot

            button = Gtk.ToggleButton(child=content)
            add_css_class(button, "sd-maintab")
            button.connect("toggled", self.on_group_toggled, group_id)
            press = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
            press.connect("pressed", self.on_group_pressed, button)
            button.add_controller(press)

            self.group_buttons[group_id] = button
            self.group_badges[group_id] = badge

        # Drop search results on Transfers to download them
        from pynicotine.gtkgui.sddragresults import add_drop_target  # pylint: disable=import-outside-toplevel
        add_drop_target(self.group_buttons["transfers"],
                        on_dropped=lambda: self.window.change_main_page(self.window.downloads_page))
        add_drop_target(self.window.downloads_page)

        self.update_tab_order()

        end_box = Gtk.Box(spacing=4, hexpand=True, halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
        add_css_class(end_box, "sd-tabrow-end")

        self.theme_button = Gtk.Button(icon_name="sd-theme-dark-symbolic")
        self.theme_button.connect("clicked", self.on_toggle_theme)

        self.settings_button = settings_button = Gtk.Button(tooltip_text=with_shortcut(_("Settings"), "Ctrl+,"))
        # The gear turns by one tooth when the pointer comes in
        settings_button.set_child(animated_icon(Gtk.Image(icon_name="sd-settings-symbolic"), "sd-anim-gear",
                                                settings_button, once_ms=GEAR_MS))
        settings_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Settings")])
        settings_button.set_action_name("app.preferences")

        # Light and dark mode belong in Settings and the command palette, as in PowerToys and Terminal
        theme_action = Gio.SimpleAction(name="sd-toggle-theme")
        theme_action.connect("activate", self.on_toggle_theme)
        self.window.application.add_action(theme_action)
        self.theme_menu_section = Gio.Menu()

        # No ··· menu and no Help button: Help is F1, Settings › About and the command palette, and the bar stays clean

        # The downloads folder in one click, as in SoulseekQt
        self.downloads_folder_button = Gtk.Button(tooltip_text=_("Open the downloads folder"))
        # The front of the folder opens a little while the pointer is over it. Two pieces of the same Fluent icon, one
        # on top of the other; at rest they look as sd-folder-open
        folder_icon = Gtk.Overlay(child=Gtk.Image(icon_name="sd-folder-open-back-symbolic"))
        folder_front = Gtk.Image(icon_name="sd-folder-open-front-symbolic")
        add_css_class(folder_front, "sd-anim-folder-front")
        folder_icon.add_overlay(folder_front)
        folder_button = self.downloads_folder_button
        folder_button.set_child(animated_icon(folder_icon, "sd-anim-folder", folder_button))
        self.downloads_folder_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Open the downloads folder")])
        self.downloads_folder_button.connect("clicked", self.on_open_downloads_folder)
        add_css_class(self.downloads_folder_button, "sd-icon-button")
        end_box.append(self.downloads_folder_button)

        # The bell
        from pynicotine.gtkgui.sdbell import ActivityBell
        self.bell = ActivityBell(self.window)
        end_box.append(self.bell.button)

        # The theme button isn't in the bar; it stays as the state the command palette reads
        add_css_class(settings_button, "sd-icon-button")
        end_box.append(settings_button)

        # You, at the top right: your initial and a status dot. Its menu takes you to your profile, history and
        # statistics, and changes your status. Set apart from the tools by a thin line, as the account in Windows apps
        account_separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        add_css_class(account_separator, "sd-bar-sep")
        add_css_class(account_separator, "sd-tabrow-separator")
        end_box.append(account_separator)
        end_box.append(self._create_me_button())

        self.tab_row.append(end_box)

        # The flyouts of the top bar open 8 px under its bottom line, as in Windows 11. Each popover gets its offset
        # just before it shows.
        for button in (self.bell.button, self.me_button):
            popover = button.get_popover()

            if popover is not None:
                popover.set_has_arrow(False)  # Windows 11 flyouts have no arrow
                popover.connect("show", self.on_top_popover_show, button)
        self.window.content.prepend(self.tab_row)
        self.update_theme_button()

        add_colors_listener(self.update_theme_button)

    def on_top_popover_show(self, popover, button):

        from gi.repository import Graphene

        point = Graphene.Point()
        point.y = button.get_height()
        success, row_point = button.compute_point(self.tab_row, point)

        if not success:
            return

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        gap = max(0, self.tab_row.get_height() - row_point.y)
        offset = int(gap + 8 * get_ui_scale())

        if popover.get_offset()[1] != offset:
            popover.set_offset(0, offset)

    def _create_me_button(self):

        application = self.window.application

        for page_id in ("profile", "history", "stats"):
            action = Gio.SimpleAction(name="sd-my-" + page_id)
            action.connect("activate", self.on_show_own_page, page_id)
            application.add_action(action)

        # A popover of our own, not a menu model: a custom child in Gtk.PopoverMenu shows up empty on Windows, and
        # attaching it again freezes the program
        self.me_menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.me_menu, "sd-me-menu")
        self.me_menu_offline = None
        self.away_items = []
        self.me_away_item = self.create_away_item()
        me_popover = Gtk.Popover(child=self.me_menu, has_arrow=False)
        add_css_class(me_popover, "menu")
        add_css_class(me_popover, "sd-me-popover")
        self.me_button = Gtk.MenuButton(popover=me_popover, valign=Gtk.Align.CENTER, tooltip_text=_("Your profile"))
        # The picture seems to move from the button to the account card, without two pictures at once. (sdlayout hides
        # the avatar's tooltip while its menu is open, as for every menu)
        me_popover.connect("show", self._on_me_menu_shown)
        me_popover.connect("closed", self._on_me_menu_closed)

        self._close_as_flyout(me_popover)

        # The account card on top of the menu, as in Windows 11's Start menu and PowerToys: your initial with the status
        # dot, as the avatar, your name and "Show your profile", which says what a click does, as the account menus of
        # Microsoft's apps
        self.me_header = Gtk.Button(hexpand=True)
        add_css_class(self.me_header, "flat")
        add_css_class(self.me_header, "sd-me-header")
        header_box = Gtk.Box(spacing=12)
        initial_overlay = self.me_header_avatar = Gtk.Overlay(valign=Gtk.Align.CENTER)
        add_css_class(initial_overlay, "sd-me-header-avatar")
        self.me_header_initial = Gtk.Label(xalign=0.5, valign=Gtk.Align.CENTER)
        add_css_class(self.me_header_initial, "sd-me-header-initial")
        initial_overlay.set_child(self.me_header_initial)
        # Your picture, cut round from the same square copy as your profile, over the initial
        self.me_header_picture = round_picture(40)
        initial_overlay.add_overlay(self.me_header_picture)
        self.me_header_dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END)
        add_css_class(self.me_header_dot, "sd-me-dot")
        initial_overlay.add_overlay(self.me_header_dot)
        header_box.append(initial_overlay)
        header_texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.me_header_name = Gtk.Label(xalign=0, ellipsize=3)  # Pango.EllipsizeMode.END
        add_css_class(self.me_header_name, "sd-me-header-name")
        header_texts.append(self.me_header_name)
        show_profile = Gtk.Box(spacing=4)
        show_profile.append(Gtk.Label(label=_("Show your profile"), xalign=0))
        show_profile.append(Gtk.Image(icon_name="sd-chevron-right-symbolic"))
        add_css_class(show_profile, "sd-me-header-link")
        header_texts.append(show_profile)
        header_box.append(header_texts)
        self.me_header.set_child(header_box)
        # The same way as History and Statistics, which open fine on Windows: the action, then the menu closes
        # (a click on the name only closed the menu)
        self.me_header.set_action_name("app.sd-my-profile")
        self.me_header.connect("clicked", lambda *_args: self.me_button.popdown())

        add_css_class(self.me_button, "sd-icon-button")
        add_css_class(self.me_button, "sd-me-button")

        overlay = Gtk.Overlay(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.me_initial = Gtk.Label(xalign=0.5, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        add_css_class(self.me_initial, "sd-me-initial")
        overlay.set_child(self.me_initial)
        # Signed out, there's no name to take a letter from
        self.me_nobody_icon = Gtk.Image(icon_name="sd-person-symbolic", pixel_size=14, halign=Gtk.Align.CENTER,
                                        valign=Gtk.Align.CENTER, can_target=False)
        add_css_class(self.me_nobody_icon, "sd-me-nobody")
        overlay.add_overlay(self.me_nobody_icon)
        self.me_picture = round_picture(22)

        for frame in (self.me_picture, self.me_header_picture):
            # A screen with another scale (or 100 % → 125 %) needs the picture shrunk again to its new pixels
            frame.connect("notify::scale-factor", lambda *_args: self._update_me_pictures())
        overlay.add_overlay(self.me_picture)
        add_css_class(self.me_initial, "sd-me-avatar")
        add_css_class(self.me_picture, "sd-me-avatar")

        self.me_dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END)
        add_css_class(self.me_dot, "sd-me-dot")
        overlay.add_overlay(self.me_dot)
        self.me_button.set_child(overlay)

        from pynicotine.events import events

        for event_name in ("server-login", "server-disconnect", "user-status"):
            events.connect(event_name, self.update_me_button)

        self.update_me_button()
        return self.me_button

    def _close_as_flyout(self, popover):
        """A click outside the menu closes it, as any Windows flyout. The same workaround as Nicotine+'s own popovers
        (widgets/popover.py, GTK issue 4529): on Windows the popover can catch the clicks outside its card, so a click
        on the popover that did not land on its content closes it."""

        clicked_content = False

        def on_click_popover(*_args):
            nonlocal clicked_content

            if not clicked_content:
                popover.popdown()

            clicked_content = False

        def on_click_content(*_args):
            nonlocal clicked_content
            clicked_content = True

        for widget, callback in ((popover, on_click_popover), (popover.get_child().get_parent(), on_click_content)):
            gesture_click = Gtk.GestureClick(button=0)
            gesture_click.connect("pressed", callback)
            if callback is on_click_content:
                # Before the buttons of the menu take the click
                gesture_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            widget.add_controller(gesture_click)

        # Going to another program closes it too, as Windows menus do
        self.window.widget.connect("notify::is-active", self._on_window_active_changed, popover)

    def _on_window_active_changed(self, window, _param, popover):

        if window.is_active() or not popover.get_visible():
            return

        if sys.platform != "win32":
            popover.popdown()
            return

        # On Windows, a click on the popover takes the activation from the window, and that's not going to another
        # program: the switch of "Away" closed its own menu. Once Windows has decided who has it
        idle_add(self._close_unless_clicked_win32, window, popover)

    @staticmethod
    def _close_unless_clicked_win32(window, popover):

        from ctypes import windll, wintypes  # pylint: disable=import-outside-toplevel

        if window.is_active() or not popover.get_visible():
            return False

        get_foreground_window = windll.user32.GetForegroundWindow
        get_foreground_window.restype = wintypes.HWND

        if get_foreground_window() == popover.get_surface().get_handle():
            # Back to the window, so it notices when you do go to another program
            windll.user32.SetForegroundWindow(wintypes.HWND(window.get_surface().get_handle()))
        else:
            popover.popdown()

        return False

    def _on_me_menu_shown(self, *_args):
        """As the menu opens, the button's picture fades and shrinks while the account card's grows from the same
        corner (167 ms, as Windows 11's flyouts). Under it your initial in its circle shows again, with the status
        dot. The CSS transitions do it; with Windows' animations off, GTK changes it at once."""

        add_css_class(self.me_button, "sd-me-open")
        remove_css_class(self.me_header_avatar, "sd-shown")

        # A frame later, so the card is drawn small first and its picture grows from there
        GLib.timeout_add(16, self._show_me_header_avatar)

    def _show_me_header_avatar(self):
        add_css_class(self.me_header_avatar, "sd-shown")
        return False

    def _on_me_menu_closed(self, *_args):
        remove_css_class(self.me_button, "sd-me-open")
        remove_css_class(self.me_header_avatar, "sd-shown")

    def _update_me_pictures(self):

        for frame in (self.me_picture, self.me_header_picture):
            show_own_picture(frame)

        refresh_own_pictures()

    def update_me_button(self, *_args):

        from pynicotine.slskmessages import UserStatus

        status = core.users.login_status if core.users is not None else UserStatus.OFFLINE
        username = (core.users.login_username if core.users is not None else None) or \
            ("" if config.need_config() else config.sections["server"]["login"])

        settings = getattr(self.window.application, "sd_settings", None)

        if settings is not None:
            settings.update_account()

        self.me_initial.set_text(get_initial(username) if username else "")
        self.me_nobody_icon.set_visible(not username)

        for css_class in ("sd-online", "sd-absent", "sd-offline"):
            remove_css_class(self.me_dot, css_class)

        add_css_class(self.me_dot, {UserStatus.ONLINE: "sd-online", UserStatus.AWAY: "sd-absent"}.get(
            status, "sd-offline"))

        status_text = {UserStatus.ONLINE: _("Connected"), UserStatus.AWAY: _("Away")}.get(status, _("Disconnected"))
        self.me_button.set_tooltip_text(f"{username} · {status_text}" if username else _("Sign in"))

        # Your account on top (it opens your profile), then your status and Disconnect
        self.me_header_initial.set_text(get_initial(username))
        self.me_header_name.set_text(username or _("Your profile"))
        self._update_me_pictures()

        for css_class in ("sd-online", "sd-absent", "sd-offline"):
            remove_css_class(self.me_header_dot, css_class)

        add_css_class(self.me_header_dot, {UserStatus.ONLINE: "sd-online", UserStatus.AWAY: "sd-absent"}.get(
            status, "sd-offline"))

        for away_item in self.away_items:
            self._update_away_item(away_item)

        is_offline = (status == UserStatus.OFFLINE)

        menu_state = (is_offline, config.need_config())

        if menu_state == self.me_menu_offline:
            # The same rows: made again, the one with the keyboard would lose it, and the switch would not slide
            return

        self.me_menu_offline = menu_state

        while (child := self.me_menu.get_first_child()) is not None:
            self.me_menu.remove(child)

        if not config.need_config():
            self.me_menu.append(self.me_header)
            self.me_menu.append(Gtk.Separator())

        self._append_status_rows(self.me_menu, self.me_away_item)

        if not config.need_config():
            self.me_menu.append(self.create_menu_item(_("Sign out"), "sd-fl-sign-out-symbolic", "app.sign-out"))

    def _append_status_rows(self, menu, away_item):

        from pynicotine.slskmessages import UserStatus

        if core.users is None or core.users.login_status == UserStatus.OFFLINE:
            if config.need_config():
                menu.append(self.create_menu_item(_("Sign in"), "sd-person-symbolic", "app.connect"))
                return

            menu.append(self.create_menu_item(_("Connect"), "sd-fl-plug-connected-symbolic", "app.connect"))
            return

        menu.append(away_item)
        menu.append(self.create_menu_item(_("Disconnect"), "sd-fl-plug-disconnected-symbolic", "app.disconnect"))

    def create_away_item(self):
        """"Away" with a switch: off is connected. The same row in the avatar's menu, the status bar's and the tray's.
        The menu stays open, so you see it change; the moon has its colour only when you're away."""

        content = Gtk.Box(spacing=12)
        moon = Gtk.Box(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)

        for css_class in ("sd-dot", "sd-me-status-dot", "sd-absent"):
            add_css_class(moon, css_class)

        # The whole row is the control: the switch only shows it
        switch = Gtk.Switch(valign=Gtk.Align.CENTER, can_target=False, can_focus=False, focusable=False,
                            accessible_role=Gtk.AccessibleRole.PRESENTATION)
        add_css_class(switch, "sd-dense")

        content.append(moon)
        content.append(Gtk.Label(label=_("Away"), xalign=0, hexpand=True))
        content.append(switch)

        button = Gtk.Button(child=content, accessible_role=Gtk.AccessibleRole.SWITCH)
        button.sd_moon, button.sd_switch = moon, switch
        add_css_class(button, "flat")
        add_css_class(button, "sd-me-item")
        button.connect("clicked", self.window.application.on_away)

        self.away_items.append(button)
        self._update_away_item(button)
        return button

    @staticmethod
    def _update_away_item(button):

        from pynicotine.slskmessages import UserStatus

        is_away = core.users is not None and core.users.login_status == UserStatus.AWAY
        button.sd_switch.set_active(is_away)
        button.update_state([Gtk.AccessibleState.CHECKED], [int(is_away)])

        if is_away:
            remove_css_class(button.sd_moon, "sd-off")
        else:
            add_css_class(button.sd_moon, "sd-off")

    def _close_status_menus(self, *_args):
        """Not from the clicked row: a change of status may have already replaced it."""

        self.me_button.popdown()

        if self.status_popover is not None:
            self.status_popover.popdown()

    def show_status_menu(self, parent):
        """The menu of "● Connected" in the status bar: the same rows as the avatar's menu, not a menu model, which
        can't draw a switch."""

        if self.status_popover is None:
            menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            add_css_class(menu, "sd-me-menu")
            self.status_popover = Gtk.Popover(child=menu, has_arrow=False, position=Gtk.PositionType.TOP)
            add_css_class(self.status_popover, "menu")
            add_css_class(self.status_popover, "sd-me-popover")
            add_css_class(self.status_popover, "sd-status-popover")
            self.status_away_item = self.create_away_item()
            self.status_popover.set_parent(parent)
            self._close_as_flyout(self.status_popover)

        menu = self.status_popover.get_child()

        while (child := menu.get_first_child()) is not None:
            menu.remove(child)

        self._append_status_rows(menu, self.status_away_item)
        self.status_popover.popup()

    def create_menu_item(self, label, icon_name, action_name=None):
        """A row of the avatar's menu and of the tray's, as a menu item: its icon and name, and on the right its
        shortcut."""

        content = Gtk.Box(spacing=12)
        content.append(Gtk.Image(icon_name=icon_name))
        content.append(Gtk.Label(label=label, xalign=0, hexpand=True))

        accels = self.window.application.get_accels_for_action(action_name) if action_name else []

        if accels:
            parsed, key, mods = Gtk.accelerator_parse(accels[0])

            if parsed:
                accel_label = Gtk.Label(label=windows_accelerator_text(Gtk.accelerator_get_label(key, mods)))
                add_css_class(accel_label, "sd-me-accel")
                accel_label.set_margin_start(12)
                content.append(accel_label)

        button = Gtk.Button(child=content)
        add_css_class(button, "flat")
        add_css_class(button, "sd-me-item")

        if action_name:
            button.set_action_name(action_name)
            button.connect("clicked", self._close_status_menus)

        return button

    def on_show_own_page(self, _action, _parameter, page_id):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is not None:
            users_view.show_own_profile(page_id)

    def show_collection(self):
        """From its tab: as you left it. From inside, one step each time: from the album or the artist on screen to all
        of it, to the top of the list, and to the first of its tabs. Back undoes each one."""

        own_profile = self.window.sd_users.own_profile
        is_here = self.is_in_collection()
        left_places = [place for place in self.back_stack if self._is_collection_place(place)] if is_here else []
        left_place = self._current_place() if is_here else None
        self._navigating_by_tab = True

        try:
            if not is_here:
                if self.collection_state is not None:
                    self.window.sd_users.show_own_place_state(self.collection_state)
                else:
                    self.window.sd_users.show_own_profile(COLLECTION)

            elif not own_profile.is_whole_collection():
                own_profile.show(COLLECTION)
                left_places.append(left_place)

            elif own_profile.collection_page.go_to_top():
                if left_places and left_places[-1] == left_place:
                    # The same list, as you leave it now
                    left_places.pop()

                left_places.append(left_place)

            elif own_profile.collection_page.go_to_first_kind():
                if not left_places or left_places[-1] != left_place:
                    # Or else the click before this one left it further down, and that is where back goes
                    left_places.append(left_place)

            else:
                # Already at its start: only the tab answers
                return

            own_profile.set_section()
        finally:
            self._navigating_by_tab = False

        self._start_again(*left_places[-20:])

    def _is_collection_place(self, place):
        return (place[0] == "overlay" and place[1] == "own-profile" and place[2] is not None
                and self.window.sd_users.own_profile.is_section_page(place[2][0]))

    def _go_to_start(self, group_id):
        """The tab where you already are, clicked again: to the first screen of its section. Back returns to what you
        had open."""

        page = self.window.notebook.get_current_page()
        first_tab = self.window.tabs[next(group[3][0] for group in self.GROUPS if group[0] == group_id)]
        left_place = self._main_place(page)
        restore = None

        def show():
            nonlocal restore

            if page is not first_tab.page:
                self.window.change_main_page(first_tab.page)

            if hasattr(first_tab, "sd_go_to_start"):
                restore = first_tab.sd_go_to_start()

        self.show_without_remembering(show)

        if restore is not None:
            self._start_again(("left", left_place, *restore))

        elif self._current_place() != left_place:
            self._start_again(left_place)

    def _start_again(self, *left_places):
        """Choosing a section forgets where you had been, except what you had open in that same section."""

        self.back_stack.clear()
        self.forward_stack.clear()

        self.back_stack.extend(left_places)
        self.update_back_button()

    def on_group_pressed(self, _gesture, _num_press, _x, _y, button):
        """The tab where you already are answers as you press, before anything there goes back to its start."""

        self._is_knocked = button.get_active()

        if self._is_knocked:
            self._knock_tab(button)

    def _knock_tab(self, button):

        self.tabs_line.knock(button)
        sdhere.knock_icon(button.get_child().get_first_child())

    def on_group_toggled(self, button, group_id):

        if self._updating:
            return

        if not button.get_active():
            # Once, not again when a slow click lets go
            if not self._is_knocked:
                self._knock_tab(button)

            self._is_knocked = False

        if group_id == COLLECTION:
            self.show_collection()
            self._set_active_group(COLLECTION)
            return

        if not button.get_active():
            # A tab can't be unselected by clicking it again
            self._set_active_group(self.group_of_page.get(self.current_page_id))

            if self._is_settings_visible():
                # The tab of the section under Settings shows that section, as starting again
                self._navigating_by_tab = True
                self.hide_settings()
                self._navigating_by_tab = False
                self._start_again()
            else:
                self._go_to_start(group_id)
            return

        page_id = self.last_page_of_group[group_id]
        tab = self.window.tabs.get(page_id)

        if tab is not None:
            self._navigating_by_tab = True

            try:
                self.window.change_main_page(tab.page)
            finally:
                self._navigating_by_tab = False

            self._start_again()

    def select_group_num(self, num):
        """Ctrl+1, Ctrl+2…: the main tabs, in order."""

        groups = self.get_ordered_groups()

        if num > len(groups):
            return False

        group_id = groups[num - 1][0]
        button = self.group_buttons[group_id]

        if not button.get_visible():
            return True

        if button.get_active():
            # As a click on it: it goes off, and on_group_toggled puts it on again
            button.set_active(False)
        else:
            button.set_active(True)

        return True

    def _get_tab_line_rect(self, button):
        """Where the CSS draws the line of a chosen main tab (button.sd-maintab:checked: 24×3 px, centred below)."""

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        rect = widget_rect(button, self.tabs_box)

        if rect is None:
            return None

        x, y, width, height = rect
        line_width, line_height = round(24 * get_ui_scale()), round(3 * get_ui_scale())
        return x + (width - line_width) / 2, y + height - line_height, line_width, line_height

    def _set_active_group(self, active_group_id):

        if active_group_id != self.active_group_id:
            previous_group_id, self.active_group_id = self.active_group_id, active_group_id
            self.tabs_line.slide(self.group_buttons.get(previous_group_id), self.group_buttons.get(active_group_id))

        self._updating = True

        for group_id, button in self.group_buttons.items():
            button.set_active(group_id == active_group_id)

        self._updating = False

    def on_toggle_theme(self, *_args):

        is_dark = is_dark_mode()  # "System" can be dark too
        config.sections["ui"]["dark_mode"] = not is_dark
        config.sections["ui"]["sd_theme"] = "light" if is_dark else "dark"
        set_dark_mode(not is_dark)
        self.update_theme_button()
        settings = self.window.application.sd_settings

        if settings is not None:
            # From the command palette, with "Theme" on the screen
            settings.update_values()

    # Light and dark change at once, as in Windows 11 and its apps (no fade) #

    def _get_content(self):
        return self.page_turn.get_first_child()

    def _set_content(self, widget):
        self.page_turn.set_content(widget)

    def update_theme_button(self, *_args):

        is_dark = is_dark_mode()
        self.theme_button.set_icon_name("sd-theme-dark-symbolic" if is_dark else "sd-theme-light-symbolic")
        self.theme_button.set_tooltip_text(_("Light mode") if is_dark else _("Dark mode"))

        theme_section = getattr(self, "theme_menu_section", None)

        if theme_section is not None:
            theme_section.remove_all()
            theme_section.append(_("Light mode") if is_dark else _("Dark mode"), "app.sd-toggle-theme")

    def _align_toolbars(self):
        """The fields and buttons of each page's top bar start where the card under them starts (12 px from the
        window edge)."""

        for tab in self.window.tabs.values():
            toolbar_content = next(iter(tab.toolbar), None)

            if toolbar_content is not None and tab.toolbar in (
                    self.window.search_toolbar, self.window.userbrowse_toolbar):
                # The bars of Search and Social are in the row of their tabs, which gives the spacing (search.py,
                # userbrowse.py)
                continue

            if toolbar_content is not None:
                toolbar_content.set_margin_start(12)
                toolbar_content.set_margin_end(12)

                # The first row 12 px under the tabs (the page already starts there) and 12 px above the card, the same
                # in every section
                toolbar_content.set_margin_top(0)
                toolbar_content.set_margin_bottom(12)

    # Pages that share a tab #

    def _create_sub_switchers(self):

        for _group_id, _label, _icon, page_ids, sub_labels in self.GROUPS:
            if len(page_ids) < 2 or not sub_labels:
                continue

            for page_id in page_ids:
                tab = self.window.tabs.get(page_id)

                if tab is None:
                    continue

                # Text 24 px from the window edge
                switcher = SelectorBar(valign=Gtk.Align.CENTER)
                add_css_class(switcher, "sd-subtabs")
                add_css_class(switcher, "sd-selector-bar")
                buttons = {}

                for sub_page_id, sub_label in zip(page_ids, sub_labels):
                    content = Gtk.Box(spacing=4)
                    content.append(Gtk.Label(label=sub_label))
                    count_label = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
                    add_css_class(count_label, "sd-subtab-count")
                    content.append(count_label)

                    button = Gtk.ToggleButton(child=content, active=(sub_page_id == page_id))
                    add_css_class(button, "sd-view-tab")
                    button.connect("clicked", self.on_sub_tab_clicked, sub_page_id, page_id)
                    switcher.append(button)
                    buttons[sub_page_id] = (button, count_label)

                toolbar_content = next(iter(tab.toolbar))
                toolbar_content.prepend(switcher)
                self.sub_buttons[page_id] = buttons

    def on_sub_tab_clicked(self, button, sub_page_id, page_id):

        # Each page has its own switcher: the button of the page itself stays on
        button.set_active(sub_page_id == page_id)

        if sub_page_id != page_id:
            self.window.change_main_page(self.window.tabs[sub_page_id].page)

    def after_main_page_change(self, previous_page_id):
        """Between two pages of a section, the piece of their selector slides however you go: a click on it, the speeds
        of the status bar, the palette, a notification, back…"""

        page_id = self.current_page_id

        if self._left_overlay:
            # From Settings, Help or your profile: the selector wasn't on the screen
            return

        buttons = self.sub_buttons.get(page_id, {})

        if previous_page_id != page_id and previous_page_id in buttons:
            buttons[page_id][0].get_parent().slide_from(buttons[previous_page_id][0])

        self.chat_sidebar.slide_chat_view(previous_page_id, page_id)

    # Status bar: "● Connected · You share 4,212 files (38 locked) · minimum…" … ↓ ↑ #

    def _arrange_status_bar(self):

        window = self.window
        status_button = window.user_status_button
        self.status_bar = window.status_label.get_parent().get_parent()
        add_css_class(self.status_bar, "sd-statusbar")

        status_button.get_parent().remove(status_button)
        self.status_bar.prepend(status_button)
        add_css_class(status_button, "sd-status-button")

        # Short ("📁 1,771 files · 🔒 1"), with the whole sentence in the tooltip. The folder icon says whose files they
        # are (yours, shared)
        shares_box = Gtk.Box(spacing=6)
        shares_box.append(Gtk.Image(icon_name="sd-shared-folder-symbolic", pixel_size=12))
        self.shares_files_label = Gtk.Label(xalign=0)
        shares_box.append(self.shares_files_label)
        self.shares_locked_box = Gtk.Box(spacing=6, visible=False)
        self.shares_locked_box.append(Gtk.Label(label="·"))
        self.shares_locked_box.append(Gtk.Image(icon_name="sd-lock-symbolic", pixel_size=12))
        self.shares_locked_label = Gtk.Label(xalign=0)
        self.shares_locked_box.append(self.shares_locked_label)
        shares_box.append(self.shares_locked_box)

        # A click takes you to Shared folders, where those files and locks are. As wide as its text, not as the empty
        # space up to the speeds
        self.shares_button = Gtk.Button(child=shares_box, halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        self._add_status_link(self.shares_button, window.myshares.page)
        self.status_bar.insert_child_after(self.shares_button, status_button)

        connections_button = window.download_status_button.get_parent().get_first_child()

        if connections_button is not window.download_status_button:
            # Not in the status bar; still in the transfer statistics
            connections_button.set_visible(False)

        # The status bar: status, what you share, download and upload speed. No log lines ("Rescan complete…",
        # privileges), and no button for the log pane.
        window.status_label.get_parent().set_visible(False)
        window.user_status_label.set_text(_("Disconnected"))
        self.shares_button.set_hexpand(True)

        # The scan is told in plain text (no text cursor over it); if it fails, a button takes its place
        window.scan_progress_label.set_selectable(False)
        self.scan_failed_button = Gtk.Button(
            child=Gtk.Box(spacing=6), visible=False, valign=Gtk.Align.CENTER,
            tooltip_text=_("Click to see why, in Shared folders"))
        self.scan_failed_button.get_child().append(Gtk.Image(icon_name="dialog-error-symbolic", pixel_size=12))
        self.scan_failed_button.get_child().append(Gtk.Label(label=_("Shares not updated")))
        add_css_class(self.scan_failed_button, "error")
        self._add_status_link(self.scan_failed_button, window.myshares.page)
        window.scan_progress_container.get_parent().insert_child_after(
            self.scan_failed_button, window.scan_progress_container)
        self._hide_log_pane_button(self.status_bar)

        for button, icon_name in ((window.download_status_button, "sd-arrow-download-symbolic"),
                                  (window.upload_status_button, "sd-arrow-upload-symbolic")):
            icon = button.get_child()

            while icon is not None and not isinstance(icon, Gtk.Image):
                icon = icon.get_first_child()

            if icon is not None:
                icon.set_from_icon_name(icon_name)

        # The download speed opens Downloads and the upload speed Uploads, instead of Nicotine+'s speed limit menu
        # (KiB/s and an "alternative limit" found nowhere else). The limits are in Settings › Downloads and Uploads. The
        # same icon and label move into a plain button; the menu button stays, hidden, for the code that updates it
        for menu_button, page, tooltip in (
                (window.download_status_button, window.downloads_page, _("Downloads")),
                (window.upload_status_button, window.uploads_page, _("Uploads"))):
            content = menu_button.get_child()

            if content is None:
                continue

            menu_button.set_child(None)
            child = content.get_first_child()

            while child is not None:
                # The icon's tooltip was bound to the menu button's ("Downloading (Speed / Active Users)")
                child.set_tooltip_text(None)
                child = child.get_next_sibling()

            button = Gtk.Button(child=content, tooltip_text=tooltip, valign=Gtk.Align.CENTER)
            add_css_class(button, "tabular")

            for css_class in menu_button.get_css_classes():
                if css_class.startswith("sd-"):
                    add_css_class(button, css_class)

            self._add_status_link(button, page)
            menu_button.get_parent().insert_child_after(button, menu_button)
            menu_button.set_visible(False)

    empty_text_labels = {}
    empty_title_labels = {}
    empty_buttons = {}

    def _arrange_empty_states(self):
        """Nicotine+'s empty pages (128 px grey icon and a big title) become ours: the large size of
        StateView (sdstate), with a short explanation."""

        empty_states = {
            "downloads": (
                "sd-arrow-download-symbolic", _("You haven't downloaded anything yet"), ""),  # update_empty_texts
            "uploads": (
                "sd-arrow-upload-symbolic", _("Nobody has downloaded anything from you yet"), ""),
            "userinfo": (
                "sd-users-symbolic", _("No profile is open"),
                _("Open someone's profile from a search result, a conversation or the users you follow.")),
            "private": (
                # The list beside it already says that there's no conversation
                "sd-chat-symbolic", _("Start a conversation from a user's profile"), ""),
            "userlist": (
                "sd-users-symbolic", _("You don't follow anyone yet"),
                _("You can follow someone from a conversation, from search results or from their profile.")),
            "chatrooms": (
                "sd-fl-chat-multiple-symbolic", _("You're not in any room"),
                _("Join one from “Rooms” on the left, or create one with “New room”."))
        }

        for page_id, (icon_name, title, text) in empty_states.items():
            tab = self.window.tabs.get(page_id)

            if tab is None:
                continue

            image = self._find_empty_state_image(tab.page)

            if image is None:
                continue

            image.set_from_icon_name(icon_name)
            image.set_pixel_size(-1)  # 36 px from the CSS, which follows the Windows scale
            image.remove_css_class("dim-label")
            add_css_class(image, "sd-empty-icon")

            outer_box = image.get_parent()
            outer_box.set_spacing(8)
            add_css_class(outer_box, "sd-empty-state")
            add_css_class(outer_box, "sd-state-large")
            text_box = image.get_next_sibling()

            if text_box is None:
                continue

            text_box.set_spacing(8)
            text_box.set_halign(Gtk.Align.CENTER)
            title_label = text_box.get_first_child()
            text_label = title_label.get_next_sibling() if title_label is not None else None

            if title_label is not None:
                title_label.remove_css_class("title-1")
                add_css_class(title_label, "sd-empty-title")
                title_label.set_text(title)
                self.empty_title_labels[page_id] = title_label

            if text_label is not None:
                text_label.set_text(text)
                add_css_class(text_label, "sd-empty-text")
                text_box.remove(text_label)
                text_box.insert_child_after(readable_text(text_label, centred=True), title_label)
                self.empty_text_labels[page_id] = text_label

            # Inside a card, with the main action under the text
            card = outer_box.get_parent()

            if isinstance(card, Gtk.Box):
                add_css_class(card, "sd-empty-card")
                # It scrolls: otherwise it sets the height of the window, which got taller than a 1366×768 screen
                previous = outer_box.get_prev_sibling()
                card.remove(outer_box)
                card.insert_child_after(
                    Gtk.ScrolledWindow(child=outer_box, hexpand=True, vexpand=True,
                                       hscrollbar_policy=Gtk.PolicyType.NEVER), previous)

            # No button for History nor for the downloads folder: both are always in sight at the top right
            buttons = self._get_empty_state_buttons(page_id)

            if buttons is not None:
                text_box.append(buttons)
                self.empty_buttons[page_id] = buttons

        self.update_empty_texts()

        # The history can't be read until the database opens, after the window is made
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        events.connect("start", self.update_empty_texts)

    def _get_empty_state_buttons(self, page_id):

        window = self.window
        actions = {
            "downloads": (_("Make your first search"), "sd-search-symbolic",
                          lambda *_args: window.change_main_page(window.search_page)),
            # Only while you share nothing: the same as the banner of the 30 days. No button to lock things: there's no
            # need to push people to do it
            "uploads": (_("Share a folder"), "sd-shared-folder-symbolic",
                        lambda *_args: window.application.on_preferences(page_id="shares")),
            "chatrooms": (_("All Rooms"), "sd-globe-symbolic",
                          lambda *_args: window.application.lookup_action("room-list").activate()),
            "userbrowse": None,
            "private": None
        }
        action = actions.get(page_id)

        if action is None:
            return None

        label, icon_name, callback = action
        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name=icon_name))
        text = Gtk.Label(label=label)
        content.append(text)
        button = Gtk.Button(child=content, halign=Gtk.Align.CENTER, margin_top=8)
        button.sd_label = text
        add_css_class(button, "suggested-action")
        add_css_class(button, "sd-empty-button")
        button.connect("clicked", callback)
        return button

    def update_empty_texts(self):
        """Texts with real data: your downloads folder, how many files you share."""

        text_label = self.empty_text_labels.get("downloads")

        if text_label is not None and core.downloads is not None:
            num_downloaded = self._count_finished("down")
            # The folder by its name, not the whole path inside the sentence
            folder_path = os.path.normpath(core.downloads.get_default_download_folder())
            folder_name = os.path.basename(folder_path.rstrip(os.sep)) or folder_path
            text_label.set_text(
                _("What you download will go to your “%s” folder.") % folder_name)

            title_label = self.empty_title_labels.get("downloads")
            button = self.empty_buttons.get("downloads")

            if num_downloaded:
                # "You haven't downloaded anything yet" wouldn't be true after clearing the list
                text_label.set_text(
                    _("What you've downloaded is in History and in your “%s” folder.") % folder_name)

            if title_label is not None:
                title_label.set_text(_("No downloads in the list") if num_downloaded
                                     else _("You haven't downloaded anything yet"))

            if button is not None:
                button.sd_label.set_text(_("Search for music") if num_downloaded else _("Make your first search"))

        text_label = self.empty_text_labels.get("uploads")

        if text_label is not None and core.shares is not None:
            num_files = core.shares.get_num_shared_files()
            title_label = self.empty_title_labels.get("uploads")
            button = self.empty_buttons.get("uploads")

            if button is not None:
                button.set_visible(not num_files)

            if not num_files:
                # "Your 0 files are already visible" made no sense
                if title_label is not None:
                    title_label.set_text(_("You don't share anything yet"))

                text_label.set_text(_("Share a folder so others can find your music."))
                return

            num_uploaded = self._count_finished("up")

            if num_uploaded:
                # "Nobody has downloaded anything from you yet" wouldn't be true after clearing the list
                if title_label is not None:
                    title_label.set_text(_("No uploads in the list"))

                text_label.set_text(_("The ones already made are in History."))
                return

            if title_label is not None:
                title_label.set_text(_("Nobody has downloaded anything from you yet"))

            text_label.set_text(_("Your %s files are already visible on the network.") % humanize(num_files))

    @staticmethod
    def _count_finished(direction):

        try:
            from pynicotine.gtkgui.sdcommon import get_database  # pylint: disable=import-outside-toplevel
            database = get_database()
            return database.count_all_finished(direction) if database is not None else 0

        except Exception:  # pylint: disable=broad-except
            return 0

    def _find_empty_state_image(self, widget):

        child = widget.get_first_child()

        while child is not None:
            # 128 px in the .ui file, or more at 125 % (the .ui sizes follow the Windows scale)
            if isinstance(child, Gtk.Image) and child.get_pixel_size() >= 128:
                return child

            found = self._find_empty_state_image(child)

            if found is not None:
                return found

            child = child.get_next_sibling()

        return None

    def _hide_log_pane_button(self, widget):

        child = widget.get_first_child()

        while child is not None:
            if isinstance(child, Gtk.Actionable) and child.get_action_name() == "win.show-log-pane":
                child.set_visible(False)
                return

            self._hide_log_pane_button(child)
            child = child.get_next_sibling()

    def update_shares_summary(self):

        shares = core.shares

        if shares is None:
            return

        num_files = shares.get_num_shared_files()
        num_locked = len(shares.share_dbs.get("buddy_files", {}))
        minimum = core.leechrules.get_minimum() if core.leechrules is not None else 0

        # The short line, and the detail in the tooltip, one fact per line. "1 file", not "1 files"
        files_text = ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}
        tooltip_lines = [ngettext("You share %(num)s file", "You share %(num)s files", num_files) % {
            "num": humanize(num_files)}]

        if num_locked:
            tooltip_lines.append(_("%s locked: only users with access can download them") % humanize(num_locked))

        if minimum > 0:
            tooltip_lines.append(_("Minimum to download from you: %s files") % humanize(minimum))

        if self.shares_files_label.get_text() != files_text:
            self.shares_files_label.set_text(files_text)

        self.shares_locked_label.set_text(humanize(num_locked))
        self.shares_locked_box.set_visible(bool(num_locked))
        self.shares_button.set_tooltip_text("\n".join(tooltip_lines))

        # During the first scan, "0 files" isn't true yet; "Scanned folders: …" beside it says what's going on
        is_scanning = getattr(shares, "_scanner_process", None) is not None
        self.shares_button.set_visible(bool(num_files) or not is_scanning)

    # State #

    def set_active_page(self, page_id):
        """Called when the main notebook changes page: shows its toolbar under the tabs."""

        window = self.window
        previous_page_id = self.current_page_id

        if previous_page_id and previous_page_id != page_id:
            window.tabs[previous_page_id].toolbar.set_visible(False)

        for widget in window.tabs[page_id].toolbar_end_content:
            if isinstance(widget, Gtk.Button):
                add_css_class(widget, "flat")

        window.tabs[page_id].toolbar.set_visible(True)
        self.current_page_id = page_id
        self.chat_sidebar.set_active_page(page_id)

        group_id = self.group_of_page.get(page_id)

        if group_id is not None:
            self.last_page_of_group[group_id] = page_id

        self._set_active_group(group_id)
        self.update_counts()

        if page_id in {"downloads", "uploads"}:
            self.update_empty_texts()

    def update_counts(self):

        window = self.window

        if getattr(window.notebook, "widget", None) is None:
            # The window is closing: the timer stops
            return False

        unread_main_pages = window.notebook.unread_pages

        # Chat: number of private conversations with new messages
        num_unread_chats = len(getattr(window.privatechat, "unread_pages", ()))
        # In Social, its own rows and lists say it, and the tab doesn't repeat it
        says_chats, says_mention = self.chat_sidebar.update_counts()

        num_downloading = 0

        if config.sections["souldigger"]["transfers_tab_count"]:
            num_downloading = sum(
                1 for transfer in core.downloads.transfers.values() if transfer.status == TransferStatus.TRANSFERRING)

        num_requests = getattr(window.myshares, "num_pending_requests", 0)

        for group_id, _label, _icon, page_ids, _sub_labels in self.GROUPS:
            badge = self.group_badges[group_id]
            button = self.group_buttons[group_id]
            has_news = any(window.tabs[page_id].page in unread_main_pages for page_id in page_ids)

            if group_id == "social" and num_unread_chats and says_chats:
                badge.set_text(humanize(num_unread_chats))
                badge.set_visible(True)

            elif group_id == "transfers" and num_downloading:
                # Only the files downloading right now (it can be turned off)
                badge.set_text(humanize(num_downloading))
                badge.set_visible(True)

            elif group_id == "myshares" and num_requests:
                # Who asks you for access is inside, in "With a lock"
                badge.set_text(humanize(num_requests))
                badge.set_visible(True)
            else:
                badge.set_visible(False)

            if group_id == "social":
                # Rooms only reach this tab when they mention you (chatrooms.py), and then with a dot; the number of
                # private conversations already says there's something to read
                self.group_dots[group_id].set_visible(says_mention and not num_unread_chats)
                remove_css_class(button, "sd-has-news")

            elif has_news:
                add_css_class(button, "sd-has-news")
            else:
                remove_css_class(button, "sd-has-news")

        self.update_shares_summary()

        # Downloads 7 | Uploads 6: only what is on its way (downloading, waiting or in the queue), as a browser's
        # download manager; finished, failed, denied or paused ones don't count
        on_their_way = {TransferStatus.TRANSFERRING, TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED,
                        TransferStatus.QUEUED_PRIVILEGED, TransferStatus.GETTING_STATUS}
        # Plus the ones that finished in the last hour, so at a glance you see what you've done lately too; they leave
        # the count on their own once the hour has passed
        recent_since = time.time() - 3600

        def count(page):
            # Albums (folders of one person), as the status bar ("42 albums") and the rows of the list, not files: one
            # unit in one place
            albums = set()

            for transfer in page.transfer_list:
                is_counted = transfer.status in on_their_way

                if not is_counted and transfer.status == TransferStatus.FINISHED:
                    finished_at = page._get_finished_at(transfer)  # pylint: disable=protected-access
                    is_counted = bool(finished_at and finished_at >= recent_since)

                if is_counted:
                    albums.add((transfer.username, transfer.virtual_path.rpartition("\\")[0]))

            return len(albums)

        counts = {
            "downloads": count(window.downloads),
            "uploads": count(window.uploads)
        }

        for buttons in self.sub_buttons.values():
            for sub_page_id, (_button, count_label) in buttons.items():
                count = counts.get(sub_page_id)

                if count:
                    count_label.set_text(humanize(count))
                    count_label.set_visible(True)
                    # Says what it counts: what's on its way, and what finished in the last hour
                    count_label.set_tooltip_text(
                        ngettext("%(num)s folder on its way or finished in the last hour",
                                 "%(num)s folders on their way or finished in the last hour", count)
                        % {"num": humanize(count)})
                else:
                    count_label.set_visible(False)

        return True
