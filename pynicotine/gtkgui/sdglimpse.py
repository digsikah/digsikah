# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A glimpse of Statistics on your profile: how much you have given since the first day, how far it got and the artists
people take most. While that is still little, what you have downloaded too. Each piece opens its own place in
Statistics."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdartistcell import ArtistCircle
from pynicotine.gtkgui.sdartistcell import get_picture_key
from pynicotine.gtkgui.sdcommon import limit_lines
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdstatsdata import format_files
from pynicotine.gtkgui.sdstatsdata import format_users
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstories import format_countries
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.sdcollectionitems import ArtistItem
from pynicotine.sdstats import count_by
from pynicotine.utils import human_size
from pynicotine.utils import humanize

MAX_ARTISTS = 5
MIN_ARTISTS = 3
MIN_USERS = 3          # of the first artist: with fewer, "the most downloaded" says nothing
MAX_COUNTRIES = 3
PHOTO_SIZE = 118       # as the covers of your collection, in the box above
CIRCLE_SIZE = 40
MIN_NUMBER_WIDTH = 64
FIRST_TEXT_WIDTH = 108
MAX_WORD_LETTERS = 9   # in the largest letter: a longer one would be split


def get_top_artists(transfers):
    """The count of the artists that most people took something from, or [] while there are too few to compare."""

    counts = [count for count in count_by(transfers, "artist") if count.key]
    counts.sort(key=lambda count: (-len(count.usernames), -count.num_files))

    if len(counts) < MIN_ARTISTS or len(counts[0].usernames) < MIN_USERS:
        return []

    return counts[:MAX_ARTISTS]


def get_top_countries(transfers):
    """[(country, how many users)], the most users first."""

    users = {}

    for transfer in transfers:
        if transfer.country is not None:
            users.setdefault(transfer.country, set()).add(transfer.username)

    return sorted(((country, len(usernames)) for country, usernames in users.items()),
                  key=lambda country: (-country[1], country[0]))


class ArtistPhoto(Cover):
    """The picture of an artist, as large as a cover. Without one, the cover of their album that people take most."""

    __gtype_name__ = "SdGlimpseArtistPhoto"

    def __init__(self, size):

        super().__init__(size)
        self._other_cover = None
        self._is_waiting = False
        self.set_valign(Gtk.Align.START)

    def show_artist(self, name, album, loader):
        """album: (key, album), or None."""

        self.set_initial(name)
        key = get_picture_key(name)
        self._other_cover = (*album, loader) if album is not None else None
        self._is_waiting = True
        self.show_album(key, ArtistItem(name, "", 0, 0, 0, key[1], ""), loader)

    def _on_read(self, textures):

        if textures is None and self._other_cover is not None:
            other_cover, self._other_cover = self._other_cover, None
            self.show_album(*other_cover)
            return

        self._is_waiting = False
        super()._on_read(textures)

    def _show_icon(self, is_shown):
        super()._show_icon(is_shown and not self._is_waiting)


class CountryList(Gtk.Widget):
    """The countries with the most users, in order: flags with their name or, where the names don't fit, the shorter
    names and then the flags alone. Always all of them, and never a name that is cut."""

    __gtype_name__ = "SdGlimpseCountries"

    GAP = 12

    def __init__(self, countries):
        """countries: [(country, how many users)]."""

        super().__init__(hexpand=True)
        self.lines = []
        countries = [(country, get_country_name(country), num_users)
                     for country, num_users in countries[:MAX_COUNTRIES]]

        for get_name in (lambda _country, name: name, self._get_short_name, None) if countries else ():
            line = Gtk.Box(spacing=self.GAP)

            for country, name, num_users in countries:
                piece = Gtk.Box(spacing=4, tooltip_text=_("%(country)s: %(users)s") % {
                    "country": name, "users": format_users(num_users)})
                add_css_class(piece, "sd-glimpse-country")
                piece.append(Gtk.Image(icon_name=get_flag_icon_name(country)))

                if get_name is not None:
                    piece.append(new_label(get_name(country, name), css_classes=("sd-small",), ellipsize=False))

                line.append(piece)

            line.set_parent(self)
            self.lines.append(line)

    @staticmethod
    def _get_short_name(country, name):
        return _("USA") if country == "US" else name

    def do_measure(self, orientation, _for_size):

        sizes = [line.measure(orientation, -1)[1] for line in self.lines] or [0]

        if orientation == Gtk.Orientation.HORIZONTAL:
            return min(sizes), sizes[0], -1, -1

        return max(sizes), max(sizes), -1, -1

    def do_size_allocate(self, width, height, _baseline):

        shown = next((line for line in self.lines if line.measure(Gtk.Orientation.HORIZONTAL, -1)[1] <= width),
                     self.lines[-1] if self.lines else None)

        for line in self.lines:
            line.set_child_visible(line is shown)

        if shown is not None:
            shown.allocate(width, height, -1, None)

    def do_dispose(self):

        for line in self.lines:
            line.unparent()

        self.lines = []


