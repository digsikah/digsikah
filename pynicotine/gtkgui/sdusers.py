# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The people of Social: who you follow, who you banned, the profiles and the lists you browsed.

The pages of Users: Following (sdfollowing), Discover (sddiscover) and the banned users (sdbanned). It keeps the
relationship with each one (follow, bell, private note, ban) and the only profile view.

It takes the place of Nicotine+'s buddy list and profile pages. Those you follow are the Digsikah database's list, kept
in step with Nicotine+'s buddy list, which still sends the connection alerts."""

import time

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine import sdbrowsecache
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.sddates import format_time_ago
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sdmotion import when_still
from pynicotine.gtkgui.widgets.sdnote import ACTION_TIME
from pynicotine.gtkgui.widgets.sdnote import Note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdpagestack import PageStack
from pynicotine.gtkgui.widgets.sdpersonpicture import keep_picture
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.sddates import format_date


def get_ban_text(username, database=None):
    """What the ban of this person covers, as one sentence, or None if they aren't banned. The same words appear in
    the list of banned users, the badge beside their name and its tooltip."""

    if database is None:
        database = get_database()

    if database is None or not username:
        return None

    ban = database.get_ban(username)

    if ban is None:
        return None

    if ban["block_downloads"] and ban["hide_messages"]:
        text = _("Can't download from you, and their messages are hidden")
    elif ban["hide_messages"]:
        text = _("Their messages are hidden")
    else:
        text = _("Can't download from you")

    if ban["expires_at"]:
        text = _("%(what)s · until %(date)s") % {
            "what": text, "date": format_date(ban["expires_at"])}

    return text


def banned_badge(username, database=None):
    """The grey "⊘ Banned by you" badge beside their name, in the big header of their page and of the card beside a
    chat, so a ban is visible at a glance. None if they aren't banned."""

    text = get_ban_text(username, database)

    if text is None:
        return None

    badge = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER, tooltip_text=text)
    add_css_class(badge, "sd-banned-badge")
    badge.append(Gtk.Image(icon_name="sd-prohibited-symbolic"))
    badge.append(Gtk.Label(label=_("Banned by you")))
    badge.update_property([Gtk.AccessibleProperty.LABEL], [_("Banned by you") + ": " + text])
    return badge


def get_ban_tooltip(username):
    """"Banned by you · Can't download from you", or None if they aren't banned."""

    text = get_ban_text(username)
    return _("Banned by you") + " · " + text if text else None


def update_banned_mark(image, username):
    """The small grey ⊘ after a name that has no picture beside it, which is where the ⊘ goes otherwise."""

    text = get_ban_tooltip(username)
    image.set_visible(text is not None)
    image.set_tooltip_text(text)


def update_banned_name(label, username, is_grey=True):
    """The name of someone you banned steps back to grey, in every list. is_grey: False while their row has something to
    read. Returns whether they are banned."""

    text = get_ban_tooltip(username)
    (add_css_class if text and is_grey else remove_css_class)(label, "sd-banned-name")
    # Not only a colour: screen readers say it too
    label.update_property([Gtk.AccessibleProperty.DESCRIPTION], [text or ""])
    return text is not None


def banned_mark(name_label):
    """A (hidden) ⊘ right after name_label, in a box that takes the label's place and its stretch, so what comes after
    the name stays where it was whether the ⊘ shows or not."""

    image = Gtk.Image(icon_name="sd-prohibited-symbolic", valign=Gtk.Align.CENTER, visible=False)
    add_css_class(image, "sd-banned-mark")
    parent = name_label.get_parent()
    holder = Gtk.Box(spacing=6, hexpand=name_label.get_hexpand(), visible=True)
    previous = name_label.get_prev_sibling()
    parent.remove(name_label)
    parent.insert_child_after(holder, previous)
    name_label.set_hexpand(False)
    holder.append(name_label)
    holder.append(image)
    return image


def is_following(username):

    database = get_database()
    person = database.get_person(username) if database is not None else None

    return bool(person is not None and person["following"]) or username in core.buddies.users


def follow(username):
    """Follow someone: the database's list, and Nicotine+'s buddy list for the connection alerts."""

    database = get_database()

    if database is not None:
        person = database.get_person(username)
        database.follow(username, notify_status=bool(person is not None and person["notify_status"]))

    if username not in core.buddies.users:
        core.buddies.add_buddy(username)


