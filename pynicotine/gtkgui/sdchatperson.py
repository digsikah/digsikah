# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-528 (replaces the card on top of D-525): in a private chat, the conversation keeps a comfortable width for
reading and the user's card is on the right. D-728: the card has two tabs, «Profile · Folders» (the overview of
D-530 repeated the profile, it's gone), and is as wide on both, the width their folders need: changing tab
doesn't move the conversation. Like the details pane of Teams, wider."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdprofile import _get_database
from pynicotine.gtkgui.sdprofile import _label
from pynicotine.gtkgui.widgets.theme import add_css_class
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

    def take_folders(self, username, path=None):

        if self.username != username:
            self.return_folders()

        self.username = username
        page = self.window.userbrowse.pages.get(username)

        if page is None or path is not None or username not in core.userbrowse.users:
            # Their list is asked for only now, as in Users; their tab in Users is made, without going there
            core.userbrowse.browse_user(username, path=path, switch_page=False)
            page = self.window.userbrowse.pages.get(username)

        if page is not None:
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

        # D-530, D-728: «Profile · Folders» at the top: the same views as in Users, brought here, so you can look at
        # who they are, what they share and download while you talk
        self.mode = "profile"
        self.mode_buttons = {}
        self.first_moment = None
        # D-537: the bar and the cards of Profile and Folders start on the same line, 16 px from the card's edge,
        # with air above and below the bar
        bar = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.CENTER, margin_top=16, margin_start=16,
                      margin_end=16)
        add_css_class(bar, "sd-segmented")
        add_css_class(bar, "sd-chat-person-modes")
        group_button = None

        for mode, title in (("profile", _("Profile")), ("folders", _("Folders"))):
            button = Gtk.ToggleButton(label=title, group=group_button, active=(mode == "profile"))
            button.connect("toggled", self.on_mode_toggled, mode)
            bar.append(button)
            self.mode_buttons[mode] = button
            group_button = group_button or button

        # D-748: ⤢ at the end of the bar opens the same tab of the person at full width, under «Opened» in Social
        bar_row = Gtk.Box()
        bar_row.append(bar)
        open_button = Gtk.Button(icon_name="sd-full-screen-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.END,
                                 hexpand=True, margin_end=16, tooltip_text=_("Open at full width"))
        open_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Open at full width")])
        add_css_class(open_button, "flat")
        add_css_class(open_button, "sd-chat-person-open")
        open_button.connect("clicked", self.on_open_full)
        bar_row.append(open_button)
        self.open_button = open_button

        self.widget.append(bar_row)
        self.mode_bar = bar
        self.header = None

        # D-546: under «Overview · Profile · Folders», the same line as under the conversation's header
        from pynicotine.gtkgui.sdlayout import add_header_line  # pylint: disable=import-outside-toplevel
        add_header_line(self.widget, bar_row, min_space=12)

        self.person_views = PersonViews(window, self)
        self.profile_holder = self.person_views.profile_holder
        self.folders_holder = self.person_views.folders_holder

        # D-728 (replaces D-572 here): both tabs as wide, so the card doesn't change width when you change tab
        self.stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=True)
        self.stack.add_named(self.profile_holder, "profile")
        self.stack.add_named(self.folders_holder, "folders")
        # What each tab holds doesn't change the card's width: the tabs go in a frame that asks for nothing,
        # and the card asks for PANE_WIDTH (its natural width, not a minimum: in a narrow window it shrinks)
        self.widget.append(Gtk.ScrolledWindow(child=self.stack, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                              vscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True))
        # D-748 (PC at 1366): but the card hides when what the tabs need doesn't fit, instead of being cut on the
        # right (the 4 tiles of Profile); in the Chat, the list becomes the strip of pictures first (D-697)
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
        """D-544: the bar stays in this card (it changes only this card), at the height of the conversation's
        header beside it (the user's name), so both cards start on the same line."""

        self.header = header
        self.widget.add_tick_callback(self._align_bar)

    def _align_bar(self, *_args):

        from pynicotine.gtkgui.widgets.theme import set_margin_unscaled  # pylint: disable=import-outside-toplevel

        header = self.header
        bar = self.mode_bar

        if header is None or not header.get_mapped() or not bar.get_mapped():
            return True

        found, bounds = header.compute_bounds(self.widget)
        bar_height = bar.get_height()

        if not found or bar_height <= 0:
            return True

        margin_top = max(0, round(bounds.get_y() + (bounds.get_height() - bar_height) / 2))

        if margin_top != bar.get_margin_top():
            set_margin_unscaled(bar, "top", margin_top)

        return True

    # Profile · Folders #

    def show_mode(self, mode, path=None):

        if mode == "card":
            # D-728: there's no overview any more: the profile is the first tab (Esc in it stays)
            mode = "profile"

        button = self.mode_buttons[mode]

        if not button.get_active():
            self.mode_path = path
            button.set_active(True)
            return

        self.mode = mode

        if mode != "folders":
            self._return_folders()

        if mode == "profile":
            self._take_profile()

        elif mode == "folders":
            self._take_folders(path)

        self.stack.set_visible_child_name(mode)

    def on_open_full(self, *_args):
        """D-748: the person at full width, on the same tab (Profile or Folders), as a row of «Opened»."""

        mode = self.mode
        self._return_folders()
        self.window.userbrowse.sd_open_person(self.username, subpage=mode)

    def on_mode_toggled(self, button, mode):

        if button.get_active():
            path, self.mode_path = getattr(self, "mode_path", None), None
            self.show_mode(mode, path)

    def _take_profile(self):
        self.person_views.take_profile(self.username)

    def _take_folders(self, path=None):
        self.person_views.take_folders(self.username, path)

    def _return_folders(self):
        self.person_views.return_folders()

    def on_map(self, *_args):
        self.show_mode(self.mode)

    def on_unmap(self, *_args):
        self._return_folders()

    def refresh(self, first_moment=None):
        """New messages or a new status: the profile beside the chat shows them (D-728: «First message» is in its
        header)."""

        self.first_moment = first_moment

        if self.mode == "profile" and self.widget.get_mapped():
            self._take_profile()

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
