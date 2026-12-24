# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The user's card beside a private chat, with their profile and folders. The conversation and the card take half of the
width each, so opening their folders doesn't move the conversation. Like the details pane of Teams, wider."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize

# A conversation and what's beside it take half of the width each, in private and in a room. The conversation stops
# here, and on a wide window the card gets the rest, where their folders (the tree and the files side by side) need 760
CONVERSATION_MAX_WIDTH = 800
PANE_MIN_WIDTH = 300
# Beside the card, the conversation is never narrower than this; with less room the card hides by itself
CONVERSATION_MIN_WIDTH = 440


def split_soulseek_url(url):
    """"slsk://user/Music/Album/" → ("user", "Music\\Album\\"), as Users opens it."""

    import urllib.parse  # pylint: disable=import-outside-toplevel

    owner, _separator, file_path = urllib.parse.unquote(url[len("slsk://"):]).partition("/")
    return owner, file_path.replace("/", "\\") or None


def mark_from_chat(window, username):
    """A list opened by the card beside a chat isn't one you opened: it isn't among your opened profiles until
    you open it at full width."""

    page = window.userbrowse.pages.get(username)

    if page is not None and not hasattr(page, "sd_from_chat"):
        page.sd_from_chat = True


class PersonViews:
    """Someone's Profile and Folders inside a chat. They're the views of Users, borrowed: Users takes them back when
    it shows them. owner has "widget" and "show_mode(mode, path=None)", with mode "card" (leave them), "profile"
    or "folders"."""

    def __init__(self, window, owner):

        self.window = window
        self.owner = owner
        self.username = None
        # The views of Users leave 12 px around their cards: 4 more, so they line up 16 px from the edge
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
    """The user's card on the right of a private chat: their profile, and under it their new folders, what you
    downloaded from them and everything they share. In a room (head_buttons, the place for them in chat_head), the
    header that says who they are is the card's own."""

    def __init__(self, window, username, chat_head, head_buttons=None):

        self.window = window
        self.username = username
        self.chat_head = chat_head      # the header of the conversation (PersonHead), which says who they are
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(self.widget, "sd-chat-person")
        self.widget.set_size_request(PANE_MIN_WIDTH, -1)
        self.first_moment = None
        self.buttons = head_buttons

        if head_buttons is None:
            self._add_header()

        self.person_views = PersonViews(window, self)
        self.profile_holder = self.person_views.profile_holder
        self.folders_holder = self.person_views.folders_holder
        self.profile_holder.set_vexpand(False)

        # All their folders, or what to do while there aren't any: load them, or why there aren't any
        from pynicotine.gtkgui.widgets.sdstate import StateView  # pylint: disable=import-outside-toplevel
        self.folders_state = StateView("sd-folder-symbolic")
        self.folders_stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=True)
        self.folders_stack.add_named(self.folders_holder, "list")
        self.folders_stack.add_named(self.folders_state.widget, "state")

        from pynicotine.gtkgui.sdpersonfolders import PersonFolders  # pylint: disable=import-outside-toplevel
        self.folders = PersonFolders(username, window.sd_users, self.folders_stack,
                                     on_all=self._update_folders, on_leave_all=self._return_folders)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        self.content.append(self.profile_holder)
        self.content.append(self.folders.widget)
        # What it holds doesn't change the card's width: it goes in a frame that asks for nothing
        self.widget.append(Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                              vscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True))
        # The card hides when what it needs doesn't fit, instead of being cut on the right
        self.widget.sd_min_width_func = self._get_content_min_width

        # The views are one each: Users takes them back when it shows them, and this card takes them again
        # when it's shown. Their folders go back to Users while you're not looking at this chat
        self.widget.connect("map", self.on_map)
        self.widget.connect("unmap", self.on_unmap)

    def _add_header(self):

        add_css_class(self.widget, "sd-card")
        # The conversation's card leaves GAP on its right; the same below and at the end
        self.widget.set_margin_end(GAP)
        self.widget.set_margin_bottom(GAP)

        header, _title = card_header(self.widget, _("Profile"))
        self.buttons = Gtk.Box(valign=Gtk.Align.CENTER)
        header.append(self.buttons)

        # ⛶ at the end opens the person at full width
        open_button = Gtk.Button(icon_name="sd-full-screen-symbolic", valign=Gtk.Align.CENTER,
                                 tooltip_text=_("Open at full width"))
        open_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Open at full width")])
        add_css_class(open_button, "flat")
        add_css_class(open_button, "sd-chat-person-open")
        open_button.connect("clicked", self.on_open_full)
        header.append(open_button)

    def _get_content_min_width(self):
        return self.content.measure(Gtk.Orientation.HORIZONTAL, -1)[0]

    def show_buttons(self, buttons):
        """Follow, the bell and ···, built again with the profile."""

        clear_box(self.buttons)
        self.buttons.append(buttons)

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
        """The person at full width, as someone you opened."""

        self._return_folders()
        self.window.userbrowse.sd_open_person(self.username, subpage="profile")

    def _update(self):

        self._take_profile()
        self.folders.refresh()

    def _update_folders(self):
        """Their folders if their list is here (this session or the copy of the last 30 days), without asking them
        for it; otherwise the button that asks, or why there's nothing to ask for."""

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

    def refresh_folders(self):
        """They added new folders: the number and the rows of New folders."""

        self.folders.refresh()

    def refresh(self, first_moment=None):
        """New messages or a new status: the profile beside the chat shows them (First message is in its header)."""

        self.first_moment = first_moment

        if self.widget.get_mapped():
            # A new status: "Show their folders" when they connect, "they're offline" when they leave
            self._update()