def unfollow(username):
    """Returns what to call to undo it."""

    database = get_database()
    was_alerting = is_alerting(username)
    deleted = database.unfollow(username) if database is not None else None

    if username in core.buddies.users:
        core.buddies.remove_buddy(username)

    def undo():

        if is_following(username):
            return

        follow(username)

        if deleted is not None:
            database.follow_again(username, deleted)

        if was_alerting:
            set_alert(username, True)

    return undo


# What you do about a person says the same wherever you click: their profile, a menu or the list of banned users

def will_be_told(username):
    """Whether they'll know if you follow them now: another Digsikah user, unless you don't want to."""

    return core.follownotices is not None and not is_following(username) and core.follownotices.can_tell(username)


def _show_told_note(text, username):
    """With time to change your mind: nothing is sent while the note is on show."""

    def dont_tell():
        core.follownotices.cancel(username)
        show_note(_("%s won't be told") % username)

    core.follownotices.tell(username)

    if Note.current is not None:
        Note.current.show(text, show_time=ACTION_TIME, button_label=_("Don't tell them"), callback=dont_tell)


def follow_and_tell(username):

    is_told = will_be_told(username)
    follow(username)

    if is_told:
        _show_told_note(_("You now follow %s, and they'll get a notice") % username, username)
    else:
        show_note(_("You now follow %s") % username)


def unfollow_and_tell(username):
    show_note(_("You no longer follow %s") % username, undo=unfollow(username))


def set_alert_and_tell(username, notify):

    is_new = notify and not is_following(username)
    is_told = is_new and will_be_told(username)
    set_alert(username, notify)

    if is_told:
        _show_told_note(
            _("You now follow %s, and they'll know. You'll get an alert when they come online") % username, username)
        return

    if is_new:
        text = _("You now follow %s, and you'll get an alert when they come online")
    elif notify:
        text = _("You'll get an alert when %s comes online")
    else:
        text = _("No more alerts when %s comes online")

    show_note(text % username)


def show_banned_note(application, username):
    """With the way to all of them: the list is in a menu of Users, where nobody looks for it."""

    if Note.current is not None:
        Note.current.show(_("You banned %s") % username, show_time=ACTION_TIME, button_label=_("Show banned"),
                          callback=lambda: application.window.sd_users.show_ban(username))


def remove_ban_and_tell(username):

    core.network_filter.remove_ban(username)
    show_note(_("%s is no longer banned") % username)


def is_alerting(username):
    """Whether you get an alert when they come online, go away or go offline."""

    database = get_database()
    person = database.get_person(username) if database is not None else None

    if person is not None and person["notify_status"]:
        return True

    return username in core.buddies.users and core.buddies.users[username].notify_status


def set_alert(username, notify):
    """Turn on or off the alert when they come online. Turning it on follows them if you don't yet: the server only
    reports on the people in the buddy list."""

    database = get_database()

    if notify and not is_following(username):
        follow(username)

    if database is not None and is_following(username):
        database.follow(username, notify_status=notify)

    if username in core.buddies.users:
        core.buddies.set_buddy_notify(username, notify)


