# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A glimpse of Statistics on your profile: who downloads from you, what they want most and a fun fact. Each piece opens
its own place in Statistics."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdstatsdata import format_users
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import Row
from pynicotine.gtkgui.sdstatspage import RowCell
from pynicotine.gtkgui.sdstories import format_countries
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.sdstats import count_by
from pynicotine.utils import humanize

NUM_ALBUMS = 3
MIN_USERS = 3         # of the first album: with fewer, "the most downloaded" says nothing
MAX_FLAGS = 4
WHO_WIDTH = 168
WIDE_TITLE_CHARS = 36  # a long title keeps this much, and the artist is cut before


def get_top_albums(statistics, transfers):
    """The count of the albums that most people took something from, or [] while there are too few to compare."""

    counts = statistics.sort_albums(count_by(transfers, "album"))

    if len(counts) < NUM_ALBUMS or len(counts[0].usernames) < MIN_USERS:
        return []

    return counts[:NUM_ALBUMS]


class Glimpse(Gtk.Box):

    __gtype_name__ = "SdStatsGlimpse"

    def __init__(self, statistics, transfers, albums, covers, stories, on_open=None):
        """transfers: of the period. albums: get_top_albums(). on_open(card_id=None, filters=None), or None where
        nothing leads away."""

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self, "sd-glimpse")
        self.on_open = on_open

        columns = Gtk.Box()
        columns.append(self._create_who(transfers))
        columns.append(self._create_albums(statistics, albums, covers))
        self.append(columns)

        if stories.shown:
            on_click = None if on_open is None else lambda: on_open(card_id="facts")
            self.append(stories.create_tile(stories.shown[0], on_click, _("Show statistics")))

    def _create_piece(self, content, css_class, tooltip=None, **place):
        """What a click opens in Statistics, or the same without the click."""

        if self.on_open is None:
            piece = Gtk.Box()
            content.set_hexpand(True)
            piece.append(content)
        else:
            piece = Gtk.Button(child=content)
            add_css_class(piece, "flat")
            piece.connect("clicked", lambda *_args: self.on_open(**place))
            tooltip = "\n".join(text for text in (tooltip, _("Show statistics")) if text)

        add_css_class(piece, css_class)
        piece.set_tooltip_text(tooltip)
        return piece

    @staticmethod
    def _create_number(text, number, css_class):
        """"316 users", with the number larger, wherever each language puts it."""

        box = Gtk.Box(spacing=8)
        before, number, after = text.partition(humanize(number))

        for part, css_classes in ((before, ("sd-t2", "sd-small")), (number, (css_class,)),
                                  (after, ("sd-t2", "sd-small"))):
            if part.strip():
                label = new_label(part.strip(), css_classes=css_classes, ellipsize=False)
                label.set_valign(Gtk.Align.BASELINE_CENTER)
                box.append(label)

        return box

    def _create_who(self, transfers):

        users = {}

        for transfer in transfers:
            if transfer.country is not None:
                users.setdefault(transfer.country, set()).add(transfer.username)

        num_users = len({transfer.username for transfer in transfers})
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(new_label(_("Who downloads from you"), css_classes=("sd-t2", "sd-small", "sd-glimpse-title")))
        content.append(self._create_number(format_users(num_users), num_users, "sd-subtitle"))

        if users:
            # With its flags close, at the height of the last album
            countries = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True, valign=Gtk.Align.END)
            add_css_class(countries, "sd-glimpse-countries")
            countries.append(self._create_number(format_countries(len(users)), len(users), "sd-body-strong"))
            countries.append(self._create_flags(sorted(users, key=lambda country: (-len(users[country]), country))))
            content.append(countries)

        piece = self._create_piece(content, "sd-glimpse-who", card_id="map")
        piece.set_size_request(WHO_WIDTH, -1)
        return piece

    @staticmethod
    def _create_flags(countries):

        box = Gtk.Box(spacing=8)

        for country in countries[:MAX_FLAGS]:
            flag = Gtk.Image(icon_name=get_flag_icon_name(country), tooltip_text=get_country_name(country))
            add_css_class(flag, "sd-stats-story-flag")
            box.append(flag)

        if len(countries) > MAX_FLAGS:
            box.append(new_label(f"+{humanize(len(countries) - MAX_FLAGS)}", css_classes=("sd-t2", "sd-small"),
                                 ellipsize=False))

        return box

    def _create_albums(self, statistics, counts, covers):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(box, "sd-glimpse-albums")
        box.append(new_label(_("Albums they download most"), css_classes=("sd-t2", "sd-small", "sd-glimpse-title")))

        for count in counts:
            album = statistics.albums[count.key]
            cover = Cover(32)
            cover.set_valign(Gtk.Align.CENTER)
            add_css_class(cover, "sd-small-cover")
            cover.show_album(count.key, album, covers)

            cell = RowCell()
            cell.show_row(Row(count.key, album.title, len(count.usernames) / len(counts[0].usernames),
                              format_users(len(count.usernames)), detail=album.artist or "", can_cut_detail=True))
            cell.prepend(cover)

            if len(album.title) > WIDE_TITLE_CHARS:
                cell.name_label.set_width_chars(WIDE_TITLE_CHARS)

            name = " · ".join(text for text in (album.title, album.artist) if text)
            box.append(self._create_piece(cell, "sd-glimpse-album", name, filters={"album": count.key}))

        return box
