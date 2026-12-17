# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: Users (W-Usuaris, D-303; the whole width since D-380).

The first tab of Users (D-472, D-486): «Following / Discover / Banned / Browsed lately» and ···, filtered
by the section's «Username» field. Below, the list the whole width: status, name, Digsikah mark, bell,
your private note, what they share and your relationship (groups and access, or the ban), with Browse,
Message and ··· on the row. A click opens their tab, on Profile.

It takes the place of Nicotine+'s buddy list and profile pages. Following is the Digsikah
database's list (D-258), kept in step with Nicotine+'s buddy list, which still sends the connection
alerts."""

import time

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine import sdbrowsecache
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.sdbell import time_ago
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize


def _get_database():

    if core.souldigger is not None and core.souldigger.db is not None and core.souldigger.db.is_open:
        return core.souldigger.db

    return None


def is_following(username):

    database = _get_database()
    person = database.get_person(username) if database is not None else None

    return bool(person is not None and person["following"]) or username in core.buddies.users


def follow(username):
    """Follow someone: the database's list, and Nicotine+'s buddy list for the connection alerts."""

    database = _get_database()

    if database is not None:
        person = database.get_person(username)
        database.follow(username, notify_status=bool(person is not None and person["notify_status"]))

    if username not in core.buddies.users:
        core.buddies.add_buddy(username)


def unfollow(username):

    database = _get_database()

    if database is not None:
        database.unfollow(username)

    if username in core.buddies.users:
        core.buddies.remove_buddy(username)


def is_alerting(username):
    """If you get an alert when they come online, go away or go offline (D-677)."""

    database = _get_database()
    person = database.get_person(username) if database is not None else None

    if person is not None and person["notify_status"]:
        return True

    return username in core.buddies.users and core.buddies.users[username].notify_status


def set_alert(username, notify):
    """Turn on or off the alert when they come online (D-677). Turning it on follows them, if you don't yet:
    the server only tells us about the people in the buddy list."""

    database = _get_database()

    if notify and not is_following(username):
        follow(username)

    if database is not None and is_following(username):
        database.follow(username, notify_status=notify)

    if username in core.buddies.users:
        core.buddies.set_buddy_notify(username, notify)


def toggle_follow(username):
    """The «Follow» / «Following» button does the same everywhere: follow, or stop following."""

    if is_following(username):
        unfollow(username)
    else:
        follow(username)


def show_follow_state(button, username):
    """The button shows if you follow them, as on their profile: «Following» (click to stop) or «Follow».
    The button's child is a box with an icon and a label."""

    child = button.get_child()
    icon = child.get_first_child() if child is not None else None
    label = icon.get_next_sibling() if icon is not None else None

    if icon is None or label is None:
        return

    if is_following(username):
        # D-760: ✓, as the same button on their page and beside a chat (D-756: the person alone means «Profile»)
        icon.set_from_icon_name("sd-checkmark-symbolic")
        label.set_text(_("Following"))
        button.set_tooltip_text(_("Click to stop following them"))
    else:
        icon.set_from_icon_name("sd-person-add-symbolic")
        label.set_text(_("Follow"))
        # Only its icon when there's no room for the name (D-760): the name goes to the tooltip
        button.set_tooltip_text(None if label.get_visible() else label.get_text())


class _Column(Gtk.Widget):
    """A column of the list with the same width in every row and in the header, so they stay aligned (PC
    review V6). D-549: the columns don't grow with the window any more; in a narrow one they give up width
    down to what their content can't do without."""

    __gtype_name__ = "DigsikahUsersColumn"

    def __init__(self, child, width):

        super().__init__(hexpand=False)
        self.width = width
        self.child = child
        child.set_parent(self)

    def do_measure(self, orientation, for_size):

        minimum, natural, minimum_baseline, natural_baseline = self.child.measure(orientation, for_size)

        if orientation == Gtk.Orientation.HORIZONTAL:
            # The Windows scale, as width_request has (install_px_scaling)
            width = int(self.width * get_ui_scale() + 0.5)
            return min(minimum, width), width, -1, -1

        return minimum, natural, minimum_baseline, natural_baseline

    def do_size_allocate(self, width, height, baseline):
        self.child.allocate(width, height, baseline, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


def _label(text="", css_classes=(), xalign=0, ellipsize=True, wrap=False, hexpand=False):

    label = Gtk.Label(label=text, xalign=xalign, wrap=wrap, hexpand=hexpand)

    if wrap:
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)

    elif ellipsize:
        label.set_ellipsize(Pango.EllipsizeMode.END)
        sdlayout.full_text_when_cut(label)  # D-569

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


def _icon_button(icon_name, text=None, tooltip_text=None, css_classes=()):

    if text is None:
        button = Gtk.Button(icon_name=icon_name, tooltip_text=tooltip_text, valign=Gtk.Align.CENTER)
    else:
        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name=icon_name))
        content.append(Gtk.Label(label=text))
        button = Gtk.Button(child=content, tooltip_text=tooltip_text, valign=Gtk.Align.CENTER)

    for css_class in css_classes:
        add_css_class(button, css_class)

    return button


def _clear(box):

    child = box.get_first_child()

    while child is not None:
        next_child = child.get_next_sibling()
        box.remove(child)
        child = next_child