class UsersView:

    SUGGESTIONS_MAXIMUM = 6  # people you downloaded from and don't follow, in Discover

    def __init__(self, window):

        self.window = window
        self.view_id = "following"
        self.discover_page = None
        self.selected_username = None
        self.descriptions = {}      # username: description from their profile
        self._saved_num_files = {}  # username: how many files the list of theirs saved on disk has
        self._news = {}             # username: [(folder path, files, first seen)] of the last 30 days
        self._refresh_timer_id = None
        self._menu_user_popup = None
        self.stats_received = set()  # Usernames whose numbers the server has sent: a 0 is then a real 0
        self.is_compact = False  # Window under 1008 px

        # No top margin: the page already starts under the tabs, as in the other sections
        self.people_widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=12, margin_end=12,
                                     margin_bottom=12, hexpand=True, vexpand=True)
        add_css_class(self.people_widget, "sd-users-view")
        sdlayout.connect_compact(self.on_compact_changed)

        self.more_button = self._build_more_button()

        from pynicotine.gtkgui.sdbanned import BannedPage  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdfollowing import FollowingPage  # pylint: disable=import-outside-toplevel
        self.following_page = FollowingPage(self)
        self.banned_page = BannedPage(self)
        core.userbrowse.find_known_list = self._find_known_list
        # Not homogeneous, so the page underneath (Discover, with someone's records and songs side by side) doesn't
        # set the minimum width of the other
        self.view_stack = PageStack(hexpand=True, vexpand=True, hhomogeneous=False)
        self.view_stack.add_named(self.following_page.container, "following")
        self.view_stack.add_named(self.banned_page.container, "banned")
        self.people_widget.append(self.view_stack)

        # There is one person profile view, and it goes into the card on screen: beside a chat, in a room, in Discover
        from pynicotine.gtkgui.sdpersonprofile import PersonProfileView
        self.person_profile = PersonProfileView(self)

        # What's yours (profile, history, statistics) isn't in Users. The avatar at the top right opens it in place of
        # the content, with ← in the title bar, like Settings
        from pynicotine.gtkgui.sdprofile import OwnProfileView
        self.own_profile = OwnProfileView(self)
        Accelerator("Escape", self.own_profile.widget, self.on_own_profile_escape)

        self.widget = self.people_widget

        self.more_menu = PopupMenu(window.application)
        self.more_menu.add_items(
            ("$" + _("Alert me when they come online"), self.on_toggle_alert),
            ("", None),
            ("#" + _("Send them a folder…"), self.on_send_folder),
            ("#" + _("Copy username"), self.on_copy_username),
            ("#" + _("Gift privileges…"), self.on_gift_privileges),
            ("", None),
            ("#" + _("Access to locked files…"), self.on_change_access),
            ("#" + _("Ban…"), self.on_ban_or_remove_ban)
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
        """The People tab of Users, the first one, which can't be closed."""

        userbrowses.sd_install_home(self.widget)
        self.widget.connect("map", self.on_map)

    def on_map(self, *_args):
        # The list was already built and kept up to date while you were away (queue_refresh): it's checked again right
        # after the first frame instead of before it (about 9 ms each time)
        after_first_frame(self.widget, self.refresh_list)

    def show_user(self, username, switch_page=True):
        """Someone's profile, opened from anywhere: in Following, with what's most interesting of their folders."""

        own_username = core.users.login_username or config.sections["server"]["login"]

        if not username:
            username = own_username

        if not username:
            return

        if username == own_username:
            self.show_own_profile(switch_page=switch_page)
            return

        self.window.userbrowse.sd_open_person(username, "profile", switch_page=switch_page)

    def leave_songs(self):
        return self.view_id == "following" and self.following_page.leave_songs()

    def open_person(self, username, folder_path=None):
        """In Following, also someone you don't follow. folder_path: at this album. Back returns to where you were."""

        userbrowses = self.window.userbrowse
        chrome = self.window.sd_chrome

        if self.window.current_page_id == self.window.userbrowse_page.id and (
                userbrowses.sd_get_place_state()[:2] != ("following", username)
                or userbrowses.get_current_page() is not userbrowses.sd_home_page):
            chrome.remember_current_place()

        self.hide_own_profile()
        self.set_view("following")
        self.following_page.show_person(username, folder_path)
        userbrowses.sd_show_home()
        chrome.chat_sidebar.refresh()
        chrome.chat_sidebar.narrow.show_detail()

    def is_showing_person(self, username):
        """Their profile is already in front of you."""

        page = self.following_page
        return page.selected_username == username and page.container.get_mapped()

    def show_own_profile(self, page_id=None, switch_page=True):
        """Profile · History · Statistics, from the avatar, in place of the content like Settings."""

        page_id = page_id or "profile"
        chrome = getattr(self.window, "sd_chrome", None)

        if (switch_page and chrome is not None and chrome.is_in_collection()
                and not self.own_profile.is_section_page(page_id)):
            # Out of a section, though both are pages of the same widget: Back returns to it
            chrome.jump_inside(lambda: self.own_profile.open_page(page_id))
            chrome.update_back_button()
            return

        is_here = self.own_profile.page_id == page_id and self.own_profile.widget.get_mapped()

        if switch_page and self.show_own_widget(page_id):
            self.own_profile.open_page(page_id)

            if is_here and page_id == "profile":
                self.own_profile.point_at_picture()

    def show_transfer_history(self, direction, only_refused=False):
        """History, from Downloads ("down"), Uploads ("up") or Activity: Back returns there, not to your profile."""

        if self.show_own_widget():
            self.own_profile.open_page("history", direction, only_refused)
            self.own_profile.set_entry()
            self.window.sd_chrome.update_back_button()

    def show_in_collection(self, file_path):
        """The page of your collection where this file is, from anywhere in the program."""

        self.show_from_player(lambda page, is_here: page.show_file(file_path, is_here))

    def show_from_player(self, show):
        """show(collection page, is_here): a page of your collection, that Back leaves for where you were, not for the
        covers. is_here: your pages are in sight already, and it may be the one you're looking at."""

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is None:
            return

        own_profile = self.own_profile

        if chrome.is_overlay_shown("own-profile"):
            if chrome.jump_inside(lambda: show(own_profile.collection_page, True)):
                own_profile.set_entry()

        elif self.show_own_widget("collection"):
            show(own_profile.collection_page, False)
            own_profile.set_entry()

        chrome.update_back_button()

    def show_own_widget(self, page_id=None):
        """Its place in the window; whoever calls it then shows page_id. False if there is no place for it."""

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is None:
            return False

        chrome.settings_back_handlers["own-profile"] = self.own_profile.go_back
        chrome.settings_escape_handlers["own-profile"] = self.on_own_profile_escape
        chrome.settings_search_handlers["own-profile"] = self.own_profile.focus_search
        chrome.settings_back_texts["own-profile"] = self.own_profile.get_back_text
        # Coming back from Settings, someone's profile and so on returns to the same page of yours
        chrome.register_overlay_place("own-profile", self.own_profile.get_place_label, self.own_profile.get_place_state,
                                      self.show_own_place_state)
        chrome.show_settings(self.own_profile.widget, name="own-profile")
        return True

    def show_following(self):
        """Following · N on your profile leads here."""
        self.show_users()

    def show_users(self):
        self.window.sd_chrome.chat_sidebar.show_view("following")

    def hide_own_profile(self):

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is not None:
            chrome.hide_settings()

    def show_own_place_state(self, state):

        if self.show_own_widget(state[0]):
            self.own_profile.show_place_state(state)
            self.window.sd_chrome.update_back_button()

    def on_own_profile_escape(self, *_args):

        if self.own_profile.is_writing():
            # Esc leaves the text as it was, or closes the menu of the field: it's the field that answers
            return False

        if self.own_profile.page_id == "stats" and self.own_profile.stats_page.on_escape():
            # First, the card being dragged or the filters of Statistics
            return True

        if self.own_profile.page_id == "map" and self.own_profile.map_page.on_escape():
            # First, the chosen country
            return True

        if self.own_profile.clear_search():
            return True

        chrome = getattr(self.window, "sd_chrome", None)

        if chrome is not None and chrome.is_in_collection() and self.own_profile.is_section_top():
            # Esc never takes you to another section
            return False

        if chrome is not None:
            # Esc goes back: from History to your profile first, then where you were before
            chrome.go_back()

        elif not self.own_profile.go_back():
            self.hide_own_profile()

        return True

    def _build_more_button(self):
        """What's rarely used about your users, in the header of the list of Following."""

        more_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"), valign=Gtk.Align.CENTER)
        more_button.update_property([Gtk.AccessibleProperty.LABEL], [_("More")])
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
        return more_button

    def on_open_saved_list(self, *_args):
        self.window.application.lookup_action("load-shares-from-disk").activate()

    def on_show_banned(self, *_args):

        self.hide_own_profile()
        self.show_view("banned")

    def show_ban(self, username):
        """Banned users with this one chosen, from anywhere. The view first: ← goes back to where you were."""

        self.on_show_banned()
        self.window.change_main_page(self.window.userbrowse_page)
        self.banned_page.select_user(username)

    def leave_subpage(self):
        """← in Banned users and in Users like you, to the ones you follow. They aren't a place to go back to then: the
        ← of the title bar would open them again."""

        chrome = self.window.sd_chrome
        chrome.show_without_remembering(lambda: self.show_view("following"))
        chrome.forget_current_place()

    def on_forget_recent(self, *_args):
        """The names under "Username" (Down key), browsed lately."""

        from pynicotine.gtkgui.sdbrowsehome import forget_browsed  # pylint: disable=import-outside-toplevel

        recent = config.sections["userbrowse"]["sd_recent"]
        forget_browsed()
        self.window.userbrowse.update_sd_recent_names()

        def undo():
            config.sections["userbrowse"]["sd_recent"] = recent
            self.window.userbrowse.update_sd_recent_names()

        show_note(_("Recent names forgotten"), undo=undo if recent else None)

    def on_compact_changed(self, is_compact):
        """In a narrow window, the bar's buttons keep their icon (the name goes to the tooltip) and the list keeps
        the person, the relationship and the actions."""

        self.is_compact = is_compact

    # The people you downloaded from and don't follow yet, for Discover #

    def get_suggestions(self, database):
        """{username: (folders, files, last time)}."""

        if database is None:
            return {}

        own_username = core.users.login_username or config.sections["server"]["login"]
        skipped = set(self.get_following()).union(self._get_banned(), (own_username,))
        suggestions = {}

        for username, num_folders, num_files, last_at in database.get_download_sources():
            if username in skipped:
                continue

            suggestions[username] = (num_folders, num_files, last_at)

            if len(suggestions) >= self.SUGGESTIONS_MAXIMUM:
                break

        return suggestions

    def show_view(self, view_id):
        """"following", "discover" or "banned"."""

        userbrowses = self.window.userbrowse

        if self.window.current_page_id == self.window.userbrowse_page.id and (
                view_id != self.view_id or userbrowses.get_current_page() is not userbrowses.sd_home_page):
            # The same page of the window, so nobody else sees the jump
            self.window.sd_chrome.remember_current_place()

        self.set_view(view_id)
        userbrowses.sd_show_home()
        self.window.sd_chrome.chat_sidebar.refresh()

    def set_view(self, view_id):

        if view_id != self.view_id and (chrome := getattr(self.window, "sd_chrome", None)) is not None:
            # From the ones you follow to Users like you, or to the banned ones
            chrome.turn_part(self.view_stack, view_id != "following")

        self.view_id = view_id

        if view_id == "discover":
            self._create_discover_page()
        elif view_id == "banned":
            self.banned_page.refresh()

        self.view_stack.set_visible_child_name(view_id)

    # Users like you, with similar tastes, and what they have ("discover") #

    def _create_discover_page(self):

        if self.discover_page is None:
            from pynicotine.gtkgui.sddiscover import DiscoverPage  # pylint: disable=import-outside-toplevel

            self.discover_page = DiscoverPage(self.window.search)
            self.discover_page.content.set_visible(True)

            # The section already has its margins, and the same space under the boxes as every section. Your tastes are
            # inside the left box, so the boxes are the page's only row
            for child in self.discover_page.content:
                child.set_margin_start(0)
                child.set_margin_end(0)
                child.set_margin_bottom(0)

            self.view_stack.add_named(self.discover_page.container, "discover")

            sidebar = getattr(getattr(self.window, "sd_chrome", None), "chat_sidebar", None)

            if sidebar is not None:
                # Created only now: in a narrow window, one column
                sidebar.narrow.apply()

    def show_discover(self):
        self.window.sd_chrome.chat_sidebar.show_view("discover")

    def get_query(self):
        """What you type in Username, on this tab, filters the list."""

        userbrowses = self.window.userbrowse

        if userbrowses.get_current_page() != userbrowses.sd_home_page:
            return ""

        # The field of Social, on top of the list
        chrome = getattr(self.window, "sd_chrome", None)
        sidebar = getattr(chrome, "chat_sidebar", None)
        return sidebar.search_entry.get_text().strip() if sidebar is not None else ""

    def on_query_changed(self, *_args):

        if self.view_id == "banned" and self.widget.get_mapped():
            self.banned_page.refresh()

    def queue_refresh(self, *_args):

        if self._refresh_timer_id is None:
            self._refresh_timer_id = GLib.timeout_add(150, self._refresh_now)

    def _refresh_now(self):

        self._refresh_timer_id = None
        when_still(self._refresh_all)
        return False

    def _refresh_all(self):

        self.refresh_list()

        if self.person_profile.is_on_screen():
            self.person_profile.refresh()

    def get_following(self):

        database = get_database()
        usernames = set(core.buddies.users)

        if database is not None:
            usernames.update(database.get_following())

        return sorted(usernames, key=str.lower)

    def _get_banned(self):

        database = get_database()

        if database is None:
            return []

        return [row["username"] for row in database.get_bans()]

    def refresh_list(self):

        if core.users.login_status != UserStatus.OFFLINE:
            self._watch_following()

        from pynicotine.gtkgui.sdfollowing import get_news  # pylint: disable=import-outside-toplevel
        self._news = get_news(get_database())
        self._saved_num_files.clear()

        if self.view_id == "banned":
            self.banned_page.refresh()
        elif self.view_id == "following" and self.widget.get_mapped():
            self.following_page.refresh()

    def get_news(self):
        """{username: [(folder path, files, first seen)]} of the people you follow."""
        return self._news

    @staticmethod
    def get_ban_text(username):
        return get_ban_text(username) or ""

    def _get_status(self, username):
        """None while the server hasn't said it."""
        return core.users.statuses.get(username, None if core.users.login_status != UserStatus.OFFLINE
                                       else UserStatus.OFFLINE)

    def get_library(self, username):
        """{"public": [(folder path, files)], "private": the locked ones}: their list, if Following or Discover asked
        for it to show their records. None if not."""

        for page in (self.following_page, self.discover_page):
            if page is not None and page.libraries.get(username):
                return page.libraries[username]

        return None

    def get_list_date(self, username):
        """When the list of get_library() was saved, if it's the copy we keep; None if they sent it now."""

        for page in (self.following_page, self.discover_page):
            if page is not None and page.libraries.get(username):
                return page.list_dates.get(username)

        return None

    def _find_known_list(self, username):
        """Their list for their folders, from wherever they're opened, so it isn't asked for again. Not the copy we
        keep: now they may send the new one."""

        library = self.get_library(username)

        if library is None or not any(library.values()) or self.get_list_date(username) is not None:
            return None

        return library["public"], library["private"]

    def _get_num_files(self, username):

        browsed_user = core.userbrowse.users.get(username)

        if browsed_user is not None and browsed_user.num_files:
            return browsed_user.num_files

        watched_user = core.users.watched.get(username)

        if watched_user is not None and watched_user.stats.num_files:
            return watched_user.stats.num_files

        return None

    def get_num_locked_files(self, username):
        """The files they only let some people have, of the list of theirs that's here. 0 if none has come."""

        browsed_user = core.userbrowse.users.get(username)

        if browsed_user is not None and browsed_user.num_files:
            return sum(map(len, browsed_user.private_folders.values()))

        library = self.get_library(username)
        return sum(len(files) for _folder_path, files in library["private"]) if library else 0

    def get_saved_num_files(self, username):
        """Those of the list of theirs saved on disk, read once until the list of users changes."""

        if username not in self._saved_num_files:
            self._saved_num_files[username] = sdbrowsecache.get_saved_num_files(username)

        return self._saved_num_files[username]

    # Server events #

    def on_server_login(self, *_args):
        self.person_profile.on_server_login()

        self._watch_following()
        self.queue_refresh()

    def _watch_following(self):
        """Their status and how much they share, for Social's list."""

        for username in self.get_following():
            core.users.watch_user(username, context="sdusers")

    def on_user_status(self, msg):

        if msg.status == UserStatus.OFFLINE:
            # The server sends 0 files for someone offline, which isn't an answer. It's asked again when they connect
            self.stats_received.discard(msg.username)

        if msg.username in self.banned_page.rows or msg.username == self.selected_username:
            self.queue_refresh()

    def on_user_country(self, username, _country_code):

        # The country under the name on their profile
        if username == self.selected_username:
            self.queue_refresh()

    def on_user_stats(self, msg):

        if core.users.statuses.get(msg.username) != UserStatus.OFFLINE:
            self.stats_received.add(msg.username)

        if msg.username in self.banned_page.rows or msg.username == self.selected_username:
            self.queue_refresh()

    def on_user_info_response(self, msg):

        username = msg.username

        if username is None:
            return

        self.descriptions[username] = (msg.description or "").strip()
        self.person_profile.on_user_info_response(msg)

        if username != (core.users.login_username or config.sections["server"]["login"]):
            keep_picture(username, msg.picture)

        if username == self.selected_username:
            self.queue_refresh()

    def on_user_interests(self, msg):
        """Their I like list fills Artists they share most until you open their Folders."""

        self.person_profile.on_user_interests(msg)

        if msg.username == self.selected_username:
            self.queue_refresh()

    def show_person(self, username):
        """The person the profile and its ··· menu are about; marked in the list for when you come back."""

        self.selected_username = username

    @staticmethod
    def _icon_and_label(icon_name, text):

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name=icon_name))
        content.append(Gtk.Label(label=text))
        return content

    def update_more_menu(self, username):
        """The last item of the ··· of their profile is Ban or Remove ban, and the first one says whether you get an
        alert."""

        alert = self.more_menu.actions[_("Alert me when they come online")]
        alert.set_state(GLib.Variant.new_boolean(is_alerting(username)))
        database = get_database()
        is_banned = database is not None and database.get_ban(username) is not None
        self.more_menu.update_item_label(_("Ban…"), _("Remove ban") if is_banned else _("Ban…"))

    def build_sent_requests(self, username):
        """What you asked them for, and how it went. Soulseek sends no denial: after a week without an answer it says
        so, and that you can try again. None if you asked for nothing."""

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
                    "item": name, "when": format_time_ago(request["created_at"]).lower()})

        if granted_path is not None:
            button = Gtk.Button(label=_("Download it now"), valign=Gtk.Align.CENTER)
            with_icon(button, "sd-arrow-download-symbolic")
            button.connect("clicked", lambda *_args: self.window.sd_chrome.bell.download_unlocked(
                username, granted_path))
        else:
            button = Gtk.Button(label=_("Their folders"), valign=Gtk.Align.CENTER)
            with_icon(button, "sd-folder-symbolic")
            button.connect("clicked", lambda *_args: self.window.userbrowse.sd_open_person(username, "folders"))

        box = Gtk.Box(spacing=16)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(new_label(_("Access you asked for"), css_classes=("sd-list-strong",)))
        texts.append(card_text(new_label("\n".join(lines), css_classes=("sd-t2",), wrap=True)))
        box.append(texts)
        box.append(button)
        return box

    # Actions #

    def on_follow(self, _button, username):
        follow_and_tell(username)
        self.queue_refresh()

    def on_unfollow(self, _button, username):
        unfollow_and_tell(username)
        self.queue_refresh()

    def on_message(self, _button, username):
        core.privatechat.show_user(username)

    def on_toggle_alert(self, action, state):

        set_alert_and_tell(self.selected_username, state.get_boolean())
        action.set_state(state)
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

        database = get_database()

        if database is None:
            return

        person = database.get_person(username)
        current = (person["stars"] if person is not None else None) or 0

        # Clicking the current number of stars again clears the rating
        database.set_stars(username, None if number == current else number)
        self.queue_refresh()

    @staticmethod
    def on_note_changed(entry, username):

        database = get_database()

        if database is None:
            return

        person = database.get_person(username)
        old_note = (person["private_note"] if person is not None else None) or ""
        new_note = entry.get_text().strip()

        if new_note != old_note:
            database.set_private_note(username, new_note or None)

    def on_change_access(self, *_args):
        """What they can access, in Shared folders, where you give and take it."""

        username = self.selected_username
        self.window.change_main_page(self.window.myshares_ui.page)
        self.window.myshares.show_access(("person", username))

    def on_ban(self, _button, username):

        from pynicotine.gtkgui.dialogs.ban import show_ban_dialog
        show_ban_dialog(self.window.application, username)

    def on_ban_or_remove_ban(self, *_args):

        username = self.selected_username
        database = get_database()

        if database is not None and database.get_ban(username) is not None:
            self.on_remove_ban(None, username)
        else:
            self.on_ban(None, username)

    def on_remove_ban(self, _button, username):
        remove_ban_and_tell(username)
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
