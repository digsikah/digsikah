# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A glimpse of Statistics on your profile: how much you have given since the first day, how far it got and the artists
people take most. Each piece opens its own place in Statistics."""

from gi.repository import Gdk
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
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdcollectionitems import ArtistItem
from pynicotine.sdstats import count_by
from pynicotine.utils import human_size
from pynicotine.utils import humanize

MAX_ARTISTS = 5
MIN_ARTISTS = 3
MIN_USERS = 3          # of the first artist: with fewer, "the most downloaded" says nothing
MAX_COUNTRIES = 4
PHOTO_SIZE = 118       # as the covers of your collection, in the box above
CIRCLE_SIZE = 40
NUMBER_WIDTHS = (80, 80, 88, -1)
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
    """Flags with the name of their country, two by two, at the right. Where the names are too long, two or one of them:
    better fewer than a name that is cut."""

    __gtype_name__ = "SdGlimpseCountries"

    COLUMN_GAP = 16
    ROW_GAP = 4

    def __init__(self, countries):
        """countries: [(country, how many users)]."""

        super().__init__(hexpand=True, valign=Gtk.Align.CENTER)
        self.pieces = []

        for country, num_users in countries[:MAX_COUNTRIES]:
            name = get_country_name(country)
            piece = Gtk.Box(spacing=8, tooltip_text=_("%(country)s: %(users)s") % {
                "country": name, "users": format_users(num_users)})
            add_css_class(piece, "sd-glimpse-country")
            piece.append(Gtk.Image(icon_name=get_flag_icon_name(country)))
            piece.append(new_label(name, css_classes=("sd-small",), ellipsize=False))
            piece.set_parent(self)
            self.pieces.append(piece)

    def _get_layouts(self):
        """[(pieces in sight, width of each column)], from the one that shows the most."""

        widths = [piece.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for piece in self.pieces]
        layouts = [(len(widths), [max(widths[::2]), max(widths[1::2])])] if len(widths) > 2 else []
        layouts += [(num, [max(widths[:num])]) for num in (2, 1) if num <= len(widths)]
        return layouts

    def _get_width(self, columns):
        return sum(columns) + round(self.COLUMN_GAP * get_ui_scale()) * (len(columns) - 1)

    def _get_row_height(self):
        return max((piece.measure(Gtk.Orientation.VERTICAL, -1)[1] for piece in self.pieces), default=0)

    def do_measure(self, orientation, _for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            return 0, max((self._get_width(columns) for _num, columns in self._get_layouts()), default=0), -1, -1

        num_rows = min(2, len(self.pieces))
        height = self._get_row_height() * num_rows + round(self.ROW_GAP * get_ui_scale()) * max(0, num_rows - 1)
        return height, height, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        num_shown, columns = next(
            (layout for layout in self._get_layouts() if self._get_width(layout[1]) <= width), (0, [0]))
        scale = get_ui_scale()
        row_height = self._get_row_height()
        num_rows = -(-num_shown // len(columns))
        top = (height - row_height * num_rows - round(self.ROW_GAP * scale) * (num_rows - 1)) // 2
        is_rtl = self.get_direction() == Gtk.TextDirection.RTL

        for index, piece in enumerate(self.pieces):
            piece.set_child_visible(index < num_shown)

            if index >= num_shown:
                continue

            row, column = divmod(index, len(columns))
            before = sum(columns[:column]) + round(self.COLUMN_GAP * scale) * column
            left = width - self._get_width(columns) + before
            allocation = Gdk.Rectangle()
            allocation.x = width - left - columns[column] if is_rtl else left
            allocation.y = top + row * (row_height + round(self.ROW_GAP * scale))
            allocation.width = columns[column]
            allocation.height = row_height
            piece.size_allocate(allocation, -1)

    def do_dispose(self):

        for piece in self.pieces:
            piece.unparent()

        self.pieces = []


class Glimpse(Gtk.Box):

    __gtype_name__ = "SdStatsGlimpse"

    def __init__(self, statistics, transfers, covers, on_open=None):
        """on_open(card_id=None, filters=None), or None where nothing leads away."""

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self, "sd-glimpse")
        self.on_open = on_open
        self.append(self._create_numbers(transfers))
        artists = get_top_artists(transfers)

        if artists:
            self.append(self._create_artists(statistics, transfers, artists, covers))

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

        for part, css_classes in ((before, ("sd-t2", "sd-small")), (number, ("sd-subtitle",)),
                                  (after, ("sd-t2", "sd-small"))):
            if part.strip():
                label = new_label(part.strip(), css_classes=css_classes, ellipsize=False)
                label.set_valign(Gtk.Align.BASELINE_FILL)
                box.append(label)

        return box

    def _create_numbers(self, transfers):

        num_users = len({transfer.username for transfer in transfers})
        countries = get_top_countries(transfers)
        size = human_size(sum(transfer.size for transfer in transfers))
        numbers = [
            (_("You've uploaded"), size, size, {}),
            (_("They've downloaded"), format_files(len(transfers)), humanize(len(transfers)), {}),
            (ngettext("Has downloaded from you", "Have downloaded from you", num_users), format_users(num_users),
             humanize(num_users), {"card_id": "users"})]

        if countries:
            numbers.append((_("You've reached"), format_countries(len(countries)), humanize(len(countries)),
                            {"card_id": "map"}))

        box = Gtk.Box()
        add_css_class(box, "sd-glimpse-numbers")

        for (title, text, number, place), width in zip(numbers, NUMBER_WIDTHS):
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.append(new_label(title, css_classes=("sd-t2", "sd-small"), ellipsize=False))
            words.append(self._create_number(text, number))
            words.set_size_request(width, -1)
            content = Gtk.Box(spacing=16)
            content.append(words)

            if place.get("card_id") == "map":
                content.append(CountryList(countries))

            box.append(self._create_piece(content, "sd-glimpse-number", **place))

        box.get_last_child().set_hexpand(True)
        return box

    # The artists #

    def _create_artists(self, statistics, transfers, counts, covers):

        box = Gtk.Box()
        add_css_class(box, "sd-glimpse-artists")
        box.append(self._create_first_artist(statistics, transfers, counts[0], covers))

        others = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        others.append(new_label(_("They also download a lot"), css_classes=("sd-t2", "sd-small", "sd-glimpse-title")))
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
        name = new_label(count.key, css_classes=("sd-body-strong" if is_long else "sd-subtitle",))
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
