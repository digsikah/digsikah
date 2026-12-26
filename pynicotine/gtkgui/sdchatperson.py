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
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdclamp import WidthWatcher
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize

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

    def take_folders(self, username, path=None, is_full=False):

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

            page.sd_lend_folders(self.folders_holder, is_full=is_full)

    def return_folders(self):

        page = self.window.userbrowse.pages.get(self.username) if self.username else None

        if page is not None and page.sd_folders_lent_to is self.folders_holder:
            page.sd_return_folders()


class ChatPersonPane:
    """The user's card on the right of a private chat: their profile, and under it their new folders, what you
    downloaded from them and everything they share. In a room (head_buttons, the place for them in chat_head), the
    header that says who they are is the card's own.

    At full width (set_full) it's the same card with the chat hidden, and their profile has the shape of yours: who
    they are in a column on the left (side_box), and on the right their music, what's between you two and their folders.
    on_full_changed(is_full) shows and hides the chat."""

    SIDE_WIDTH = 280
    STACKED_WIDTH = 700  # with less, who they are goes over the rest
    FOLDERS_WIDE = 760   # the tree and all the columns of the files side by side

    def __init__(self, window, username, chat_head, head_buttons=None, on_full_changed=None):

        self.window = window
        self.username = username
        self.chat_head = chat_head      # the header of the conversation (PersonHead), which says who they are
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(self.widget, "sd-chat-person")
        self.widget.set_size_request(PANE_MIN_WIDTH, -1)
        self.first_moment = None
        self.buttons = head_buttons
        self.on_full_changed = on_full_changed
        self.is_full = False
        self.header = self.full_head = None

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

        self.main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        self.main_box.append(self.profile_holder)
        folders_watcher = WidthWatcher(self.folders.widget, self.FOLDERS_WIDE, self._on_folders_narrow)
        self.main_box.append(folders_watcher)
        self._are_folders_narrow = False

        # What the profile fills at full width: who they are (sdpersonprofile)
        self.side_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        add_css_class(self.side_box, "sd-profile-left")
        self.side_holder = Gtk.Box(margin_start=16, margin_end=16, margin_top=16, margin_bottom=16, visible=False)
        self.side_line = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, visible=False)
        self._is_side_stacked = None

        self.columns = Gtk.Box(hexpand=True, vexpand=True)
        self.columns.append(self.side_holder)
        self.columns.append(self.side_line)
        self.columns.append(self.main_box)
        self._place_side(False)
        self.content = WidthWatcher(self.columns, self.STACKED_WIDTH, self._place_side)
        # In a low window the card scrolls whole, instead of cutting the profile; the folders keep room for a few rows
        self.folders.widget.set_size_request(-1, FOLDERS_MIN_HEIGHT)
        # What it holds doesn't change the card's width: it goes in a frame that asks for nothing
        self.widget.append(Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                              vscrollbar_policy=Gtk.PolicyType.AUTOMATIC, hexpand=True, vexpand=True))
        # The card hides when what it needs doesn't fit, instead of being cut on the right
        self.widget.sd_min_width_func = self._get_content_min_width

        # The views are one each: this card takes them when it's shown, and gives their folders back while you're not
        # looking at this chat
        self.widget.connect("map", self.on_map)
        self.widget.connect("unmap", self.on_unmap)

    def _add_header(self):

        add_css_class(self.widget, "sd-card")
        # The conversation's card leaves GAP on its right; the same below and at the end
        self.widget.set_margin_end(GAP)
        self.widget.set_margin_bottom(GAP)

        self.header = header = card_header(self.widget, _("Profile"))[0]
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

    def _place_side(self, is_stacked):
        """Who they are on the left, or over the rest when the card is narrow."""

        if is_stacked == self._is_side_stacked:
            return

        self._is_side_stacked = is_stacked
        column = self.side_box.get_parent()

        if isinstance(column, FixedColumn):
            column.child = None
            self.side_box.unparent()
            self.side_holder.remove(column)

        elif column is not None:
            column.remove(self.side_box)

        if is_stacked:
            self.side_box.set_size_request(-1, -1)
            self.side_box.set_hexpand(True)
            self.side_holder.append(self.side_box)
        else:
            self.side_box.set_size_request(self.SIDE_WIDTH, -1)
            self.side_box.set_hexpand(False)
            self.side_holder.append(FixedColumn(self.side_box))

        self._arrange_columns()

    def _arrange_columns(self):

        is_stacked = self.is_full and self._is_side_stacked
        self.columns.set_orientation(Gtk.Orientation.VERTICAL if is_stacked else Gtk.Orientation.HORIZONTAL)
        self.side_holder.set_visible(self.is_full)
        self.side_line.set_visible(self.is_full and not is_stacked)

    def _on_folders_narrow(self, is_narrow):

        self._are_folders_narrow = is_narrow

        if self.is_full and self.folders_holder.get_first_child() is not None:
            self._take_folders()

    def _get_content_min_width(self):
        # What it needs beside the chat, also while it's at full width: whether both fit
        return self.main_box.measure(Gtk.Orientation.HORIZONTAL, -1)[0]

    def show_buttons(self, buttons):
        """Follow, the bell and ···, built again with the profile."""

        place = self.full_head.buttons if self.is_full else self.buttons
        clear_box(place)
        place.append(buttons)

    def show_head(self, status, line, get_picture):
        """Who they are, in the header of the chat. At full width the profile says it (side_box)."""

        self.chat_head.show_person(self.username, status=status, line=line, picture=get_picture())

    # At full width #

    def set_full(self, is_full):

        if is_full == self.is_full:
            return

        self.is_full = is_full

        if self.full_head is None:
            from pynicotine.gtkgui.sddiscover import PersonHead  # pylint: disable=import-outside-toplevel

            self.full_head = PersonHead(self.on_leave_full)
            self.full_head.set_is_full()
            self.widget.prepend(self.full_head.widget)

        # The conversation leaves GAP before the card; alone, the card leaves it itself
        self.widget.set_margin_start(GAP if is_full else 0)
        self.header.set_visible(not is_full)
        self.full_head.widget.set_visible(is_full)
        # The ones of the header that hides would keep the ··· menu
        clear_box(self.buttons)
        clear_box(self.full_head.buttons)
        clear_box(self.side_box)
        self._arrange_columns()

        if self.widget.get_mapped():
            self._update()
            # At once: what it has was built for the other shape
            self.person_views.refresh_profile()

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
        self.person_views.take_folders(self.username, path, is_full=self.is_full and not self._are_folders_narrow)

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
