# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The user's card beside a private chat or a room: who they are, in a column as wide as every side pane. Their folders
are in Users (sdfollowing), one button away."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdpersoncard import corner_button
from pynicotine.gtkgui.widgets.theme import add_css_class

PANE_WIDTH = 360  # a side pane is 360 px everywhere
# Beside the card, the conversation is never narrower than this; with less room the card hides by itself
CONVERSATION_MIN_WIDTH = 440


def split_soulseek_url(url):
    """"slsk://user/Music/Album/" → ("user", "Music\\Album\\"), as Users opens it."""

    import urllib.parse  # pylint: disable=import-outside-toplevel

    owner, _separator, file_path = urllib.parse.unquote(url[len("slsk://"):]).partition("/")
    return owner, file_path.replace("/", "\\") or None


class PersonViews:
    """Someone's profile in a card. There's one profile view for the whole program, lent to the card on screen, whose
    owner has "widget"."""

    def __init__(self, window, owner):

        self.window = window
        self.owner = owner
        self.username = None
        self.profile_holder = Gtk.Box(hexpand=True, vexpand=True)

    def take_profile(self, username):

        users_view = getattr(self.window, "sd_users", None)

        if users_view is None:
            return

        self.username = username
        profile = users_view.person_profile
        holder = profile.widget.get_parent()

        if holder is not None and holder.get_mapped() and not self.owner.widget.get_mapped():
            # A long list of someone in Users came while you were in a chat: the profile beside the chat stays, and
            # this page takes it when it's shown again
            return

        if (profile.username == username and getattr(profile, "sd_borrowed_by", None) is self.owner
                and profile.widget.get_parent() is self.profile_holder):
            # Already here, built for them (back to Social from another section, a new message): the section appears
            # with it as it was, and it's brought up to date once, right after that first frame. Rebuilding it at once
            # cost about 18 ms, often twice, each time Social was shown
            after_first_frame(self.owner.widget, self._refresh_profile_if_here, key=(self, "profile"))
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
                and profile.widget.get_parent() is self.profile_holder and profile.is_on_screen()):
            profile.refresh()


class ChatPersonPane:
    """on_back: in a room, ← goes back to its users."""

    has_message_button = False  # you're already writing to them, or to the room

    def __init__(self, window, username, chat_head=None, on_back=None):

        self.window = window
        self.username = username
        self.chat_head = chat_head      # the header of the conversation (PersonHead), or None in a room
        self.has_message_button = on_back is not None
        self.first_moment = None
        self.is_hidden = False  # a window too narrow hides it: then the header of the chat says who they are

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.widget, "sd-chat-person")
        self.person_views = PersonViews(window, self)
        person = Gtk.Overlay(child=self.person_views.profile_holder)

        if on_back is None:
            add_css_class(self.widget, "sd-card")
            self.widget.set_size_request(PANE_WIDTH, -1)
            # The conversation's card leaves GAP on its right; the same below and at the end
            self.widget.set_margin_end(GAP)
            self.widget.set_margin_bottom(GAP)
        else:
            person.add_overlay(corner_button("sd-arrow-left-symbolic", _("Back to the room's users"), on_back,
                                             is_start=True))

        self.widget.append(person)
        # There's one view: this card takes it when it's shown
        self.widget.connect("map", self.on_map)

    def set_hidden(self, is_hidden):

        self.is_hidden = is_hidden
        self._update_chat_head()

    def _update_chat_head(self):

        users_view = getattr(self.window, "sd_users", None)

        if self.chat_head is not None and users_view is not None:
            users_view.person_profile.show_head(self.chat_head, self.username, self.first_moment,
                                                is_whole=self.is_hidden)

    def on_map(self, *_args):
        self.person_views.take_profile(self.username)

    def refresh(self, first_moment=None):
        """New messages or a new status: the profile beside the chat shows them (First message is in its header)."""

        self.first_moment = first_moment
        self._update_chat_head()

        if self.widget.get_mapped():
            self.on_map()
