# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger: Users (W-Usuaris, D-303; the whole width since D-380).

On top: «I Follow / Suggestions / Banned People» (groups are in Shared Folders › Who Has Access,
D-331), a search field, «My Profile» and «Follow Someone». Below, the list the whole width: status,
name, Souldigger mark, bell, your private note, what they share, what you downloaded from each other
and your relationship (groups and access, or the ban), with Browse, Message and ··· on the row.
A click opens their whole profile (D-372), with ← to come back.

It takes the place of Nicotine+'s buddy list and profile pages. Following is the Souldigger
database's list (D-258), kept in step with Nicotine+'s buddy list, which still sends the connection
alerts."""

from collections import Counter

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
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


class _Column(Gtk.Widget):
    """A column of the list that grows with the window. Its natural width is the same in every row (the
    width asked for, or what its content can't do without), so the rows stay aligned when the room left
    is shared between several columns (PC review V6: the columns ended halfway)."""

    __gtype_name__ = "SouldiggerUsersColumn"

    def __init__(self, child, width):

        super().__init__(hexpand=True, width_request=width)
        self.child = child
        child.set_parent(self)

    def do_measure(self, orientation, for_size):

        minimum, natural, minimum_baseline, natural_baseline = self.child.measure(orientation, for_size)

        if orientation == Gtk.Orientation.HORIZONTAL:
            return minimum, minimum, -1, -1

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

    VIEWS = ("following", "suggestions", "banned")

    # Width of the columns after «Person», the same in the header and in every row (D-380)
    COLUMN_WIDTHS = (96, 120, 120, 220, 112)
    NARROW_HIDDEN_COLUMNS = (1, 2, 3)
    GROWING_COLUMNS = {0: 200, 4: 220}  # column: the width it starts from

    def __init__(self, window):

        self.window = window
        self.view_id = "following"
        self.selected_username = None
        self.descriptions = {}      # username: description from their profile
        self.pictures = {}          # username: picture bytes
        self.rows = {}              # username: list row
        self.person_menu = None
        self._refresh_timer_id = None
        self._menu_user_popup = None
        self._summary = {}          # username: (albums you downloaded, files they downloaded)
        self._group_names = {}      # username: [names of your groups they're in]
        self._access = {}           # username: (has access, expiry or None)
        self._news_counts = {}      # username: new folders in the last 30 days (D-381)
        self.is_compact = False     # window under 1008 px (D-401)
        self.number_columns = []
        self.compact_labels = []

        # D-380: no list on the left and short card on the right any more. One bar on top and the
        # list the whole width; a click opens their whole profile (D-372). No top margin: the page
        # already starts under the tabs, as the other sections (D-375).
        self.people_widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=12,
                                     margin_end=12, margin_bottom=12, margin_top=0, hexpand=True, vexpand=True)
        add_css_class(self.people_widget, "sd-users-view")
        sdlayout.connect_compact(self.on_compact_changed)

        self.people_widget.append(self._build_toolbar())

        # D-472: «Browsed lately» and «Saved lists», from Browse, are two more views of the same selector
        people_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        people_box.append(self._build_news_card())
        people_box.append(self._build_list_card())
        self.view_stack = Gtk.Stack(hexpand=True, vexpand=True)
        self.view_stack.add_named(people_box, "people")
        self._add_browse_views(window)
        self.people_widget.append(self.view_stack)

        # D-472: Users and Browse are one section. This is its first tab («People»); each person you open is a
        # tab of their own, with «Profile» and «Folders» (yours also «History» and «Statistics»). The profile
        # views are one each, and go into the tab you're looking at
        from pynicotine.gtkgui.sdprofile import OwnProfileView
        self.own_profile = OwnProfileView(self)
        Accelerator("Escape", self.own_profile.widget, self.on_own_profile_escape)

        from pynicotine.gtkgui.sdpersonprofile import PersonProfileView
        self.person_profile = PersonProfileView(self)
        Accelerator("Escape", self.person_profile.widget, self.on_person_profile_escape)

        # Inside a tab, the tab says whose it is: no «← Users › name» row, no «Profile · History · Statistics»
        self.person_profile.widget.get_first_child().set_visible(False)
        self.own_profile.back_button.set_visible(False)
        self.own_profile.tabs_box.set_visible(False)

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
            ("ban-user", self.queue_refresh),
            ("remove-buddy", self.queue_refresh),
            ("server-disconnect", self.queue_refresh),
            ("server-login", self.on_server_login),
            ("unban-user", self.queue_refresh),
            ("ignore-user", self.queue_refresh),
            ("unignore-user", self.queue_refresh),
            ("souldigger-follow-news", self.queue_refresh),
            ("user-info-response", self.on_user_info_response),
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

        if not self._go_back_first():
            self.hide_person_profile()

        return True

    def show_own_profile(self, page_id=None, switch_page=True):

        own_username = core.users.login_username or config.sections["server"]["login"]

        if own_username:
            self.window.userbrowse.sd_open_person(own_username, page_id or "profile", switch_page=switch_page)

    def hide_own_profile(self):
        self.window.userbrowse.sd_show_home()

    def on_own_profile_escape(self, *_args):

        if not self._go_back_first():
            self.hide_own_profile()

        return True

    # The bar on top #

    def _build_toolbar(self):

        toolbar = Gtk.Box(spacing=8)

        tabs = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        add_css_class(tabs, "sd-users-tabs")
        add_css_class(tabs, "sd-selector-bar")
        self.view_buttons = {}
        group_button = None

        for view_id, title in (
            ("following", _("Following")),
            ("suggestions", _("Suggestions")),
            ("banned", _("Banned people")),
            ("recent", _("Browsed lately")),
            ("saved", _("Saved lists"))
        ):
            button = Gtk.ToggleButton(label=title, group=group_button, active=(view_id == self.view_id))
            add_css_class(button, "sd-view-tab")
            button.connect("toggled", self.on_view_toggled, view_id)
            tabs.append(button)
            self.view_buttons[view_id] = button
            group_button = group_button or button

        toolbar.append(tabs)

        # D-401: the field and the buttons don't set the window's minimum width; in a narrow window
        # the buttons keep only their icon (as a CommandBar)
        actions = Gtk.Box(spacing=8, hexpand=True)
        toolbar.append(sdlayout.shrinkable(actions))

        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Search the people you follow"), width_chars=12,
                                            valign=Gtk.Align.CENTER)
        add_css_class(self.search_entry, "sd-panel-search")
        self.search_entry.connect("search-changed", self.on_search_changed)
        # D-399: first row as the CommandBar: tabs, the main field (stretched), the accent action, the rest
        search_box = Gtk.Overlay(child=self.search_entry, valign=Gtk.Align.CENTER, hexpand=True)
        self.search_box = search_box
        search_hint = Gtk.Label(label=_("Ctrl+F"), halign=Gtk.Align.END, valign=Gtk.Align.CENTER, margin_end=12,
                                can_target=False)
        add_css_class(search_hint, "sd-shortcut-hint")
        search_box.add_overlay(search_hint)
        sdlayout.keep_room_for_hint(self.search_entry, search_hint)
        self.search_hint = search_hint
        self.search_entry.connect("changed", lambda entry: search_hint.set_visible(
            not entry.get_text() and not self.is_compact))
        actions.append(search_box)
        # D-462: it grows up to a readable width, and «Follow someone» stays right after it
        sdlayout.cap_field(search_box)
        Accelerator("<Primary>f", self.people_widget, self.on_search_accelerator)

        # The page's main action, in the accent colour (one per page, D-360)
        follow_button = _icon_button("sd-person-add-symbolic", _("Follow someone"),
                                     css_classes=("suggested-action", "sd-users-follow"))
        follow_button.connect("clicked", self.on_follow_someone)
        actions.append(follow_button)
        self.compact_labels = [(follow_button, follow_button.get_child().get_last_child(), None)]

        # You: your profile, history and statistics (D-336)
        me_button = Gtk.Button(tooltip_text=_("Profile, history and statistics"), valign=Gtk.Align.CENTER)
        add_css_class(me_button, "sd-users-me")
        me_content = Gtk.Box(spacing=8)
        self.me_avatar = _label("", css_classes=("sd-avatar", "sd-avatar-small"), xalign=0.5, ellipsize=False)
        self.me_avatar.set_valign(Gtk.Align.CENTER)
        me_content.append(self.me_avatar)
        me_label = Gtk.Label(label=_("My profile"))
        me_content.append(me_label)
        me_button.set_child(me_content)
        me_button.connect("clicked", lambda *_args: self.show_own_profile())
        actions.append(me_button)
        self.compact_labels.append((me_button, me_label, me_button.get_tooltip_text()))
        self._update_me_button()

        return toolbar

    def _add_browse_views(self, window):
        """«Browsed lately» (with «See your own folders as others see them») and «Saved lists», each in the
        same card as the list of people."""

        browse_home = window.userbrowse.sd_home

        if browse_home is None:
            return

        for view_id, cards in (("recent", (browse_home.recent_card, browse_home.own_button)),
                               ("saved", (browse_home.saved_card,))):
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

            for card in cards:
                content.append(card)

            scroll = Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
            card_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
            add_css_class(card_box, "sd-card")
            add_css_class(card_box, "sd-users-browse-card")
            card_box.append(scroll)
            self.view_stack.add_named(card_box, view_id)

    def on_compact_changed(self, is_compact):
        """D-401: in a narrow window, the bar's buttons keep their icon (the name goes to the tooltip) and
        the list keeps the person, the relationship and the actions."""

        self.is_compact = is_compact

        for button, label, tooltip in self.compact_labels:
            label.set_visible(not is_compact)
            button.set_tooltip_text(label.get_label() if is_compact else tooltip)

        for column in self.number_columns:
            column.set_visible(not is_compact)

        self.search_hint.set_visible(not is_compact and not self.search_entry.get_text())

    def _update_me_button(self):

        username = core.users.login_username or config.sections["server"]["login"] or "—"
        self.me_avatar.set_label(username[:1].upper())

    # News of the people you follow (D-381, D-387) #

    def _build_news_card(self):

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-users-news")

        header = Gtk.Box(spacing=8)
        self.news_title = _label(css_classes=("sd-users-news-title",), hexpand=True)
        header.append(self.news_title)
        self.news_fold_button = Gtk.Button(valign=Gtk.Align.CENTER)
        add_css_class(self.news_fold_button, "flat")
        add_css_class(self.news_fold_button, "sd-icon-button")
        self.news_fold_button.connect("clicked", self.on_news_fold_clicked)
        header.append(self.news_fold_button)
        card.append(header)

        self.news_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=4,
                                    min_children_per_line=1, column_spacing=8, row_spacing=4)
        add_css_class(self.news_box, "sd-users-news-list")
        card.append(self.news_box)

        self.news_empty = _label(css_classes=("sd-t2",), wrap=True)
        card.append(self.news_empty)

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
        self.news_card.set_visible(is_shown)

        if not is_shown:
            self._news_counts = {}
            return

        self._news_counts = follow_news.count_news()
        rows = follow_news.get_news(limit=8)
        is_folded = config.sections["souldigger"].get("users_news_folded", False)
        num_news = sum(self._news_counts.values())

        self.news_title.set_label(
            _("News from people you follow") if not num_news else
            ngettext("News from people you follow · %(num)s new folder",
                     "News from people you follow · %(num)s new folders", num_news) % {"num": humanize(num_news)})
        self.news_fold_button.set_icon_name("sd-chevron-down-symbolic" if is_folded else "sd-chevron-up-symbolic")
        self.news_fold_button.set_tooltip_text(_("Expand") if is_folded else _("Collapse"))

        while (child := self.news_box.get_first_child()) is not None:
            self.news_box.remove(child)

        for row in rows:
            self.news_box.append(self._build_news_item(row))

        self.news_box.set_visible(bool(rows) and not is_folded)
        self.news_empty.set_visible(not rows and not is_folded)
        self.news_empty.set_label(_("Nothing new yet. Once a day, while they're online, we check the list of each "
                                    "person you follow and show the folders they add here."))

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
        """Column «index» of a row or of the header: the first one takes the room left."""

        if index in self.GROWING_COLUMNS:
            # The person and the relationship share the room left, so the list fills the whole width
            widget.set_hexpand(True)
            row_box.append(_Column(widget, self.GROWING_COLUMNS[index]))
            return

        column = Gtk.Box(width_request=self.COLUMN_WIDTHS[index - 1], hexpand=False)
        widget.set_hexpand(True)
        column.append(widget)
        row_box.append(column)

        if index in self.NARROW_HIDDEN_COLUMNS:
            # D-401: the numbers go away in a narrow window; the profile has them
            column.set_visible(not self.is_compact)
            self.number_columns.append(column)

    def _build_list_card(self):

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-users-list-card")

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

        list_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        list_content.append(self.list_box)
        list_content.append(self.empty_box)

        scroll = Gtk.ScrolledWindow(child=list_content, hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vexpand=True)
        card.append(scroll)
        return card

    def on_view_toggled(self, button, view_id):

        if not button.get_active():
            return

        self.view_id = view_id

        if view_id in {"recent", "saved"}:
            # Browse's two lists (D-472): no search field, they're short
            self.view_stack.set_visible_child_name(view_id)
            self.search_box.set_visible(False)
            self.window.userbrowse.sd_home.refresh()
            return

        self.view_stack.set_visible_child_name("people")
        self.search_box.set_visible(True)
        self.search_entry.set_placeholder_text({
            "following": _("Search the people you follow"),
            "suggestions": _("Search suggestions"),
            "banned": _("Search the people you've banned")
        }[view_id])
        self.refresh_list()

    def on_search_changed(self, *_args):
        self.refresh_list()

    def on_search_accelerator(self, *_args):
        self.search_entry.grab_focus()
        return True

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

    def _get_suggestions(self):
        """People who download a lot from you and you don't follow yet (W-Usuaris)."""

        database = _get_database()

        if database is None:
            return []

        own_username = core.users.login_username or config.sections["server"]["login"]
        following = set(self.get_following())
        counts = Counter(
            row["username"] for row in database.get_transfers(direction="up", limit=5000)
            if row["result"] == "done" and row["username"] not in following and row["username"] != own_username)

        return [username for username, _count in counts.most_common(20)]

    def _get_banned(self):

        database = _get_database()

        if database is None:
            return []

        return [row["username"] for row in database.get_bans()]

    def _load_relationships(self, database):
        """Groups and access of everyone at once, for the «Relationship» column."""

        self._summary = database.summarize_people() if database is not None else {}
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
            # «Browsed lately» or «Saved lists» (D-472)
            if self.window.userbrowse.sd_home is not None:
                self.window.userbrowse.sd_home.refresh()
            return

        _clear(self.list_box)
        self.rows.clear()
        self.number_columns = self.number_columns[:len(self.NARROW_HIDDEN_COLUMNS)]  # the header's
        query = self.search_entry.get_text().strip().lower()
        matches = (lambda username: query in username.lower()) if query else (lambda _username: True)
        database = _get_database()
        self._load_relationships(database)
        self.refresh_news()

        usernames = {
            "following": self.get_following,
            "suggestions": self._get_suggestions,
            "banned": self._get_banned
        }[self.view_id]()

        for index, text in enumerate((
            _("Person"), _("They share"), _("You downloaded"), _("They downloaded"),
            _("What the ban covers") if self.view_id == "banned" else _("Relationship"), ""
        )):
            self.header_labels[index].set_label(text)

        for username in usernames:
            if matches(username):
                self._add_person_row(username, database)

        self._mark_selected_row()
        self._update_empty_state(bool(usernames), query)

    def _update_empty_state(self, has_people, query):

        has_rows = bool(self.rows)
        self.header.set_visible(has_rows)
        self.empty_box.set_visible(not has_rows)

        if has_rows:
            return

        icon_name = "sd-users-symbolic"

        if has_people and query:
            icon_name = "sd-search-symbolic"
            title = _("Nobody matches “%s”.") % self.search_entry.get_text().strip()
            text = ""

        elif self.view_id == "following":
            # W-Buides: nobody followed yet
            title = _("You don't follow anyone yet")
            text = _("You can follow someone from the chat, from search results or from their profile. When someone "
                     "downloads a lot from you, they'll show up in Suggestions.")

        elif self.view_id == "suggestions":
            title = _("No suggestions yet")
            text = _("When someone you don't follow downloads a lot from you, they'll show up here, "
                     "so you can follow them or thank them.")

        else:
            icon_name = "sd-prohibited-symbolic"
            title = _("You haven't banned anyone")
            text = _("Someone you ban can't download from you or browse your folders. You can ban "
                     "someone from their profile or from the right-click menu.")

        self.state_view.show_empty(title, text, icon_name=icon_name)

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

        # Person: status dot, name, Souldigger mark, bell and «away»/«offline»
        person_box = Gtk.Box(spacing=8)
        status = self._get_status(username)
        dot = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(dot, "sd-dot")
        add_css_class(dot, {UserStatus.ONLINE: "sd-online", UserStatus.AWAY: "sd-absent"}.get(status, "sd-offline"))
        person_box.append(dot)

        name_label = _label(username)
        add_css_class(name_label, "sd-users-name")
        person_box.append(name_label)

        if core.souldigger is not None and core.souldigger.uses_souldigger(username):
            mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=_("Uses Souldigger"))
            add_css_class(mark, "sd-users-mark")
            person_box.append(mark)

        if person is not None and person["notify_status"] or (
                username in core.buddies.users and core.buddies.users[username].notify_status):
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
        num_albums, num_up = self._summary.get(username, (0, 0))
        relationship, tooltip = self._relationship_text(username, database)

        for index, text in enumerate((
            humanize(num_files) if num_files else "—",
            ngettext("%(num)s album", "%(num)s albums", num_albums) % {"num": humanize(num_albums)}
            if num_albums else "—",
            ngettext("%(num)s file", "%(num)s files", num_up) % {"num": humanize(num_up)} if num_up else "—"
        ), start=1):
            self._put(content, index, _label(text, css_classes=("numeric",) if text != "—" else ("dim-label",)))

        relationship_label = _label(relationship, css_classes=("dim-label",) if relationship == "—" else ())
        relationship_label.set_tooltip_text(tooltip or None)
        self._put(content, 4, relationship_label)

        # Quick actions, seen when the pointer is on the row (or the keyboard on it), as in Search
        actions = Gtk.Box(spacing=4, halign=Gtk.Align.END)
        add_css_class(actions, "sd-row-actions")

        for icon_name, tooltip_text, callback in (
            ("sd-browse-symbolic", _("Browse"), self.on_browse),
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
        self._put(content, 5, actions)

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

    def on_follow_someone(self, *_args):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog

        EntryDialog(
            application=self.window.application,
            title=_("Follow someone"),
            message=_("Enter the username of the person you want to follow."),
            action_button_label=_("_Follow"),
            callback=self.on_follow_someone_response
        ).present()

    def on_follow_someone_response(self, dialog, *_args):

        username = dialog.get_entry_value().strip()

        if not username:
            return

        follow(username)
        self.view_buttons["following"].set_active(True)
        self.show_person(username)
        self.refresh_list()

    # Server events #

    def on_server_login(self, *_args):

        self._update_me_button()

        for username in self.get_following():
            core.users.watch_user(username, context="sdusers")

        self.queue_refresh()

    def on_user_status(self, msg):

        if msg.username in self.rows or msg.username == self.selected_username:
            self.queue_refresh()

    def on_user_stats(self, msg):

        if msg.username in self.rows or msg.username == self.selected_username:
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
        add_css_class(box, "sd-stat-tile")
        add_css_class(box, "sd-relationship")
        box.append(_label(_("Your relationship"), css_classes=("dim-label", "sd-relationship-title")))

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
            ban_button.connect("clicked", self.on_remove_ban, username)
            title = _("Banned")
        else:
            ban_text = _("If you ban them, you choose whether to stop them downloading from you, to stop seeing "
                         "their messages, or both. It can be temporary.")
            ban_button = Gtk.Button(label=_("Ban…"), valign=Gtk.Align.CENTER)
            add_css_class(ban_button, "sd-ban-button")
            ban_button.connect("clicked", self.on_ban, username)
            title = _("Ban")

        box.append(self._relationship_row("action-unavailable-symbolic", title, ban_text, ban_button))
        return box

    @staticmethod
    def _relationship_row(icon_name, title, text, button):

        row = Gtk.Box(spacing=16)
        add_css_class(row, "sd-relationship-row")
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "dim-label")
        row.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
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

        notify = button.get_active()
        database = _get_database()

        if notify and not is_following(username):
            follow(username)

        if database is not None:
            database.follow(username, notify_status=notify)

        if username in core.buddies.users:
            core.buddies.set_buddy_notify(username, notify)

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
