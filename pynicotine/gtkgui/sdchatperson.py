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
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import humanize

# The conversation's natural width beside the card: about 70 characters a line, as Telegram's wide layout
READING_WIDTH = 860
PANE_MIN_WIDTH = 300
MAX_WISHES = 3
MAX_TRANSFERS = 5
MAX_NEW_FOLDERS = 5
MAX_ARTISTS = 8
MAX_RECOMMENDED = 3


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

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        add_css_class(self.content, "sd-chat-person-content")
        self.widget.append(Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                              vexpand=True))

    def refresh(self, first_moment=None):

        from pynicotine.gtkgui.sdpersonprofile import find_folder_by_title  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdpersonprofile import get_artist_counts  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdpersonprofile import get_browsed_folders  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.textview import ChatView  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import split_profile_text  # pylint: disable=import-outside-toplevel

        username = self.username
        users_view = getattr(self.window, "sd_users", None)
        widget = self.content
        _clear(widget)

        # Who: their picture, name, where they are, what they share, and since when you talk
        status = core.users.statuses.get(username, UserStatus.OFFLINE)
        top = Gtk.Box(spacing=16)
        top.append(PersonAvatar(username, size="large", status=status).widget)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(_label(username, css_classes=("sd-chat-intro-name",)))

        country_code = core.users.countries.get(username)
        country = core.network_filter.COUNTRIES.get(country_code) if country_code else None
        parts = [part for part in (
            country,
            {UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))) if part]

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

        buttons = Gtk.Box(spacing=8, homogeneous=True, halign=Gtk.Align.START)

        for icon_name, label, callback in (
            ("sd-browse-symbolic", _("Folders"), lambda *_args: core.userbrowse.browse_user(username)),
            ("sd-person-symbolic", _("Profile"), lambda *_args: core.userinfo.show_user(username))
        ):
            button = Gtk.Button(valign=Gtk.Align.CENTER)
            content = Gtk.Box(spacing=8)
            content.append(Gtk.Image(icon_name=icon_name))
            content.append(Gtk.Label(label=label))
            button.set_child(content)
            button.connect("clicked", callback)
            buttons.append(button)

        widget.append(buttons)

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
        core.userbrowse.browse_user(self.username, path=folder_path)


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
