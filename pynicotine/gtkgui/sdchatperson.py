# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The user's card beside a private chat, with their profile and folders (sdpersoncard). The conversation and the card
take half of the width each, so opening their folders doesn't move the conversation. Like the details pane of Teams,
wider."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdpersoncard import PersonColumns
from pynicotine.gtkgui.sdpersoncard import corner_button
from pynicotine.gtkgui.sdpersoncard import set_corner_button
from pynicotine.gtkgui.sdpersoncard import with_header_reference
from pynicotine.gtkgui.widgets.sdclamp import WidthWatcher
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus

# A conversation and what's beside it take half of the width each, in private and in a room. The conversation stops
# here, and on a wide window the card gets the rest, where their folders (the tree and the files side by side) need 760
CONVERSATION_MAX_WIDTH = 800
FOLDERS_MIN_HEIGHT = 280
PANE_MIN_WIDTH = 300
# Beside the card, the conversation is never narrower than this; with less room the card hides by itself
CONVERSATION_MIN_WIDTH = 440


def split_soulseek_url(url):
    """"slsk://user/Music/Album/" → ("user", "Music\\Album\\"), as Users opens it."""

    import urllib.parse  # pylint: disable=import-outside-toplevel

    owner, _separator, file_path = urllib.parse.unquote(url[len("slsk://"):]).partition("/")
    return owner, file_path.replace("/", "\\") or None


class PersonViews:
    """Someone's profile and folders in a card. There's one profile view for the whole program and one list of folders
    per person, lent to the card on screen. owner has "widget" and "show_mode(mode, path=None)", with mode
    "profile" or "folders"."""

    def __init__(self, window, owner):

        self.window = window
        self.owner = owner
        self.username = None
        self.profile_holder = Gtk.Box(hexpand=True, vexpand=True)
        self.folders_holder = Gtk.Box(hexpand=True, vexpand=True)
        add_css_class(self.folders_holder, "sd-chat-person-folders")

    def take_profile(self, username):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return

        self.username = username
        profile = users_view.person_profile

        if (profile.username == username and getattr(profile, "sd_borrowed_by", None) is self.owner
                and profile.widget.get_parent() is self.profile_holder):
            # Already here, built for them (back to Social from another section, a new message): the section appears
            # with it as it was, and it's brought up to date once, right after that first frame. Rebuilding it at once
            # cost about 18 ms, often twice, each time Social was shown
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

    def refresh_profile(self):
        """Builds it again now, if it's shown here."""
        self._refresh_profile_if_here()

    def _refresh_profile_if_here(self):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return

        profile = users_view.person_profile

        if (profile.username == self.username and getattr(profile, "sd_borrowed_by", None) is self.owner
                and profile.widget.get_parent() is self.profile_holder and profile.widget.get_mapped()):
            profile.refresh()

    def take_folders(self, username, path=None, is_full=False, has_tools=False, beside=None):
        """is_full: there's room for all the columns of the files. has_tools: with their tree, their search field and
        the path. Without them, beside.on_place_changed(page) says where you are in its own header."""

        if self.username != username:
            self.return_folders()

        self.username = username
        page = self.window.userbrowse.pages.get(username)

        if page is None or path is not None or username not in core.userbrowse.users:
            # Their list is asked for only now; its page is made, without going there
            core.userbrowse.browse_user(username, path=path, switch_page=False)
            page = self.window.userbrowse.pages.get(username)

        if page is not None:
            # A list whose tab was closed while it was here (its page is gone) leaves no widget behind
            child = self.folders_holder.get_first_child()

            while child is not None:
                next_child = child.get_next_sibling()

                if child is not page.sd_folders_widget:
                    self.folders_holder.remove(child)

                child = next_child

            page.sd_lend_folders(self.folders_holder, is_full=is_full, has_tools=has_tools, beside=beside)

    def return_folders(self):

        page = self.window.userbrowse.pages.get(self.username) if self.username else None

        if page is not None and page.sd_folders_lent_to is self.folders_holder:
            page.sd_return_folders()