class Glimpse(Gtk.Box):

    __gtype_name__ = "SdStatsGlimpse"

    def __init__(self, statistics, transfers, covers, on_open=None, downloads=()):
        """statistics, transfers: of your uploads. on_open(direction="up", card_id=None, filters=None), or None where
        nothing leads away."""

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self, "sd-glimpse")
        self.on_open = on_open
        artists = get_top_artists(transfers)
        rows = []

        if transfers:
            rows.append(self._create_numbers(self._get_upload_numbers(transfers), transfers))

        if downloads and not artists:
            # Until there's enough to say about what they take from you
            rows.append(self._create_numbers(self._get_download_numbers(downloads), downloads, direction="down"))

        self._line_up(rows)

        for row in rows:
            self.append(row)

        if artists:
            self.append(self._create_artists(statistics, transfers, artists, covers))

    @staticmethod
    def _line_up(rows):
        """The same columns in both rows, also when the countries of one of them aren't known."""

        rows = [list(row) for row in rows]
        num_columns = max(map(len, rows), default=0)

        if len(rows) < 2:
            return

        for cells in rows:
            for _index in range(num_columns - len(cells)):
                filler = Gtk.Box(hexpand=True)
                cells[0].get_parent().append(filler)
                cells.append(filler)

        for column in zip(*rows):
            size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

            for cell in column:
                size_group.add_widget(cell)

    def _create_piece(self, content, css_class, tooltip=None, **place):
        """What a click opens in Statistics, or the same without the click."""

        content.set_hexpand(True)

        if self.on_open is None:
            piece = Gtk.Box()
            piece.append(content)
        else:
            piece = Gtk.Button(child=content)
            add_css_class(piece, "flat")
            piece.connect("clicked", lambda *_args: self.on_open(**place))
            tooltip = "\n".join(text for text in (tooltip, _("Show statistics")) if text)

        add_css_class(piece, css_class)
        piece.set_tooltip_text(tooltip)
        return piece

    # How much #

    @staticmethod
    def _create_number(text, number):
        """"316 users", with the number larger, wherever each language puts it."""

        box = Gtk.Box(spacing=4)
        before, number, after = text.partition(number)

        for part, css_classes in ((before, ("sd-t2", "sd-small")), (number, ("sd-large-strong",)),
                                  (after, ("sd-t2", "sd-small"))):
            if part.strip():
                label = new_label(part.strip(), css_classes=css_classes, ellipsize=False)
                label.set_valign(Gtk.Align.BASELINE_FILL)
                box.append(label)

        return box

    @staticmethod
    def _get_upload_numbers(transfers):
        """What each number says: (size, files, users, countries, the countries with the most users)."""

        num_users = len({transfer.username for transfer in transfers})
        return (_("You've uploaded"), _("They've downloaded"),
                ngettext("Has downloaded from you", "Have downloaded from you", num_users),
                _("You've reached"), _("Where they download most"))

    @staticmethod
    def _get_download_numbers(transfers):

        num_users = len({transfer.username for transfer in transfers})
        return (_("You've downloaded"), _("They've sent you"),
                ngettext("Has given you files", "Have given you files", num_users),
                _("They come from"), _("Where you download most from"))

    def _create_numbers(self, titles, transfers, **direction):

        size_title, files_title, users_title, countries_title, top_title = titles
        num_users = len({transfer.username for transfer in transfers})
        countries = get_top_countries(transfers)
        size = human_size(sum(transfer.size for transfer in transfers))
        numbers = [
            (size_title, size, size, {}),
            (files_title, format_files(len(transfers)), humanize(len(transfers)), {}),
            (users_title, format_users(num_users), humanize(num_users), {"card_id": "users"})]

        if countries:
            numbers.append((countries_title, format_countries(len(countries)), humanize(len(countries)),
                            {"card_id": "map"}))

        box = Gtk.Box()
        add_css_class(box, "sd-glimpse-numbers")

        for title, text, number, place in numbers:
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.append(new_label(title, css_classes=("sd-t2", "sd-small"), ellipsize=False))
            words.append(self._create_number(text, number))
            words.set_size_request(MIN_NUMBER_WIDTH, -1)
            box.append(self._create_piece(words, "sd-glimpse-number", **direction, **place))

        if countries:
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.append(new_label(top_title, css_classes=("sd-t2", "sd-small")))
            names = CountryList(countries)
            names.set_vexpand(True)
            words.append(names)
            box.append(self._create_piece(words, "sd-glimpse-number", **direction, card_id="map"))

        return box

    # The artists #

    def _create_artists(self, statistics, transfers, counts, covers):

        box = Gtk.Box()
        add_css_class(box, "sd-glimpse-artists")
        box.append(self._create_first_artist(statistics, transfers, counts[0], covers))

        others = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        others.append(new_label(
            _("Other artists they download"), css_classes=("sd-t2", "sd-small", "sd-glimpse-title")))
        grid = Gtk.Grid(column_homogeneous=True, row_spacing=4, valign=Gtk.Align.END, vexpand=True)

        for index, count in enumerate(counts[1:]):
            grid.attach(self._create_other_artist(count, covers), index % 2, index // 2, 1, 1)

        if len(counts) <= 3:
            grid.set_valign(Gtk.Align.START)

        others.append(grid)
        box.append(others)
        return box

    def _create_first_artist(self, statistics, transfers, count, covers):

        albums = statistics.sort_albums(count_by(
            [transfer for transfer in transfers if transfer.artist == count.key], "album"))
        key = albums[0].key if albums else None
        photo = ArtistPhoto(PHOTO_SIZE)
        photo.show_artist(count.key, (key, statistics.albums[key]) if key in statistics.albums else None, covers)

        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.START)
        words.append(new_label(_("The artist they download most"), css_classes=("sd-t2", "sd-small"), wrap=True))
        is_long = max(map(len, count.key.split())) > MAX_WORD_LETTERS
        name = new_label(count.key, css_classes=("sd-body-strong" if is_long else "sd-large-strong",))
        words.append(limit_lines(name, 2))
        words.append(new_label(format_users(len(count.usernames)), css_classes=("sd-t2", "sd-small")))

        # As wide as the cover over it, whatever the name
        holder = Gtk.Overlay(child=Gtk.Box())
        holder.get_child().set_size_request(FIRST_TEXT_WIDTH, -1)
        holder.add_overlay(words)

        content = Gtk.Box(spacing=12)
        content.append(photo)
        content.append(holder)
        piece = self._create_piece(content, "sd-glimpse-first-artist", count.key, filters={"artist": count.key})
        piece.set_hexpand(False)
        return piece

    def _create_other_artist(self, count, covers):

        circle = ArtistCircle(CIRCLE_SIZE)
        circle.show_artist(count.key, covers)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        words.append(new_label(count.key, css_classes=("sd-body",)))
        words.append(new_label(format_users(len(count.usernames)), css_classes=("sd-t2", "sd-small")))
        content = Gtk.Box(spacing=12)
        content.append(circle)
        content.append(words)
        return self._create_piece(content, "sd-glimpse-artist", count.key, filters={"artist": count.key})
