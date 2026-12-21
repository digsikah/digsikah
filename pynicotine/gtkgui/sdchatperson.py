# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-528 (replaces the card on top of D-525): in a private chat, the conversation keeps a comfortable width for
reading and the user's card is on the right. D-728: the card has two tabs, «Profile · Folders» (the overview of
D-530 repeated the profile, it's gone), and is as wide on both, the width their folders need: changing tab
doesn't move the conversation. Like the details pane of Teams, wider."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdprofile import _get_database
from pynicotine.gtkgui.sdprofile import _label
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize

# The conversation's natural width beside the card. D-728 (was 860): narrower, as a chat on a phone, so the card
# has the room its folders need; lines of about 60-75 characters are also the most comfortable to read
READING_WIDTH = 600
PANE_MIN_WIDTH = 300
# D-728: the card's natural width on both tabs, what their folders need (the tree and the files side by side); in
# a narrower window it shrinks, and hides by itself when the conversation would be too narrow (D-572)
PANE_WIDTH = 760
# D-572: beside the card, the conversation is never narrower than this; with less room the card hides by itself
CONVERSATION_MIN_WIDTH = 440
MAX_NEW_FOLDERS = 5


def split_soulseek_url(url):
    """«slsk://user/Music/Album/» → («user», «Music\\Album\\»), as Users opens it."""

    import urllib.parse  # pylint: disable=import-outside-toplevel

    owner, _separator, file_path = urllib.parse.unquote(url[len("slsk://"):]).partition("/")
    return owner, file_path.replace("/", "\\") or None


def mark_from_chat(window, username):
    """D-771: a list opened by the card beside a chat isn't one you opened: it doesn't go under «Opened» in
    Social until you open it at full width."""

    page = window.userbrowse.pages.get(username)

    if page is not None and not hasattr(page, "sd_from_chat"):
        page.sd_from_chat = True


class PersonViews:
    """D-530: someone's Profile and Folders inside a chat. They're the views of Users, borrowed: Users takes
    them back when it shows them. owner has «widget» and «show_mode(mode, path=None)», with mode «card»
    (leave them), «profile» or «folders»."""

    def __init__(self, window, owner):

        self.window = window
        self.owner = owner
        self.username = None
        # The views of Users leave 12 px around their cards: 4 more, so they line up 16 px from the edge (D-537)
        self.profile_holder = Gtk.Box(hexpand=True, vexpand=True, margin_start=4, margin_end=4, margin_bottom=4)
        self.folders_holder = Gtk.Box(hexpand=True, vexpand=True, margin_start=4, margin_end=4, margin_bottom=4)
        add_css_class(self.folders_holder, "sd-chat-person-folders")

    def take_profile(self, username):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return

        self.username = username
        profile = users_view.person_profile

        if (profile.username == username and getattr(profile, "sd_borrowed_by", None) is self.owner
                and profile.widget.get_parent() is self.profile_holder):
            # Already here, built for them (back to Social from another section, a new message): the section
            # appears with it as it was, and it's brought up to date once, right after that first frame. Rebuilt
            # at once it cost about 18 ms, often twice, each time Social was shown (21-12)
            after_first_frame(self.profile_holder, self._refresh_profile_if_here, key=(self, "profile"))
            return

        profile.sd_borrowed_by = self.owner

        if profile.widget.get_parent() is not self.profile_holder:
            old_parent = profile.widget.get_parent()

            if old_parent is not None:
                old_parent.remove(profile.widget)

            self.profile_holder.append(profile.widget)

        if profile.username != username:
            users_view.show_person(username)
            profile.show(username)
        else:
            profile.refresh()

    def _refresh_profile_if_here(self):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return

        profile = users_view.person_profile

        if (profile.username == self.username and getattr(profile, "sd_borrowed_by", None) is self.owner
                and profile.widget.get_parent() is self.profile_holder and profile.widget.get_mapped()):
            profile.refresh()

    def take_folders(self, username, path=None):

        if self.username != username:
            self.return_folders()

        self.username = username
        page = self.window.userbrowse.pages.get(username)

        if page is None or path is not None or username not in core.userbrowse.users:
            # Their list is asked for only now, as in Users; their tab in Users is made, without going there
            core.userbrowse.browse_user(username, path=path, switch_page=False)
            page = self.window.userbrowse.pages.get(username)
            mark_from_chat(self.window, username)

        if page is not None:
            # A list whose tab was closed while it was here (its page is gone) leaves no widget behind
            child = self.folders_holder.get_first_child()

            while child is not None:
                next_child = child.get_next_sibling()

                if child is not page.sd_folders_widget:
                    self.folders_holder.remove(child)

                child = next_child

            page.sd_lend_folders(self.folders_holder)

    def return_folders(self):

        page = self.window.userbrowse.pages.get(self.username) if self.username else None

        if page is not None and page.sd_folders_lent_to is self.folders_holder:
            page.sd_return_folders()


