# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The large map of Statistics, a page of its own: under the pointer, what each country likes; and beside the map, all
that is known of the chosen one. The same map also says where the artists of your collection are from."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdstatsdata import format_decade
from pynicotine.gtkgui.sdstatsdata import format_files
from pynicotine.gtkgui.sdstatsdata import format_songs
from pynicotine.gtkgui.sdstatsdata import format_users
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdstatsdata import get_user_country
from pynicotine.gtkgui.sdstatspage import CountryArrows
from pynicotine.gtkgui.sdstatspage import MapLegend
from pynicotine.gtkgui.sdstatspage import MapZoomButtons
from pynicotine.gtkgui.sdstatspage import Row
from pynicotine.gtkgui.sdstatspage import RowCell
from pynicotine.gtkgui.sdstatspage import RowList
from pynicotine.gtkgui.sdstatspage import WorldProgress
from pynicotine.gtkgui.sdstories import format_distance
from pynicotine.gtkgui.widgets.sdboard import BoardCard
from pynicotine.gtkgui.widgets.sdboard import CardShape
from pynicotine.gtkgui.widgets.sdcharts import FadingScroll
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdworldmap import WorldMap
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdartistplaces import get_places
from pynicotine.sdcollectionitems import count_artist_songs
from pynicotine.sddates import format_days_ago
from pynicotine.sdmapfacts import get_country_facts
from pynicotine.sdmapfacts import group_artists
from pynicotine.sdplacenames import start_with_capital
from pynicotine.sdstats import WORLD_COUNTRIES
from pynicotine.sdstats import count_by
from pynicotine.sdstats import format_percent
from pynicotine.sdterritories import get_territory_name
from pynicotine.sdtravels import get_distance
from pynicotine.utils import humanize

CIRCLE_SIZE = 32


def format_artists(num_artists):
    return ngettext("%(num)s artist", "%(num)s artists", num_artists) % {"num": humanize(num_artists)}


def get_artist_line(artist):
    """"Ska · València, Catalan Countries": of a CountryArtist, whose country is already said over the list."""

    territory = get_territory_name(artist.place.territory) if artist.place.territory is not None else ""
    place = ", ".join(dict.fromkeys(filter(None, (artist.place.city, territory))))
    return " · ".join(filter(None, (artist.genre, start_with_capital(place) if place else "")))


def create_flag(country):

    flag = Gtk.Image(icon_name=get_flag_icon_name(country), valign=Gtk.Align.CENTER)
    add_css_class(flag, "sd-stats-flag")
    return flag