class ChatPersonPane:
    """The user's card on the right of a private chat or of a room: who they are and, beside a line, the albums they
    recommend and their folders. on_back: in a room, ← goes back to its users.

    At full width (set_full) it's the same card with the chat hidden, and their folders have their tree and their tools.
    on_full_changed(is_full) shows and hides the chat."""

    FOLDERS_WIDE = 760  # the tree and all the columns of the files side by side
    MUSIC_COLUMNS = 3
    MUSIC_COLUMNS_WIDE = 5

    def __init__(self, window, username, chat_head=None, on_full_changed=None, on_back=None):

        self.window = window
        self.username = username
        self.chat_head = chat_head      # the header of the conversation (PersonHead), or None in a room
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(self.widget, "sd-chat-person")
        self.widget.set_size_request(PANE_MIN_WIDTH, -1)
        self.first_moment = None
        self.on_full_changed = on_full_changed
        self.is_full = False
        self.is_hidden = False  # a window too narrow hides it: then the header of the chat says who they are

        if on_back is None:
            add_css_class(self.widget, "sd-card")
            # The conversation's card leaves GAP on its right; the same below and at the end
            self.widget.set_margin_end(GAP)
            self.widget.set_margin_bottom(GAP)

        self.person_views = PersonViews(window, self)
        self.profile_holder = self.person_views.profile_holder
        self.folders_holder = self.person_views.folders_holder

        # Who they are, with ⛶ in its corner and, in a room, ← in the other
        person = Gtk.Overlay(child=self.profile_holder)
        self.full_button = corner_button("sd-full-screen-symbolic", _("Open at full width"), self._on_full_button)
        person.add_overlay(self.full_button)

        if on_back is not None:
            person.add_overlay(corner_button("sd-arrow-left-symbolic", _("Back to the room's users"), on_back,
                                             is_start=True))

        # All their folders, or what to do while there aren't any: load them, or why there aren't any
        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel
        self.folders_state = StateView("sd-folder-symbolic")
        self.folders_stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=True)
        self.folders_stack.add_named(self.folders_holder, "list")
        self.folders_stack.add_named(self.folders_state.widget, "state")

        from pynicotine.gtkgui.sdpersonfolders import PersonFolders  # pylint: disable=import-outside-toplevel
        self.folders = PersonFolders(username, window.sd_users, self.folders_stack,
                                     on_all=self._update_folders, on_leave_all=self._return_folders)
        # In a low window they keep room for a few rows, and the card scrolls whole
        self.folders.widget.set_size_request(-1, FOLDERS_MIN_HEIGHT)

        # The albums they recommend and the ones you're looking for: the profile fills them (sdpersonprofile)
        self.music_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.num_music_columns = self.MUSIC_COLUMNS
        self.main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        self.main_box.append(self.music_box)
        self.main_box.append(self.folders.widget)
        self._are_folders_narrow = True

        self.content = PersonColumns(person, WidthWatcher(self.main_box, self.FOLDERS_WIDE, self._on_folders_narrow))
        # What it holds doesn't change the card's width: it goes in a frame that asks for nothing
        frame = Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                   vscrollbar_policy=Gtk.PolicyType.AUTOMATIC, hexpand=True, vexpand=True)
        overlay, self.header_reference = with_header_reference(frame)
        self.header_reference.set_visible(False)
        self.widget.append(overlay)
        # The card hides when what it needs doesn't fit, instead of being cut on the right
        self.widget.sd_min_width_func = self._get_content_min_width

        # The views are one each: this card takes them when it's shown, and gives their folders back while you're not
        # looking at this chat
        self.widget.connect("map", self.on_map)
        self.widget.connect("unmap", self.on_unmap)

    def _on_folders_narrow(self, is_narrow):

        self._are_folders_narrow = is_narrow
        num_columns = self.MUSIC_COLUMNS if is_narrow else self.MUSIC_COLUMNS_WIDE

        if num_columns != self.num_music_columns:
            self.num_music_columns = num_columns
            self.person_views.refresh_profile()

        if self.is_full and self.folders_holder.get_first_child() is not None:
            self._take_folders()

    def _get_content_min_width(self):
        """What it needs beside the chat, also while it's at full width: whether both fit."""
        return self.content.measure(Gtk.Orientation.HORIZONTAL, -1)[0]

    def set_hidden(self, is_hidden):

        self.is_hidden = is_hidden
        self._update_chat_head()

    def _update_chat_head(self):

        users_view = getattr(self.window, "sd_users", None)

        if self.chat_head is not None and users_view is not None:
            users_view.person_profile.show_head(self.chat_head, self.username, self.first_moment,
                                                is_whole=self.is_hidden)

    # At full width #

    def set_full(self, is_full):

        if is_full == self.is_full:
            return

        self.is_full = is_full

        # The conversation leaves GAP before the card; alone, the card leaves it itself
        self.widget.set_margin_start(GAP if is_full else 0)
        # The header of the chat, that set the line of the list on the left, goes away with it
        self.header_reference.set_visible(is_full)

        if is_full:
            set_corner_button(self.full_button, "sd-full-screen-minimize-symbolic", _("Back to the chat"))
        else:
            set_corner_button(self.full_button, "sd-full-screen-symbolic", _("Open at full width"))

        if self.widget.get_mapped():
            self._update()

    def _on_full_button(self, *_args):

        if self.is_full:
            self.on_leave_full()
        else:
            self.on_open_full()

    def on_leave_full(self, *_args):
        self.on_full_changed(False)

    # Profile and folders #

    def show_mode(self, mode, path=None):
        """"profile" shows the card as it is; "folders" (a link to one of their folders) opens their list, at that
        folder if there's one."""

        if mode == "folders":
            self._take_profile()
            self.folders.view_buttons["all"][0].emit("clicked")
            self._take_folders(path)
            self.folders_stack.set_visible_child_name("list")
            return

        self._update()

    def on_open_full(self, *_args):
        """The card at full width: here in a conversation, in their conversation from a room."""

        if self.on_full_changed is not None:
            self.on_full_changed(True)
            return

        self._return_folders()
        self.window.userbrowse.sd_open_person(self.username, is_full=True)

    def _update(self):

        self._take_profile()
        self.folders.refresh()

    def _update_folders(self):
        """Their folders if their list is here (this session or the copy of the last 30 days), without asking them
        for it; otherwise the button that asks, or why there's nothing to ask for."""

        username = self.username

        if username in core.userbrowse.users or core.userbrowse.sd_show_saved(username):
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

        status = core.users.statuses.get(username)

        if status is None and core.users.login_status != UserStatus.OFFLINE:
            # The server says in a moment whether they're connected: until then, nothing to ask for nor to regret
            state.show_waiting(_("Their folders"))

        elif core.users.login_status == UserStatus.OFFLINE:
            state.show_empty(_("You're not connected"), _("You'll see their list when you're connected."),
                             icon_name="sd-globe-symbolic")
        elif status in {None, UserStatus.OFFLINE}:
            state.show_empty(_("You'll see their music when they connect"), icon_name="sd-folder-symbolic")

        elif num_files_known and not num_files:
            state.show_empty(_("They don't share any folder"),
                             _("Maybe they haven't set it up. You can tell them in the chat: on Soulseek, sharing "
                               "is what makes it all work."), icon_name="sd-folder-symbolic")
        else:
            state.show_empty(_("You haven't seen their folders yet"), icon_name="sd-folder-symbolic",
                             button_label=_("Show their folders"), callback=self.on_show_folders, primary=True)

        self.folders.set_place(None)
        self.folders_stack.set_visible_child_name("state")

    def on_show_folders(self, *_args):

        self._take_folders()
        self.folders_stack.set_visible_child_name("list")

    def _take_profile(self):
        self.person_views.take_profile(self.username)

    def _take_folders(self, path=None):
        self.person_views.take_folders(self.username, path, is_full=self.is_full and not self._are_folders_narrow,
                                       has_tools=self.is_full, beside=self.folders)

    def _return_folders(self):
        self.person_views.return_folders()

    def on_map(self, *_args):
        self._update()

    def on_unmap(self, *_args):
        self._return_folders()

    def refresh_folders(self):
        """They added new folders: the number and the rows of New folders."""

        self.folders.refresh()

    def refresh(self, first_moment=None):
        """New messages or a new status: the profile beside the chat shows them (First message is in its header)."""

        self.first_moment = first_moment
        self._update_chat_head()

        if self.widget.get_mapped():
            # A new status: "Show their folders" when they connect, "they're offline" when they leave
            self._update()
