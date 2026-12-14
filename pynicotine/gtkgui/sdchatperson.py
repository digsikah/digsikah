# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-528 (replaces the card on top of D-525): in a private chat, the conversation keeps a comfortable width for
reading and the user's card fills the rest on the right: who they are, Folders and Profile, the artists they share
most, what they have from your Wishes, the albums they recommend, the folders you've downloaded from each other
and their new folders. Like the details pane of Teams, wider."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdprofile import _clear
from pynicotine.gtkgui.sdprofile import _get_database
from pynicotine.gtkgui.sdprofile import _label
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import humanize

# The conversation's natural width beside the card: about 70 characters a line, as Telegram's wide layout
READING_WIDTH = 860
PANE_MIN_WIDTH = 300
# D-572: beside the card, the conversation is never narrower than this; with less room the card hides by itself
CONVERSATION_MIN_WIDTH = 440
MAX_WISHES = 3
MAX_TRANSFERS = 5
MAX_NEW_FOLDERS = 5
MAX_ARTISTS = 8
MAX_RECOMMENDED = 3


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
    """D-528: the user's card on the right of a private chat. Each part only when there's something to say;
    the parts go in two columns when the card is wide."""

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

        # D-530: «Overview · Profile · Folders» at the top. Profile and Folders are the same views as in Users,
        # brought here, so you can look at what they share and download while you talk
        self.mode = "card"
        self.mode_buttons = {}
        self.first_moment = None
        # D-537: the bar, the overview's text and the cards of Profile and Folders start on the same line, 16 px
        # from the card's edge, with air above and below the bar
        bar = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.CENTER, margin_top=16, margin_start=16,
                      margin_end=16)
        add_css_class(bar, "sd-segmented")
        add_css_class(bar, "sd-chat-person-modes")
        group_button = None

        for mode, title in (("card", _("Overview")), ("profile", _("Profile")), ("folders", _("Folders"))):
            button = Gtk.ToggleButton(label=title, group=group_button, active=(mode == "card"))
            button.connect("toggled", self.on_mode_toggled, mode)
            bar.append(button)
            self.mode_buttons[mode] = button
            group_button = group_button or button

        self.widget.append(bar)
        self.mode_bar = bar
        self.header = None

        # D-546: under «Overview · Profile · Folders», the same line as under the conversation's header
        from pynicotine.gtkgui.sdlayout import add_header_line  # pylint: disable=import-outside-toplevel
        add_header_line(self.widget, bar, min_space=12)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        add_css_class(self.content, "sd-chat-person-content")
        self.person_views = PersonViews(window, self)
        self.profile_holder = self.person_views.profile_holder
        self.folders_holder = self.person_views.folders_holder

        # D-572: each view asks for its own width, not the widest one's
        self.stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=False)
        self.stack.add_named(Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                vexpand=True), "card")
        self.stack.add_named(self.profile_holder, "profile")
        self.stack.add_named(self.folders_holder, "folders")
        self.widget.append(self.stack)

        # The views are one each: Users takes them back when it shows them, and this card takes them again
        # when it's shown. Their folders go back to Users while you're not looking at this chat
        self.widget.connect("map", self.on_map)
        self.widget.connect("unmap", self.on_unmap)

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

    # Overview · Profile · Folders #

    def show_mode(self, mode, path=None):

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

        elif self.stack.get_visible_child_name() != "card":
            self.refresh(self.first_moment)

        self.stack.set_visible_child_name(mode)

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

        if self.mode != "card":
            self.show_mode(self.mode)

    def on_unmap(self, *_args):
        self._return_folders()

    def refresh(self, first_moment=None):

        from pynicotine.gtkgui.sdpersonprofile import find_folder_by_title  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdpersonprofile import get_artist_counts  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdpersonprofile import get_browsed_folders  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.textview import ChatView  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel

        username = self.username
        users_view = getattr(self.window, "sd_users", None)
        widget = self.content
        self.first_moment = first_moment
        _clear(widget)

        # Who: their picture, name, where they are, what they share, and since when you talk
        status = core.users.statuses.get(username, UserStatus.OFFLINE)
        top = Gtk.Box(spacing=16)
        top.append(PersonAvatar(username, size="large", status=status).widget)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(_label(username, css_classes=("sd-chat-intro-name",)))

        country_code = core.users.countries.get(username)
        country = format_country(country_code, core.network_filter.COUNTRIES.get(country_code) if country_code else None)
        from pynicotine.gtkgui.sdstatus import describe_person_status  # pylint: disable=import-outside-toplevel
        parts = [part for part in (country, describe_person_status(status, self.window)) if part]

        watched_user = core.users.watched.get(username)
        stats = watched_user.stats if watched_user is not None else None
        # pylint: disable-next=protected-access
        num_files = users_view._get_num_files(username) if users_view is not None else 0
        num_files = num_files or (stats.num_files if stats is not None else 0)

        if num_files:
            parts.append(ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)})

        if username in core.buddies.users:
            parts.append(_("You follow them"))

        texts.append(_label(" · ".join(parts), css_classes=("sd-t2",), wrap=True))

        if first_moment:
            texts.append(_label(_("First message: %s") % ChatView.sd_day_text(first_moment),
                                css_classes=("sd-t2",)))

        top.append(texts)
        widget.append(top)

        # What they share, as far as we know it, and what you've sent each other: two columns when there's room
        columns = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1,
                              max_children_per_line=2, column_spacing=32, row_spacing=24)
        folders = get_browsed_folders(username, users_view)
        counts = get_artist_counts(username, users_view)

        if counts:
            from pynicotine.gtkgui.sddiscover import _create_wrap_box  # pylint: disable=import-outside-toplevel

            chips = _create_wrap_box()
            chips.set_size_request(-1, -1)

            for artist, _num in counts.most_common(MAX_ARTISTS):
                chip = _label(artist, ellipsize=False)
                add_css_class(chip, "sd-chat-tag")
                chips.append(chip)

            widget.append(self._column(_("Artists they share most"), [chips]))

        if folders:
            from pynicotine.sdprofiletext import find_wish_matches  # pylint: disable=import-outside-toplevel

            database = _get_database()
            wishes = [row["query"] for row in database.get_wishes() if row["state"] in {"pending", "found"}] \
                if database is not None else list(core.search.wishlist)
            matches = find_wish_matches(wishes, folders)

            if matches:
                columns.append(self._column(_("Things you're looking for"), [
                    self._line("sd-star-symbolic", wish,
                               ngettext("%(num)s folder", "%(num)s folders", len(folder_paths))
                               % {"num": humanize(len(folder_paths))}, folder_paths[0])
                    for wish, folder_paths in matches[:MAX_WISHES]]))

        description = users_view.descriptions.get(username) if users_view is not None else None
        _description, blocks = split_profile_text(description or "")
        recommended = blocks.get("recommended") or []

        if recommended:
            columns.append(self._column(_("Albums they recommend"), [
                self._line("sd-fl-album-symbolic", title, "",
                           find_folder_by_title(folders, title) if folders else None)
                for title in recommended[:MAX_RECOMMENDED]]))

        transfers = get_transfer_entries(username)[-MAX_TRANSFERS:]

        if transfers:
            columns.append(self._column(_("Your downloads"), [
                self._line("sd-arrow-upload-symbolic" if direction == "up" else "sd-arrow-download-symbolic", title,
                           f"{subtitle} · {ChatView.sd_day_text(moment)}")
                for moment, direction, title, subtitle in reversed(transfers)]))

        new_folders = self._get_new_folders()

        if new_folders:
            columns.append(self._column(_("Their new folders"), new_folders))

        if not folders:
            widget.append(self._column(_("Artists they share most"), [
                _label(_("Open their Folders to see the artists they share most and the ones you have in common."),
                       css_classes=("sd-t2",), wrap=True)]))

        widget.append(columns)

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

    @staticmethod
    def _column(title, children):

        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        column.append(_label(title, css_classes=("sd-chat-person-title",)))

        for child in children:
            column.append(child)

        return column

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