class MapPage:

    SIDE_WIDTH = 360
    NARROW_SIDE_WIDTH = 280
    WIDE_PAGE = 960          # with less, the panel leaves some more for the map
    MIN_LEGEND_WIDTH = 720
    MAX_TEXT_CHARS = 36      # the panel isn't wider to have a sentence in a line
    MAX_CARD_ARTISTS = 3
    MAX_ROWS = 5             # of genres and of artists, of the chosen country

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.source = own_profile.source
        self.pictures = own_profile.collection_page.pictures
        self.is_artists = False   # where your artists are from, and not who downloads
        self.country = None
        self.period = None
        self.statistics = None
        self.transfers = []
        self.values = {}          # country: files, or artists
        self.num_files = 0        # with those of no known country, as in the small map
        self.num_users = {}
        self.artists = {}         # country: [CountryArtist]
        self._grouped = (None, None, None)
        self.has_collection = False

        self.map = WorldMap(self.toggle, get_country_name, self._create_card)
        self.map.UNCHOSEN = 1.0     # the green is what there is of each one, and here they are compared
        overlay = Gtk.Overlay(child=self.map, hexpand=True, vexpand=True)
        zoom_buttons = MapZoomButtons(self.map)
        zoom_buttons.set_margin_start(16)
        zoom_buttons.set_margin_bottom(16)
        overlay.add_overlay(zoom_buttons)
        self.progress = WorldProgress(self._show_world_country)
        self.progress.set_margin_top(12)
        line = Gtk.Box()
        add_css_class(line, "sd-map-divider")
        map_side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)

        for widget in (overlay, line, self.progress):
            map_side.append(widget)

        self.country_list = RowList(self.toggle, lambda *_args: False, on_hover=self._on_country_hovered)
        self.country_list.text_label.set_max_width_chars(self.MAX_TEXT_CHARS)
        self.artist_list = RowList(self._open_artist, lambda *_args: False, is_tall=True, pictures=self.pictures)
        self.facts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_bottom=16)
        facts_scroll = FadingScroll(child=self.facts_box, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        add_css_class(facts_scroll, "sd-stats-scroll")
        self.stack = Gtk.Stack(vexpand=True, hhomogeneous=False, vhomogeneous=False)
        self.stack.add_named(self.country_list, "countries")
        self.stack.add_named(self.artist_list, "artists")
        self.stack.add_named(facts_scroll, "facts")
        self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False)
        add_css_class(self.side, "sd-map-side")
        self.side.append(self._create_country_header())
        self.side.append(self.stack)

        body = Gtk.Box()
        body.append(map_side)
        body.append(self.side)
        self.card = BoardCard("large-map", CardShape("users"), body)
        self.card.menu_button.set_visible(False)
        self.card.set_vexpand(True)
        self.note_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        self.note_label.set_margin_top(2)  # on the line of the title, that is bigger
        self.legend = MapLegend()
        self.arrows = CountryArrows(self.toggle)
        self.arrows.set_margin_end(8)
        self.arrows.set_halign(Gtk.Align.END)
        self.card.extras.append(self.note_label)
        self.card.extras.append(self.legend)
        self.card.add_controls(self.arrows)
        self.widget = AdaptiveWidth(self.card, 480, self._on_width)
        self.widget.set_vexpand(True)

    def _create_country_header(self):
        """The chosen country, and the way back to all of them."""

        self.country_flag = create_flag("")
        self.country_label = full_text_when_cut(new_label(css_classes=("sd-map-country",)))
        self.close_button = Gtk.Button(icon_name="sd-dismiss-symbolic", valign=Gtk.Align.CENTER,
                                       tooltip_text=_("All the countries"))
        add_css_class(self.close_button, "sd-icon-button")
        set_name(self.close_button, _("All the countries"))
        self.close_button.connect("clicked", lambda *_args: self.toggle(self.country))
        name_box = Gtk.Box(spacing=8)
        self.country_label.set_hexpand(True)

        for widget in (self.country_flag, self.country_label, self.close_button):
            name_box.append(widget)

        self.amount_label = new_label(css_classes=("sd-t2", "sd-small"))
        self.country_header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=16, margin_end=16,
                                      margin_top=8, margin_bottom=12)
        self.country_header.append(name_box)
        self.country_header.append(self.amount_label)
        return self.country_header

    def _on_width(self, width):

        scale = get_ui_scale()
        side_width = self.SIDE_WIDTH if width >= self.WIDE_PAGE * scale else self.NARROW_SIDE_WIDTH
        self.side.set_size_request(side_width, -1)
        has_legend = width >= self.MIN_LEGEND_WIDTH * scale
        self.legend.set_visible(has_legend)
        self.arrows.set_hexpand(not has_legend)  # one of the two takes the rest of the header
        self.progress.set_width(width - round(side_width * scale))
        return GLib.SOURCE_REMOVE

    # What is chosen #

    def get_view(self):
        return self.is_artists, self.country

    def return_to_view(self, view):
        self.is_artists, self.country = view

    def toggle(self, country):

        self.country = None if country == self.country else country
        self._fill()

    def on_escape(self):
        """Esc: first all the countries again. False if there's nothing to undo."""

        if self.country is None:
            return False

        self.toggle(self.country)
        return True

    def _show_world_country(self, country):
        """The first one or the latest one: of the whole history, so it may not be in the period."""

        if country == self.country:
            self.map.show_selected_again()
            return

        self.country = country

        if country in self.values:
            self._fill()
        else:
            self.own_profile.set_period("all")

    def _on_country_hovered(self, row):
        self.map.set_highlighted(row.key if row is not None and row.country is not None else None)

    def _open_artist(self, name):
        """Their page in Your collection. Back returns here."""
        self.own_profile.users_view.show_from_player(lambda page, is_here: page.show_artist(name, is_here))

    # Filling #

    @property
    def _is_up(self):
        return self.own_profile.direction == "up"

    def refresh(self):

        self.values = {}
        self.num_users = {}
        self.transfers = []
        self.artists = {}
        note = ""
        # What a row of your collection opens is known once it's read. Asked for here, it's read only once
        self.has_collection = self.own_profile.collection_page.load_items()

        if self.is_artists:
            self._group_artists()
            self.values = {country: len(artists) for country, artists in self.artists.items()}
            total = len(self.own_profile.collection_page.items["artists"]) if self.has_collection else 0
        else:
            self.statistics = self.source.get_statistics(self.own_profile.direction)
            self.period = self.source.get_period(self.own_profile.period)
            self.transfers = self.statistics.get_period_transfers(self.period)
            counts = count_by(self.transfers, "country")
            self.num_files = sum(count.num_files for count in counts)
            self.values = {count.key: count.num_files for count in counts if count.key is not None}
            self.num_users = {count.key: len(count.usernames) for count in counts}
            total = self.num_files

        num_unknown = total - sum(self.values.values())

        if self.values and num_unknown > 0:
            note = _("%s with no known country") % format_percent(num_unknown, total)

        if self.country not in self.values:
            self.country = None

        self.note_label.set_label(note)
        self.card.set_titles(
            _("Where your artists are from") if self.is_artists
            else _("Where they download from") if self._is_up else _("Where you download from"))
        self.map.update_property([Gtk.AccessibleProperty.LABEL], [self.card.title])
        self.legend.more_label.set_label(_("More artists") if self.is_artists else _("More files"))
        self.legend.set_maximum(max(self.values.values(), default=0),
                                format_artists if self.is_artists else format_files)

        if self.is_artists:
            self.progress.set_artist_countries([country for country in self.values if country in WORLD_COUNTRIES])
        else:
            self.progress.set_countries(
                self.statistics.get_world_countries(), self.source.get_period("all").today, self._is_up)

        self.map.update_card()
        self._fill()

    def _group_artists(self):
        """It takes a moment for thousands of songs: only again when something has changed."""

        page = self.own_profile.collection_page
        places = get_places()

        if not self.has_collection:
            return

        if self._grouped[0] is not page.items["artists"] or self._grouped[1] != places:
            num_songs = count_artist_songs(page.items["albums"], page.items["songs"], page.song_artists)
            self._grouped = page.items["artists"], places, group_artists(page.items["artists"], num_songs, places)

        self.artists = self._grouped[2]

    def _fill(self):

        countries = sorted(self.values, key=lambda country: (-self.values[country], get_country_name(country)))
        self.arrows.set_country(self.country, countries)
        self.country_header.set_visible(self.country is not None)
        self.map.set_values(self.values, self.country)

        if self.country is None:
            self._fill_countries(countries)
            self.stack.set_visible_child_name("countries")
            return

        self.country_flag.set_from_icon_name(get_flag_icon_name(self.country))
        self.country_label.set_label(get_country_name(self.country))
        self.amount_label.set_label(self._get_amount(self.country))

        if self.is_artists:
            self.artist_list.set_rows([
                Row(artist.name, artist.name, 0, format_songs(artist.num_songs), second_line=get_artist_line(artist),
                    artist=artist.name)
                for artist in self.artists[self.country]])
            self.stack.set_visible_child_name("artists")
        else:
            self._fill_facts()
            self.stack.set_visible_child_name("facts")

    def _fill_countries(self, countries):

        if not countries:
            if self.is_artists and not self.has_collection and self.own_profile.is_reading_collection():
                self.own_profile.get_collection(self._on_collection_read)
                self.country_list.show_reading()
            else:
                self.country_list.show_text(
                    _("It isn't known yet where your artists are from: Digsikah finds it out along with their photos.")
                    if self.is_artists else
                    _("No countries yet: they show up as Soulseek tells us where people connect from."))

            return

        maximum = self.values[countries[0]]
        self.country_list.set_rows([
            Row(country, get_country_name(country), self.values[country] / maximum,
                format_artists(self.values[country]) if self.is_artists
                else format_percent(self.values[country], self.num_files),
                "" if self.is_artists else self._get_amount(country), country=country)
            for country in countries])

    def _on_collection_read(self):
        if self.own_profile.page_id == "map" and self.is_artists:
            self.own_profile.refresh()

    def _get_amount(self, country):

        if self.is_artists:
            artists = self.artists[country]
            return f"{format_artists(len(artists))} · {format_songs(sum(artist.num_songs for artist in artists))}"

        return f"{format_users(self.num_users[country])} · {format_files(self.values[country])}"

    def _format_count(self, count):
        """How many share a taste. Of what you download, how many songs."""
        return format_users(count) if self._is_up else format_songs(count)

    def _get_facts(self, country):
        return get_country_facts(self.transfers, self.statistics.transfers, country, self._is_up)

    # The card under the pointer #

    def _create_circle(self, artist):

        from pynicotine.gtkgui.sdartistcell import ArtistCircle  # pylint: disable=import-outside-toplevel

        circle = ArtistCircle(CIRCLE_SIZE)
        circle.show_artist(artist, self.pictures)
        return circle

    def _create_card(self, country):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        name_box = Gtk.Box(spacing=8)

        if country in self.values:
            name_box.append(create_flag(country))

        name_box.append(new_label(get_country_name(country), css_classes=("sd-box-title",), ellipsize=False))
        box.append(name_box)

        if country not in self.values:
            return box

        amount_label = new_label(self._get_amount(country), css_classes=("sd-t2", "sd-small"), ellipsize=False)
        amount_label.set_margin_top(4)
        box.append(amount_label)
        rows = self._create_artist_rows(country) if self.is_artists else self._create_taste_rows(country)

        if rows is not None:
            line = Gtk.Box(margin_top=12, margin_bottom=12)
            add_css_class(line, "sd-map-divider")
            box.append(line)
            box.append(rows)

        return box

    def _create_artist_rows(self, country):

        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        for artist in self.artists[country][:self.MAX_CARD_ARTISTS]:
            row = Gtk.Box(spacing=12)
            row.append(self._create_circle(artist.name))
            label = new_label(artist.name, css_classes=("sd-small",))
            label.set_max_width_chars(32)
            row.append(label)
            rows.append(row)

        if len(self.artists[country]) > self.MAX_CARD_ARTISTS:
            rows.append(new_label(
                _("And %s more") % humanize(len(self.artists[country]) - self.MAX_CARD_ARTISTS),
                css_classes=("sd-t2", "sd-small")))

        return rows

    def _create_taste_rows(self, country):
        """What most of them share, and of how many. Without anything in common, only what they took."""

        facts = self._get_facts(country)
        lines = [(name, value, self._format_count(count)) for name, value, count in (
            *((_("Genre"), *genre) for genre in facts.genres[:1]),
            *((_("Artist"), *artist) for artist in facts.artists[:1]),
            *((_("Decade"), format_decade(decade), count) for decade, count in facts.decades[:1]))]

        if not facts.genres and not facts.artists:
            lines = [(name, value, "") for name, value in (
                (self._get_taken_title(facts), ", ".join(facts.taken_artists[:2])), (_("Genre"), facts.taken_genre)
            ) if value]

        if not lines:
            return None

        grid = Gtk.Grid(column_spacing=12, row_spacing=4)

        for index, (name, value, count) in enumerate(lines):
            value_label = new_label(value, css_classes=("sd-small",))
            value_label.set_max_width_chars(32)
            grid.attach(new_label(name, css_classes=("sd-t2", "sd-small"), ellipsize=False), 0, index, 1, 1)
            grid.attach(value_label, 1, index, 1, 1)

            if count:
                grid.attach(new_label(count, css_classes=("sd-t2", "sd-small"), ellipsize=False, xalign=1,
                                      hexpand=True), 2, index, 1, 1)

        return grid

    @staticmethod
    def _get_taken_title(facts):
        return _("Took") if facts.num_users == 1 else _("They took")

    # The chosen country #

    def _fill_facts(self):

        facts = self._get_facts(self.country)
        clear_box(self.facts_box)

        if facts.genres:
            self._add_section(_("Genres"), [
                Row(name, name, count / facts.genres[0][1], self._format_count(count))
                for name, count in facts.genres[:self.MAX_ROWS]])

        if facts.artists:
            self._add_section(_("Artists"), [
                Row(name, name, 0, self._format_count(count), artist=name)
                for name, count in facts.artists[:self.MAX_ROWS]])

        elif facts.taken_artists:
            self._add_section(self._get_taken_title(facts), [
                Row(name, name, 0, "", artist=name) for name in facts.taken_artists[:self.MAX_ROWS]])

        self._add_more_facts(facts)

    def _add_section(self, title, rows):

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=8, margin_end=8)
        title_label = new_label(title, css_classes=("sd-box-title",))
        title_label.set_margin_start(8)
        # The same air to be seen under each title: a row with a circle has more of its own
        title_label.set_margin_bottom(8 if rows[0].artist is not None else 0)
        section.append(title_label)

        for row in rows:
            cell = RowCell(pictures=self.pictures if row.artist is not None else None)
            cell.show_row(row)

            if (row.artist is not None and self.has_collection
                    and self.own_profile.collection_page.find_artist(row.artist) is not None):
                button = Gtk.Button(child=cell)
                add_css_class(button, "sd-map-artist")
                button.connect("clicked", lambda _button, name=row.artist: self._open_artist(name))
                section.append(button)
            else:
                section.append(cell)

        self.facts_box.append(section)

    def _add_more_facts(self, facts):

        today = self.period.today.toordinal()
        lines = []

        if facts.first_day is not None:
            lines.append((_("The first time"), start_with_capital(format_days_ago(facts.first_day, today))))

            if facts.last_day != facts.first_day:
                lines.append((_("The last time"), start_with_capital(format_days_ago(facts.last_day, today))))

        if facts.decades:
            lines.append((_("Main decade"), format_decade(facts.decades[0][0])))

        own_country = get_user_country(core.users.login_username) if core.users is not None else None
        distance = get_distance(own_country, self.country) if own_country not in {None, self.country} else None

        if distance is not None:
            lines.append((_("Distance from you"), format_distance(distance)))

        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=16, margin_end=16)
        section.append(new_label(_("More details"), css_classes=("sd-box-title",)))

        for name, value in lines:
            line = Gtk.Box(spacing=8)
            line.append(new_label(name, css_classes=("sd-t2", "sd-small"), hexpand=True))
            line.append(new_label(value, css_classes=("sd-small",), ellipsize=False))
            section.append(line)

        self.facts_box.append(section)
