# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-397: in a private chat, the person's card on the right (who they are, what they share, what you have
downloaded from each other, Profile and Browse), and the conversation no wider than READING_WIDTH when
the card is hidden. Like the details pane next to a chat in Teams."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdprofile import _clear
from pynicotine.gtkgui.sdprofile import _get_database
from pynicotine.gtkgui.sdprofile import _label
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_speed
from pynicotine.utils import humanize

PANE_WIDTH = 300
READING_WIDTH = 800
MAX_WISHES = 3
MAX_ARTISTS = 8


class ChatPersonPane:
    """D-520: their picture, where they are, what they share, what you've exchanged and what they have that
    you're looking for, as the details pane of Teams and WhatsApp next to a conversation."""

    def __init__(self, window, username):

        self.window = window
        self.username = username
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-chat-person")
        self.widget.set_size_request(PANE_WIDTH, -1)
        self.widget.set_hexpand(False)
        # The conversation's card already leaves GAP on its right; the same margins as that card below and at
        # the end, so both end on the lines of the section
        self.widget.set_margin_end(GAP)
        self.widget.set_margin_bottom(GAP)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        add_css_class(self.content, "sd-chat-person-content")
        self.widget.append(Gtk.ScrolledWindow(child=self.content, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                              vexpand=True))

    def refresh(self):

        from pynicotine.gtkgui.sdpersonprofile import get_artist_counts  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdpersonprofile import get_browsed_folders  # pylint: disable=import-outside-toplevel

        username = self.username
        users_view = getattr(self.window, "sd_users", None)
        content = self.content
        _clear(content)

        # Who: their picture, their name, where they are and whether they're there
        status = core.users.statuses.get(username, UserStatus.OFFLINE)
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.CENTER)
        top.append(PersonAvatar(username, size="large", status=status).widget)
        top.append(_label(username, css_classes=("sd-user-card-name",), xalign=0.5))

        status_text = {UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))
        country_code = core.users.countries.get(username)
        country = core.network_filter.COUNTRIES.get(country_code) if country_code else None
        place = f"{country} · {status_text}" if country else status_text

        if username in core.buddies.users:
            place = f"{place} · {_('You follow them')}"

        top.append(_label(place, css_classes=("sd-t2",), xalign=0.5, wrap=True))
        content.append(top)

        # What they share, in three numbers
        watched_user = core.users.watched.get(username)
        stats = watched_user.stats if watched_user is not None else None
        # pylint: disable-next=protected-access
        num_files = users_view._get_num_files(username) if users_view is not None else 0
        num_files = num_files or (stats.num_files if stats is not None else 0)
        num_folders = stats.num_folders if stats is not None else 0
        speed = stats.upload_speed if stats is not None else 0

        tiles = Gtk.Box(spacing=8, homogeneous=True)
        add_css_class(tiles, "sd-chat-person-tiles")

        for value, caption in ((humanize(num_files) if num_files else "—", _("Files")),
                               (humanize(num_folders) if num_folders else "—", _("Folders")),
                               (human_speed(speed) if speed else "—", _("Speed"))):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            add_css_class(tile, "sd-chat-person-tile")
            tile.append(_label(value, css_classes=("sd-chat-person-number",)))
            tile.append(_label(caption, css_classes=("sd-t2", "sd-small")))
            tiles.append(tile)

        content.append(tiles)

        # Between you two (D-510)
        database = _get_database()

        if database is not None:
            num_up = database.count_finished_transfers(username, "up")
            num_albums = len({
                row["virtual_path"].rpartition("\\")[0]
                for row in database.get_transfers(direction="down", username=username, limit=5000)
                if row["result"] == "done" and row["virtual_path"]})
            section = self._section(_("Between you two"))
            section.append(self._line(
                "sd-arrow-download-symbolic", _("You downloaded"),
                ngettext("%(num)s album", "%(num)s albums", num_albums) % {"num": humanize(num_albums)}))
            section.append(self._line(
                "sd-arrow-upload-symbolic", _("They downloaded"),
                ngettext("%(num)s file", "%(num)s files", num_up) % {"num": humanize(num_up)}))

        # What they have from your Wishes (D-487) and the artists they share most, once you've seen their list
        folders = get_browsed_folders(username, users_view)

        if folders:
            from pynicotine.sdprofiletext import find_wish_matches  # pylint: disable=import-outside-toplevel

            wishes = [row["query"] for row in database.get_wishes() if row["state"] in {"pending", "found"}] \
                if database is not None else list(core.search.wishlist)
            matches = find_wish_matches(wishes, folders)

            if matches:
                section = self._section(_("Things you're looking for"))

                for wish, folder_paths in matches[:MAX_WISHES]:
                    section.append(self._line(
                        "sd-star-symbolic", wish,
                        ngettext("%(num)s folder", "%(num)s folders", len(folder_paths))
                        % {"num": humanize(len(folder_paths))}))

        counts = get_artist_counts(username, users_view)
        section = self._section(_("Artists they share most"))

        if counts:
            from pynicotine.gtkgui.sddiscover import _create_wrap_box  # pylint: disable=import-outside-toplevel

            chips = _create_wrap_box()
            chips.set_size_request(-1, -1)

            for artist, _num in counts.most_common(MAX_ARTISTS):
                chip = _label(artist, ellipsize=False)
                add_css_class(chip, "sd-chat-tag")
                chips.append(chip)

            section.append(chips)
        else:
            section.append(_label(_("Open their Folders to see the artists they share most and the ones you have "
                                    "in common."), css_classes=("sd-t2",), wrap=True))

        # D-413: no Profile / Browse buttons here: the header of the conversation already has them, like
        # every command of a page in Windows (the pane only tells about the person)

    def _section(self, title):

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(section, "sd-chat-person-section")
        section.append(_label(title, css_classes=("sd-chat-person-title",)))
        self.content.append(section)
        return section

    @staticmethod
    def _line(icon_name, title, subtitle):

        line = Gtk.Box(spacing=12)
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-chat-person-icon")
        line.append(icon)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        texts.append(_label(title))
        texts.append(_label(subtitle, css_classes=("sd-t2", "sd-small")))
        line.append(texts)
        return line


class ReadingWidth:
    """Keeps a text view and the row under it at most READING_WIDTH px wide, centred, while active."""

    def __init__(self, text_view, entry_row):

        self.text_view = text_view
        self.entry_row = entry_row
        self.active = False
        self._last_width = None
        self._base_margin = text_view.get_left_margin()
        self._row_margins = (entry_row.get_margin_start(), entry_row.get_margin_end())  # on screen
        text_view.add_tick_callback(self._on_tick)

    def set_active(self, active):

        self.active = active
        self._last_width = None

    def _on_tick(self, *_args):

        width = self.text_view.get_width()

        if width == self._last_width:
            return True

        self._last_width = width
        extra = max(0, (width - round(READING_WIDTH * get_ui_scale())) // 2) if self.active else 0
        self.text_view.set_left_margin(self._base_margin + extra)
        self.text_view.set_right_margin(self._base_margin + extra)

        # The text view's margins are on screen; the row's go through the px scaling, so undo it
        scale = get_ui_scale()
        self.entry_row.set_margin_start(round((self._row_margins[0] + extra) / scale))
        self.entry_row.set_margin_end(round((self._row_margins[1] + extra) / scale))
        return True


def is_pane_visible():
    return config.sections["ui"].get("sd_chat_details", True)
