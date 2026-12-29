# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What you listen to, in a tab of Your collection: the artists, the albums and the songs you play most and, beside
them, the last ones. A click opens the album or the artist, as everywhere in the collection."""

import os

from datetime import date

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.sdartistcell import ArtistCircle
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdstatsdata import format_decade
from pynicotine.gtkgui.sdstatsdata import format_duration
from pynicotine.gtkgui.sdstatsdata import format_hours
from pynicotine.gtkgui.sdstatsdata import format_day
from pynicotine.gtkgui.sdstatsdata import format_long_day
from pynicotine.gtkgui.sdstatsdata import format_plays
from pynicotine.gtkgui.sdstatsdata import format_songs
from pynicotine.gtkgui.sdstatsdata import format_times
from pynicotine.gtkgui.sdstatspage import AlbumItem
from pynicotine.gtkgui.sdstatspage import AlbumShelf
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import Fact
from pynicotine.gtkgui.sdstatspage import FactStrip
from pynicotine.gtkgui.sdstatspage import LooseSong
from pynicotine.gtkgui.sdstatspage import Row
from pynicotine.gtkgui.sdstatspage import RowList
from pynicotine.gtkgui.sdstatspage import create_reading_notice
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.sdboard import keep_page_scrolling
from pynicotine.gtkgui.widgets.sdcharts import FadingScroll
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdcollectionitems import VARIOUS
from pynicotine.sddates import format_clock
from pynicotine.sddates import format_weekly_moment
from pynicotine.sdstats import count_by
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import get_total

GAP = 12
SIDE_WIDTH = 360          # as every side panel
MIN_WIDE_WIDTH = 1000     # narrower, the last songs go under the rest
MIN_ROW_WIDTH = 680       # of the main column: narrower, one thing under the other
STACKED_SIDE_HEIGHT = 440
LISTS_HEIGHT = 214        # at least: three rows, and a piece of the next one
PHOTO_SIZE = 144
CIRCLE_SIZE = 40
MAX_OTHER_ARTISTS = 6
MAX_LAST_SONGS = 100
MIN_ACTIVITY_DAYS = 7     # with fewer, the best day is one of the two or three that there are
MIN_REPEATED_SONGS = 5
MIN_SONGS = 5             # with fewer, percentages of genres and decades say nothing


class ListenedPage:

    def __init__(self, collection_page):

        self.page = collection_page
        self.source = collection_page.own_profile.source
        self.period_id = "all"
        self.statistics = None
        self.total_text = ""
        self.width = 0
        self._shown = None      # (statistics, period, day, whether the tags are being read)
        self._transfers = []

        self.main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True)
        self.side_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False)
        self.content = Gtk.Box(spacing=GAP)
        self.content.append(self.main_box)
        self.content.append(self.side_box)
        self.empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False, vexpand=True)
        add_css_class(self.empty_box, "sd-card")
        add_css_class(self.empty_box, "sd-dash-box")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.content)
        box.append(self.empty_box)

        self._create_cards()
        self.widget = Gtk.ScrolledWindow(child=box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, visible=False)
        keep_page_scrolling(self.widget)

    def _create_card(self, title, content, controls=()):

        card = self.page.own_profile.create_dash_box(title, controls)
        content.set_vexpand(True)
        card.append(content)
        return card

    def _create_cards(self):

        self.artists_box = Gtk.Box()
        add_css_class(self.artists_box, "sd-listened-artists")
        self.artists_card = self._create_card(_("Artists you listen to most"), self.artists_box)
        self.activity = FactStrip()
        self.activity.set_hexpand(True)
        self.activity_card = Gtk.Box(overflow=Gtk.Overflow.HIDDEN)
        add_css_class(self.activity_card, "sd-card")
        self.activity_card.append(self.activity)
        self.shelf = AlbumShelf(self._open_album, self._popup_album_menu, self.page.covers)
        self.albums_card = self._create_card(_("Albums you listen to most"), self.shelf, (self.shelf.arrows,))

        self.lists_box = Gtk.Box(spacing=GAP, homogeneous=True, vexpand=True)
        self.lists = {}
        self.list_cards = {}

        for kind, title in (("song", _("Songs you repeat")), ("genre", _("Genres")), ("decade", _("Decades"))):
            self.lists[kind] = RowList(self._open_song, self._popup_row_menu)
            self.list_cards[kind] = self._create_card(title, self.lists[kind])
            self.lists_box.append(self.list_cards[kind])

        self.reading_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False)
        add_css_class(self.reading_card, "sd-card")
        self.reading_card.append(create_reading_notice())

        for card in (self.artists_card, self.albums_card):
            # What is left goes to the lists
            card.set_vexpand(False)

        for card in (self.reading_card, self.artists_card, self.activity_card, self.albums_card, self.lists_box):
            self.main_box.append(card)

        self.last_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.last_list, "sd-listened-list")
        self.last_list.connect("row-activated", lambda _list, row: self._open_song(row.sd_path))
        scrolled = FadingScroll(child=self.last_list, hscrollbar_policy=Gtk.PolicyType.NEVER)
        add_css_class(scrolled, "sd-stats-scroll")
        self.last_scrolled = scrolled
        last_card = self._create_card(_("Last listened to"), scrolled)
        last_card.set_vexpand(True)
        self.side_box.append(last_card)

    # Its place #

    def scroll_to_top(self):
        self.widget.get_vadjustment().set_value(0)

    def get_value(self):
        return self.widget.get_vadjustment().get_value()

    def focus_first(self):
        return self.content.child_focus(Gtk.DirectionType.TAB_FORWARD)

    def find_cover(self, album):
        """Of an album of the collection, if it's in the shelf."""

        return next((cell.cover for cell in self.shelf.get_cells()
                     if self.page.get_album_with(cell.item.album.file_path) is album), None)

    def on_width(self, width):

        self.width = width
        self._arrange()

    def _arrange(self):
        """For the width there is: the last songs beside the rest, or under it."""

        if not self.width:
            return

        scale = get_ui_scale()
        is_wide = self.width / scale >= MIN_WIDE_WIDTH
        main_width = self.width - round((SIDE_WIDTH + GAP) * scale) if is_wide else self.width
        self.side_box.set_hexpand(not is_wide)
        is_row = main_width / scale >= MIN_ROW_WIDTH
        self.content.set_orientation(Gtk.Orientation.HORIZONTAL if is_wide else Gtk.Orientation.VERTICAL)
        self.side_box.set_size_request(SIDE_WIDTH if is_wide else -1, -1 if is_wide else STACKED_SIDE_HEIGHT)
        self.artists_box.set_orientation(Gtk.Orientation.HORIZONTAL if is_row else Gtk.Orientation.VERTICAL)
        self.shelf.set_card_size(main_width, 0)
        self.albums_card.set_size_request(-1, round(AlbumShelf.get_card_height(main_width) / scale))
        self.activity.set_card_size(main_width, 0)
        self.activity_card.set_size_request(-1, round(self.activity.get_card_height(main_width) / scale))
        self.lists_box.set_orientation(Gtk.Orientation.HORIZONTAL if is_row else Gtk.Orientation.VERTICAL)
        num_lists = sum(card.get_visible() for card in self.list_cards.values())

        for card in self.list_cards.values():
            card.set_size_request(-1, LISTS_HEIGHT)

        for row_list in self.lists.values():
            row_list.set_card_size(main_width // num_lists if is_row and num_lists else main_width, 0)

    # Filling #

    def refresh(self):
        """What there is now. The same as before stays as it is, in its place."""

        self.source.load()
        self.statistics = self.source.get_statistics("played")
        period = self.source.get_period(self.period_id)
        is_reading = self.source.is_reading("played", period)
        shown = (self.statistics, self.period_id, period.today, is_reading, self.page.items["albums"])

        if self._shown is not None and all(new is old or new == old for new, old in zip(shown, self._shown)):
            return

        self._shown = shown
        self._transfers = self.statistics.get_period_transfers(period)
        self.content.set_visible(bool(self._transfers))
        self.empty_box.set_visible(not self._transfers)
        self.total_text = ""

        if not self._transfers:
            clear_box(self.empty_box)
            self.page.own_profile.fill_empty_activity(
                self.empty_box, "played", period, True, lambda: self.page.choose_listened_period("all"))
            return

        self.reading_card.set_visible(is_reading)
        days = count_by(self._transfers, "day")
        has_activity = len(days) >= MIN_ACTIVITY_DAYS
        total = get_total(self._transfers)
        num_songs = len({transfer.song for transfer in self._transfers})

        if not has_activity:
            self.total_text = f"{format_duration(total.num_bytes)} · {format_songs(num_songs)}"

        self.activity_card.set_visible(has_activity)

        if has_activity:
            self._fill_activity(total, days, period)

        self._fill_artists(total)
        self._fill_albums()
        self._fill_lists(total, num_songs)
        self._fill_last(period)
        self._arrange()

    def _count(self, kind):
        """By how long: an artist with short songs isn't listened to more."""
        return sorted((count for count in count_by(self._transfers, kind) if count.key is not None),
                      key=lambda count: -count.num_bytes)

    def _create_button(self, content, css_class, on_click, on_menu):
        """What isn't in the collection any more is still said, but there's nowhere to go."""

        content.set_hexpand(True)

        if on_click is None:
            piece = Gtk.Box()
            piece.append(content)
        else:
            piece = Gtk.Button(child=content)
            add_css_class(piece, "flat")
            piece.connect("clicked", lambda *_args: on_click())
            add_context_click(piece, lambda pos_x, pos_y: on_menu(piece, pos_x, pos_y))

        add_css_class(piece, css_class)
        return piece

    def _create_artist(self, count, css_class, content):

        item = self.page.find_artist(count.key)
        on_click = (lambda: self.page.show_artist(item.name)) if item is not None else None
        return self._create_button(
            content, css_class, on_click,
            lambda widget, pos_x, pos_y: self.page.popup_item_menu(widget, item, pos_x, pos_y))

    def _fill_artists(self, total):

        counts = self._count("artist")
        clear_box(self.artists_box)
        self.artists_card.set_visible(bool(counts))

        if not counts:
            return

        first, others = counts[0], counts[1:MAX_OTHER_ARTISTS + 1]
        num_songs = len({transfer.song for transfer in self._transfers if transfer.artist == first.key})
        photo = ArtistCircle(PHOTO_SIZE)
        photo.show_artist(first.key, self.page.pictures)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        words.append(full_text_when_cut(new_label(first.key, css_classes=("sd-title",))))
        words.append(new_label(f"{format_duration(first.num_bytes)} · {format_songs(num_songs)}",
                               css_classes=("sd-body", "sd-listened-amount")))
        words.append(new_label(_("%s of what you listen to") % format_percent(first.num_bytes, total.num_bytes),
                               css_classes=("sd-t2", "sd-small", "sd-listened-share")))
        content = Gtk.Box(spacing=20)
        content.append(photo)
        content.append(words)
        self.artists_box.append(self._create_artist(first, "sd-listened-first", content))
        self.artists_box.set_homogeneous(bool(others))

        if not others:
            return

        grid = Gtk.Grid(column_homogeneous=True, row_spacing=4, hexpand=True, valign=Gtk.Align.CENTER)

        for index, count in enumerate(others):
            circle = ArtistCircle(CIRCLE_SIZE)
            circle.show_artist(count.key, self.page.pictures)
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
            words.append(full_text_when_cut(new_label(count.key, css_classes=("sd-body",))))
            words.append(new_label(format_duration(count.num_bytes), css_classes=("sd-t2", "sd-small")))
            content = Gtk.Box(spacing=12)
            content.append(circle)
            content.append(words)
            grid.attach(self._create_artist(count, "sd-listened-artist", content), index % 2, index // 2, 1, 1)

        if len(others) == 1:
            # As wide as when there are two
            grid.attach(Gtk.Box(), 1, 0, 1, 1)

        self.artists_box.append(grid)

    def _fill_activity(self, total, days, period):

        record = max(days, key=lambda count: count.num_bytes)
        year = date.fromordinal(record.key).year
        text = " · ".join([format_duration(record.num_bytes)] + ([str(year)] if year != period.today.year else []))
        moments = {}

        for transfer in self._transfers:
            moment = transfer.weekday, transfer.hours
            moments[moment] = moments.get(moment, 0) + transfer.size

        # Of every week together, not of one day
        weekday, hours = max(moments, key=moments.get)
        amount = format_duration(moments[weekday, hours])
        facts = (
            Fact("sd-headphones-symbolic", _("In total"), format_duration(total.num_bytes),
                 format_plays(total.num_files)),
            Fact("sd-fl-calendar-star-symbolic", _("Best day"), format_long_day(record.key), text,
                 short=(format_day(record.key), text)),
            Fact("sd-fl-calendar-clock-symbolic", _("When you listen most"), format_weekly_moment(weekday, hours * 2),
                 _("%(amount)s, from %(start)s:00 to %(end)s:00") % {
                     "amount": amount, "start": hours * 2, "end": hours * 2 + 2},
                 short=(format_weekly_moment(weekday, hours * 2, is_short=True), f"{amount} · {format_hours(hours)}"))
        )
        self.activity.set_facts([FactStrip.create_tile(fact) for fact in facts])

    def _fill_albums(self):

        items = []

        for count in self.statistics.sort_albums(count_by(self._transfers, "album")):
            album = self.statistics.albums[count.key]
            items.append(AlbumItem(
                key=count.key, album=album, title=album.title,
                artist=VARIOUS if album.is_compilation else album.artist, value=format_duration(count.num_bytes),
                tooltip=format_plays(count.num_files)))

        self.albums_card.set_visible(bool(items))
        self.shelf.set_items(items)

    def _fill_lists(self, total, num_songs):

        artists = {transfer.song: transfer.artist for transfer in self._transfers}
        repeated = [count for count in count_by(self._transfers, "song")
                    if count.key is not None and count.num_files > 1]
        rows = {"song": [
            Row(count.key, self.statistics.get_song_title(count.key, artists[count.key]),
                count.num_files / repeated[0].num_files, format_times(count.num_files),
                format_duration(count.num_bytes), detail=artists[count.key] or "", can_cut_detail=True,
                is_inert=not self.page.has_song(count.key))
            for count in repeated
        ] if len(repeated) >= MIN_REPEATED_SONGS else []}
        notes = {"song": ""}

        for kind, get_name, unknown_text in (("genre", str, _("%s without a genre tag")),
                                             ("decade", format_decade, _("%s without a year"))):
            counts = self._count(kind)
            unknown = total.num_bytes - sum(count.num_bytes for count in counts)
            notes[kind] = unknown_text % format_percent(unknown, total.num_bytes) if unknown else ""
            rows[kind] = [
                Row(count.key, get_name(count.key), count.num_bytes / max(1, counts[0].num_bytes),
                    format_percent(count.num_bytes, total.num_bytes),
                    f"{format_duration(count.num_bytes)} · {format_plays(count.num_files)}", is_inert=True)
                for count in counts
            ] if num_songs >= MIN_SONGS else []

        for kind, card in self.list_cards.items():
            card.set_visible(bool(rows[kind]))
            self.lists[kind].set_rows(rows[kind], note=notes[kind])

        self.lists_box.set_visible(any(rows.values()))

    # The last ones #

    def _fill_last(self, period):

        self.last_list.remove_all()
        self.last_scrolled.get_vadjustment().set_value(0)
        today = period.today.toordinal()
        shown_day = None

        for transfer in sorted(self._transfers, key=lambda transfer: -transfer.moment)[:MAX_LAST_SONGS]:
            if transfer.day != shown_day:
                shown_day = transfer.day
                self._add_day(shown_day, today)

            self._add_song(transfer)

    def _add_day(self, day, today):

        text = {0: _("Today"), 1: _("Yesterday")}.get(today - day, format_long_day(day))
        year = date.fromordinal(day).year

        if year != date.fromordinal(today).year and today - day > 1:
            text = f"{text} · {year}"

        row = Gtk.ListBoxRow(child=new_label(text, css_classes=("sd-t2", "sd-small")), activatable=False,
                             focusable=False)
        add_css_class(row, "sd-listened-day")
        self.last_list.append(row)

    def _add_song(self, transfer):

        file_path = transfer.song
        artist = transfer.artist or ""
        title = self.statistics.get_song_title(file_path, transfer.artist)
        cover = Cover(32)
        cover.set_valign(Gtk.Align.CENTER)
        cover.show_album(("song", file_path), LooseSong(title, artist, (os.path.dirname(file_path),), file_path),
                         self.page.get_song_covers())
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        words.append(full_text_when_cut(new_label(title, css_classes=("sd-body",))))

        if artist:
            words.append(full_text_when_cut(new_label(artist, css_classes=("sd-t2", "sd-small"))))

        clock = format_clock(transfer.moment)
        content = Gtk.Box(spacing=12)
        content.append(cover)
        content.append(words)
        content.append(new_label(clock, css_classes=("sd-t2", "sd-small"), ellipsize=False))
        has_song = self.page.has_song(file_path)
        row = Gtk.ListBoxRow(child=content, activatable=has_song, focusable=has_song)
        row.sd_path = file_path
        spoken = ", ".join(text for text in (title, artist, clock) if text)
        row.update_property([Gtk.AccessibleProperty.LABEL], [spoken])
        add_css_class(row, "sd-listened-song")
        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, file_path, pos_x, pos_y))
        self.last_list.append(row)

    # Clicks and menus #

    def _open_song(self, file_path):
        self.page.show_file(file_path)

    def _popup_song_menu(self, widget, file_path, pos_x, pos_y):
        return self.page.popup_item_menu(widget, self.page.find_song(file_path), pos_x, pos_y)

    def _popup_row_menu(self, widget, row, pos_x, pos_y):
        return not row.is_inert and self._popup_song_menu(widget, row.key, pos_x, pos_y)

    def _open_album(self, key):

        file_path = self.statistics.albums[key].file_path
        album = self.page.get_album_with(file_path)

        if album is not None:
            self.page.show_album(album)
        else:
            # Only a few of its songs, that are loose ones
            self.page.show_file(file_path)

    def _popup_album_menu(self, widget, item, pos_x, pos_y):

        file_path = item.album.file_path
        return self.page.popup_item_menu(
            widget, self.page.get_album_with(file_path) or self.page.find_song(file_path), pos_x, pos_y)

    def show_from_value(self, value):
        after_layout(self.widget, lambda: self.widget.get_vadjustment().set_value(value) or GLib.SOURCE_REMOVE)