def get_transfer_entries(username):
    """D-525, D-528: what you and this person sent each other, one entry per folder and direction, oldest first:
    [(moment, «up» or «down», «Artist – Album», «They downloaded · 7 files · 412 MB»)]."""

    from pynicotine.gtkgui.sdprofile import _artist_and_album_from_path  # pylint: disable=import-outside-toplevel

    database = _get_database()

    if database is None:
        return []

    groups = {}

    for row in database.get_transfers(username=username, limit=5000):
        if row["result"] != "done" or not row["finished_at"] or not row["virtual_path"]:
            continue

        folder_path = row["virtual_path"].rpartition("\\")[0]
        key = (row["direction"], folder_path)
        group = groups.get(key)

        if group is None:
            groups[key] = group = {"moment": 0, "num": 0, "size": 0, "path": row["virtual_path"]}

        group["moment"] = max(group["moment"], row["finished_at"])
        group["num"] += 1
        group["size"] += row["size"] or 0

    entries = []

    for (direction, folder_path), group in groups.items():
        artist, album = _artist_and_album_from_path(group["path"])
        title = f"{artist} – {album}" if artist and album else (album or folder_path.rpartition("\\")[2] or "?")
        who = _("They downloaded") if direction == "up" else _("You downloaded")
        files = ngettext("%(num)s file", "%(num)s files", group["num"]) % {"num": humanize(group["num"])}
        subtitle = " · ".join(part for part in (who, files, human_size(group["size"]) if group["size"] else "")
                              if part)
        entries.append((group["moment"], direction, title, subtitle))

    entries.sort()
    return entries