class ChatPersonPane:
    """D-528: the user's card on the right of a private chat: «Profile · Folders» (D-728)."""

    def __init__(self, window, username):

        self.window = window
        self.username = username
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-chat-person")
        self.widget.set_size_request(PANE_MIN_WIDTH, -1)
        # The conversation's card leaves GAP on its right; the same below and at the end
        self.widget.set_margin_end(GAP)
        self.widget.set_margin_bottom(GAP)

        # D-771 (replaces the tabs of D-728): one card, their profile on top and their folders under it, so a
        # person who shares nothing doesn't leave an empty tab and the profile doesn't need filling
        self.mode = "profile"
        self.first_moment = None
        self.header = None

        self.person_views = PersonViews(window, self)
        self.profile_holder = self.person_views.profile_holder
        self.folders_holder = self.person_views.folders_holder
        self.profile_holder.set_vexpand(False)

        # Their folders, or what to do while there aren't any: load them, or why there aren't any
        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel
        self.folders_state = StateView("sd-folder-symbolic")
        state_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, margin_start=16, margin_end=16,
                             margin_bottom=16)
        add_css_class(state_card, "sd-card")
        state_card.append(self.folders_state.widget)
        self.folders_stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=True)
        self.folders_stack.add_named(self.folders_holder, "list")
        self.folders_stack.add_named(state_card, "state")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, vexpand=True)
        content.append(self.profile_holder)
        content.append(self.folders_stack)
        self.stack = content

        # D-748: ⤢ in the top corner opens the person at full width, under «Opened» in Social
        open_button = Gtk.Button(icon_name="sd-full-screen-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.START,
                                 margin_top=12, margin_end=12, tooltip_text=_("Open at full width"))
        open_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Open at full width")])
        add_css_class(open_button, "flat")
        add_css_class(open_button, "sd-chat-person-open")
        open_button.connect("clicked", self.on_open_full)
        self.open_button = open_button

        overlay = Gtk.Overlay(child=content, hexpand=True, vexpand=True)
        overlay.add_overlay(open_button)
        # What it holds doesn't change the card's width: it goes in a frame that asks for nothing, and the card
        # asks for PANE_WIDTH (its natural width, not a minimum: in a narrow window it shrinks)
        self.widget.append(Gtk.ScrolledWindow(child=overlay, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                              vscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True))
        # D-748 (PC at 1366): the card hides when what it needs doesn't fit, instead of being cut on the right
        self.widget.sd_min_width_func = self._get_content_min_width

        from pynicotine.gtkgui.sdlayout import shrinkable  # pylint: disable=import-outside-toplevel
        strut = Gtk.Box()
        strut.set_size_request(PANE_WIDTH, 0)
        self.widget.append(shrinkable(strut))

        # The views are one each: Users takes them back when it shows them, and this card takes them again
        # when it's shown. Their folders go back to Users while you're not looking at this chat
        self.widget.connect("map", self.on_map)
        self.widget.connect("unmap", self.on_unmap)

    def _get_content_min_width(self):
        return self.stack.measure(Gtk.Orientation.HORIZONTAL, -1)[0]

    def align_with_header(self, header):
        """D-544 aligned the tabs with the conversation's header; D-771 has no tabs: the profile starts 16 px
        from the card's top, as the conversation's header."""

        self.header = header

    # Profile and folders #

    def show_mode(self, mode, path=None):
        """«profile» shows the card as it is; «folders» (a link to one of their folders) opens their list, at that
        folder if there's one."""

        if mode == "folders":
            self._take_profile()
            self._take_folders(path)
            self.folders_stack.set_visible_child_name("list")
            return

        self._update()

    def on_open_full(self, *_args):
        """D-748: the person at full width, as a row of «Opened»."""

        self._return_folders()
        self.window.userbrowse.sd_open_person(self.username, subpage="profile")

    def _update(self):

        self._take_profile()
        self._update_folders()

    def _update_folders(self):
        """D-771: their folders if their list is here (this session or the copy of the last 30 days, D-114),
        without asking them for it; otherwise the button that asks, or why there's nothing to ask for."""

        username = self.username

        had_page = username in self.window.userbrowse.pages

        if username in core.userbrowse.users or core.userbrowse.sd_show_saved(username):
            if not had_page:
                mark_from_chat(self.window, username)

            self._take_folders()
            self.folders_stack.set_visible_child_name("list")
            return

        self._return_folders()
        state = self.folders_state
        users_view = getattr(self.window, "sd_users", None)
        # pylint: disable-next=protected-access
        num_files = users_view._get_num_files(username) if users_view is not None else None
        num_files_known = num_files is not None or (
            users_view is not None and username in getattr(users_view, "stats_received", ()))

        if core.users.statuses.get(username, UserStatus.OFFLINE) == UserStatus.OFFLINE:
            state.show_empty(_("You haven't seen their folders yet"),
                             _("They're offline. You'll see them when they connect, and then we keep a copy for "
                               "30 days."), icon_name="sd-folder-symbolic")

        elif num_files_known and not num_files:
            state.show_empty(_("They don't share any folder"),
                             _("Maybe they haven't set it up. You can tell them in the chat: on Soulseek, sharing "
                               "is what makes it all work."), icon_name="sd-folder-symbolic")
        else:
            title = (ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}
                     if num_files else _("Their folders"))
            state.show_empty(title, _("You haven't opened their list yet. Asking for it is a request to their "
                                      "connection."), icon_name="sd-folder-symbolic",
                             button_label=_("Show their folders"), callback=self.on_show_folders, primary=True)

        self.folders_stack.set_visible_child_name("state")

    def on_show_folders(self, *_args):

        self._take_folders()
        self.folders_stack.set_visible_child_name("list")

    def _take_profile(self):
        self.person_views.take_profile(self.username)

    def _take_folders(self, path=None):
        self.person_views.take_folders(self.username, path)

    def _return_folders(self):
        self.person_views.return_folders()

    def on_map(self, *_args):
        self._update()

    def on_unmap(self, *_args):
        self._return_folders()

    def refresh(self, first_moment=None):
        """New messages or a new status: the profile beside the chat shows them (D-728: «First message» is in its
        header)."""

        self.first_moment = first_moment

        if self.widget.get_mapped():
            # A new status: «Show their folders» when they connect, «they're offline» when they leave
            self._update()

    def _get_new_folders(self):

        from pynicotine.gtkgui.sdprofile import _artist_and_album_from_path  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.textview import ChatView  # pylint: disable=import-outside-toplevel

        database = _get_database()

        if database is None or self.username not in core.buddies.users:
            return []

        lines = []

        for row in database.get_new_folders_of(self.username, limit=MAX_NEW_FOLDERS):
            folder_path = row["folder_path"]
            artist, album = _artist_and_album_from_path(folder_path + "\\_")
            title = f"{artist} – {album}" if artist and album else (album or folder_path.rpartition("\\")[2])
            files = ngettext("%(num)s file", "%(num)s files", row["num_files"]) % {"num": humanize(row["num_files"])}
            lines.append(self._line("sd-folder-symbolic", title, f"{ChatView.sd_day_text(row['first_seen'])} · {files}",
                                    folder_path))

        return lines

    def _line(self, icon_name, title, subtitle, folder_path=None):

        line = Gtk.Box(spacing=12)
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-chat-intro-icon")
        line.append(icon)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(_label(title))

        if subtitle:
            texts.append(_label(subtitle, css_classes=("sd-t2", "sd-small")))

        line.append(texts)

        if folder_path is None:
            return line

        # One click opens the folder in their Folders
        button = Gtk.Button(child=line, tooltip_text=folder_path)
        add_css_class(button, "flat")
        add_css_class(button, "sd-chat-intro-link")
        button.connect("clicked", self.on_folder_clicked, folder_path)
        return button

    def on_folder_clicked(self, _button, folder_path):
        self.show_mode("folders", path=folder_path)