class UsersView:

    VIEWS = ("following", "banned")

    # D-486: Person · They share · Relationship; what you downloaded from each other is in their profile.
    # D-549 (an exception to D-519): usernames are short, so the columns go right after the name and the room
    # left stays empty at the end, with the row's actions right after the last column
    COLUMN_WIDTHS = (300, 110, 280)
    NARROW_HIDDEN_COLUMNS = (1,)
    SUGGESTIONS_MAXIMUM = 6
    SIDE_PANE_WIDTH = 360   # D-633: as the people of a room and a person's card in a chat
    LIST_MIN_WIDTH = 560    # under this, the side pane hides (D-572)

    def __init__(self, window):

        self.window = window
        self.view_id = "following"
        self.discover_page = None
        self.selected_username = None
        self.descriptions = {}      # username: description from their profile
        self.pictures = {}          # username: picture bytes
        self.rows = {}              # username: list row
        self.person_menu = None
        self._refresh_timer_id = None
        self._menu_user_popup = None
        self._group_names = {}      # username: [names of your groups they're in]
        self._access = {}           # username: (has access, expiry or None)
        self._news_counts = {}      # username: new folders in the last 30 days (D-381)
        self._suggested = set()     # usernames in «You might want to follow» (D-549)
        self.stats_received = set()  # usernames whose numbers the server has sent: a 0 is then a real 0 (D-730)
        self.is_compact = False     # window under 1008 px (D-401)
        self.number_columns = []
        self.relationship_columns = []  # the header's first, then the rows'

        # D-380: no list on the left and short card on the right any more. One bar on top and the
        # list the whole width; a click opens their whole profile (D-372). No top margin: the page
        # already starts under the tabs, as the other sections (D-375).
        self.people_widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=12,
                                     margin_end=12, margin_bottom=12, margin_top=0, hexpand=True, vexpand=True)
        add_css_class(self.people_widget, "sd-users-view")
        sdlayout.connect_compact(self.on_compact_changed)

        self.people_widget.append(self._build_toolbar())

        # D-512: one list (following or banned) and Discover
        # D-633: the list on the left and, beside it, a side pane with what happens around you: the news of
        # the people you follow (D-381) and «You might want to follow» (D-549). Not a card of the chosen person
        # (D-380 took it out: it repeated the profile); a click still opens their tab
        people_box = Gtk.Box(spacing=12, hexpand=True, vexpand=True)
        people_box.append(self._build_list_card())
        self.side_pane = side_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, vexpand=True)
        side_pane.set_size_request(self.SIDE_PANE_WIDTH, -1)
        add_css_class(side_pane, "sd-users-side-pane")
        side_pane.append(self._build_news_card())
        side_pane.append(self._build_suggestions_card())
        # D-746: 360 px, whatever the names in it; a long folder name in the news made it as wide as the name
        people_box.append(sdlayout.side_column(side_pane, self.LIST_MIN_WIDTH, fixed_width=True))
        self.view_stack = Gtk.Stack(hexpand=True, vexpand=True)
        self.view_stack.add_named(people_box, "people")
        self.people_widget.append(self.view_stack)

        # D-472: Users and Browse are one section. This is its first tab («Your people»); each person you open
        # is a tab of their own, with «Profile» and «Folders». The person's profile view is one, and goes into
        # the tab you're looking at
        from pynicotine.gtkgui.sdpersonprofile import PersonProfileView
        self.person_profile = PersonProfileView(self)
        Accelerator("Escape", self.person_profile.widget, self.on_person_profile_escape)

        # Inside a tab, the tab says whose it is: no «← Users › name» row
        self.person_profile.widget.get_first_child().set_visible(False)

        # D-485: what's yours (profile, history, statistics) isn't in Users. The avatar at the top right opens
        # it in the place of the content, with ← in the title bar, as Settings
        from pynicotine.gtkgui.sdprofile import OwnProfileView
        self.own_profile = OwnProfileView(self)
        Accelerator("Escape", self.own_profile.widget, self.on_own_profile_escape)

        self.widget = self.people_widget

        self.more_menu = PopupMenu(window.application)
        self.more_menu.add_items(
            ("#" + _("Send them a folder…"), self.on_send_folder),
            ("#" + _("Copy username"), self.on_copy_username),
            ("#" + _("Gift privileges…"), self.on_gift_privileges)
        )
        self.more_menu.update_model()

        for event_name, callback in (
            ("add-buddy", self.queue_refresh),
            ("buddy-notify", self.queue_refresh),
            ("ban-user", self.queue_refresh),
            ("remove-buddy", self.queue_refresh),
            ("server-disconnect", self.queue_refresh),
            ("server-login", self.on_server_login),
            ("unban-user", self.queue_refresh),
            ("ignore-user", self.queue_refresh),
            ("unignore-user", self.queue_refresh),
            ("souldigger-follow-news", self.queue_refresh),
            ("user-country", self.on_user_country),
            ("user-info-response", self.on_user_info_response),
            ("user-interests", self.on_user_interests),
            ("user-stats", self.on_user_stats),
            ("user-status", self.on_user_status)
        ):
            events.connect(event_name, callback)

        self.refresh_list()

    # Page #

    def install(self, userbrowses):
        """D-472: the «People» tab of Users, the first one, which can't be closed."""

        userbrowses.sd_install_home(self.widget)
        self.widget.connect("map", self.on_map)

    def on_map(self, *_args):
        self.refresh_list()

    def show_user(self, username, switch_page=True):
        """Someone's profile, opened from anywhere: their tab in Users, on «Profile»."""

        own_username = core.users.login_username or config.sections["server"]["login"]

        if not username:
            username = own_username

        if not username:
            return

        if username == own_username:
            self.show_own_profile(switch_page=switch_page)
            return

        self.show_person(username)
        self.window.userbrowse.sd_open_person(username, "profile", switch_page=switch_page)

    def show_person_profile(self, username):
        self.show_user(username)

    def hide_person_profile(self):
        self.window.userbrowse.sd_show_home()
        self._select_row(self.selected_username)

    def _go_back_first(self):
        """D-480: if you came from another section (a profile from the chat…), Esc takes you back there"""

        chrome = getattr(self.window, "sd_chrome", None)
        return chrome is not None and bool(chrome.back_stack) and chrome.go_back()

    def on_person_profile_escape(self, *_args):

        borrowed_by = getattr(self.person_profile, "sd_borrowed_by", None)

        if borrowed_by is not None and self.person_profile.widget.is_ancestor(borrowed_by.widget):
            # D-728: beside a private chat the profile is the first tab (there's no overview to go back to):
            # Esc is left to the chat
            return False

        if not self._go_back_first():
            self.hide_person_profile()

        return True

    def show_own_profile(self, page_id=None, switch_page=True):
        """D-485: Profile · History · Statistics, from the avatar, in the place of the content as Settings."""

        if not switch_page:
            return

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is None:
            return

        self.own_profile.sd_in_tab = False
        chrome.settings_back_handlers["own-profile"] = self.own_profile.go_back
        # D-517: back from Settings, someone's profile… comes to the same page of yours
        chrome.register_overlay_place("own-profile", _("Your profile"), self.own_profile.get_place_state,
                                      self._show_own_place_state)
        chrome.show_settings(self.own_profile.widget, name="own-profile")
        self.own_profile.show(page_id or "profile")

    def show_following(self):
        """D-567: «Following · N» on your profile leads here."""

        self.hide_own_profile()
        self.window.userbrowse.sd_show_home()
        self.view_buttons["following"].set_active(True)

    def hide_own_profile(self):

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is not None:
            chrome.hide_settings()

    def _show_own_place_state(self, state):
        self.show_own_profile(state[0])
        self.own_profile.show_place_state(state)

    def on_own_profile_escape(self, *_args):

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is not None:
            # D-517: Esc is back: History › your profile first (D-509), then where you were before
            chrome.go_back()

        elif not self.own_profile.go_back():
            self.hide_own_profile()

        return True

    # The bar on top #

    def _build_toolbar(self):

        toolbar = self.toolbar = Gtk.Box(spacing=8)

        tabs = self.view_tabs = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        add_css_class(tabs, "sd-users-tabs")
        add_css_class(tabs, "sd-selector-bar")
        self.view_buttons = {}
        group_button = None

        # D-512: only Following · Discover. Banned users open from ···; the names you browsed lately are under
        # the «Username» field (Down key). «banned» is still a view of the selector, without a button
        for view_id, title in (
            ("following", _("Following")),
            ("discover", _("Discover")),
            ("banned", _("Banned people"))
        ):
            button = Gtk.ToggleButton(label=title, group=group_button, active=(view_id == self.view_id),
                                      visible=(view_id != "banned"))
            add_css_class(button, "sd-view-tab")
            button.connect("toggled", self.on_view_toggled, view_id)
            tabs.append(button)
            self.view_buttons[view_id] = button
            group_button = group_button or button

        toolbar.append(tabs)

        # In «Banned users», a way back to the people you follow
        back_content = Gtk.Box(spacing=8)
        back_content.append(Gtk.Image(icon_name="sd-arrow-left-symbolic"))
        back_content.append(Gtk.Label(label=_("Banned users")))
        self.banned_back_button = Gtk.Button(child=back_content, valign=Gtk.Align.CENTER, visible=False,
                                             tooltip_text=_("Back to the users you follow"))
        add_css_class(self.banned_back_button, "flat")
        self.banned_back_button.connect("clicked", lambda *_args: self.view_buttons["following"].set_active(True))
        toolbar.append(self.banned_back_button)

        # D-486: one field for the whole section, «Username» above the tabs: it filters this list while you
        # write, and Enter opens the person. Here only what's rarely used, in ···
        more_button = self.more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                                        valign=Gtk.Align.CENTER)
        add_css_class(more_button, "sd-icon-button")
        self.home_menu = PopupMenu(self.window.application)
        self.home_menu.add_items(
            ("#" + _("Banned users…"), self.on_show_banned),
            ("", None),
            ("#" + _("Open a saved list…"), self.on_open_saved_list),
            ("#" + _("Forget recent names"), self.on_forget_recent)
        )
        self.home_menu.update_model()
        self.home_menu.set_menu_button(more_button)
        toolbar.append(more_button)

        return toolbar

    def on_open_saved_list(self, *_args):
        self.window.application.lookup_action("load-shares-from-disk").activate()

    def on_show_banned(self, *_args):
        self.view_buttons["banned"].set_active(True)

    def on_forget_recent(self, *_args):
        """The names under «Username» (Down key), browsed lately."""

        from pynicotine.gtkgui.sdbrowsehome import forget_browsed  # pylint: disable=import-outside-toplevel

        forget_browsed()
        self.window.userbrowse.update_sd_recent_names()

    def on_compact_changed(self, is_compact):
        """D-401: in a narrow window, the bar's buttons keep their icon (the name goes to the tooltip) and
        the list keeps the person, the relationship and the actions."""

        self.is_compact = is_compact

        for column in self.number_columns:
            column.set_visible(not is_compact)

    # News of the people you follow (D-381, D-387) #

    def _build_news_card(self):

        # Coherència 17-12 (4): a box as the other side panes (Locks, In the room): its 48 px header with the line on
        # the line of the list's header beside it (D-546, D-625), and its content 16 px from the edges
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-users-news")
        add_css_class(card, "sd-users-side-card")

        header, self.news_title = sdlayout.card_header(card)
        self.news_fold_button = Gtk.Button(valign=Gtk.Align.CENTER)
        add_css_class(self.news_fold_button, "flat")
        add_css_class(self.news_fold_button, "sd-icon-button")
        self.news_fold_button.connect("clicked", self.on_news_fold_clicked)
        header.append(self.news_fold_button)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(content, "sd-users-news-content")
        card.append(content)

        self.news_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=1,
                                    min_children_per_line=1, column_spacing=8, row_spacing=4)
        add_css_class(self.news_box, "sd-users-news-list")
        content.append(self.news_box)

        self.news_empty = _label(css_classes=("sd-t2",), wrap=True)
        content.append(self.news_empty)
        self.news_content = content

        self.news_card = card
        return card

    def on_news_fold_clicked(self, *_args):

        config.sections["souldigger"]["users_news_folded"] = not config.sections["souldigger"].get(
            "users_news_folded", False)
        self.refresh_news()

    def refresh_news(self):

        follow_news = core.follownews
        is_shown = (self.view_id == "following" and follow_news is not None and follow_news.is_enabled()
                    and bool(self.get_following()))

        if not is_shown:
            self.news_card.set_visible(False)
            self._news_counts = {}
            return

        self._news_counts = follow_news.count_news()
        rows = follow_news.get_news(limit=8)

        # D-633: in the side pane it's always there, with what will show in it when there's nothing yet
        self.news_card.set_visible(True)
        is_folded = config.sections["souldigger"].get("users_news_folded", False)
        num_news = sum(self._news_counts.values())

        self.news_title.set_label(_("News from people you follow"))
        self.news_title.set_tooltip_text(
            ngettext("%(num)s new folder in the last 30 days", "%(num)s new folders in the last 30 days", num_news)
            % {"num": humanize(num_news)} if num_news else None)
        self.news_fold_button.set_icon_name("sd-chevron-down-symbolic" if is_folded else "sd-chevron-up-symbolic")
        self.news_fold_button.set_tooltip_text(_("Expand") if is_folded else _("Collapse"))

        while (child := self.news_box.get_first_child()) is not None:
            self.news_box.remove(child)

        for row in rows:
            self.news_box.append(self._build_news_item(row))

        self.news_content.set_visible(not is_folded)
        self.news_box.set_visible(bool(rows) and not is_folded)
        self.news_empty.set_visible(not rows and not is_folded)
        self.news_empty.set_label(_("Nothing new yet. Once a day, while they're online, we check the list of each "
                                    "person you follow and show the folders they add here."))
        self.news_fold_button.set_visible(bool(rows))

    def _build_news_item(self, row):
        """A new folder: its name, who and when. A click opens it in Browse."""

        from pynicotine.gtkgui.sdbell import time_ago  # pylint: disable=import-outside-toplevel

        username = row["username"]
        folder_path = row["folder_path"]
        parts = [part for part in folder_path.split("\\") if part]
        name = parts[-1] if parts else folder_path

        content = Gtk.Box(spacing=8)
        icon = Gtk.Image(icon_name="sd-folder-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-users-news-icon")
        content.append(icon)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        texts.append(_label(name, css_classes=("sd-users-news-name",)))
        texts.append(_label(f"{username} · {time_ago(row['first_seen'])}", css_classes=("sd-t2", "sd-small")))
        content.append(texts)

        button = Gtk.Button(child=content, tooltip_text=folder_path)
        add_css_class(button, "flat")
        add_css_class(button, "sd-users-news-item")
        button.connect("clicked", self.on_news_item_clicked, username, folder_path)
        return button

    @staticmethod
    def on_news_item_clicked(_button, username, folder_path):
        # The path ends with «\\»: Browse opens that folder with no file chosen
        core.userbrowse.browse_user(username, path=folder_path + "\\")

    # The list #

    def _put(self, row_box, index, widget):
        """Column «index» of a row or of the header. The last one (the row's actions) takes the room left."""

        if index >= len(self.COLUMN_WIDTHS):
            column = Gtk.Box(hexpand=True)
            widget.set_hexpand(False)
            widget.set_halign(Gtk.Align.START)
            column.append(widget)
            row_box.append(column)
            return

        widget.set_hexpand(True)
        column = _Column(widget, self.COLUMN_WIDTHS[index])
        row_box.append(column)

        if index in self.NARROW_HIDDEN_COLUMNS:
            # D-401: the numbers go away in a narrow window; the profile has them
            column.set_visible(not self.is_compact)
            self.number_columns.append(column)

        if index == 2:
            self.relationship_columns.append(column)

    def _build_list_card(self):

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-users-list-card")

        # Coherència 17-12 (1): a title over the list, as every box beside another (D-625): «3 users you follow»
        _header, self.list_title = sdlayout.card_header(card, margin=12)

        self.header = Gtk.Box(spacing=12)
        add_css_class(self.header, "sd-users-header")
        self.header_labels = []

        for index in range(len(self.COLUMN_WIDTHS) + 1):
            label = _label(css_classes=("sd-t2",))
            self.header_labels.append(label)
            self._put(self.header, index, label)

        card.append(sdlayout.shrinkable(self.header))

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.list_box, "sd-users-list")
        self.list_box.connect("row-activated", self.on_row_activated)

        # U-6: type to jump to a person, as in File Explorer
        def get_people_rows():
            return [row for row in self.list_box if getattr(row, "sd_username", None) and row.get_child_visible()]

        def select_person(position):
            row = get_people_rows()[position]
            row.grab_focus()

        sdlayout.add_type_ahead(self.list_box, lambda: len(get_people_rows()),
                                lambda position: get_people_rows()[position].sd_username, select_person)

        # D-404: the same empty screen as every section
        self.state_view = StateView("sd-users-symbolic")
        self.empty_box = self.state_view.widget

        list_content = self.list_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        list_content.append(self.list_box)
        list_content.append(self.empty_box)

        scroll = self.list_scroll = Gtk.ScrolledWindow(child=list_content, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                                       vexpand=True)
        card.append(scroll)
        self.list_card = card
        return card

    # D-549: «You might want to follow», under a short list #

    def _build_suggestions_card(self):
        """Sparse state: when you follow few people, the list is as tall as what it has and, under it, the people
        you downloaded from and don't follow yet, in tiles as «Find a room» (D-538). Only people you dealt
        with: new people with your tastes, and who downloads from you, are in Discover."""

        from pynicotine.gtkgui.sdchat import ROOM_TILE_WIDTH  # pylint: disable=import-outside-toplevel

        self.suggestions_tile_width = ROOM_TILE_WIDTH

        card = self.suggestions_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True,
                                               visible=False)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-users-suggestions")
        add_css_class(card, "sd-users-side-card")

        # Coherència 17-12 (4): the same box as the news above it, with its 48 px header and line (D-625)
        sdlayout.card_header(card, _("You might want to follow"))

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        add_css_class(content, "sd-room-directory")
        content.append(_label(_("Users you downloaded music from and don't follow yet"), css_classes=("sd-t2",),
                              wrap=True))

        discover_content = Gtk.Box(spacing=8)
        discover_content.append(Gtk.Label(label=_("New people with your tastes, in Discover")))
        discover_content.append(Gtk.Image(icon_name="sd-chevron-right-symbolic"))
        discover_button = Gtk.Button(child=discover_content, valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
        add_css_class(discover_button, "flat")
        discover_button.connect("clicked", lambda *_args: self.show_discover())

        self.suggestions_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                           min_children_per_line=1, max_children_per_line=1, column_spacing=12,
                                           row_spacing=8, valign=Gtk.Align.START)
        content.append(self.suggestions_box)
        self.suggestions_empty = _label(_("When you download music from someone you don't follow, you'll see them "
                                          "here."), css_classes=("sd-t2",), wrap=True)
        content.append(self.suggestions_empty)
        content.append(discover_button)

        card.append(Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        return card

    def _get_suggestions(self, following, database):

        if database is None or self.view_id != "following":
            return []

        own_username = core.users.login_username or config.sections["server"]["login"]
        following = set(following)
        banned = set(self._get_banned())
        suggestions = []

        for username, num_folders, num_files, last_at in database.get_download_sources():
            if username in following or username in banned or username == own_username:
                continue

            suggestions.append((username, num_folders, num_files, last_at))

            if len(suggestions) >= self.SUGGESTIONS_MAXIMUM:
                break

        return suggestions

    def _suggestion_tile(self, username, num_folders, num_files, last_at):

        status = self._get_status(username)
        tile = Gtk.Box(spacing=12)
        add_css_class(tile, "sd-room-resource")

        avatar = PersonAvatar(username, status=status).widget
        avatar.set_valign(Gtk.Align.CENTER)
        tile.append(avatar)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        name_row = Gtk.Box(spacing=6)
        name_label = _label(username)
        add_css_class(name_label, "sd-bubble-transfer-title")
        name_row.append(name_label)

        if status == UserStatus.AWAY:
            name_row.append(_label(_("away"), css_classes=("sd-t2",)))

        elif status == UserStatus.OFFLINE:
            name_row.append(_label(_("offline"), css_classes=("sd-t2",)))

        texts.append(name_row)

        if num_folders > 1 or num_files == 1:
            downloaded = ngettext("You downloaded %(num)s folder from them", "You downloaded %(num)s folders from them",
                                  num_folders) % {"num": humanize(num_folders)}
        else:
            downloaded = ngettext("You downloaded %(num)s file from them", "You downloaded %(num)s files from them",
                                  num_files) % {"num": humanize(num_files)}

        if last_at:
            downloaded = f"{downloaded} · {time_ago(last_at)}"

        downloaded_label = _label(downloaded, css_classes=("sd-t2",))
        downloaded_label.set_tooltip_text(downloaded)
        texts.append(downloaded_label)

        shared_files = self._get_num_files(username) or sdbrowsecache.get_saved_num_files(username)

        if shared_files:
            texts.append(_label(ngettext("They share %(num)s file", "They share %(num)s files", shared_files)
                                % {"num": humanize(shared_files)}, css_classes=("sd-t2",)))

        tile.append(texts)

        button = with_icon(Gtk.Button(label=_("Follow"), valign=Gtk.Align.CENTER,
                                      tooltip_text=_("Add them to the users you follow")), "sd-person-add-symbolic")
        button.connect("clicked", self.on_follow, username)
        tile.append(button)

        # Their name and the rest of the tile open their profile, as a row of the list
        click = Gtk.GestureClick()
        click.connect("released", lambda *_args: self.on_suggestion_clicked(username))
        name_label.add_controller(click)
        return tile

    def on_suggestion_clicked(self, username):
        self.show_person(username)
        self.show_person_profile(username)

    def _refresh_suggestions(self, following, database, query):
        """The list shrinks to what it has, with the tiles under it, only when there's someone to suggest."""

        suggestions = [] if query else self._get_suggestions(following, database)
        is_sparse = bool(suggestions)

        child = self.suggestions_box.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
            self.suggestions_box.remove(child)
            child = next_child

        self._suggested = set()

        for username, num_folders, num_files, last_at in suggestions:
            core.users.watch_user(username, context="sdusers")
            self.suggestions_box.append(self._suggestion_tile(username, num_folders, num_files, last_at))
            self._suggested.add(username)

            # Tiles aren't chosen as rows: only their button does something
            flow_child = self.suggestions_box.get_last_child()
            flow_child.set_focusable(False)
            add_css_class(flow_child, "sd-room-tile-child")

        # D-633: in the side pane, always (with a line when there's nobody); the list keeps its whole height
        self.suggestions_card.set_visible(True)
        self.suggestions_empty.set_visible(not is_sparse)
        self.side_pane.set_visible(self.view_id == "following")

    def on_view_toggled(self, button, view_id):

        if not button.get_active():
            return

        self.view_id = view_id
        userbrowses = getattr(self.window, "userbrowse", None)

        if userbrowses is not None:
            userbrowses.sd_update_field_visibility()  # D-733

        if view_id == "discover":
            self._show_discover_view()
            return

        self._put_view_tabs_back()
        self.banned_back_button.set_visible(view_id == "banned")
        self.view_stack.set_visible_child_name("people")
        self.refresh_list()

    # Discover (D-491): users with tastes like yours and what they have, instead of «Suggestions» #

    def _show_discover_view(self):

        if self.discover_page is None:
            from pynicotine.gtkgui.sddiscover import DiscoverPage  # pylint: disable=import-outside-toplevel

            self.discover_page = DiscoverPage(self.window.search)
            self.discover_page.content.set_visible(True)

            # The section already has its margins. D-519: the same air under the boxes as in every section.
            # D-622: your tastes are inside the left box now, so the boxes are the page's only row
            for child in self.discover_page.content:
                child.set_margin_start(0)
                child.set_margin_end(0)
                child.set_margin_bottom(0)

            self.view_stack.add_named(self.discover_page.container, "discover")

        # The selector stays at the start of the section's first row (Users' own, userbrowse.py), as in every view
        self.toolbar.set_visible(False)
        self.view_stack.set_visible_child_name("discover")

    def _put_view_tabs_back(self):

        self.toolbar.set_visible(True)

    def show_discover(self):

        self.window.userbrowse.sd_show_home()
        self.view_buttons["discover"].set_active(True)

    def get_query(self):
        """D-486: what you're writing in «Username», on this tab, filters the list."""

        userbrowses = self.window.userbrowse

        if userbrowses.get_current_page() != userbrowses.sd_home_page:
            return ""

        # D-748: the field of Social, on top of the list
        chrome = getattr(self.window, "sd_chrome", None)
        sidebar = getattr(chrome, "chat_sidebar", None)

        if sidebar is not None:
            return sidebar.search_entry.get_text().strip()

        return self.window.userbrowse_entry.get_text().strip()

    def on_query_changed(self, *_args):

        if self.view_id in self.VIEWS and self.widget.get_mapped():
            self.refresh_list()

    def queue_refresh(self, *_args):

        if self._refresh_timer_id is None:
            self._refresh_timer_id = GLib.timeout_add(150, self._refresh_now)

    def _refresh_now(self):

        self._refresh_timer_id = None
        self.refresh_list()

        if self.person_profile.widget.get_mapped():
            self.person_profile.refresh()

        return False

    def get_following(self):

        database = _get_database()
        usernames = set(core.buddies.users)

        if database is not None:
            usernames.update(database.get_following())

        return sorted(usernames, key=str.lower)

    def _get_banned(self):

        database = _get_database()

        if database is None:
            return []

        return [row["username"] for row in database.get_bans()]

    def _load_relationships(self, database):
        """Groups and access of everyone at once, for the «Relationship» column."""

        self._group_names = {}
        self._access = {}

        if database is None:
            return

        groups = {row["id"]: row["name"] for row in database.get_groups()}

        for group_id, name in groups.items():
            for username in database.get_group_members(group_id):
                self._group_names.setdefault(username, []).append(name)

        for grant in database.get_grants():
            usernames = [grant["username"]] if grant["username"] else (
                database.get_group_members(grant["group_id"]) if grant["group_id"] in groups else [])

            for username in usernames:
                _has_access, expiry = self._access.get(username, (True, None))

                if grant["expires_at"]:
                    expiry = min(expiry or grant["expires_at"], grant["expires_at"])

                self._access[username] = (True, expiry)

    def refresh_list(self):

        if self.view_id not in self.VIEWS:
            # «Browsed lately» (D-472)
            if self.window.userbrowse.sd_home is not None:
                self.window.userbrowse.sd_home.refresh()
            return

        _clear(self.list_box)
        self.rows.clear()
        self.number_columns = self.number_columns[:len(self.NARROW_HIDDEN_COLUMNS)]  # the header's
        self.relationship_columns = self.relationship_columns[:1]
        query = self.get_query().lower()
        matches = (lambda username: query in username.lower()) if query else (lambda _username: True)
        database = _get_database()
        self._load_relationships(database)
        self.refresh_news()

        usernames = {
            "following": self.get_following,
            "banned": self._get_banned
        }[self.view_id]()

        for index, text in enumerate((
            _("Person"), _("They share"),
            _("What the ban covers") if self.view_id == "banned" else _("Relationship"), ""
        )):
            self.header_labels[index].set_label(text)

        for username in usernames:
            if matches(username):
                self._add_person_row(username, database)

        # Recorregut 16-12 (17): «Relationship» says your groups and the access you gave. When nobody in the list
        # has any, the column was a row of «—»: it goes away until someone has one (no empty column, D-751)
        has_relationship = self.view_id != "following" or any(
            self._relationship_text(username, database)[0] != "—" for username in self.rows)

        for column in self.relationship_columns:
            column.set_visible(has_relationship)

        num_people = len(usernames)
        self.list_title.set_label(
            ngettext("%s user you follow", "%s users you follow", num_people) % humanize(num_people)
            if self.view_id == "following"
            else ngettext("%s banned user", "%s banned users", num_people) % humanize(num_people))

        self._mark_selected_row()
        self._update_empty_state(bool(usernames), query)
        self._refresh_suggestions(usernames, database, query)

    def _update_empty_state(self, has_people, query):

        has_rows = bool(self.rows)
        self.header.set_visible(has_rows)
        self.empty_box.set_visible(not has_rows)

        if has_rows:
            return

        icon_name = "sd-users-symbolic"
        button_label = callback = None

        if has_people and query:
            icon_name = "sd-search-symbolic"
            title = _("Nobody matches “%s”.") % self.get_query()
            # D-553 (4): what you can do
            text = _("Press Enter to open their profile.")

        elif self.view_id == "following":
            # W-Buides: nobody followed yet
            title = _("You don't follow anyone yet")
            # D-751: no «chat» since Social (D-748)
            text = _("You can follow someone from a conversation, from search results or from their profile. "
                     "Discover shows users with tastes like yours, and who downloads a lot from you.")
            button_label, callback = _("Discover"), self.show_discover

        else:
            icon_name = "sd-prohibited-symbolic"
            title = _("You haven't banned anyone")
            text = _("Someone you ban can't download from you or browse your folders. You can ban "
                     "someone from their profile or from the right-click menu.")

        self.state_view.show_empty(title, text, icon_name=icon_name, button_label=button_label, callback=callback)

    def _get_status(self, username):
        return core.users.statuses.get(username, UserStatus.OFFLINE)

    def _get_num_files(self, username):

        browsed_user = core.userbrowse.users.get(username)

        if browsed_user is not None and browsed_user.num_files:
            return browsed_user.num_files

        watched_user = core.users.watched.get(username)

        if watched_user is not None and watched_user.stats.num_files:
            return watched_user.stats.num_files

        return None

    def _relationship_text(self, username, database):
        """One short line: the ban in «Banned People»; groups and access everywhere else."""

        if self.view_id == "banned" and database is not None:
            ban = database.get_ban(username)

            if ban is None:
                return "", ""

            if ban["block_downloads"] and ban["hide_messages"]:
                text = _("Downloads and messages")
            elif ban["hide_messages"]:
                text = _("Messages")
            else:
                text = _("Downloads")

            if ban["expires_at"]:
                text = _("%(what)s · until %(date)s") % {
                    "what": text, "date": GLib.DateTime.new_from_unix_local(ban["expires_at"]).format("%x")}

            return text, ""

        groups = sorted(self._group_names.get(username, []), key=str.lower)
        has_access, expiry = self._access.get(username, (False, None))
        parts = []

        if groups:
            parts.append(_("Group “%s”") % groups[0] if len(groups) == 1 else
                         ngettext("%(num)s group", "%(num)s groups", len(groups)) % {"num": len(groups)})

        if has_access:
            parts.append(_("Access until %s") % GLib.DateTime.new_from_unix_local(expiry).format("%x")
                         if expiry else _("Access"))

        tooltip = ", ".join(groups)
        return " · ".join(parts) or "—", tooltip

    def _add_person_row(self, username, database):

        if username in self.rows:
            return

        person = database.get_person(username) if database is not None else None

        # Their status and number of files come from the server
        core.users.watch_user(username, context="sdusers")

        row = Gtk.ListBoxRow()
        row.sd_username = username
        content = Gtk.Box(spacing=12)

        # Person: avatar with the status dot (D-549, as in the chat), name, Digsikah mark, bell and «away»/«offline»
        person_box = Gtk.Box(spacing=8)
        status = self._get_status(username)
        avatar = PersonAvatar(username, size="small", status=status).widget
        avatar.set_valign(Gtk.Align.CENTER)
        person_box.append(avatar)

        name_label = _label(username)
        add_css_class(name_label, "sd-users-name")
        person_box.append(name_label)

        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Digsikah"))
            add_css_class(mark, "sd-users-mark")
            person_box.append(mark)

        if is_alerting(username):
            bell = Gtk.Image(icon_name="sd-activity-symbolic", tooltip_text=_("Alert when they come online"))
            add_css_class(bell, "sd-users-bell")
            person_box.append(bell)

        num_news = self._news_counts.get(username)

        if num_news:
            # New folders since the last days (D-381)
            news_label = _label(ngettext("%(num)s new", "%(num)s new", num_news) % {"num": humanize(num_news)},
                                css_classes=("sd-users-news-count",))
            news_label.set_tooltip_text(ngettext("%(num)s new folder in the last 30 days",
                                                 "%(num)s new folders in the last 30 days", num_news)
                                        % {"num": humanize(num_news)})
            person_box.append(news_label)

        if status == UserStatus.AWAY:
            person_box.append(_label(_("away"), css_classes=("dim-label",)))

        elif status == UserStatus.OFFLINE:
            person_box.append(_label(_("offline"), css_classes=("dim-label",)))

        note = (person["private_note"] if person is not None else None) or ""

        if note:
            # Your private note, so you remember who they are
            person_box.append(_label(note, css_classes=("dim-label", "sd-users-note")))

        self._put(content, 0, person_box)

        num_files = self._get_num_files(username)
        relationship, tooltip = self._relationship_text(username, database)

        if num_files:
            files_label = _label(humanize(num_files), css_classes=("numeric",))
        else:
            # D-549: while they're away, the number of their saved list (30 days), in grey
            saved_num_files = sdbrowsecache.get_saved_num_files(username)
            files_label = _label(humanize(saved_num_files) if saved_num_files else "—", css_classes=("dim-label",))

            if saved_num_files:
                add_css_class(files_label, "numeric")
                files_label.set_tooltip_text(_("According to their list saved %s")
                                             % time_ago(sdbrowsecache.get_saved_time(username)))

        self._put(content, 1, files_label)

        relationship_label = _label(relationship, css_classes=("dim-label",) if relationship == "—" else ())
        relationship_label.set_tooltip_text(tooltip or None)
        self._put(content, 2, relationship_label)

        # Quick actions, seen when the pointer is on the row (or the keyboard on it), as in Search
        actions = Gtk.Box(spacing=4, halign=Gtk.Align.END)
        add_css_class(actions, "sd-row-actions")

        for icon_name, tooltip_text, callback in (
            ("sd-browse-symbolic", _("Folders"), self.on_browse),  # D-523: as the tab it opens
            ("sd-chat-symbolic", _("Message"), self.on_message)
        ):
            button = Gtk.Button(icon_name=icon_name, tooltip_text=tooltip_text, valign=Gtk.Align.CENTER)
            add_css_class(button, "flat")
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", callback, username)
            actions.append(button)

        more_button = Gtk.Button(icon_name="sd-more-symbolic", tooltip_text=_("More"), valign=Gtk.Align.CENTER)
        add_css_class(more_button, "flat")
        add_css_class(more_button, "sd-icon-button")
        more_button.connect("clicked", self.on_row_more_clicked, row)
        actions.append(more_button)
        self._put(content, 3, actions)

        row.set_child(content)

        # Right click: the usual things to do with the person (PC review M-b)
        right_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        right_click.connect("pressed", self.on_person_right_click, row)
        row.add_controller(right_click)

        self.list_box.append(row)
        self.rows[username] = row

    def on_row_more_clicked(self, button, row):

        allocation = button.compute_bounds(row)[1]
        self._popup_person_menu(row, allocation.get_x(), allocation.get_y() + allocation.get_height())

    def on_person_right_click(self, gesture, _num_press, pos_x, pos_y, row):
        """The person's menu, the same everywhere (D-332)."""

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._popup_person_menu(row, pos_x, pos_y)

    def _popup_person_menu(self, row, pos_x, pos_y):

        if self.person_menu is None:
            self.person_menu = UserPopupMenu(self.window.application, tab_name="userlist")

        self.person_menu.update_model()
        self.person_menu.set_user(row.sd_username)
        self.person_menu.toggle_user_items()

        popover = Gtk.PopoverMenu(menu_model=self.person_menu.model, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(row)
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y, rectangle.width, rectangle.height = int(pos_x), int(pos_y), 1, 1
        popover.set_pointing_to(rectangle)
        popover.connect("closed", lambda popover: GLib.idle_add(popover.unparent))
        popover.popup()

    def _select_row(self, username):
        self._mark_selected_row()

        row = self.rows.get(username)

        if row is not None:
            row.grab_focus()

    def _mark_selected_row(self):

        for username, row in self.rows.items():
            if username == self.selected_username:
                add_css_class(row, "sd-current")
            else:
                remove_css_class(row, "sd-current")

    def on_row_activated(self, _list_box, row):

        username = getattr(row, "sd_username", None)

        if username is not None:
            self.show_person(username)
            self.show_person_profile(username)

    # Server events #

    def on_server_login(self, *_args):

        for username in self.get_following():
            core.users.watch_user(username, context="sdusers")

        self.queue_refresh()

    def on_user_status(self, msg):

        if msg.username in self.rows or msg.username in self._suggested or msg.username == self.selected_username:
            self.queue_refresh()

    def on_user_country(self, username, _country_code):

        # D-507: the country under the name of their profile
        if username == self.selected_username:
            self.queue_refresh()

    def on_user_stats(self, msg):

        self.stats_received.add(msg.username)

        if msg.username in self.rows or msg.username in self._suggested or msg.username == self.selected_username:
            self.queue_refresh()

    def on_user_info_response(self, msg):

        username = msg.username

        if username is None:
            return

        self.descriptions[username] = (msg.description or "").strip()
        self.person_profile.on_user_info_response(msg)

        if msg.picture:
            self.pictures[username] = msg.picture

        if username == self.selected_username:
            self.queue_refresh()

    def on_user_interests(self, msg):
        """D-757: their «I like» list fills «Artists they share most» until you open their Folders."""

        self.person_profile.on_user_interests(msg)

        if msg.username == self.selected_username:
            self.queue_refresh()

    def show_person(self, username):
        """The person the profile and its ··· menu are about; marked in the list for when you come back."""

        self.selected_username = username
        self._mark_selected_row()

    @staticmethod
    def _icon_and_label(icon_name, text):

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name=icon_name))
        content.append(Gtk.Label(label=text))
        return content

    def _build_relationship(self, username, database):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        # D-751: a box as the others beside it («Between you two», «Artists…»), not a darker inset tile
        add_css_class(box, "sd-card")
        add_css_class(box, "sd-relationship")
        # D-751: a header as the other boxes of the profile (D-625, D-713): icon, title and the line under it
        header = Gtk.Box(spacing=12)
        add_css_class(header, "sd-dash-header")
        icon = Gtk.Image(icon_name="sd-fl-people-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-dash-icon")
        header.append(icon)
        header.append(_label(_("Your relationship"), css_classes=("sd-box-title", "sd-dash-title"), hexpand=True))
        box.append(header)

        # Access to locked files
        access_text = _("They have no access to your locked files.")

        if database is not None:
            group_names = {}

            for group_id in database.get_user_groups(username):
                for row in database.get_groups():
                    if row["id"] == group_id:
                        group_names[group_id] = row["name"]

            reasons = set()
            expiry = None
            has_expiry = False

            for grant in database.get_grants():
                if grant["username"] == username:
                    reasons.add(None)
                elif grant["group_id"] in group_names:
                    reasons.add(group_names[grant["group_id"]])
                else:
                    continue

                if grant["expires_at"]:
                    has_expiry = True
                    expiry = min(expiry or grant["expires_at"], grant["expires_at"])

            if reasons:
                groups = sorted(reason for reason in reasons if reason)

                if groups:
                    access_text = _("They have access because they're in the group “%s”.") % "», «".join(groups)
                else:
                    access_text = _("You gave them access yourself.")

                if has_expiry:
                    access_text += " " + _("Until %s.") % GLib.DateTime.new_from_unix_local(expiry).format("%x")
                else:
                    access_text += " " + _("No expiry.")

            elif group_names:
                access_text = _("They're in the group “%s”, which doesn't open anything yet.") % "», «".join(
                    sorted(group_names.values()))

        change_button = Gtk.Button(label=_("Change…"), valign=Gtk.Align.CENTER)
        change_button.connect("clicked", self.on_change_access)
        box.append(self._relationship_row("sd-key-symbolic", _("Access to locked files"), access_text,
                                          change_button))

        # D-710: what you asked them for, and how it went. A denial isn't sent in Soulseek: after a week
        # without an answer it says so, and that you can try again
        sent_row = self._build_sent_requests_row(username)

        if sent_row is not None:
            box.append(sent_row)

        # Ban
        ban = database.get_ban(username) if database is not None else None

        if ban is not None:
            parts = []

            if ban["block_downloads"]:
                parts.append(_("can't download from you"))

            if ban["hide_messages"]:
                parts.append(_("you don't see their messages"))

            ban_text = _("Banned: %s.") % ", ".join(parts)

            if ban["expires_at"]:
                ban_text += " " + _("Until %s.") % GLib.DateTime.new_from_unix_local(ban["expires_at"]).format("%x")

            ban_button = Gtk.Button(label=_("Remove ban"), valign=Gtk.Align.CENTER)
            # D-521; D-756: ×, as the other «remove» buttons (person ✓ means «Online»)
            with_icon(ban_button, "sd-dismiss-symbolic")
            ban_button.connect("clicked", self.on_remove_ban, username)
            title = _("Banned")
        else:
            ban_text = _("If you ban them, you choose whether to stop them downloading from you, to stop seeing "
                         "their messages, or both. It can be temporary.")
            ban_button = Gtk.Button(label=_("Ban…"), valign=Gtk.Align.CENTER)
            with_icon(ban_button, "sd-prohibited-symbolic")  # D-521
            add_css_class(ban_button, "sd-ban-button")
            ban_button.connect("clicked", self.on_ban, username)
            title = _("Ban")

        box.append(self._relationship_row("action-unavailable-symbolic", title, ban_text, ban_button))
        return box

    def _build_sent_requests_row(self, username):

        if core.accessrequests is None:
            return None

        requests = [request for request in core.accessrequests.get_sent_requests(username)
                    if request["state"] in {"pending", "granted", "expired"}][:3]

        if not requests:
            return None

        lines = []
        granted_path = None
        no_answer_after = time.time() - core.accessrequests.SENT_NO_ANSWER_DAYS * 24 * 60 * 60

        for request in requests:
            parts = core.accessrequests.get_parts(request["path"])
            name = parts[-2] if len(parts) > 1 else (parts[-1] if parts else request["path"])

            if request["state"] == "granted":
                lines.append(_("“%s”: they unlocked it for you") % name)
                granted_path = granted_path or request["path"]
            elif request["state"] == "expired" or request["created_at"] <= no_answer_after:
                lines.append(_("“%s”: no answer · you can try again") % name)
            else:
                lines.append(_("“%(item)s”: asked %(when)s") % {
                    "item": name, "when": time_ago(request["created_at"]).lower()})

        if granted_path is not None:
            button = Gtk.Button(label=_("Download it now"), valign=Gtk.Align.CENTER)
            with_icon(button, "sd-arrow-download-symbolic")  # D-521
            button.connect("clicked", lambda *_args: self.window.sd_chrome.bell.download_unlocked(
                username, granted_path))
        else:
            button = Gtk.Button(label=_("Their folders"), valign=Gtk.Align.CENTER)
            with_icon(button, "sd-folder-symbolic")  # D-521
            button.connect("clicked", lambda *_args: self.window.userbrowse.sd_open_person(username, "folders"))

        return self._relationship_row("sd-lock-symbolic", _("Access you asked for"), "\n".join(lines), button)

    @staticmethod
    def _relationship_row(icon_name, title, text, button):

        row = Gtk.Box(spacing=16)
        add_css_class(row, "sd-relationship-row")
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "dim-label")
        row.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(_label(title, css_classes=("heading",)))
        texts.append(_label(text, wrap=True))
        row.append(texts)
        row.append(button)
        return row

    # Actions #

    def on_browse(self, _button, username):
        core.userbrowse.browse_user(username)

    def on_follow(self, _button, username):
        follow(username)
        self.queue_refresh()

    def on_unfollow(self, _button, username):
        unfollow(username)
        self.queue_refresh()

    def on_message(self, _button, username):
        core.privatechat.show_user(username)

    def on_bell_toggled(self, button, username):
        set_alert(username, button.get_active())
        self.queue_refresh()

    @staticmethod
    def _paint_stars(star_buttons, number):

        for index, star in enumerate(star_buttons, start=1):
            is_on = index <= number
            star.set_icon_name("sd-star-filled-symbolic" if is_on else "sd-star-symbolic")

            if is_on:
                add_css_class(star, "sd-on")
            else:
                remove_css_class(star, "sd-on")

    def on_star_clicked(self, _button, username, number):

        database = _get_database()

        if database is None:
            return

        person = database.get_person(username)
        current = (person["stars"] if person is not None else None) or 0

        # Clicking the current number of stars again clears the rating
        database.set_stars(username, None if number == current else number)
        self.queue_refresh()

    @staticmethod
    def on_note_changed(entry, username):

        database = _get_database()

        if database is None:
            return

        person = database.get_person(username)
        old_note = (person["private_note"] if person is not None else None) or ""
        new_note = entry.get_text().strip()

        if new_note != old_note:
            database.set_private_note(username, new_note or None)

    def on_change_access(self, *_args):
        """Access and groups are managed in Shared Folders › Who Has Access (D-331)."""

        self.window.change_main_page(self.window.myshares_ui.page)
        self.window.myshares.show_groups()

    def on_ban(self, _button, username):

        from pynicotine.gtkgui.dialogs.ban import show_ban_dialog
        show_ban_dialog(self.window.application, username)

    def on_remove_ban(self, _button, username):
        core.network_filter.remove_ban(username)
        self.queue_refresh()

    def _get_user_popup(self):

        username = self.selected_username

        if self._menu_user_popup is None:
            self._menu_user_popup = UserPopupMenu(self.window.application, username=username)

        self._menu_user_popup.set_user(username)
        return self._menu_user_popup

    def on_send_folder(self, *_args):
        self._get_user_popup().on_send_folder()

    def on_copy_username(self, *_args):
        clipboard.copy_text(self.selected_username)

    def on_gift_privileges(self, *_args):
        self._get_user_popup().on_gift_privileges()
