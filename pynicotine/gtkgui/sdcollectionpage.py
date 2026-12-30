# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Two pages of your profile: "Your collection", all the music you share by its covers, and one of its albums. They are
only to look and to listen: the files are managed in Shared Folders. The one of an artist is in sdartistpage."""

import math
import os
import random
import re
import threading
import time

from dataclasses import dataclass
from dataclasses import field
from datetime import date
from itertools import chain
from itertools import islice
from itertools import zip_longest
from math import inf
from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.events import events
from pynicotine.gtkgui import sdartistauto
from pynicotine.gtkgui import sdartistpass
from pynicotine.gtkgui import sdopen
from pynicotine.gtkgui.sdaddsongs import AddSongsFlyout
from pynicotine.gtkgui.sdalbumsongs import BLOCK_COVER_SIZE
from pynicotine.gtkgui.sdalbumsongs import SONG_COVER_SIZE
from pynicotine.gtkgui.sdalbumsongs import AlbumHeader
from pynicotine.gtkgui.sdalbumsongs import AlbumPlayButton
from pynicotine.gtkgui.sdalbumsongs import AlbumSongs
from pynicotine.gtkgui.sdalbumsongs import PileSongs
from pynicotine.gtkgui.sdalbumsongs import SongTile
from pynicotine.gtkgui.sdalbumsongs import update_hearts
from pynicotine.gtkgui.sdartistcell import ArtistCell
from pynicotine.gtkgui.sdartistcell import ArtistCircle
from pynicotine.gtkgui.sdartistcell import get_picture_key
from pynicotine.gtkgui.sdartistpage import ArtistPage
from pynicotine.gtkgui.sdartistreview import PictureReview
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import is_collection_shown
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import limit_lines
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdcoverfinder import CoverFinder
from pynicotine.gtkgui.sdgenrepanel import Genre
from pynicotine.gtkgui.sdgenrepanel import GenrePanel
from pynicotine.gtkgui.sdgenrepanel import get_family_title
from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import stand_on_line
from pynicotine.gtkgui.sdlistenedpage import ListenedPage
from pynicotine.gtkgui.sdplayer import MAX_NOTE_LETTERS
from pynicotine.gtkgui.sdplayer import FailedMark
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdplayer import read_song_info
from pynicotine.gtkgui.sdstatsdata import COVER_SIZE as READ_COVER_SIZE
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import AlbumCell
from pynicotine.gtkgui.sdstatspage import AlbumItem
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.sdstatspage import show_from_start
from pynicotine.gtkgui.sdsonglists import ALBUM
from pynicotine.gtkgui.sdsonglists import SONG
from pynicotine.gtkgui.sdsonglists import ListActions
from pynicotine.gtkgui.sdstories import shorten
from pynicotine.gtkgui.sdstatsdata import format_duration
from pynicotine.gtkgui.sdstatsdata import format_times
from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets.columnview import add_unselect_on_empty_click
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import join_sections
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdfade import skip_fade
from pynicotine.gtkgui.widgets.sdgridmotion import GridMotion
from pynicotine.gtkgui.widgets.sdgridmotion import Piece
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdjumpmotion import JumpMotion
from pynicotine.gtkgui.widgets.sdheart import HeartButton
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_title
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars
from pynicotine.gtkgui.widgets.sdrelease import release_children
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdartistpicture import UNSEEN
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import read_list
from pynicotine.sdcollection import get_album_folder
from pynicotine.sdcollectionitems import ARTIST_ORDERS
from pynicotine.sdcollectionitems import EARLIER
from pynicotine.sdcollectionitems import GENRES
from pynicotine.sdcollectionitems import GROUPINGS
from pynicotine.sdcollectionitems import LATELY
from pynicotine.sdcollectionitems import LATELY_DAYS
from pynicotine.sdcollectionitems import LONG_AGO
from pynicotine.sdcollectionitems import MIN_GENRE_ITEMS
from pynicotine.sdcollectionitems import NAME
from pynicotine.sdcollectionitems import NEVER_PLAYED
from pynicotine.sdcollectionitems import PLAYED
from pynicotine.sdcollectionitems import RECENT
from pynicotine.sdcollectionitems import THIS_MONTH
from pynicotine.sdcollectionitems import THIS_WEEK
from pynicotine.sdcollectionitems import YEARS
from pynicotine.sdcollectionitems import ArtistItem
from pynicotine.sdcollectionitems import ListItem
from pynicotine.sdcollectionitems import PileItem
from pynicotine.sdcollectionitems import Section
from pynicotine.sdcollectionitems import arrange_families
from pynicotine.sdcollectionitems import arrange_items
from pynicotine.sdcollectionitems import VARIOUS
from pynicotine.sdcollectionitems import count_words
from pynicotine.sdcollectionitems import create_album_songs
from pynicotine.sdcollectionitems import create_artist_items
from pynicotine.sdcollectionitems import create_piles
from pynicotine.sdcollectionitems import find_items
from pynicotine.sdcollectionitems import find_same_album
from pynicotine.sdcollectionitems import format_artist
from pynicotine.sdcollectionitems import get_release_order
from pynicotine.sdcollectionitems import get_family_order
from pynicotine.sdcollectionitems import get_song_artists
from pynicotine.sdcollectionitems import has_title
from pynicotine.sdcollectionitems import list_artists
from pynicotine.sdcollectionitems import pick_artist
from pynicotine.sdcollectionitems import sort_found
from pynicotine.sdcollectionitems import suggest_query
from pynicotine.sddates import format_date_ago
from pynicotine.sdfind import fold
from pynicotine.sdlistening import PlayedSongs
from pynicotine.sdlists import ARTIST
from pynicotine.sdlists import FAVORITES
from pynicotine.sdlists import LISTS
from pynicotine.sdlists import NEWEST
from pynicotine.sdlists import ORDERS
from pynicotine.sdlists import OWN_ORDER
from pynicotine.sdlists import TITLE
from pynicotine.sdlists import YEAR
from pynicotine.sdstats import get_song_title
from pynicotine.sdstats import tidy_tag
from pynicotine.slskmessages import FileAttributes
from pynicotine.utils import encode_path
from pynicotine.utils import human_size
from pynicotine.utils import humanize

ALBUMS, ARTISTS, SONGS, _LISTS = KINDS = ("albums", "artists", "songs", LISTS)
FOUND_KINDS = (ALBUMS, ARTISTS, LISTS, SONGS)  # the songs take all the room that is left
LISTENED = "listened"                       # what you play most: a page of its own, with a button in place of a tab
ALL = "all"                                 # only while you search: a few of each
MAX_FOUND_ROWS = {ALBUMS: 1, ARTISTS: 1, LISTS: 1, SONGS: 8}
MIN_FOUND_SONG_ROWS = 4                     # of an artist: the same cover over and over, and the album is there too
FOUND_ALBUM_MARGIN = 4                      # under the title of albums or artists found: as the songs from theirs
FOUND_LINE_MARGIN = 8                       # under the line between two kinds of what was found
COVER_SIZES = {"large": 196, "small": 132}  # about: the covers fill the row
ARTIST_SIZES = {"large": 148, "small": 108}
SMALL_WIDTH = 288                           # about: the small rows of artists
SMALL_ARTIST_HEIGHT = 48
LARGE_SONGS = "large-songs"
LIST_CORNER_RADIUS = 4
LIST_COVER_SIZE = 48                        # your lists: low, and with their name beside, unlike the piles under them
LIST_GAP = 8
LIST_TEXT_MARGIN = 12                       # at both sides of their texts
MAX_LIST_TEXT_WIDTH = 160
LIST_HEART_WIDTH = 14 + 4                   # before the name of your favorites
TRACKS = "tracks"                           # songs under the header of their album
SONG_HEIGHT = 52
TRACK_HEIGHT = 32
ALBUM_HEADER_HEIGHT = 16 + BLOCK_COVER_SIZE + 12
ALBUM_LINE_MARGIN = 12                      # over the line between two albums
MIN_SONG_WIDTH = 400                        # of a column of songs: with less, many of their titles are cut
MIN_BESIDE_WIDTH = 320                      # and next to their artist, that they don't have to say
MAX_SONG_COLUMNS = 3
BESIDE = "beside"                           # the only artist found, and some songs next to them
BESIDE_COLUMNS = 2                          # of covers, that the artist takes
MAX_BESIDE_ROWS = 4                         # of songs, about as high as the artist
MIN_SPLIT_TRACKS = 4                        # of an album: with fewer, one under the other
MAX_LARGE_SONGS = 3                         # found, and nothing else: as the header of an album, and not as a line
LARGE_COVER_SIZE = 112                      # of them: a title of two lines, whose it is and a button
LARGE_SONG_HEIGHT = 16 + LARGE_COVER_SIZE + 16
SONG_DURATION_WIDTH = 36                    # of one of more than ten minutes: the hearts are one under the other
LIST_MARGIN = 4                             # over the first song, and under the last one
AVERAGE_SONG_TIME = 240                     # seconds
MAX_TIMED_SONGS = 3000                      # how long they are is read from the disk
GAP = 16
MARGIN = 16
TEXTS_HEIGHT = 6 + 20 + 16
TITLE_HEIGHT = 48
TITLE_MARGIN = 8
GENRE_TITLE_HEIGHT = 56  # with a button at its end: as much under it as over it, once you jump there
TITLE_ACTION_MARGIN = 4  # and the space of the line: what a title does is 12 px from it
TITLE_ACTION_DROP = 3    # and its text rests on the same line as the title and its count
LONG_STEP_KEYS = {Gdk.KEY_Home, Gdk.KEY_KP_Home, Gdk.KEY_End, Gdk.KEY_KP_End,
                  Gdk.KEY_Page_Up, Gdk.KEY_KP_Page_Up, Gdk.KEY_Page_Down, Gdk.KEY_KP_Page_Down}
JUMP_TRIES = 6
JUMP_WAIT_MS = 40
FOCUS_TRIES = 25
JUMP_MARGIN = 12
RING_MARGIN = 5         # around the cover of what is playing
MAX_JUMP_TRIES = 50     # until the list has stopped, 2 seconds at most
SONGS_WAIT_MS = 150    # for the songs of an album, with the page before it still in sight
MAX_READ_ALBUMS = 30
FOUND_WAIT_MS = 350    # without another letter, after what the field itself waits
LISTENED_WAIT_MS = 1000
READING_LINE = 1 / 3
SCROLLED_PLACE_TIME = 0.167  # seconds: scrolling, the piece that says where you are only goes along
LETTER_COLUMNS = 7
MAX_COVERS = 150  # in memory: a few screens
MAX_PICTURES = 300
NUM_READY_COVERS = 40  # read while you are still on your profile: about the first screen
READY_WAIT_MS = 1500   # after your folders are read, while the rest of the program settles
READING_NOTE_MS = 300
ALBUM_COVER_SIZE = 256
ALBUM_ARTIST_SIZE = 40
STACKED_COVER_SIZE = 196
MORE_COLUMNS = 5
MAX_SIDE_ALBUMS = 6
SIDE_COVER_SIZE = 48
SIDE_ALBUMS_WIDTH = 1160  # two columns of 288, and over 500 for the songs between them
PLACE_WIDTH_CHARS = 24
MAX_BUTTON_LETTERS = 18
NUMBER_PATTERN = re.compile(r"\d+")


def get_artist_text(item):
    """Whose it is. A song without tags says at least the folder it's in: with nothing, all of them look the same."""

    if item.is_compilation:
        return VARIOUS

    return item.artist or (item.is_song and os.path.basename(item.folder_path)) or "—"


def count_text(num_items, kind):

    if kind == ALL:
        return ngettext("%(num)s result", "%(num)s results", num_items) % {"num": humanize(num_items)}

    if kind == ALBUMS:
        return ngettext("%(num)s album", "%(num)s albums", num_items) % {"num": humanize(num_items)}

    if kind == ARTISTS:
        return ngettext("%(num)s artist", "%(num)s artists", num_items) % {"num": humanize(num_items)}

    if kind == LISTS:
        return ngettext("%(num)s list", "%(num)s lists", num_items) % {"num": humanize(num_items)}

    return ngettext("%(num)s song", "%(num)s songs", num_items) % {"num": humanize(num_items)}


class Divider(NamedTuple):
    """Where a section starts: its title in a line of its own, over its covers."""

    title: str
    count: str
    kind: str = ""  # of what is under it, when not all of it is there
    genre: str = ""  # that can be played whole
    album: "CollectionItem | None" = None  # whose songs are under it: it says all of it
    tools: str = ""  # LISTS or SONGS: what is done with what is under it, at its end
    is_small: bool = False  # a part of the section over it
    beside: "Divider | None" = None  # the title of the songs next to the only artist


class Place(NamedTuple):
    """Somewhere to jump to: a decade, a genre, a letter, a month."""

    title: str
    row: int
    column: int
    count: str = ""


@dataclass(frozen=True)
class CollectionView:
    """What the list shows, to come back to it. It's the same one wherever the list is."""

    kind: str
    grouping: str
    query: str = ""
    is_reviewing: bool = False
    is_various: bool = False
    has_chosen_kind: bool = field(default=False, compare=False)
    before_search: "tuple | None" = field(default=None, compare=False)
    place: "tuple | None" = field(default=None, compare=False)  # (first item in sight, how far it is from the top)


@dataclass(frozen=True)
class PagePosition:
    """How the page of an album or of an artist was left. It doesn't tell one page from another: they are all equal."""

    value: float = field(default=0, compare=False)
    is_showing_all: bool = field(default=False, compare=False)
    is_showing_related: bool = field(default=False, compare=False)
    is_showing_songs: bool = field(default=None, compare=False)  # of an artist; None: as you chose


def scroll_to_value(scrolled, value, num_tries=JUMP_TRIES):
    """Before the page is painted. If it isn't as long as it was yet, it's tried again a moment later."""

    adjustment = scrolled.get_vadjustment()

    if not value:
        adjustment.set_value(0)
        return

    def go():

        adjustment.set_value(value)

        if num_tries and abs(adjustment.get_value() - value) >= 1 and scrolled.get_mapped():
            GLib.timeout_add(
                JUMP_WAIT_MS, lambda: scroll_to_value(scrolled, value, num_tries - 1) or GLib.SOURCE_REMOVE)

    after_layout(scrolled, go)


class PlaceButton(Gtk.Button):
    """A section in the header. It's chosen by where the list is, not by the click itself."""

    __gtype_name__ = "DigsikahPlaceButton"

    active = GObject.Property(type=bool, default=False)

    def __init__(self, content, title=None, tooltip_text=None):

        super().__init__(child=content, valign=Gtk.Align.CENTER, tooltip_text=tooltip_text)
        self.title = title
        add_css_class(self, "flat")
        add_css_class(self, "sd-collection-place")

    def get_active(self):
        return self.active

    def set_active(self, is_active):

        if is_active != self.active:
            # The bar paints the piece with the look of the chosen button
            set_css_class(self, "sd-current", is_active)
            self.active = is_active


def _new_place_label(title):
    """A long name is cut: it can't make the header, and the page with it, wider than there's room for."""

    label = Gtk.Label(label=title, ellipsize=Pango.EllipsizeMode.END, max_width_chars=PLACE_WIDTH_CHARS)
    full_text_when_cut(label)
    return label


def fit_before_year(text, label, year_label, available):
    """A label that is cut takes all the width there is, and leaves a gap before the year: the text is cut here, and the
    year follows it. available: for both."""

    available -= min(year_label.create_pango_layout(year_label.get_label()).get_pixel_size()[0], available // 2)
    layout = label.create_pango_layout(text)
    label.set_label(text)
    label.set_tooltip_text(None)

    if layout.get_pixel_size()[0] <= available:
        return

    shortest, longest = 0, len(text)

    while shortest < longest:
        length = (shortest + longest + 1) // 2
        layout.set_text(text[:length].rstrip() + "…", -1)

        if layout.get_pixel_size()[0] <= available:
            shortest = length
        else:
            longest = length - 1

    label.set_label(text[:shortest].rstrip() + "…")
    label.set_tooltip_text(text)


class CollectionCell(Gtk.Button):
    """The cover of an album or a song, and what it is. An album opens; a song plays, and says so with a ▶."""

    __gtype_name__ = "DigsikahCollectionCell"

    def __init__(self, cover_size, page, width=None):
        """width: that of its column, outside of the list of the page."""

        self.width = width
        self.song_path = None  # to open the album at one of its songs
        self.shows_playing = True  # not beside its songs: what is playing is said once, in the song
        self.cell = AlbumCell(cover_size)
        super().__init__(child=self.cell, valign=Gtk.Align.START, hexpand=True)
        add_css_class(self, "flat")
        add_css_class(self, "sd-dash-album")
        self.page = page
        self.item = None

        cover = self.cell.cover
        cover.can_shrink = True
        self.cover_box = overlay = Gtk.Overlay()
        self.cell.remove(cover)
        self.cell.prepend(overlay)
        # The gap to the texts goes under the box: inside it, the ▶ would be lower than its margin
        overlay.set_margin_bottom(cover.get_margin_bottom())
        cover.set_margin_bottom(0)
        overlay.set_child(cover)
        self.play_mark = Gtk.Image(icon_name="sd-play-filled-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.END,
                                   can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        add_css_class(self.play_mark, "sd-cover-play")
        overlay.add_overlay(self.play_mark)
        # What is playing is found by them, however fast the page goes by; the button comes back under the pointer
        self.bars = PlayingBars(hexpand=True, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.playing_mark = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END, can_target=False, visible=False)
        add_css_class(self.playing_mark, "sd-cover-playing")
        self.playing_mark.append(self.bars)
        overlay.add_overlay(self.playing_mark)
        self.failed_mark = FailedMark(halign=Gtk.Align.END, valign=Gtk.Align.START)
        add_css_class(self.failed_mark, "sd-cover-failed")
        overlay.add_overlay(self.failed_mark)
        add_css_class(overlay, "sd-cover-box")

        # The artist and the year in one line: a long name is cut, the year never is
        _title_label, artist_label, year_label = self.cell.labels
        line = Gtk.Box()
        self.cell.remove(artist_label)
        self.cell.remove(year_label)
        artist_label.set_hexpand(False)
        artist_label.set_max_width_chars(-1)
        year_label.set_hexpand(False)
        year_label.set_max_width_chars(-1)
        line.append(artist_label)
        line.append(year_label)
        self.cell.append(line)

        for label in self.cell.labels:
            full_text_when_cut(label)

        # The list of your favorites has its heart before the name
        title_label = self.cell.labels[0]
        title_line = Gtk.Box(spacing=4)
        add_css_class(title_line, "sd-cell-title")
        self.heart_mark = Gtk.Image(icon_name="sd-heart-filled-symbolic", pixel_size=14, visible=False)
        self.cell.remove(title_label)
        title_line.append(self.heart_mark)
        title_line.append(title_label)
        self.cell.insert_child_after(title_line, self.cover_box)
        self.text_widgets = (title_line, line)
        self.connect("clicked", lambda *_args: self.page.open_item(self.item, self.song_path))
        add_context_click(self, self._on_menu)

    def set_size(self, size):
        self.cell.cover.set_size(size)

    def point_out(self):
        sdhere.beat(self.cover_box)

    def paint_cover(self, snapshot):
        self.cell.snapshot_child(self.cover_box, snapshot)

    def get_painted_width(self):
        return self.cover_box.get_width()

    def paint_texts(self, snapshot):
        for widget in self.text_widgets:
            self.cell.snapshot_child(widget, snapshot)

    def show_item(self, item, last_line, has_artist=True):

        if item is not self.item:
            sdhere.stop(self.cover_box)

        self.item = item
        # In the list of the compilations, whose they are would be the same under each one
        is_among_compilations = (self.width is None and self.page.is_various and item.is_compilation
                                 and not isinstance(item, PileItem))
        artist = "" if is_among_compilations or not has_artist else self.page.get_item_text(item)
        self.play_mark.set_visible(item.is_song)
        self.heart_mark.set_visible(isinstance(item, ListItem) and item.name == FAVORITES)
        set_css_class(self, "sd-plays", item.is_song)
        self.update_playing()
        self.cell.cover.set_icon_name(
            "sd-music-note-symbolic" if item.is_song
            else get_list_icon(item) if isinstance(item, ListItem) else "sd-fl-album-symbolic")
        # A genre can be cut; a year can't
        self.cell.labels[2].set_ellipsize(
            Pango.EllipsizeMode.END if last_line and not last_line.isdigit() else Pango.EllipsizeMode.NONE)

        ending = f" · {last_line}" if artist and last_line else last_line
        self.cell.show_item(
            AlbumItem(item.key, item, item.title, artist, ending, None),
            self.page.covers, False, False)
        # The abbreviation, in full under the pointer and for a screen reader
        full_name = _("Various artists") if artist == VARIOUS else None
        self.cell.labels[1].set_tooltip_text(full_name)
        set_name(self, ", ".join(filter(None, (
            _("Play “%s”") % item.title if item.is_song else item.title, full_name or artist))))
        self._fit_second_line(artist)

    def _fit_second_line(self, text):
        fit_before_year(text, *self.cell.labels[1:], int((self.width or self.page.cell_width) * get_ui_scale()))

    def update_playing(self):
        """What sounds, in the accent color, and over a song, its button to pause it."""

        if self.item is None:
            return

        is_playing = self.page.get_playing()[1]
        is_open = self.shows_playing and self.page.is_in_player(self.item)
        set_css_class(self, "sd-playing", is_open)
        self.playing_mark.set_visible(is_open)
        self.failed_mark.update(self.page.get_player(), self.item.file_path if self.item.is_song else None)
        self.bars.set_playing(is_open and is_playing)
        self.play_mark.set_from_icon_name(
            "sd-pause-filled-symbolic" if is_open and is_playing else "sd-play-filled-symbolic")

    def _on_menu(self, pos_x, pos_y):
        return self.page.popup_item_menu(self, self.item, pos_x, pos_y)


class ListCell(CollectionCell):
    """One of your lists: its cover and, at its side, its name, in a box as wide as those of the others."""

    __gtype_name__ = "DigsikahListCell"

    def __init__(self, page):

        super().__init__(LIST_COVER_SIZE, page)
        add_css_class(self, "sd-list-cell")
        self.cell.set_orientation(Gtk.Orientation.HORIZONTAL)
        self.cover_box.set_margin_bottom(0)
        self.texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True,
                             margin_start=LIST_TEXT_MARGIN, margin_end=LIST_TEXT_MARGIN)
        add_css_class(self.texts, "sd-list-texts")

        for widget in self.text_widgets:
            self.cell.remove(widget)
            self.texts.append(widget)

        self.cell.append(self.texts)

    def set_size(self, size):
        """Always the same one."""

    def paint_texts(self, snapshot):

        # Its box, with its corners, doesn't go away while the covers under it change their size
        box = Gsk.RoundedRect()
        box.init_from_rect(
            Graphene.Rect().init(0, 0, self.cell.get_width(), self.cell.get_height()), LIST_CORNER_RADIUS)
        snapshot.push_rounded_clip(box)
        snapshot.append_color(self.texts.get_color(), box.bounds)
        snapshot.pop()
        self.cell.snapshot_child(self.texts, snapshot)

    def _fit_second_line(self, text):
        """It has no year that has to be whole."""


def get_list_id(item):
    """None if it isn't one of your lists."""
    return item.name if isinstance(item, ListItem) else None


def get_list_icon(item):
    """Without any cover to show."""
    return "sd-heart-symbolic" if item.name == FAVORITES else "sd-fl-text-bullet-list-symbolic"


class SongCell(SongTile):
    """A song by date or in a search, as those of a list of yours: its cover, its name, whose it is and its album, and
    how long it is. With is_track, it's under the header of its album, that already says most of it: only its
    number."""

    __gtype_name__ = "DigsikahSongCell"

    def __init__(self, page, is_track=False):

        self.cell = Gtk.Box(spacing=8)
        super().__init__(self.cell)
        self.page = page
        self.is_track = is_track
        self.item = None
        self.beside_artist = None  # the sort name of whoever is next to it: it isn't said again
        # Nothing over it: at this size, a ▶ would hide half of what it's recognized by
        self.cover_box = self.cell.cover = Cover(SONG_COVER_SIZE)
        self.cover_box.set_icon_name("sd-music-note-symbolic")
        self.cover_box.set_valign(Gtk.Align.CENTER)
        self.cover_box.set_margin_end(4)  # 12 in all
        self.cover_box.set_visible(not is_track)
        self.number_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        self.number_label.set_size_request(20, -1)
        self.number_label.set_margin_end(4)
        self.number_label.set_visible(is_track)
        self.title_label = full_text_when_cut(new_label(css_classes=("sd-body",)))
        self.artist_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        self.bars = PlayingBars(is_in_line=True, valign=Gtk.Align.BASELINE_CENTER, visible=False)
        add_css_class(self.bars, "sd-playing-bars")
        self.failed_mark = FailedMark()
        # After the title, as in every list
        title_line = self.texts = Gtk.Box(spacing=8)
        title_line.append(self.title_label)

        if is_track:
            # Who else is in it, after a dot
            self.dot_label = new_label("·", css_classes=("sd-t2", "sd-small"), ellipsize=False)
            title_line.append(self.dot_label)
            title_line.append(self.artist_label)
        else:
            self.texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            self.texts.append(title_line)
            self.texts.append(self.artist_label)

        title_line.append(self.bars)
        title_line.append(self.failed_mark)
        self.texts.set_hexpand(True)
        self.duration_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        self.duration_label.set_size_request(SONG_DURATION_WIDTH, -1)
        self.heart = HeartButton(lambda: self.page.lists.toggle_favorite(self.item.file_path))

        if is_track:
            # In the line of the letters, as in the page of an album
            self.heart.set_valign(Gtk.Align.BASELINE_CENTER)
            add_css_class(self.heart, "sd-small")

        for widget in (self.number_label, self.cover_box, self.texts, self.heart, self.duration_label):
            self.cell.append(widget)

        # All the letters of a line stand on the same one: with is_track, those of the whole cell
        stand_on_line(self.cell if is_track else title_line)
        add_css_class(self, "sd-song-cell")
        set_css_class(self, "sd-song-track", is_track)
        add_context_click(self, self._on_menu)
        self.connect("map", self.update_heart)  # it may have changed in another page

    def choose(self):
        self.page.choose_song(self.item.file_path)

    def play(self):
        self.page.play_song(self.item.file_path)

    def update_chosen(self):
        self.set_chosen(self.item is not None and self.item.file_path == self.page.chosen_path)

    def set_size(self, _size):
        """Always the same one."""

    def point_out(self):
        """All of it, and not only its small cover."""
        sdhere.light_up(self)

    def paint_cover(self, snapshot):
        self.cell.snapshot_child(self.cover_box, snapshot)

    def get_painted_width(self):
        return self.cover_box.get_width()

    def paint_texts(self, snapshot):
        self.cell.snapshot_child(self.texts, snapshot)

    def get_covers(self):
        return self.page.get_song_covers()

    def show_item(self, item, last_line=""):

        if item is not self.item:
            sdhere.stop(self)

        self.item = item
        self.title_label.set_label(item.title)
        song = self.page.get_read_song(item.file_path)
        self.duration_label.set_label(format_time(song.duration) if song is not None and song.duration else "")

        if self.is_track:
            artist = " · ".join(filter(None, get_song_artists(item, self.page.get_album_of(item))))
            self.number_label.set_label(str(song.number or "") if song is not None else "")
            self.dot_label.set_visible(bool(artist))
            self.artist_label.set_visible(bool(artist))
        else:
            artist = " · ".join(filter(None, (self.page.get_item_text(item, self.beside_artist), last_line)))
            self.cell.cover.show_album(item.key, item, self.get_covers())

        self.artist_label.set_label(artist)
        set_name(self, ", ".join(filter(None, (item.title, artist))))
        self.update_heart()
        self.update_playing()
        self.update_chosen()

    def update_playing(self):

        if self.item is None:
            return

        file_path, is_playing = self.page.get_playing()
        is_open = file_path == self.item.file_path
        set_css_class(self, "sd-playing", is_open)
        self.bars.set_visible(is_open)
        self.bars.set_playing(is_open and is_playing)
        self.failed_mark.update(self.page.get_player(), self.item.file_path)

    def update_heart(self, *_args):
        if self.item is not None:
            self.heart.set_on(self.page.lists.lists.is_favorite(self.item.file_path))

    def _on_menu(self, pos_x, pos_y):
        self.choose()
        return self.page.popup_item_menu(self, self.item, pos_x, pos_y)


class LargeSongCell(SongCell):
    """One of the few songs that were found, when there's nothing else to see: as the header of an album in the same
    list, with its cover, and a ▶ under its name."""

    __gtype_name__ = "DigsikahLargeSongCell"

    def __init__(self, page):

        super().__init__(page)
        self.cell.set_spacing(16)

        for widget in (self.cover_box, self.heart, self.duration_label):
            self.cell.remove(widget)

        self.cover_box = self.cell.cover = Cover(LARGE_COVER_SIZE)
        self.cover_box.set_icon_name("sd-music-note-symbolic")
        self.cover_box.set_valign(Gtk.Align.CENTER)
        self.cell.prepend(self.cover_box)
        self.title_label.remove_css_class("sd-body")
        add_css_class(self.title_label, "sd-large-strong")
        self.title_label.set_wrap(True)
        self.title_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.title_label.set_natural_wrap_mode(Gtk.NaturalWrapMode.NONE)  # as far as there is room
        self.title_label.set_lines(2)
        add_css_class(self, "sd-song-large")

        # Only for the pointer: with the keyboard, Enter does the same
        self.play_button = AlbumPlayButton(page, self.play, focusable=False, focus_on_click=False)
        add_css_class(self.play_button, "sd-artist-command")
        self.duration_label.set_size_request(-1, -1)
        commands = Gtk.Box(spacing=12, valign=Gtk.Align.END, vexpand=True)

        # The heart comes and goes: at the end, it leaves no gap
        for widget in (self.play_button, self.duration_label, self.heart):
            commands.append(widget)

        self.texts.set_spacing(4)
        self.texts.set_size_request(-1, LARGE_COVER_SIZE)
        self.texts.append(commands)

    def get_covers(self):
        return self.page.covers

    def show_item(self, item, last_line=""):
        self.play_button.album = item
        super().show_item(item, last_line)
        self.title_label.set_label(tie_title(item.title))

    def update_playing(self):

        super().update_playing()

        if self.item is not None:
            self.play_button.update_playing()


class ListTools(Gtk.Box):
    """Next to the title of your lists."""

    __gtype_name__ = "DigsikahListTools"
    tools_name = LISTS

    def __init__(self, page):
        super().__init__(valign=Gtk.Align.CENTER, margin_start=TITLE_ACTION_MARGIN, margin_top=TITLE_ACTION_DROP)
        self.append(page.create_new_list_button())

    def update(self):
        """It's always the same."""


class SongTools(Gtk.Box):
    """Next to the title of the other songs: only they are sorted, and not the lists over them.

    Shuffle is first, as next to the title of a genre."""

    __gtype_name__ = "DigsikahSongTools"
    tools_name = SONGS

    def __init__(self, page):

        super().__init__(
            spacing=8, valign=Gtk.Align.CENTER,
            margin_start=TITLE_ACTION_MARGIN, margin_top=TITLE_ACTION_DROP)
        self.page = page
        self.groupings = ()
        self.is_updating = False
        self.shuffle_button = Gtk.Button(
            child=page.own_profile._icon_and_label(  # pylint: disable=protected-access
                "sd-shuffle-symbolic", _("Shuffle all")),
            valign=Gtk.Align.CENTER)
        self.shuffle_button.connect("clicked", lambda *_args: self.page.shuffle_other_songs())
        self.append(self.shuffle_button)
        self.sort_label = new_label(_("Sort by"), css_classes=("sd-t2",), ellipsize=False)
        self.append(self.sort_label)
        self.dropdown = create_dropdown(valign=Gtk.Align.CENTER)
        self.dropdown.update_property([Gtk.AccessibleProperty.LABEL], [_("Sort by")])
        self.dropdown.connect("notify::selected", self.on_selected)
        self.append(self.dropdown)
        content = Gtk.Box(spacing=8)
        content.append(Gtk.Label(label=_("All genres")))
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic", css_classes=["sd-field-arrow"]))
        self.genres_button = Gtk.Button(child=content, valign=Gtk.Align.CENTER)
        self.genres_button.connect("clicked", lambda *_args: self.page.popup_genres(self.get_parent(), self))
        self.append(self.genres_button)

    def update(self):

        page = self.page
        self.is_updating = True

        if self.groupings != page.groupings:
            self.groupings = page.groupings
            self.dropdown.set_model(Gtk.StringList.new([page.grouping_names[name] for name in self.groupings]))

        if page.grouping in self.groupings:
            self.dropdown.set_selected(self.groupings.index(page.grouping))

        self.is_updating = False
        is_narrow = page.is_narrow()
        self.sort_label.set_visible(not is_narrow)
        self.genres_button.set_visible(page.has_many_genres() and not is_narrow)
        self.shuffle_button.set_visible(len(page.items[SONGS]) > 1)

    def on_selected(self, dropdown, _pspec):

        if self.is_updating or dropdown.get_selected() >= len(self.groupings):
            return

        # The list is made again, and this row with it: not while its own menu is closing
        grouping = self.groupings[dropdown.get_selected()]
        idle_add(lambda: self.page.choose_grouping(grouping) or GLib.SOURCE_REMOVE)


class CollectionRow(Gtk.Box):
    """A row of the list: covers side by side. They are made when it comes into sight:
    a Gtk.ListView has some 200 rows ready, and they would all be read."""

    __gtype_name__ = "DigsikahCollectionRow"

    def __init__(self, page):

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.page = page
        self.index = -1
        self.shape = None     # what the page says: (what they are, columns, size of a cover)
        self.cells = []
        self.grid = None
        self.beside_box = self.beside_grid = None
        self.title_line = self.title_box = self.title_label = self.title_count = None
        self.title_button = self.genre_button = None
        self.main_title = self.beside_title = self.beside_label = self.beside_count = None
        self.shown_kind = self.shown_genre = ""  # what the buttons beside the title are about
        self.title_tools = None
        self.album_header = None
        self.is_outdated = False
        self.is_queued = False
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def bind(self, index):

        self.index = index
        self.is_outdated = True
        margin_top = self.page.get_row_margin(index)
        self.set_size_request(-1, self.page.get_row_height(index) + margin_top)

        if self.get_mapped():
            self._queue_update()

    def _on_map(self, *_args):
        if self.is_outdated:
            self._queue_update()

    def _on_unmap(self, *_args):
        """Out of sight, it lets go of its images: they come back from those the loader remembers."""

        if (self.cells or self.album_header is not None) and not self.is_outdated:
            self.is_outdated = True

            if self.album_header is not None:
                self.album_header.cover.clear()

            for cell in self.cells:
                cell.cell.cover.clear()

    def _queue_update(self):
        """A moment later, and only if it's still in sight: when the list is made again, GTK first maps many more rows
        than fit."""

        if self.is_queued or self.page.is_out_of_sight(self.index):
            return

        self.is_queued = True

        def update():
            self.is_queued = False

            if self.is_outdated and self.get_mapped():
                self._update()

            return GLib.SOURCE_REMOVE

        GLib.idle_add(update, priority=GLib.PRIORITY_HIGH_IDLE + 15)

    def update_now(self):
        if self.is_outdated:
            self._update()

    def _update(self):

        if self.index >= len(self.page.rows):
            return

        self.is_outdated = False
        self._show_covers(self.page.rows[self.index])

    def _set_shape(self, shape):
        """Its covers are used again in another size: they take longer to make than all the rest."""

        old_kind = self.shape[0] if self.shape is not None else None
        self.shape = shape
        kind, num_columns, cover_size = shape

        if self.grid is None:
            self.grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, margin_start=MARGIN, margin_end=MARGIN)
            self.append(self.grid)

        if kind != old_kind:
            self._drop_cells(0)

        self._drop_cells(num_columns)

        # The rows of songs light up from edge to edge, as in every list
        margin = 0 if kind in {SONGS, TRACKS, LARGE_SONGS} else MARGIN
        self.grid.set_margin_start(margin)
        self.grid.set_margin_end(margin)

        for cell in self.cells:
            cell.set_size(cover_size)

        if kind == BESIDE:
            self._set_beside(num_columns, cover_size)
            return

        # The boxes of your lists are closer to each other than the covers
        self.grid.set_column_spacing(LIST_GAP if kind == LISTS else GAP)

        for column in range(len(self.cells), num_columns):
            cell = self.page.create_cell(kind, cover_size)
            self.cells.append(cell)
            self.grid.attach(cell, column, 0, 1, 1)

    def _set_beside(self, num_cells, cover_size):
        """The first cell is the artist, and the others their songs: down a column, and then the next one."""

        if self.beside_box is None:
            self.beside_box = Gtk.Box()
            self.beside_grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, hexpand=True,
                                        valign=Gtk.Align.START)
            self.beside_box.append(self.beside_grid)
            self.append(self.beside_box)

            for column in range(MAX_SONG_COLUMNS):
                # All the columns, or a few songs would have wider ones
                self.beside_grid.attach(Gtk.Box(), column, MAX_BESIDE_ROWS, 1, 1)

        for index in range(len(self.cells), num_cells):
            if index:
                cell = self.page.create_cell(SONGS, 0)
                self.beside_grid.attach(cell, *divmod(index - 1, MAX_BESIDE_ROWS), 1, 1)
            else:
                cell = self.page.create_cell("found-artists", cover_size)
                cell.set_margin_start(MARGIN)
                cell.set_margin_top(FOUND_ALBUM_MARGIN)
                cell.set_hexpand(False)
                self.beside_box.prepend(cell)

            self.cells.append(cell)

    def _fit_beside(self):

        for column in range(MAX_SONG_COLUMNS):
            self.beside_grid.get_child_at(column, MAX_BESIDE_ROWS).set_visible(
                column < self.page.num_beside_columns)

        cover_size = self.page.cover_size
        self.cells[0].set_size_request(cover_size, -1)
        self.cells[0].set_margin_end(max(0, self.page.get_beside_start() - MARGIN - cover_size))

    def _fit_lists(self):
        """As wide as the longest text; in more than one row, they get to the edge of the box."""

        width = self.page.get_list_width() if self.shape[0] == LISTS else -1
        self.grid.set_halign(Gtk.Align.FILL if width == -1 else Gtk.Align.START)

        for cell in self.cells if self.shape[0] == LISTS else ():
            cell.set_size_request(width, -1)

    def _drop_cells(self, num_left):

        while len(self.cells) > num_left:
            cell = self.cells.pop()
            cell.get_parent().remove(cell)
            release_page(cell)

    def _show_line(self, is_shown):
        """Over the title of a section."""

        if self.title_line is None and is_shown:
            self.title_line = Gtk.Separator(margin_start=MARGIN, margin_end=MARGIN)
            add_css_class(self.title_line, "sd-collection-line")
            self.prepend(self.title_line)

        if self.title_line is not None:
            self.title_line.set_visible(is_shown)
            self.title_line.set_margin_top(self.page.get_line_margin())
            is_over_album = is_shown and self.page.rows[self.index][0].album is not None
            self.title_line.set_margin_bottom(0 if is_over_album else FOUND_LINE_MARGIN)

    def _show_album_header(self, divider):

        if self.album_header is None:
            self.album_header = AlbumHeader(
                self.page, lambda: self.page.play_whole_album(self.album_header.album))
            self.append(self.album_header)

        self.album_header.show_album(divider.album, self.page.get_header_details(divider.album))

    def _show_title(self, divider):

        if self.title_box is None:
            self.title_box = Gtk.Box(spacing=8, margin_start=MARGIN, margin_end=MARGIN, vexpand=True)
            self.title_label = new_label(css_classes=("sd-large-strong",))
            self.title_label.set_valign(Gtk.Align.BASELINE)
            self.title_count = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)
            self.title_count.set_valign(Gtk.Align.BASELINE)
            self.main_title = Gtk.Box(spacing=8)
            self.main_title.append(self.title_label)
            self.main_title.append(self.title_count)
            self.title_box.append(self.main_title)
            # What each title does is next to it: at the other end of the row, nothing said what it was about
            self.title_button = Gtk.Button(label=_("Show everything"), valign=Gtk.Align.CENTER,
                                           margin_start=TITLE_ACTION_MARGIN, margin_top=TITLE_ACTION_DROP)
            self.title_button.connect("clicked", lambda *_args: self.page.show_kind(self.shown_kind))
            self.title_box.append(self.title_button)
            self.genre_button = Gtk.Button(child=self.page.own_profile._icon_and_label(
                "sd-shuffle-symbolic", _("Shuffle")), valign=Gtk.Align.CENTER,
                margin_start=TITLE_ACTION_MARGIN, margin_top=TITLE_ACTION_DROP)
            self.genre_button.connect("clicked", lambda *_args: self.page.shuffle_genre(self.shown_genre))
            self.title_box.append(self.genre_button)
            add_context_click(self.title_label, lambda pos_x, pos_y: self.page.popup_genre_menu(
                self.title_label, self.shown_genre, pos_x, pos_y))
            self.append(self.title_box)

        self._show_tools(divider.tools)
        self.title_label.set_label(divider.title)
        set_css_class(self.title_label, "sd-large-strong", not divider.is_small)
        set_css_class(self.title_label, "sd-body-strong", divider.is_small)
        self.title_count.set_label(divider.count)
        # Without any list, what they are for, as far as it fits
        self.title_count.set_ellipsize(Pango.EllipsizeMode.END if divider.tools == LISTS else Pango.EllipsizeMode.NONE)
        self._show_beside_title(divider.beside)
        self.shown_kind = divider.beside.kind if divider.beside is not None else divider.kind
        self.shown_genre = divider.genre
        self.title_button.set_visible(bool(self.shown_kind))
        self.genre_button.set_visible(bool(divider.genre))
        self.title_box.set_margin_top(TITLE_MARGIN + self.page.get_row_margin(self.index))

        for label in filter(None, (self.title_label, self.title_count, self.beside_label, self.beside_count)):
            # Its capitals at the height of those of the button
            label.set_margin_bottom(
                4 if divider.genre or self.page.families or self.page.row_kinds is not None else 0)

        self.title_box.set_margin_bottom(MARGIN if divider.genre or divider.tools else TITLE_MARGIN)

    def _show_tools(self, name):

        if self.title_tools is not None and self.title_tools.tools_name != name:
            self.title_box.remove(self.title_tools)
            release_page(self.title_tools)
            self.title_tools = None

        if name and self.title_tools is None:
            self.title_tools = ListTools(self.page) if name == LISTS else SongTools(self.page)
            self.title_box.append(self.title_tools)

        if self.title_tools is not None:
            self.title_tools.update()

    def _show_beside_title(self, divider):
        """Over the songs next to the only artist, in the line of theirs."""

        if self.beside_title is None and divider is not None:
            self.beside_title = Gtk.Box(spacing=8)
            self.beside_label = new_label(css_classes=("sd-large-strong",), ellipsize=False)
            self.beside_count = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)

            for label in (self.beside_label, self.beside_count):
                label.set_valign(Gtk.Align.BASELINE)
                self.beside_title.append(label)

            self.title_box.insert_child_after(self.beside_title, self.main_title)

        # Where the covers of the songs start, without the space between the two titles
        self.main_title.set_size_request(
            self.page.get_beside_start() - self.title_box.get_spacing() if divider is not None else -1, -1)

        if self.beside_title is not None:
            self.beside_title.set_visible(divider is not None)

        if divider is not None:
            self.beside_label.set_label(divider.title)
            self.beside_count.set_label(divider.count)

    def paint_titles(self, snapshot, view):

        success, point = self.compute_point(view, Graphene.Point())

        for widget in (self.title_line, self.title_box, self.album_header):
            if success and widget is not None and widget.get_visible():
                snapshot.save()
                snapshot.translate(point)
                self.snapshot_child(widget, snapshot)
                snapshot.restore()

    def _show_covers(self, items):

        is_title = isinstance(items[0], Divider)
        is_album = is_title and items[0].album is not None
        self._show_line(is_title and self.page.has_line(self.index))

        if is_album:
            self._show_album_header(items[0])
        elif is_title:
            self._show_title(items[0])

        if self.title_box is not None:
            self.title_box.set_visible(is_title and not is_album)

        if self.album_header is not None:
            self.album_header.set_visible(is_album)

        is_beside = not is_title and self.page.is_beside_row(self.index)

        if self.grid is not None:
            self.grid.set_visible(not is_title and not is_beside)

        if self.beside_box is not None:
            self.beside_box.set_visible(is_beside)

        if is_title:
            return

        shape = self.page.get_row_shape(self.index)

        if self.shape != shape:
            self._set_shape(shape)
            self.grid.set_visible(not is_beside)

        if is_beside:
            self._fit_beside()
        else:
            self._fit_lists()

        self.grid.set_margin_top(self.page.get_row_margin(self.index))

        for column, cell in enumerate(self.cells):
            has_item = column < len(items)
            # Its place stays, so that the covers of a short row don't get larger
            cell.set_child_visible(has_item)
            cell.set_opacity(1 if has_item else 0)
            cell.set_can_target(has_item)
            cell.set_focusable(has_item)

            if has_item:
                if isinstance(cell, SongCell):
                    cell.beside_artist = items[0].sort_name if is_beside else None
                    set_css_class(cell, "sd-in-columns", is_beside or shape[1] > 1)
                    set_css_class(cell, "sd-lined", (column - 1) % MAX_BESIDE_ROWS > 0 if is_beside
                                  else self.page.is_under_song(self.index))

                cell.show_item(items[column], self.page.get_item_note(items[column]))
            else:
                cell.cell.cover.clear()


class CollectionPage:
    """Everything you share: the albums and the loose songs by their covers, by years, genres or as they came, and the
    artists by their pictures."""

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.covers = CoverLoader(max_covers=MAX_COVERS)
        self.sharp_covers = {}  # size in pixels: the CoverLoader of the large ones
        self.pictures = CoverLoader(max_covers=MAX_PICTURES)  # of the artists
        self.song_covers = None      # small
        self.items = {kind: [] for kind in KINDS}
        self._album_songs = (None, [])  # (albums, their songs), for the search
        self._albums_by_path = (None, {})
        self._songs_by_path = (None, None, {})
        self.found_songs = []        # by a search, in their order: more than the ones in sight
        self.row_kinds = None        # what is in each row, when there are a few of each
        self.is_song_list = False    # the loose songs one by one, not in piles
        self.has_covers = True       # that can be larger or smaller
        self._piles = (None, None, [])  # (songs, grouping, their piles)
        self._timed_paths = frozenset()  # the songs whose durations are being read
        self._durations = {}         # path: seconds, or None
        self._read_songs = {}        # path: AlbumSong
        self.lists = ListActions(self)
        self.kind = ALBUMS
        self.query = ""
        self._words = (None, None)   # (the albums, {word: (how it's written, how many have it)}), for a suggestion
        self._kind_places = {}       # where each tab was left: (its order, the first cover in sight, how far it was)
        self._is_kind_new = False    # this click has just changed the tab
        self._kind_before_listened = ALBUMS
        self._next_kind = None       # the tab chosen, while its piece gets there and before its page is made
        self._before_search = None   # what the list showed, and where, before you wrote in the field
        self.genre_albums = {}       # {genre: its albums}, where they can be played whole
        self.rows = []
        self.places = []
        self.genres = []         # [Genre], for the panel with all of them
        self.place_buttons = []
        self.jumped_place = None  # it stays marked while it's where the jump left it
        self.shown_place = None
        self.num_shown = 0
        self.small_genres = set()  # inside of "Other genres"
        self.families = []         # the order of the sections by genres, when each one is of a few alike
        self.num_columns = 6
        self.num_small_columns = 4
        self.num_list_columns = 1
        self.list_width = LIST_COVER_SIZE + 2 * LIST_TEXT_MARGIN + MAX_LIST_TEXT_WIDTH
        self.num_shown_lists = 0
        self._list_labels = None     # to know how wide the texts of the lists are
        self.num_song_columns = 1
        self.num_beside_columns = 0     # of songs next to the only artist found, if they fit
        self.track_paths = frozenset()  # of the songs that are under the header of their album
        self.found_columns = None  # of a few songs, that need less than the rest
        self.first_small_row = None  # from there on, the artists you only have a few songs by
        self.cover_size = self.cell_width = COVER_SIZES["large"]
        self.album = None         # the one that is open
        self.artist = None        # and the artist
        self.song_artists = {}    # path: artist, of every song
        self.song_titles = {}     # path: what its tag says
        # Where Back goes from one to another: [("album", CollectionItem, position) or ("artist", name, position)]
        self.trail = []
        self.awaited_position = None  # of the album or the artist that you come back to
        self._awaited_view = None     # of the list, for when it's in sight again
        self._left_place = None       # where the list was the last time that it was in sight
        self.is_album_from_profile = False
        self.has_chosen_kind = False
        self.is_reviewing = False    # in the place of the list, the pictures added without you
        self.num_unseen = 0          # of those
        self.is_various = False      # only the compilations, among the albums
        self.place_without_various = None  # (where you were, where the list left you), if there were none there
        self.filler = sdartistauto.PictureFiller(
            own_profile.get_collection, self._update_filling, self.on_picture_added, self.on_filled)
        self.jump_timer_id = 0
        self._pointing_timer_id = 0  # on the way to what you asked for, to point at it
        self._pointed_item = None
        self._num_jumps = 0
        self._ready_timer_id = 0     # until it's time to read what you have, before you ask for it
        self.is_place_queued = False
        self.is_listening = False
        self._listened_timer_id = 0
        self.chosen_path = None      # the loose song that a click chose
        self._playing_artist = (None, None)  # (path, sort_name)
        self.is_reading = False   # the tags, for the first time
        self._read_albums = None  # those of the last time that the collection was read
        self._shown = None        # what the list shows, to leave it as it was when you come back from an album
        self._setting = False
        self._awaited_path = None    # what to go to, once the tags are read
        self._note_timer = None
        self._is_resizing = False
        self._num_resizes = 0
        self._held_place = None  # the cover that stays where it is, until the change of size is over
        self._num_fills = 0
        self._num_first_rows = None  # until the new rows are painted, only the ones that will be in sight are filled

        options = config.sections["souldigger"]
        self.music_grouping = options["collection_grouping"] if options["collection_grouping"] in GROUPINGS else YEARS
        self.artist_order = options["collection_artists"] if options["collection_artists"] in ARTIST_ORDERS else NAME
        self.covers_name = options["collection_covers"] if options["collection_covers"] in COVER_SIZES else "large"

        self.genre_panel = GenrePanel(self.pictures, self.on_genre_chosen, self.popup_genre_menu)
        self.manage_link = own_profile.create_link(_("Manage the files in Shared folders"), own_profile.show_shares)
        self.manage_link.set_valign(Gtk.Align.CENTER)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, vexpand=True, hexpand=True)
        self.bar = self._build_bar()
        content.append(self.bar)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        add_css_class(self.card, "sd-card")
        add_css_class(self.card, "sd-dash-box")
        self._build_list()
        content.append(self.card)
        # In the place of the list, when there's only one thing to show
        self.found_page = FoundPage(self)
        self.found_page.widget.set_visible(False)
        content.append(self.found_page.widget)
        self.listened_page = ListenedPage(self)
        content.append(self.listened_page.widget)
        self._found_timer_id = 0
        self._found_ahead = (None, None, None)  # (query, albums, what was found), until it's shown
        self.adaptive = AdaptiveWidth(content, 480, self.on_width)
        self.adaptive.set_vexpand(True)
        self.widget = Clamp(self.adaptive, own_profile.WIDE_CONTENT_WIDTH)
        self.add_actions(self.widget)

        self.has_played = False
        self._played_list = (None, ())  # (id of the list you put to play last, its songs in the order they play)
        self.played_songs = PlayedSongs(get_database, self.lists.lists.find_song)
        self.album_page = AlbumPage(self)
        self.artist_page = ArtistPage(self)
        self.add_actions(self.album_page.widget)
        self.add_actions(self.artist_page.widget)
        self.artist_page.create_actions(self.widget)
        self._set_kind(self.kind)
        events.connect("shares-ready", self.on_shares_ready)

    @property
    def grouping(self):
        """What the list is sorted by: one for the artists, and one for the albums and the songs."""
        return self.artist_order if self.kind == ARTISTS else self.music_grouping

    @grouping.setter
    def grouping(self, grouping):

        options = config.sections["souldigger"]

        if self.kind == ARTISTS:
            self.artist_order = options["collection_artists"] = grouping
        else:
            self.music_grouping = options["collection_grouping"] = grouping

        config.write_configuration()

    # What is above the list #

    def _build_bar(self):

        self.kind_box = SelectorBar(valign=Gtk.Align.CENTER, halign=Gtk.Align.START)
        add_css_class(self.kind_box, "sd-segmented")
        self.kind_buttons = {}
        self.kind_counts = {}

        for kind, text in ((ALL, _("All")), (ALBUMS, _("Albums")), (ARTISTS, _("Artists")), (SONGS, _("Songs"))):
            label = Gtk.Box(spacing=8)
            label.append(Gtk.Label(label=text))
            self.kind_counts[kind] = new_label(css_classes=("sd-t2",), ellipsize=False)
            self.kind_counts[kind].set_visible(False)
            label.append(self.kind_counts[kind])
            button = Gtk.ToggleButton(
                child=label, group=self.kind_buttons.get(ALL), active=kind == self.kind,
                visible=kind != ALL)
            set_name(button, text)
            self.kind_buttons[kind] = button
            self.kind_box.append(button)
            button.connect("notify::active", self.on_kind_toggled, kind)
            button.connect("clicked", self.on_kind_clicked)

        # The number beside it: how much there is of what is in sight, if the box doesn't say it
        self.grouping_names = {YEARS: _("Years"), NAME: _("Name"), GENRES: _("Genres"), RECENT: _("Recent"),
                               PLAYED: _("Most listened to")}
        self.groupings = ()  # those of the drop-down now
        self.grouping_dropdown = create_dropdown(valign=Gtk.Align.CENTER)
        self.grouping_dropdown.update_property([Gtk.AccessibleProperty.LABEL], [_("Sort by")])
        self.grouping_dropdown.connect("notify::selected", self.on_grouping_selected)
        self.total_label = new_label(css_classes=("sd-t2",), ellipsize=False)
        self.total_label.set_visible(False)
        self.total_label.set_margin_start(4)  # 12 in all

        self.size_box = SelectorBar(valign=Gtk.Align.CENTER)
        add_css_class(self.size_box, "sd-segmented")
        add_css_class(self.size_box, "sd-collection-sizes")
        group_button = None

        for name, icon_name, text in (("large", "sd-fl-grid-symbolic", _("Large covers")),
                                      ("small", "sd-grid-small-symbolic", _("Small covers"))):
            button = Gtk.ToggleButton(icon_name=icon_name, tooltip_text=text, group=group_button,
                                      active=name == self.covers_name)
            group_button = group_button or button
            self.size_box.append(button)
            button.connect("notify::active", self.on_covers_toggled, name)

        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Search your collection"), valign=Gtk.Align.CENTER)
        add_css_class(self.search_entry, "sd-panel-search")
        # Wider if what it says doesn't fit in some language. 32: the magnifying glass and the margins
        text_width = self.search_entry.create_pango_layout(self.search_entry.get_placeholder_text()).get_pixel_size()[0]
        self.search_entry.set_size_request(max(200, math.ceil(text_width / get_ui_scale()) + 36), -1)
        self.search_entry.connect("search-changed", self.on_search_changed)
        # As in Settings and Shared folders: on to what was found. Before the field, that would leave the page alone
        self.search_entry.connect("activate", lambda *_args: self.focus_found())
        search_keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        search_keys.connect("key-pressed", lambda _controller, keyval, _keycode, _state: (
            keyval in {Gdk.KEY_Down, Gdk.KEY_KP_Down} and self.focus_found()))
        self.search_entry.add_controller(search_keys)

        self.choices_box = Gtk.Box(spacing=24, hexpand=True)
        self.choices_box.append(self.kind_box)
        # What it's for: without it, the two look like one choice
        sort_box = Gtk.Box(spacing=8)
        sort_box.append(new_label(_("Sort by"), css_classes=("sd-t2",), ellipsize=False))
        sort_box.append(self.grouping_dropdown)
        sort_box.append(self.total_label)
        self.choices_box.append(sort_box)
        self.sort_box = sort_box
        self.period_dropdown = create_dropdown(
            [label for _period, label in self.own_profile.get_periods()], valign=Gtk.Align.CENTER,
            get_details=self.own_profile.get_period_days)
        self.period_dropdown.set_selected(len(self.own_profile.get_periods()) - 1)
        self.period_dropdown.update_property([Gtk.AccessibleProperty.LABEL], [_("Period")])
        self.period_dropdown.connect("notify::selected", lambda dropdown, _pspec: self.choose_listened_period(
            self.own_profile.get_periods()[dropdown.get_selected()][0]))
        self.listened_label = new_label(css_classes=("sd-t2",), ellipsize=False)
        self.listened_label.set_margin_start(4)  # 12 in all
        self.listened_box = Gtk.Box(spacing=8, visible=False)
        self.listened_box.append(self.period_dropdown)
        self.listened_box.append(self.listened_label)
        self.choices_box.append(self.listened_box)
        self.pictures_button = Gtk.Button(
            icon_name="sd-image-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Pictures of artists"))
        set_name(self.pictures_button, _("Pictures of artists"))
        self.pictures_button.connect("clicked", self.on_pictures)

        self.filling_box = Gtk.Box(spacing=8, visible=False)
        self.filling_spinner = Spinner(css_class="sd-inline-spinner", valign=Gtk.Align.CENTER)
        self.filling_box.append(self.filling_spinner)
        self.filling_label = new_label(css_classes=("sd-t2",), ellipsize=False)
        self.filling_box.append(self.filling_label)
        stop_button = Gtk.Button(label=_("Stop"), valign=Gtk.Align.CENTER, margin_start=4)
        stop_button.connect("clicked", lambda *_args: self.filler.stop())
        self.filling_box.append(stop_button)

        # It isn't something that you have, as the tabs are, but what you've done with it
        self.listened_button = Gtk.ToggleButton(
            child=self.own_profile._icon_and_label(  # pylint: disable=protected-access
                "sd-headphones-symbolic", _("Listened to")),
            valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.listened_button, "sd-quiet-toggle")
        self.listened_button.connect("notify::active", self.on_listened_toggled)

        self.tools_box = Gtk.Box(spacing=8)
        self.tools_box.append(self.filling_box)
        self.tools_box.append(self.pictures_button)
        self.tools_box.append(self.size_box)
        self.tools_box.append(self.listened_button)
        self.tools_box.append(self.search_entry)
        bar = Gtk.Box(spacing=8)
        add_css_class(bar, "sd-own-profile-selectors")
        bar.append(self.choices_box)
        bar.append(self.tools_box)
        return bar

    def _build_list(self):

        # Where you are, always in sight, and the way to somewhere else
        self.header = Gtk.Box(spacing=4)
        add_css_class(self.header, "sd-collection-header")
        self.count_label = new_label(css_classes=("sd-body-strong",))
        self.places_box = SelectorBar(spacing=4, hexpand=True)
        content = Gtk.Box(spacing=8)
        self.more_label = _new_place_label(_("More"))
        self.more_label.set_xalign(1)  # next to its arrow, also with the room for the semibold
        content.append(self.more_label)
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic", css_classes=["sd-field-arrow"]))
        self.more_button = PlaceButton(content)
        self.more_button.connect("clicked", self.on_show_places)
        count_line = Gtk.Box()
        count_line.append(self.count_label)
        stand_on_line(count_line)
        self.count_label.bind_property("visible", count_line, "visible", GObject.BindingFlags.SYNC_CREATE)
        self.header.append(count_line)
        self.places_box.append(self.more_button)
        self.header.append(self.places_box)
        # With any order: the ones of House, or of the nineties
        self.various_box = Gtk.Box(spacing=8, visible=False)
        self.various_box.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, margin_top=12, margin_bottom=12))
        various_content = Gtk.Box(spacing=8)
        various_content.append(Gtk.Label(label=VARIOUS))
        self.various_count = new_label(css_classes=("sd-t2",), ellipsize=False)
        various_content.append(self.various_count)
        self.various_button = Gtk.ToggleButton(child=various_content, valign=Gtk.Align.CENTER,
                                               tooltip_text=_("Various artists"))
        set_name(self.various_button, _("Various artists"))
        add_css_class(self.various_button, "flat")
        add_css_class(self.various_button, "sd-collection-place")
        self.various_button.connect("notify::active", self.on_various_toggled)
        self.various_box.append(self.various_button)
        self.header.append(self.various_box)
        self.card.append(self.header)
        self.review = PictureReview(self, self.on_change_pictures, lambda: self._set_reviewing(False))
        self.card.append(self.review.widget)

        self.model = Gtk.StringList()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup_row)
        factory.connect("bind", lambda _factory, list_item: list_item.get_child().bind(list_item.get_position()))
        factory.connect("teardown", self._tear_down_row)
        self.view = Gtk.ListView(model=Gtk.NoSelection(model=self.model), factory=factory)
        add_css_class(self.view, "sd-collection-list")
        set_name(self.view, _("Your collection"))
        self.scrolled = Gtk.ScrolledWindow(child=self.view, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        add_unselect_on_empty_click(self.scrolled, self, is_grid=True)
        self.scrolled.get_vadjustment().connect("value-changed", self._queue_place_update)
        self.motion = GridMotion(self.scrolled)
        self.jump_motion = JumpMotion(self.scrolled)
        self.list_box = Gtk.Overlay(child=self.scrolled, vexpand=True)
        self.list_box.add_overlay(self.motion)
        self.list_box.add_overlay(self.jump_motion)
        self.card.append(self.list_box)

        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                          propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self.on_wheel)
        self.scrolled.add_controller(wheel)

        arrows = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        arrows.connect("key-pressed", self.on_key_pressed)
        self.view.add_controller(arrows)
        self.letters = None
        self.view.connect("realize", self._on_realize)

        # What takes the place of the list: nothing shared, nothing found, or still reading
        self.state_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.card.append(self.state_box)

    def create_new_list_button(self):

        button = Gtk.Button(
            child=self.own_profile._icon_and_label(  # pylint: disable=protected-access
                "sd-add-symbolic", _("New list")),
            valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda *_args: self.lists.create())
        return button

    def _setup_row(self, _factory, list_item):
        list_item.set_activatable(False)
        list_item.set_focusable(False)
        list_item.sd_row = CollectionRow(self)
        list_item.set_child(list_item.sd_row)

    @staticmethod
    def _tear_down_row(_factory, list_item):
        """Its cells know themselves, for their clicks and menus: left alone, none would ever be freed. By now, GTK has
        already taken the row out of the item."""

        release_page(list_item.sd_row)
        list_item.sd_row = None

    def on_width(self, width):

        self._fit_bar(width)
        self.listened_page.on_width(width)

        if self.kind == LISTENED:
            # The list is made again when it's back
            self._fit_covers(width)
            return GLib.SOURCE_REMOVE

        if self.own_profile.page_id != "collection":
            self._fit_covers(width)

        elif self._fit_covers(width):
            is_shown = self._shown is not None and self.list_box.get_mapped()
            place = self._get_held_place() if is_shown else None
            self.fill()

            if is_shown and self._shown is not None:
                self._put_in_place(*place)

            # In this same frame, or the page would show without covers for a moment
            after_layout(self.view, self._fill_first_rows)

        elif self._shown is not None:
            # As many covers as before, but maybe not as many places to jump to
            self._build_places()
            self._show_place(self._get_place_in_sight() or self.shown_place)

        return GLib.SOURCE_REMOVE

    def _get_width(self):
        """Never opened yet, it's going to be as wide as the page you come from lets it: with another width, all the
        rows would be made twice."""

        return self.adaptive.width or min(
            self.own_profile.stack.get_width(), round(self.own_profile.WIDE_CONTENT_WIDTH * get_ui_scale()))

    def is_narrow(self):
        return self._get_width() / get_ui_scale() < self.own_profile.STACKED_WIDTH

    def _fit_bar(self, width):
        """In a narrow window, the search under the choices; narrower still, the choices one over the other."""

        def get_width(widget):
            return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1]

        # Better the short text than the title cut
        is_narrow = width / get_ui_scale() < self.own_profile.STACKED_WIDTH
        self.manage_link.get_child().get_first_child().set_label(
            _("Shared folders") if is_narrow else _("Manage the files in Shared folders"))

        spacing = 8 * get_ui_scale()
        choices_width = (get_width(self.kind_box) + get_width(self.sort_box) + get_width(self.listened_box)
                         + 24 * get_ui_scale())
        is_wide = choices_width + get_width(self.tools_box) + spacing <= width
        self.bar.set_orientation(Gtk.Orientation.HORIZONTAL if is_wide else Gtk.Orientation.VERTICAL)
        self.choices_box.set_orientation(
            Gtk.Orientation.HORIZONTAL if choices_width <= width else Gtk.Orientation.VERTICAL)
        self.choices_box.set_spacing(24 if choices_width <= width else 8)

    def _fit_covers(self, width):

        width = width / get_ui_scale() - 2 - 2 * MARGIN
        sizes = ARTIST_SIZES if self.kind == ARTISTS else COVER_SIZES
        # A few of each: the songs have to be in sight too
        size = sizes["small" if self.kind == ALL else self.covers_name]
        num_columns = max(2, round((width + GAP) / (size + GAP)))
        self.num_small_columns = max(1, int((width + GAP) / (SMALL_WIDTH + GAP)))
        old_columns = self.num_song_columns, self.num_beside_columns, self.num_list_columns
        self.cell_width = (width - GAP * (num_columns - 1)) / num_columns
        fitted = (num_columns, int(self.cell_width))
        is_changed = fitted != (self.num_columns, self.cover_size)
        self.num_columns, self.cover_size = fitted
        list_width = width + 2 * MARGIN
        # Their names and how long they are shouldn't be far from each other
        self.num_song_columns = max(1, min(MAX_SONG_COLUMNS, int(list_width // MIN_SONG_WIDTH)))
        self.num_beside_columns = min(
            MAX_SONG_COLUMNS, int((list_width - self.get_beside_start()) // MIN_BESIDE_WIDTH))
        self._fit_list_columns()
        return is_changed or old_columns != (self.num_song_columns, self.num_beside_columns, self.num_list_columns)

    def _fit_list_columns(self):
        width = (self.cell_width + GAP) * self.num_columns - GAP
        self.num_list_columns = max(1, int((width + LIST_GAP) / (self.list_width + LIST_GAP)))

    def _fit_lists(self, lists):
        """All of them as wide as the longest of their names, or of what is said under them."""

        if self._list_labels is None:
            self._list_labels = [new_label(css_classes=("sd-body",), ellipsize=False),
                                 new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)]

        def get_width(label, text):
            label.set_label(text)
            return label.measure(Gtk.Orientation.HORIZONTAL, -1)[1] / get_ui_scale()

        name_label, text_label = self._list_labels
        text_width = 0

        for item in lists:
            heart_width = LIST_HEART_WIDTH if item.name == FAVORITES else 0
            text_width = max(text_width, get_width(name_label, item.title) + heart_width,
                             get_width(text_label, self.get_item_text(item, has_room=True)))

        # In steps of 8: a list with one minute more doesn't move the others
        text_width = min(MAX_LIST_TEXT_WIDTH, math.ceil((text_width + 1) / 8) * 8)
        self.list_width = LIST_COVER_SIZE + 2 * LIST_TEXT_MARGIN + text_width
        self.num_shown_lists = len(lists)
        self._fit_list_columns()

    def get_list_width(self):
        """-1 if they share all the width there is."""
        return -1 if self.num_shown_lists > self.num_list_columns else self.list_width

    def get_beside_start(self):
        """Where the songs next to the only artist start: under the left of a cover."""
        return round(BESIDE_COLUMNS * (self.cell_width + GAP))

    # What it shows #

    def reset(self):
        """Opened from your profile: from the top, without the search of the last time."""

        if self.kind == ALL:
            self._set_kind(self._before_search[0] if self._before_search is not None else ALBUMS)

        self.query = ""
        self.is_reviewing = False
        self.is_various = False
        self._before_search = None
        self._kind_places = {}
        self._awaited_view = None
        self._left_place = None
        self._set_search_text("")
        self._go_to_top()

    def _go_to_top(self):
        """With the rows it has, if they are still the right ones: to make them again takes longer than all the rest of
        opening the page."""

        self._held_place = None
        self._stop_jump()
        self.jump_motion.finish()
        self.motion.finish()
        self.jumped_place = None
        self.scrolled.get_vadjustment().set_value(0)
        self.listened_page.scroll_to_top()

        if self._shown is not None and self.places:
            self._show_place(self.places[0])

    def go_to_top(self):
        """The list as it is, from its top. False if it's there already, or on its way."""

        self._open_next_kind()

        if self.jump_motion.is_held:
            return False

        if self.kind == LISTENED:
            is_down = self.listened_page.get_value() >= 1
            self.listened_page.scroll_to_top()
            return is_down

        if self.scrolled.get_vadjustment().get_value() < 1:
            return False

        self._go_to_row(0, self.places[0] if self.places else None)
        return True

    def go_to_first_kind(self):
        """The tab where the collection starts, without a search. False if it's there already."""

        if self.jump_motion.is_held:
            # A double click: still on its way to the top
            return False

        has_only_songs = self.items[SONGS] and not self.items[ALBUMS]
        kind = SONGS if has_only_songs else ALBUMS

        if self.kind == kind and not (self.query or self.is_reviewing or self.is_various):
            return False

        self.go_to_kind(kind)
        return True

    def get_view_label(self, view):
        """For the back button, with the list in sight. None if it's the same one, further down."""

        if view.query and view.query != self.query:
            return f"“{view.query}”"

        if view.kind == self.kind:
            return None

        return {ALBUMS: _("Albums"), ARTISTS: _("Artists"), SONGS: _("Songs"),
                LISTENED: _("Listened to")}.get(view.kind)

    def _set_search_text(self, text):
        self._setting = True
        self.search_entry.set_text(text)
        self._setting = False

    def get_view(self):
        """What the list shows and where it is, also from the page of an album or of an artist."""

        if self._awaited_view is not None:
            return self._awaited_view

        self.keep_place()
        return CollectionView(self.kind, self.grouping, self.query, self.is_reviewing, self.is_various,
                              self.has_chosen_kind, self._before_search, self._left_place)

    def keep_place(self):
        """Before the list goes out of sight."""

        if self.is_listened_shown():
            self._left_place = (None, self.listened_page.get_value())
            return

        if self._shown is None or self.own_profile.page_id != "collection" or not self.scrolled.get_mapped():
            return

        place = self._get_first_in_sight(is_exact=True)

        if place[0] is not None or self.scrolled.get_vadjustment().get_value() < 1:
            # Or else its rows aren't there yet
            self._left_place = place

    def return_to_view(self, view):
        """The next time that the list is in sight, it's this one: the player may have opened another in it."""
        self._awaited_view = view

    def _show_awaited_view(self):
        """The place where the list has to be, or None if it's there already."""

        old_view = CollectionView(self.kind, self.grouping, self.query, self.is_reviewing, self.is_various)
        view, self._awaited_view = self._awaited_view, None

        if view is None:
            return None

        if view != old_view:
            self.query = view.query
            self._set_search_text(view.query)
            self._before_search = view.before_search
            self.is_reviewing = view.is_reviewing
            self.is_various = view.is_various
            self.has_chosen_kind = view.has_chosen_kind
            self._set_kind(view.kind)

            if view.grouping != self.grouping:
                self.grouping = view.grouping
                self._update_groupings()

        elif view.place == self._left_place:
            return None

        return view.place

    def refresh(self):

        self._open_next_kind()
        self._listen()
        num_fills = self._num_fills
        place = self._show_awaited_view()
        summary = self.own_profile.get_collection(self._on_read)
        found = summary.get("items") if summary else None

        if found is not None:
            self._stop_waiting()
            self._set_items(summary)
            albums, songs = found

            if not self.has_chosen_kind and not self.query and not albums and songs:
                self._set_kind(SONGS)

        width = self._get_width()

        if width:
            self._fit_covers(width)

        is_pending = found is None and self.own_profile.is_reading_collection()
        # While it's read again, what there was
        self.is_reading = is_pending and not self.has_music()

        if found is None and not is_pending:
            # Nothing is shared any more
            self.items = {kind: [] for kind in KINDS}

        self.fill()

        if place is None and self._num_fills != num_fills:
            # Made again meanwhile, with what has just come or in a window of another size
            place = self._left_place

        if place is not None and (self._shown is not None or self.kind == LISTENED):
            self._put_in_place(*place)

    def _set_items(self, summary):

        albums, songs = summary["items"]

        if self._read_albums is not albums:
            self._read_albums = albums
            song_artists = summary.get("artists", {})

            song_titles = summary.get("song_titles", {})

            # A file may be another one now, or its disk may be back
            self._durations = {path: duration for path, duration in self._durations.items() if duration}
            self._read_songs = {path: song for path, song in self._read_songs.items() if song.duration}

            if (albums, songs, song_artists, song_titles) == (
                    self.items[ALBUMS], self.items[SONGS], self.song_artists, self.song_titles):
                # Your folders were scanned again, and nothing has changed: the list stays as it is
                return

            self.song_artists = song_artists
            self.song_titles = song_titles
            artists = summary.get("artist_items")

            if artists is None:
                artists = create_artist_items(albums, songs, self.song_artists, self.song_titles)

            self.items = {ALBUMS: albums, ARTISTS: artists, SONGS: songs, LISTS: []}
            self._shown = None

    def load_items(self):
        """What there is now, for the pages of an album or of an artist. False if the tags are still being read."""

        summary = self.own_profile.get_collection(None)

        if not summary or not summary.get("items"):
            return False

        self._set_items(summary)
        return True

    # The loose songs, in piles #

    def get_piles(self):
        """[PileItem] of all the loose songs, by genres or by decades. None if a list says more."""

        songs, grouping = self.items[SONGS], self.music_grouping

        if self._piles[0] is not songs or self._piles[1] != grouping:
            self._piles = (songs, grouping, create_piles(
                songs, grouping, lambda name, items: self._get_pile_title(grouping, name, items)))

        return self._piles[2]

    @staticmethod
    def _get_pile_title(grouping, name, items):

        if grouping == YEARS:
            return f"{name}–{name + 9}" if name is not None else _("No year")

        if name is not None:
            return name

        return _("Other genres") if any(item.genre for item in items) else _("No genre")

    def get_song_covers(self):
        """The covers beside the songs, at their size: at that of an album, some hundreds of them would take as many
        megabytes, and more time to paint."""

        size = round(SONG_COVER_SIZE * get_ui_scale()) * self.own_profile.widget.get_scale_factor()

        if self.song_covers is None or self.song_covers.size != size:
            self.song_covers = CoverLoader(max_covers=MAX_PICTURES, size=size)

        return self.song_covers

    def get_duration(self, songs):
        """Of all of them together, or None until it's known."""

        if any(song.file_path not in self._durations for song in songs):
            return None

        return sum(self._durations[song.file_path] or 0 for song in songs) or None

    def keep_durations(self, songs):
        """[AlbumSong], already read for a page."""
        self._durations.update((song.file_path, song.duration) for song in songs)
        self._read_songs.update((song.file_path, song) for song in songs)

    def get_read_song(self, file_path):
        """Its AlbumSong, or None until it's read."""
        return self._read_songs.get(file_path)

    def get_durations(self):
        """{path: seconds}, of the ones that have been read."""
        return self._durations

    def get_item_text(self, item, beside_artist=None, has_room=False):
        """What is said under its title: whose it is or, of a pile, how much music there is. beside_artist: the sort
        name of the artist that is next to it, whose songs only say their album. has_room: with about how long a pile
        is, until it's known, to measure the text."""

        if not isinstance(item, PileItem):
            if beside_artist and item.album_title and item.sort_name == beside_artist:
                return item.album_title

            artist = get_artist_text(item)
            # One with the name of its artist isn't said twice
            has_album = item.is_song and item.album_title and item.album_title.casefold() != artist.casefold()
            return f"{artist} · {item.album_title}" if has_album else artist

        duration = self.get_duration(item.songs)

        if duration is None and has_room:
            duration = len(item.songs) * AVERAGE_SONG_TIME

        if duration and duration >= 10 * 60 * 60:
            # Without the minutes, that don't fit under a small cover. The page of the pile says them
            duration = round(duration / 3600) * 3600

        return " · ".join(filter(None, (
            count_text(len(item.songs), SONGS), format_duration(duration) if duration else "")))

    def _read_durations(self):
        """In a thread: it takes a while for some hundreds of songs, and the page is there without them."""

        if self.query:
            songs = [item for row in self.rows for item in row if not isinstance(item, Divider) and item.is_song]
        else:
            songs = self.items[SONGS]

        paths = frozenset(song.file_path for song in songs) - self._read_songs.keys()
        # The lists found say how long they are too
        paths |= frozenset(song.file_path for item in self.items[LISTS] for song in item.songs
                           ) - self._durations.keys()

        if not paths or paths <= self._timed_paths or len(paths) > MAX_TIMED_SONGS:
            return

        self._timed_paths = paths

        def on_read(songs):

            self.keep_durations(songs)

            if self._timed_paths is paths:
                self._timed_paths = frozenset()
                self._show_durations()

        def read():

            songs = []

            for file_path in paths:
                if self._timed_paths is not paths:
                    # Others are wanted meanwhile
                    break

                songs.append(read_song(file_path))

            call_from_thread(on_read, songs)

        threading.Thread(target=read, name="DigsikahSongTimes", daemon=True).start()

    def _show_durations(self):

        if self.track_paths and self._shown is not None and self.own_profile.page_id == "collection":
            tracks = [song.file_path for song in self.found_songs if song.file_path in self.track_paths]
            albums = [row[0].album for row in self.rows if isinstance(row[0], Divider) and row[0].album is not None]

            if tracks != [path for album in albums for path in self._sort_tracks(
                    [path for path in album.file_paths if path in self.track_paths])]:
                # Their names didn't say their order, and now it's known
                self.keep_place()
                self._shown = None
                self.fill()

                if self._left_place is not None and self._shown is not None:
                    self._put_in_place(*self._left_place)

                return

        if self.num_shown_lists and self.kind in {ALL, SONGS} and self._shown is not None:
            old_shape = self.num_list_columns, self.get_list_width()
            self._fit_lists([item for index, row in enumerate(self.rows) if self.is_list_row(index) for item in row])

            if old_shape != (self.num_list_columns, self.get_list_width()):
                self.keep_place()
                self.fill()

                if self._left_place is not None and self._shown is not None:
                    self._put_in_place(*self._left_place)

                return

        for row in self._get_rows() if self.kind in {ALL, SONGS} else ():
            if row.album_header is not None and row.album_header.get_visible() and not row.is_outdated:
                row.album_header.show_album(
                    row.album_header.album, self.get_header_details(row.album_header.album))

            for cell in row.cells if not row.is_outdated else ():
                if cell.item is not None and cell.get_child_visible():
                    cell.show_item(cell.item, self.get_item_note(cell.item))

    def shuffle_other_songs(self):
        self.shuffle(song.file_path for song in self.items[SONGS])

    def shuffle(self, file_paths, list_id=None):
        """All of them, in any order, this time only: the mode of the player stays as you have it."""

        file_paths = list(file_paths)
        random.shuffle(file_paths)

        if file_paths:
            self.play_album(file_paths, can_pause=False, list_id=list_id)

    def _set_kind(self, kind):
        """The tab, with what its list can be sorted by."""

        self.kind = kind
        self._next_kind = None
        self._set_active(self.listened_button, kind == LISTENED)

        if kind == LISTENED:
            for button in self.kind_buttons.values():
                self._set_active(button, False)

            # The next one that is chosen doesn't come from where nothing is
            self.kind_box.forget_chosen()
        else:
            self._set_active(self.kind_buttons[kind])

        self._update_groupings()

        for button, text in zip(self.size_box, (_("Large pictures"), _("Small pictures")) if kind == ARTISTS
                                else (_("Large covers"), _("Small covers"))):
            button.set_tooltip_text(text)

        if (width := self._get_width()):
            self._fit_covers(width)

    def _update_groupings(self):
        """What there is to choose in the drop-down, and what is chosen."""

        groupings = tuple(grouping for grouping in (ARTIST_ORDERS if self.kind == ARTISTS else GROUPINGS)
                          if grouping != PLAYED or self.has_played)
        self._setting = True

        if groupings != self.groupings:
            self.groupings = groupings
            self.grouping_dropdown.set_model(Gtk.StringList.new([self.grouping_names[name] for name in groupings]))

        self.grouping_dropdown.set_selected(groupings.index(self.grouping) if self.grouping in groupings else 0)
        self._setting = False

    def _set_active(self, button, is_active=True):
        self._setting = True
        button.set_active(is_active)
        self._setting = False

    def _on_read(self):

        file_path, self._awaited_path = self._awaited_path, None

        if self.own_profile.page_id != "collection":
            return

        self.keep_place()
        self.own_profile.refresh()

        if file_path:
            self.show_file(file_path)

    def on_shares_ready(self, *_args):
        """The list in sight shows what has come or gone, in the same place."""

        if self.own_profile.page_id == "collection":
            self.keep_place()
            self.own_profile.refresh()

        elif is_collection_shown() and not self._ready_timer_id:
            # Its tab is always in sight. Without this, the first visit was a second of grey squares
            self._ready_timer_id = GLib.timeout_add(READY_WAIT_MS, self._prepare_from_afar)

    def _prepare_from_afar(self):
        self._ready_timer_id = 0
        self._prepare_out_of_sight()
        return GLib.SOURCE_REMOVE

    def _prepare_out_of_sight(self):
        """Once your folders are read, and again when the tags are."""

        if not self.own_profile.widget.get_mapped():
            self.prepare(self._prepare_out_of_sight)

    def has_music(self):
        return bool(self.items[ALBUMS] or self.items[SONGS])

    def get_all_songs(self):
        """(the loose ones, those of the albums)."""
        return self.items[SONGS], self.get_album_songs()

    def find_songs(self, query):
        """With the best first, as in the search of the collection."""
        return sort_found({SONGS: find_items(list(chain(*self.get_all_songs())), query)}, query)[SONGS]

    def get_last_listened(self, songs):
        """Those of these that you've listened to in the player, the last one first."""

        self.played_songs.update(self.items[ALBUMS])
        times = [(self.played_songs.get(song.file_paths).last_at, song) for song in songs]
        return [song for last_at, song in sorted(times, key=lambda pair: -pair[0]) if last_at]

    def on_lists_changed(self):
        """A list has other songs, or another name, or isn't there: what is in sight says it, in the same place."""

        page_id = self.own_profile.page_id
        self.items[LISTS] = self.lists.get_items()

        if (player := self.get_player()) is not None:
            player.update_heart()

        for page in (self.album_page, self.found_page):
            if page.song_list is not None:
                update_hearts(page.song_list.song_rows, self.lists)

        if page_id == "artist":
            self.artist_page.on_favorites_changed()

        if page_id == "collection":
            for row in self._get_rows():
                for cell in row.cells:
                    if isinstance(cell, SongCell):
                        cell.update_heart()

            self.keep_place()
            self.fill()

            if self.kind in {ALL, SONGS} and self._left_place is not None and self._shown is not None:
                self._put_in_place(*self._left_place)

        elif page_id == "album" and isinstance(self.album, ListItem):
            album = self.lists.lists.get_item(self.album.name)

            if album is None:
                # Deleted
                if not self.go_back():
                    self.own_profile.show("collection")

            elif album != self.album:
                self.album = album
                self.album_page.update_list(album)
                self.own_profile.update_title()

    def count_songs(self, num_songs):
        return count_text(num_songs, SONGS)

    def read_songs_of(self, file_path, callback):
        """callback(album, [AlbumSong]) of the album that begins with this file, in its order."""

        album = self.find_album((False, file_path))

        if album is not None:
            read_album_songs(album, lambda songs: callback(album, songs))

    def _update_played(self):
        """The button of what you listen to, once there is something."""

        has_played = self.has_music() and self.played_songs.update(self.items[ALBUMS])

        is_cleared = self.has_music() and not has_played and self.music_grouping == PLAYED

        if is_cleared:
            self.music_grouping = YEARS

        if is_cleared or has_played != self.has_played:
            self.has_played = has_played
            self._set_kind(self.kind)

    def is_by_plays(self):
        """Songs found are in the order of the search, whatever the rest is sorted by."""
        return self.grouping == PLAYED and not (self.query and self.kind in {ALL, SONGS})

    def _get_played(self, item):
        return self.played_songs.get(item.file_paths)

    def get_item_note(self, item):
        """After whose it is: the year or, by what you listen to, how much or since when. Of a song, only what it's
        sorted by: anywhere else, nothing says what it's there for. In a section with more than one genre, which one."""

        if item.genre and (self.families or item.genre in self.small_genres):
            return item.genre

        played = self._get_played(item) if self.is_by_plays() and not isinstance(item, PileItem) else None

        if played is None or not played.last_at:
            has_year = not item.is_song or self.grouping == YEARS and not self.query
            return str(item.year or "") if has_year else ""

        if time.time() - played.last_at > LATELY_DAYS * 24 * 60 * 60:
            return format_date_ago(played.last_at)

        return format_times(played.num_times) if item.is_song else format_duration(played.seconds)

    def _find(self, query):

        found = {kind: find_items(self.items[kind], query) for kind in KINDS}

        if query:
            found[SONGS] = found[SONGS] + find_items(self.get_album_songs(), query)
            found = sort_found(found, query)

        found[ALL] = [item for kind in KINDS for item in found[kind]]
        return found

    def _get_only_found(self, found):
        """An album, or a song of one, if nothing else was found: they have a page to show. None if not."""

        if len(found[ALL]) != 1:
            return None

        item, = found[ALL]

        if item.is_song:
            return item if self.get_album_of(item) is not None else None

        return item if item in found[ALBUMS] else None

    def fill(self):

        self._open_next_kind()

        if self.has_music():
            self.items[LISTS] = self.lists.get_items()

        self._update_played()
        (query, albums, found), self._found_ahead = self._found_ahead, (None, None, None)

        if found is None or query != self.query or albums is not self.items[ALBUMS]:
            found = self._find(self.query)

        if (not self.query and self.kind == ALL) or (self.kind == LISTENED and not self.has_played):
            self._set_kind(ALBUMS)

        self.kind_buttons[ALL].set_visible(bool(self.query))
        # Nothing of it is looked for: what you play is in the other tabs
        self.listened_button.set_visible(self.has_played and not self.query and not self.is_reviewing)
        self.search_entry.set_visible(not self.is_reviewing)
        has_music = self.has_music()
        unseen = self._find_unseen(self.items[ARTISTS])

        if self.kind != ARTISTS or not unseen and not self.review.is_open:
            self.is_reviewing = False

        if not self.is_reviewing:
            self.review.close()

        for kind, label in self.kind_counts.items():
            num_found = len(found[kind]) + (len(found[LISTS]) if kind == SONGS else 0)
            # Only of a search: which tabs have something. The rest of the time they were four numbers to read past
            is_counted = has_music and not self.is_reading and bool(self.query)
            label.set_visible(is_counted and num_found > 0)
            label.set_label(humanize(num_found))
            # Nothing to go to there. Never the one you are in, that says so itself
            self.kind_buttons[kind].set_sensitive(not is_counted or num_found > 0 or kind == self.kind)

        various = [item for item in found[ALBUMS] if item.is_compilation]
        is_various = self.is_various and self.kind == ALBUMS and bool(various)
        self.various_box.set_visible(self.kind == ALBUMS and bool(various))
        self.various_count.set_label(humanize(len(various)))
        self.various_count.set_visible(bool(self.query))  # as in the tabs
        self.various_button.set_tooltip_text(
            _("Various artists") if self.query else f"{_('Various artists')} · {count_text(len(various), ALBUMS)}")
        self._set_active(self.various_button, is_various)

        if is_various:
            found[ALBUMS] = various

        self.is_song_list = self.kind == SONGS and (bool(self.query) or not self.get_piles())
        only_item = self._get_only_found(found) if self.query and found.get(self.kind) else None
        self.has_covers = self.kind not in {ALL, LISTENED} and not self.is_song_list
        self.size_box.set_visible(self.has_covers and only_item is None and not self.is_reviewing)
        # That of the songs is in their title. When found, they go by albums, those of an artist in the order of their
        # career: there's nothing to choose
        self.sort_box.set_visible(self.kind in {ALBUMS, ARTISTS} and only_item is None and not self.is_reviewing)
        self.bar.set_visible(has_music or self.is_reading)
        self.manage_link.set_visible(has_music or self.is_reading)
        self.grouping_dropdown.set_sensitive(has_music)
        self.search_entry.set_sensitive(has_music)
        self.pictures_button.set_sensitive(has_music)
        self._update_picture_tools(len(unseen))
        self._show_listened(self.kind == LISTENED)

        if self.adaptive.width:
            self._fit_bar(self.adaptive.width)  # the counts are wider now

        if self.kind == LISTENED:
            return

        if self.is_reviewing:
            # The list stays as it is under it
            self._show_state(False)
            self._show_only_found(None)

            if not self.review.is_open:
                self.review.open(unseen)

            return

        if self.kind in {ALL, SONGS}:
            self._fit_lists(found[LISTS])

        shown = (id(self.items[ALBUMS]), self.kind, self.grouping, self.query, self.num_columns, self.cover_size,
                 self.num_small_columns, self.num_song_columns, self.num_beside_columns,
                 is_various,
                 date.today() if self.grouping in {RECENT, PLAYED} else None,
                 self.played_songs.state if self.grouping == PLAYED else None,
                 (self.num_list_columns, self.get_list_width(),
                  *((item.title, item.key) for item in self.items[LISTS])) if self.kind in {ALL, SONGS} else None)

        if has_music and (found[self.kind] or self.kind == SONGS and found[LISTS]):
            if shown != self._shown:
                self._shown = shown

                if self.kind == ALL:
                    self._fill_found(found)
                elif self.kind == SONGS and (not self.query or found[LISTS]):
                    self._fill_songs(found[LISTS], found[SONGS])
                else:
                    self._fill_list(found[self.kind])

            self._show_state(False)
            self._show_only_found(only_item)

            if self.kind in {ALL, SONGS}:
                self._read_durations()

            return

        self._shown = None
        clear_box(self.state_box)
        self._show_state(True)
        self._show_only_found(None)

        if self.is_reading:
            self._fill_reading()
        elif has_music:
            self._fill_not_found(found)
        else:
            self.own_profile.fill_empty_collection(self.state_box, is_large=True)

    def _show_state(self, is_shown):
        # With a few of each, the title of the first ones is in its place. How many were found, their tab says it
        self.header.set_visible(not is_shown and not self.is_reviewing and self.row_kinds is None and (
            not self.query or len(self.places) > 1 or self.various_box.get_visible()))
        self.review.widget.set_visible(self.is_reviewing)
        self.list_box.set_visible(not is_shown and not self.is_reviewing)
        self.state_box.set_visible(is_shown)

        if is_shown:
            self.total_label.set_visible(False)

        # A few results in a box as high as the window would be lost in it
        is_as_high_as_list = bool(self.query) and not is_shown and not self.is_reviewing
        self.card.set_valign(Gtk.Align.START if is_as_high_as_list else Gtk.Align.FILL)
        self.scrolled.set_propagate_natural_height(is_as_high_as_list)

    def _show_only_found(self, item):

        if item is not None:
            self.found_page.show_item(item)

        self.card.set_visible(item is None)
        self.found_page.widget.set_visible(item is not None)

    def _show_listened(self, is_shown):

        self.listened_box.set_visible(is_shown)
        self.listened_page.widget.set_visible(is_shown)

        if not is_shown:
            return

        self.card.set_visible(False)
        self.found_page.widget.set_visible(False)
        self.listened_page.refresh()
        self.listened_label.set_label(self.listened_page.total_text)
        self.listened_label.set_visible(bool(self.listened_page.total_text))

    def is_listened_shown(self):
        return self.own_profile.page_id == "collection" and self.listened_page.widget.get_mapped()

    def update_listened(self):
        """More tags were read, or another song was listened to."""

        if self._listened_timer_id:
            GLib.source_remove(self._listened_timer_id)
            self._listened_timer_id = 0

        if self.is_listened_shown():
            self.fill()

        return GLib.SOURCE_REMOVE

    def choose_listened_period(self, period_id):

        periods = [period for period, _label in self.own_profile.get_periods()]

        if period_id == self.listened_page.period_id:
            return

        self.listened_page.period_id = period_id
        self.period_dropdown.set_selected(periods.index(period_id))
        self.listened_page.scroll_to_top()
        self.fill()

    def is_only_found_shown(self):
        return self.own_profile.page_id == "collection" and self.found_page.widget.get_visible()

    def _get_list_height(self):
        """What there is for the list, also while it's in a lower box. 0 if it isn't known yet."""

        if not self.adaptive.get_height() or not self.bar.get_height():
            return 0

        return self.adaptive.get_height() - self.bar.get_height() - round(12 * get_ui_scale())

    def get_album_songs(self):

        if self._album_songs[0] is not self.items[ALBUMS]:
            self._album_songs = (self.items[ALBUMS], create_album_songs(
                self.items[ALBUMS], self.song_artists, self.song_titles))

        return self._album_songs[1]

    def find_same_album(self, album):
        """Your album with the title and the artist of this one of the statistics, or None."""
        return find_same_album(self.items[ALBUMS], album) if self.load_items() else None

    def get_album_of(self, song):
        """The album that a song is inside of, or None."""
        return self.get_album_with(song.file_path)

    def get_album_with(self, file_path):

        if self._albums_by_path[0] is not self.items[ALBUMS]:
            self._albums_by_path = (self.items[ALBUMS], {
                path: album for album in self.items[ALBUMS] for path in album.file_paths})

        return self._albums_by_path[1].get(file_path)

    def find_song(self, file_path):
        """A song of an album or a loose one, or None if it isn't here any more."""

        if self._songs_by_path[:2] != (self.items[ALBUMS], self.items[SONGS]):
            self._songs_by_path = (self.items[ALBUMS], self.items[SONGS], {
                song.file_path: song for songs in self.get_all_songs() for song in songs})

        return self._songs_by_path[2].get(file_path)

    def has_song(self, file_path):
        return self.find_song(file_path) is not None

    def find_artist(self, name):

        sort_name = fold(pick_artist(name, self.song_artists))[0]
        return next((item for item in self.items[ARTISTS] if item.sort_name == sort_name), None)

    def _sort_tracks(self, file_paths):
        """In the order of their album. Until they are read, that of their names, which usually have their number."""

        songs = [self._read_songs.get(path) for path in file_paths]
        return list(file_paths) if None in songs else [song.file_path for song in sort_album_songs(songs)]

    def get_header_details(self, album):
        """Whose it is, its year, how many of its songs are under it, and how long they are."""

        songs = [self._read_songs.get(path) for path in album.file_paths if path in self.track_paths]
        num_songs, total = len(songs), len(album.file_paths)
        count = count_text(num_songs, SONGS) if num_songs == total else ngettext(
            "%(num)s of %(total)s song", "%(num)s of %(total)s songs", total) % {
                "num": humanize(num_songs), "total": humanize(total)}
        duration = sum(song.duration or 0 for song in songs) if None not in songs else 0
        return get_artist_text(album), str(album.year or ""), count, format_duration(duration) if duration else ""

    def _split_by_album(self, songs):
        """([(album, its songs)], the other ones), of a search. What was found by who it's by, or by its genre, is a lot
        of the same album: together, its cover is said only once. What was found by its title is one here and another
        there, and stays in a single list."""

        found = {}

        for song in songs:
            if (album := self.get_album_of(song)) is not None:
                found.setdefault(album.key, (album, []))[1].append(song)

        groups = []

        for album, album_songs in found.values():
            if len(album_songs) > 1 and not all(has_title(song, self.query) for song in album_songs):
                by_path = {song.file_path: song for song in album_songs}
                groups.append((album, [by_path[path] for path in self._sort_tracks(
                    [path for path in album.file_paths if path in by_path])]))

        # Those by the same artist, in the order of their career, as everywhere
        first_places = {}

        for index, (album, _songs) in enumerate(groups):
            first_places.setdefault(get_artist_text(album).casefold(), index)

        groups.sort(key=lambda group: (
            first_places[get_artist_text(group[0]).casefold()], get_release_order(group[0].year, group[0].title)))

        self.track_paths = frozenset(song.file_path for _album, album_songs in groups for song in album_songs)
        return groups, [song for song in songs if song.file_path not in self.track_paths]

    def _fit_found_columns(self, num_songs):
        """With only a few songs, as many columns as they fill: one, two or three side by side, and four in two rows of
        two. In a third of the box, their titles were cut and the rest of it was empty."""

        max_columns = 2 if num_songs == MAX_SONG_COLUMNS + 1 else num_songs
        self.found_columns = max(1, min(max_columns, self.num_song_columns))
        return self.found_columns

    @staticmethod
    def _split_songs(songs, num_columns):
        """The rows of a few songs, as in the back of a sleeve: down a column, and then the next one."""

        # Seven are 3, 2 and 2, and not 3, 3 and a lonely one
        num_rows, num_longer = divmod(len(songs), num_columns)
        songs_left = iter(songs)
        columns = [list(islice(songs_left, num_rows + (column < num_longer)))
                   for column in range(num_columns)]
        return [[song for song in row if song is not None] for row in zip_longest(*columns)]

    def _add_found_songs(self, songs):

        groups, others = self._split_by_album(songs)

        for album, album_songs in groups:
            self.rows.append([Divider(album.title, "", album=album)])
            self.rows += self._split_songs(
                album_songs, self.num_song_columns if len(album_songs) >= MIN_SPLIT_TRACKS else 1)

        num_columns = self.num_song_columns if groups else self._fit_found_columns(len(others))

        if groups and others:
            self.rows.append([Divider(_("Other songs"), "")])

        if math.ceil(len(others) / num_columns) * SONG_HEIGHT <= self._get_list_height() / get_ui_scale():
            # All in sight: down a column too, as with a few of each
            self.rows += self._split_songs(others, num_columns)
        else:
            self.rows += [others[index:index + num_columns] for index in range(0, len(others), num_columns)]

        self.found_songs = [song for _album, album_songs in groups for song in album_songs] + others

    def _pick_songs(self, songs, num_songs):
        """The ones to show, when they aren't all there. Those with what you typed in their title, and then one of each
        album by turns: the first songs of the first album would say its name, that is right above, over and over.
        Of each album, what you listen to most, then your favorites."""

        if len(songs) <= num_songs:
            return songs

        def get_order(song):
            return -self.played_songs.get(song.file_paths).num_times, not self.lists.lists.is_favorite(song.file_path)

        picked = [song for song in songs if has_title(song, self.query, has_brackets=False)]
        albums = {}

        for song in songs:
            if not has_title(song, self.query, has_brackets=False):
                album = self.get_album_of(song)
                albums.setdefault(album.key if album is not None else None, []).append(song)

        turns = zip_longest(*(sorted(album_songs, key=get_order) for album_songs in albums.values()))

        for turn in turns:
            if len(picked) >= num_songs:
                break

            picked += sorted((song for song in turn if song is not None), key=get_order)

        return picked[:num_songs]

    def _add_beside(self, found):
        """The only artist and some songs next to them, that would leave most of two rows empty. False if they go one
        under the other: there's no room, or there are more songs with that title than would fit."""

        artists, songs = found[ARTISTS], found[SONGS]
        num_songs = self.num_beside_columns * MAX_BESIDE_ROWS

        if (len(artists) != 1 or not songs or found[LISTS]
                or sum(has_title(song, self.query, has_brackets=False) for song in songs) > num_songs):
            return False

        picked = self._pick_songs(songs, num_songs)
        self._set_found_songs(songs, picked)
        self.rows += [
            [Divider(_("Artists"), humanize(1), beside=Divider(
                _("Songs"), humanize(len(songs)), SONGS if len(songs) > num_songs else ""))],
            [artists[0], *picked]
        ]
        self.row_kinds += [None, BESIDE]
        return True

    def _set_found_songs(self, songs, picked):
        """What sounds after one of them: the ones in sight, and then the rest."""

        paths = {song.file_path for song in picked}
        self.found_songs = [*picked, *(song for song in songs if song.file_path not in paths)]

    def _fill_found(self, found):
        """A few of each, the best ones, and the way to the rest of them."""

        self.rows, self.row_kinds = [], []
        self.track_paths = frozenset()
        self.found_columns = None
        self.places, self.genres = [], []
        self.small_genres = set()
        self.families = []
        self.first_small_row = None
        self.shown_kind = ALL
        self.found_songs = found[SONGS]
        self.num_shown = len(found[ALL])
        self.genre_panel.close()
        titles = {ALBUMS: _("Albums"), ARTISTS: _("Artists"), SONGS: _("Songs"), LISTS: _("Lists")}

        for kind in FOUND_KINDS:
            items = found[kind]

            if not items:
                continue

            if kind == ARTISTS and self._add_beside(found):
                break

            num_columns = (self.num_song_columns if kind == SONGS else self.num_list_columns if kind == LISTS
                           else self.num_columns)
            num_rows = MAX_FOUND_ROWS[kind]

            if kind == SONGS:
                num_titles = sum(has_title(item, self.query) for item in items)
                num_rows = min(num_rows, max(MIN_FOUND_SONG_ROWS, math.ceil(num_titles / num_columns)))
                # In a tall window, all those that fit
                num_rows = max(num_rows, self._get_num_fitting_songs())

                if len(items) <= num_columns * (num_rows + 1):
                    # A button for one more row would be more trouble than the row
                    num_rows += 1

            num_items = num_columns * num_rows

            if len(items) < len(found[ALL]):
                self.rows.append([Divider(titles[kind], humanize(len(items)), kind if len(items) > num_items else "")])
                self.row_kinds.append(None)
            else:
                # Nothing else was found: the header says it, and all of them are there
                num_items = len(items)
                self.shown_kind = kind

            if kind == SONGS:
                items = self._pick_songs(items, num_items)
                self._set_found_songs(found[SONGS], items)

            items = items[:num_items]
            rows = self._split_songs(items, self._fit_found_columns(len(items))) if kind == SONGS else [
                items[index:index + num_columns] for index in range(0, len(items), num_columns)]
            self.rows += rows
            self.row_kinds += [kind] * len(rows)

        self._show_rows()

    def _fill_songs(self, lists, songs):
        """Your lists, and under them the songs that aren't in any album. In a search, those of the albums too."""

        self.rows, self.row_kinds = [], []
        self.track_paths = frozenset()
        self.found_columns = None
        self.places, self.genres, self.found_songs = [], [], []
        self.small_genres = set()
        self.families = []
        self.genre_albums = {}
        self.first_small_row = None
        self.shown_kind = SONGS
        self.num_shown = len(lists) + len(songs)
        self.genre_panel.close()
        is_found = bool(self.query)

        def split(items, num_columns):
            return [items[index:index + num_columns] for index in range(0, len(items), num_columns)]

        self.rows.append([Divider(
            _("Lists"), humanize(len(lists)) if lists else _(
                "Put together the songs you want to hear one after the other, wherever they are. No file is moved."),
            tools="" if is_found else LISTS)])
        self.rows += split(lists, self.num_list_columns)
        self.row_kinds += [None] + [LISTS] * (len(self.rows) - 1)

        if songs:
            self.rows.append([Divider(_("Songs") if is_found else _("Other songs"), humanize(len(songs)),
                                      tools="" if is_found else SONGS)])
            piles = self.get_piles()

            if is_found:
                self._add_found_songs(songs)

            elif piles:
                self.rows += split(piles, self.num_columns)

                for pile in piles if self.grouping == GENRES else ():
                    self._add_genre(pile.title, pile.name, pile.songs, pile, is_others=pile.name is None)

            else:
                self._add_song_sections(songs, split)

            kind = SONGS if self.is_song_list else ALBUMS
            self.row_kinds += [None if isinstance(row[0], Divider) else kind
                               for row in self.rows[len(self.row_kinds):]]

        self._show_rows()

    def _add_song_sections(self, songs, split):
        """One by one: when they came, or when you listened to them."""

        sections = arrange_items(songs, self.grouping, is_flat=self.grouping not in {RECENT, PLAYED},
                                 get_played=self._get_played)

        for section in sections:
            if len(sections) > 1:
                self.rows.append([Divider(
                    self._get_section_title(section.name), humanize(len(section.items)), is_small=True)])

            self.rows += split(section.items, self.num_song_columns)

    def has_many_genres(self):
        """More than one row of piles: some are out of sight."""
        return len(self.genres) > self.num_columns

    def _get_num_fitting_songs(self):
        """How many rows of songs there is room for, under their title and the rows so far."""

        used_height = TITLE_HEIGHT + 1 + FOUND_LINE_MARGIN + LIST_MARGIN + sum(
            self.get_row_height(index) + self.get_row_margin(index) for index in range(len(self.rows)))
        return int((self._get_list_height() / get_ui_scale() - used_height) // SONG_HEIGHT)

    def _fill_list(self, items):

        self.row_kinds = None
        self.track_paths = frozenset()
        self.found_columns = None
        self.found_songs = []
        self.shown_kind = self.kind

        items, small_items = self._split_artists(items) if self.kind == ARTISTS else (items, [])
        small_items = [item for section in arrange_items(small_items, self.grouping, is_flat=True)
                       for item in section.items]
        self.num_shown = len(items) + len(small_items)
        num_columns = self.num_columns

        families = self._get_families()

        if self.is_song_list:
            sections = [Section(None, items)]
        elif families:
            sections = arrange_families(items, families)
        else:
            sections = arrange_items(
                items, self.grouping, is_flat=bool(self.query),
                # Few of each: you want those of a genre, not a full row
                min_genre_items=1 if self.various_button.get_active() else MIN_GENRE_ITEMS,
                get_played=self._get_played) if items else []

        self.first_small_row = None
        self.rows = []
        self.places = []
        self.genres = []
        self.small_genres = set()
        self.families = families
        self.genre_albums = {}
        self.genre_panel.close()  # what it goes to isn't there any more

        flow = []

        for section in sections:
            if self.grouping == GENRES and section.name is None and not self.query and not families:
                self.small_genres = {item.genre for item in section.items}

            title = self._get_section_title(section.name) if len(sections) > 1 or section.name is not None else None

            if title:
                count = count_text(len(section.items), self.kind)
                is_playable = self.kind == ALBUMS and self.grouping == GENRES and len(sections) > 1

                if is_playable:
                    self.genre_albums[title] = section.items

                # The first one has no title when it's only a title: the header says it right above
                if self.rows or is_playable:
                    self.rows.append([Divider(title, count, genre=title if is_playable else "")])

                self.places.append(Place(title, len(self.rows), 0, count))

                if families and section.name != "":
                    self._add_family_genres(section.items)

                elif self.grouping == GENRES:
                    self._add_genre(title, section.name or None, section.items, self.places[-1],
                                    is_others=section.name is None)

            flow += section.items

            if self.is_song_list:
                self._add_found_songs(section.items)
                continue

            self.rows += [section.items[index:index + num_columns]
                          for index in range(0, len(section.items), num_columns)]

        if self.grouping == NAME and not self.query:
            first_places = {}

            for index, item in enumerate(flow):
                first_places.setdefault(self._get_mark(item), divmod(index, num_columns))

            self.places = [Place(title, *place) for title, place in first_places.items()]

        if small_items:
            self._add_small_rows(small_items)

        self._show_rows()

    def _show_rows(self):

        self._held_place = None
        self._stop_jump()
        self.jump_motion.finish()
        self.jumped_place = None
        self._build_places()
        self._show_place(self.places[0] if self.places else None)

        if not self._is_resizing:
            self.motion.finish()

        self._expect_first_rows()
        show_from_start(self.view, self.model, self.scrolled.get_vadjustment(), len(self.rows))

    def _add_genre(self, title, name, items, target, is_others=False):
        """name: None for the ones that aren't a genre. is_others: the genres that are too small to have a place of
        their own are inside, and are found by what you type. target: the Place or the PileItem that it goes to."""

        self.genres.append(Genre(
            title, len(items), count_text(len(items), self.kind), items, target, is_genre=name is not None))

        small_genres = {}

        for item in items if is_others else ():
            if item.genre:
                small_genres.setdefault(item.genre, []).append(item)

        for genre, genre_items in small_genres.items():
            self.genres.append(Genre(
                genre, len(genre_items), count_text(len(genre_items), self.kind), genre_items,
                target if isinstance(target, PileItem) else None, is_small=True))

    def _add_family_genres(self, items):
        """The ones in a section, that are only found in the panel: they have no title of their own."""

        genres = {}

        for item in items:
            genres.setdefault(item.genre, []).append(item)

        for genre, genre_items in genres.items():
            self.genres.append(Genre(
                genre, len(genre_items), count_text(len(genre_items), self.kind), genre_items, None))

            if self.kind == ALBUMS:
                self.genre_albums.setdefault(genre, genre_items)

    def _get_families(self):
        """The order of the sections, if what is sorted by genres goes by families. Not what you search."""

        if self.grouping != GENRES or self.query or self.kind not in {ALBUMS, ARTISTS}:
            return []

        return get_family_order(self.items[ALBUMS], self._split_artists(self.items[ARTISTS])[0])

    def _split_artists(self, items):
        """(those with albums, those you only have loose songs by). There are usually many more of the second ones, and
        with large circles you would never reach the end. Without any album, they are what there is to see."""

        if not any(item.num_albums for item in self.items[ARTISTS]):
            return items, []

        return [item for item in items if item.num_albums], [item for item in items if not item.num_albums]

    def _add_small_rows(self, items):

        count = count_text(len(items), ARTISTS)

        if self.rows:
            self.rows.append([Divider(_("Without any album"), count)])

        if not self.query:
            self.places.append(Place(_("Without any album"), len(self.rows), 0, count))

            if self.grouping == GENRES:
                self._add_genre(_("Without any album"), None, items, self.places[-1])

        self.first_small_row = len(self.rows)
        self.rows += [items[index:index + self.num_small_columns]
                      for index in range(0, len(items), self.num_small_columns)]

    def is_small_row(self, index):
        return self.first_small_row is not None and index >= self.first_small_row

    def is_song_row(self, index):

        if self.row_kinds is not None:
            return index < len(self.row_kinds) and self.row_kinds[index] == SONGS

        return self.is_song_list

    def are_songs_large(self):
        """A few songs, and nothing else."""

        return (self.found_columns is not None and len(self.rows) <= MAX_LARGE_SONGS
                and not isinstance(self.rows[0][0], Divider) and sum(map(len, self.rows)) <= MAX_LARGE_SONGS)

    def is_list_row(self, index):
        return self.row_kinds is not None and index < len(self.row_kinds) and self.row_kinds[index] == LISTS

    def is_beside_row(self, index):
        """The only artist found, with their songs."""
        return self.row_kinds is not None and index < len(self.row_kinds) and self.row_kinds[index] == BESIDE

    def is_track_row(self, index):
        """Under the header of its album."""

        if not self.track_paths or index >= len(self.rows):
            return False

        item = self.rows[index][0]
        return not isinstance(item, Divider) and item.file_path in self.track_paths

    def is_under_song(self, index):
        """There's a line between two songs, and not under a title."""
        return index > 0 and not isinstance(self.rows[index - 1][0], Divider)

    def get_row_shape(self, index):
        """(what is in it, how many, their size): with another one, its cells are made again."""

        if self.is_small_row(index):
            return "small-artists", self.num_small_columns, 0

        if self.is_beside_row(index):
            return BESIDE, len(self.rows[index]), self.cover_size

        if self.are_songs_large():
            return LARGE_SONGS, self.found_columns, 0

        if self.is_track_row(index):
            return TRACKS, self.num_song_columns, 0

        if self.is_song_row(index):
            return SONGS, self.found_columns or self.num_song_columns, 0

        if self.is_list_row(index):
            return LISTS, self.num_list_columns, LIST_COVER_SIZE

        if self.row_kinds is not None and self.row_kinds[index] == ARTISTS:
            return "found-artists", self.num_columns, self.cover_size

        return ARTISTS if self.kind == ARTISTS else ALBUMS, self.num_columns, self.cover_size

    def create_cell(self, kind, size):

        if kind == ALBUMS:
            return CollectionCell(size, self)

        if kind == LARGE_SONGS:
            return LargeSongCell(self)

        if kind == LISTS:
            return ListCell(self)

        if kind in {SONGS, TRACKS}:
            return SongCell(self, is_track=kind == TRACKS)

        if kind == "small-artists":
            return ArtistCell(self, is_small=True)

        return ArtistCell(self, size, is_like_albums=kind != ARTISTS)

    def get_top_margin(self):

        if self.are_songs_large():
            return 0

        if self.row_kinds is not None:
            return 0 if self.row_kinds[:1] == [None] else LIST_MARGIN if self.is_song_row(0) else MARGIN

        if self.genre_albums:
            return MARGIN - TITLE_MARGIN

        if self.is_song_list:
            return 0 if self.track_paths else LIST_MARGIN

        return MARGIN

    def get_row_margin(self, index):

        if index and self.row_kinds is not None and index < len(self.row_kinds) and (
                self.row_kinds[index] in {ALBUMS, ARTISTS, LISTS}):
            title = self.rows[index - 1][0]
            return FOUND_ALBUM_MARGIN if isinstance(title, Divider) and not title.tools else 0

        return self.get_top_margin() if index == 0 else 0

    def _expect_first_rows(self):
        """With other items, GTK first puts some 25 rows on the page and then sees that only 5 fit. Filling them all
        took most of the time that the page needed to open."""

        height = self._get_list_height() or self.own_profile.users_view.window.widget.get_height()
        rows_height = num_rows = 0

        while rows_height <= height and num_rows < len(self.rows):
            rows_height += self.get_row_height(num_rows)
            num_rows += 1

        self._num_first_rows = num_rows + 1
        self._num_fills += 1
        num_fills = self._num_fills
        self._after_paint(lambda: self._fill_other_rows(num_fills))

    def call_when_painted(self, callback):
        """After the next frame, on any page of your profile."""
        self._after_paint(callback, self.own_profile.widget)

    def _after_paint(self, callback, widget=None):

        widget = widget or self.view
        clock = widget.get_frame_clock()

        if clock is None:
            GLib.idle_add(lambda: callback() or GLib.SOURCE_REMOVE)
            return

        def on_after_paint(frame_clock):
            frame_clock.disconnect(handler_id)
            GLib.idle_add(lambda: callback() or GLib.SOURCE_REMOVE, priority=GLib.PRIORITY_HIGH_IDLE + 15)

        handler_id = clock.connect("after-paint", on_after_paint)
        widget.queue_draw()

    def has_line(self, index):
        """Over the title of a kind of what was found, or of an album, but the first one: they're different things."""

        if index == 0 or not isinstance(self.rows[index][0], Divider) or self.rows[index][0].is_small:
            return False

        if isinstance(self.rows[index - 1][0], Divider) and self.rows[index][0].album is not None:
            # The first album under the title of the songs
            return False

        return self.row_kinds is not None or bool(self.track_paths)

    def get_line_margin(self):
        """Over it. After covers, there's already room."""
        return ALBUM_LINE_MARGIN if self.track_paths else 0

    def get_row_height(self, index):
        is_title = index < len(self.rows) and isinstance(self.rows[index][0], Divider)

        if is_title:
            line_height = self.get_line_margin() + 1 if self.has_line(index) else 0

            if self.rows[index][0].album is not None:
                return ALBUM_HEADER_HEIGHT + line_height

            title_height = (
                GENRE_TITLE_HEIGHT if self.rows[index][0].genre or self.rows[index][0].tools else TITLE_HEIGHT)
            return title_height + (line_height + FOUND_LINE_MARGIN if line_height else 0)

        if self.is_small_row(index):
            # Nothing under it separates the last one from the end of the box
            return SMALL_ARTIST_HEIGHT + (MARGIN // 2 if index == len(self.rows) - 1 else 0)

        if self.is_beside_row(index):
            num_rows = min(len(self.rows[index]) - 1, MAX_BESIDE_ROWS)
            return max(FOUND_ALBUM_MARGIN + self.cover_size + TEXTS_HEIGHT + GAP, num_rows * SONG_HEIGHT + LIST_MARGIN)

        if self.are_songs_large():
            return LARGE_SONG_HEIGHT

        if self.is_song_row(index):
            height = TRACK_HEIGHT if self.is_track_row(index) else SONG_HEIGHT
            return height + (LIST_MARGIN if index == len(self.rows) - 1 else 0)

        if self.is_list_row(index):
            # As much room under the last ones as between them and the title
            return LIST_COVER_SIZE + (LIST_GAP if self.is_list_row(index + 1) else MARGIN)

        return self.cover_size + TEXTS_HEIGHT + GAP

    def is_out_of_sight(self, index):
        return self._num_first_rows is not None and index >= self._num_first_rows

    def _fill_first_rows(self):

        for row in self._get_rows():
            if not self.is_out_of_sight(row.index):
                row.update_now()

    def _fill_other_rows(self, num_fills):

        if num_fills != self._num_fills:
            # The list was made again before this ran: its rows haven't been painted yet, and there would be 200
            return

        self._num_first_rows = None

        for row in self._get_rows():
            if row.is_outdated:
                row.bind(row.index)

    def _get_rows(self):
        """The rows that are on the page, in sight or close to it."""

        child = self.view.get_first_child()

        while child is not None:
            row = child.get_first_child()

            if isinstance(row, CollectionRow) and row.get_mapped():
                yield row

            child = child.get_next_sibling()

    def prepare(self, on_collection_read=None):
        """From your profile, which is a way here, or a moment after the program starts: the covers of the first screen
        are read before you ask for it."""

        summary = self.own_profile.get_collection(on_collection_read)
        found = summary.get("items") if summary else None

        if not found or self.query:
            return

        self._set_items(summary)
        kind = SONGS if not self.has_chosen_kind and not found[0] else ALBUMS if self.kind == LISTENED else self.kind
        items, loader = self.items[kind], self.covers

        if kind == ARTISTS:
            items, loader = self._split_artists(items)[0], self.pictures

        elif kind == SONGS and not self.get_piles():
            loader = self.get_song_covers()

        families = self._get_families() if kind != SONGS else []
        first_items = (self.get_piles() if kind == SONGS else []) or [
            item for section in (arrange_families(items, families) if families else arrange_items(
                items, self.grouping, get_played=self._get_played))
            for item in section.items]

        def on_read(key):
            if not self.widget.get_mapped():
                # Ready before the page is opened: nothing to appear little by little
                skip_fade(Cover.get_fade_key(key))

        for item in first_items[:NUM_READY_COVERS]:
            loader.get(item.key, item, lambda _textures, key=item.key: on_read(key))

    def _get_section_title(self, name):

        if self.families:
            return get_family_title(name) if name != "" else _("No genre")

        if self.grouping == YEARS:
            return f"{name}–{name + 9}" if name is not None else _("No year")

        if self.grouping == RECENT:
            return {THIS_WEEK: _("This week"), THIS_MONTH: _("This month"), EARLIER: _("Earlier")}[name]

        if self.grouping == PLAYED:
            return {LATELY: _("Lately"), LONG_AGO: _("Long ago"),
                    NEVER_PLAYED: _("Not listened to yet")}[name]

        return name if name is not None else _("Other genres") if any(self.small_genres) else _("No genre")

    def _get_mark(self, item):
        """Its letter: there is no title in the list for them."""

        letter = next((char for char in item.sort_name if char.isalnum()), "").upper()
        return letter if letter.isalpha() else "0–9" if letter.isdigit() else "—"

    def _fill_not_found(self, found):

        titles = {ALL: _("No results for “%s”"), ALBUMS: _("No album with “%s”"), ARTISTS: _("No artist with “%s”"),
                  SONGS: _("No song with “%s”")}
        title, icon_name = titles[self.kind] % self.query, "sd-search-symbolic"

        if not self.query and self.kind == SONGS:
            self.own_profile.fill_empty_box(
                self.state_box, "sd-fl-text-bullet-list-symbolic", _("You don't have any lists"),
                _("Put together the songs you want to hear one after the other, wherever they are. No file is moved."),
                self.create_new_list_button(), is_large=True)
            return

        if not self.query:
            # There aren't any, whatever you search for
            title = {ALBUMS: _("No albums"), ARTISTS: _("No artists")}[self.kind]
            icon_name = "sd-fl-library-symbolic"

        text = button = None
        # What there is in the other tabs, and the one that shows it all together
        counts = [count_text(len(found[kind]), kind) for kind in KINDS if found[kind]]

        if counts:
            text = _("But there are: %s") % " · ".join(counts)
            # Without a search there is no tab with everything
            other = ALL if self.query else next(kind for kind in KINDS if found[kind])
            button = Gtk.Button(label={ALL: _("Show everything"), ALBUMS: _("Show the albums"),
                                       ARTISTS: _("Show the artists"), SONGS: _("Show the songs")}[other])
            button.connect("clicked", lambda *_args: self.kind_buttons[other].set_active(True))

        elif self.query and (query := self._suggest_query()) is not None:
            button = Gtk.Button(label=_("Did you mean “%s”?") % shorten(query, MAX_BUTTON_LETTERS))
            button.connect("clicked", lambda *_args: self.search_suggested(query))

        self.own_profile.fill_empty_box(self.state_box, icon_name, title, text, button, is_large=True)

    def _suggest_query(self):
        """With one or two letters changed, something would be found. None if not."""

        items = [*self.items[ALBUMS], *self.items[SONGS], *self.get_album_songs()]

        if self._words[0] is not self.items[ALBUMS]:
            self._words = (self.items[ALBUMS], count_words(items))

        return suggest_query(items, self._words[1], self.query)

    def search_suggested(self, query):

        self.search_entry.set_text(query)
        self.search_entry.grab_focus()
        self.search_entry.set_position(-1)
        self.on_search_changed(self.search_entry, can_wait=False)

    def _fill_reading(self):
        """The first time, the tags of all the songs are read: the shape of the page, and how much is left."""

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=MARGIN, margin_end=MARGIN)
        note = new_label(css_classes=("sd-t2", "sd-small"))
        note.set_margin_top(16)
        note.set_margin_bottom(12)
        content.append(note)

        for row in range(4):
            grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, margin_bottom=GAP)

            for column in range(self.num_columns):
                cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
                add_css_class(cell, f"sd-skeleton-d{(row + column) % 4}")
                cover = Cover(self.cover_size)
                cover.can_shrink = True
                cover.icon.set_opacity(0)
                cell.append(cover)

                for part in (0.7, 0.45):
                    bar = Gtk.Box(halign=Gtk.Align.START, width_request=int(self.cover_size * part))
                    add_css_class(bar, "sd-skeleton-bar")
                    cell.append(bar)

                grid.attach(cell, column, 0, 1, 1)

            content.append(grid)

        self.state_box.append(Gtk.ScrolledWindow(child=content, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 vscrollbar_policy=Gtk.PolicyType.EXTERNAL))

        def update_note():

            progress = self.own_profile.get_reading_progress()

            if progress is None:
                note.set_label(_("Reading the tags of your files…"))
            else:
                note.set_label(_("Reading the tags of your files… %(num)s of %(total)s") % {
                    "num": humanize(progress[0]), "total": humanize(progress[1])})

            return GLib.SOURCE_CONTINUE

        update_note()
        self._stop_waiting()
        self._note_timer = GLib.timeout_add(READING_NOTE_MS, update_note)

    def _stop_waiting(self):
        if self._note_timer is not None:
            GLib.source_remove(self._note_timer)
            self._note_timer = None

    # Where you are, and jumping #

    def _build_places(self):
        """All of them side by side, to jump with one click. Those that don't fit are in a menu at the end; the letters,
        all or none."""

        for button in self.place_buttons:
            self.places_box.remove(button)

        # The new ones aren't where the piece was: it doesn't come from there
        self.more_button.set_active(False)
        self.places_box.forget_chosen()
        self.place_buttons = []
        has_places = len(self.places) > 1
        self.count_label.set_visible(not has_places)
        self.count_label.set_label(self.places[0].title if self.places and not has_places
                                   else count_text(self.num_shown, self.shown_kind))
        self.more_button.set_visible(False)
        self.total_label.set_visible(has_places and not self.query)
        self.total_label.set_label(count_text(self.num_shown, self.shown_kind))

        if (width := self._get_width()):
            self._fit_bar(width)

        if not has_places:
            return

        for place in self.places:
            button = PlaceButton(_new_place_label(place.title), place.title, place.count or None)
            button.connect("clicked", lambda _button, place=place: self.jump_to(place))

            if place.title in self.genre_albums:
                add_context_click(button, lambda pos_x, pos_y, button=button, place=place: self.popup_genre_menu(
                    button, place.title, pos_x, pos_y))

            self.places_box.append(button)
            self.place_buttons.append(button)

        spacing = self.places_box.get_spacing()
        available = self._get_width() - 2 * MARGIN * get_ui_scale() - 2  # and the border of the box

        for widget in (self.various_box,):
            if widget.get_visible():
                available -= self._get_natural_width(widget) + self.header.get_spacing()

        widths = [self._get_natural_width(button) for button in self.place_buttons]

        # By families, there's always a way to each genre
        if not self.families and sum(widths) + spacing * (len(widths) - 1) <= available:
            return

        num_shown = 0 if self.grouping == NAME else self._get_num_fitting(widths, available, spacing)

        for button in self.place_buttons[num_shown:]:
            self.places_box.remove(button)

        del self.place_buttons[num_shown:]

        if self.place_buttons:
            self.places_box.reorder_child_after(self.more_button, self.place_buttons[-1])

        # At the end of the box, and it grows towards the others: its arrow is always in the same place
        self.more_button.set_halign(Gtk.Align.END if self.place_buttons else Gtk.Align.START)
        self.more_button.set_hexpand(True)
        self.more_button.set_visible(True)

    def _get_num_fitting(self, widths, available, spacing):
        """How many places fit before the menu, which says the name of the one in sight when it's inside it: there's
        always room for the longest, so that nothing moves as you scroll."""

        text = self.more_label.get_label()
        self.more_button.set_visible(True)
        self.more_label.set_label(self._get_more_text())
        more_width = self._get_natural_width(self.more_button)
        num_shown = len(widths)

        while num_shown:
            num_shown -= 1
            self.more_label.set_label(self.places[num_shown].title)
            more_width = max(more_width, self._get_natural_width(self.more_button))

            if sum(widths[:num_shown]) + spacing * num_shown + more_width <= available:
                break

        self.more_label.set_label(text)
        return num_shown

    def _get_more_text(self):
        return _("All genres") if self.families else _("More")

    @staticmethod
    def _get_natural_width(widget):
        return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1]

    def _get_reading_line(self):
        """How far from the top is the cover that you are looking at: a third of the page. At both ends of the list it
        goes up to the first cover and down to the last one, or the sections there would never have their turn."""

        adjustment = self.scrolled.get_vadjustment()
        value, page = adjustment.get_value(), adjustment.get_page_size()
        distance = adjustment.get_upper() - page

        if distance <= 0:
            return 0

        if distance < page:
            return page * value / distance

        return max(min(page * READING_LINE, value / READING_LINE), page - (distance - value))

    def _get_place_in_sight(self):
        """The section that you are looking at, or None when the rows aren't there yet."""

        if self.jumped_place is not None:
            if self.jump_timer_id or self._is_where_it_jumped():
                return self.jumped_place

            self.jumped_place = None

        line = self._get_reading_line()
        found = None

        for row in self._get_rows():
            success, bounds = row.compute_bounds(self.scrolled)

            if success and row.index < len(self.rows) and bounds.get_y() <= line and (
                    found is None or row.index > found[0]):
                found = (row.index, (line - bounds.get_y()) / max(1, bounds.get_height()))

        if found is None:
            # At the top, the bounce of the list takes the first row away from there for a moment
            return self.places[0] if self.places and not self.scrolled.get_vadjustment().get_value() else None

        index, part = found

        if isinstance(self.rows[index][0], Divider):
            position = (index + 1, 0)
        else:
            # A letter can start and end in the middle of a row: they take turns as the row goes by
            position = (index, min(int(part * self.num_columns), len(self.rows[index]) - 1))

        return next((place for place in reversed(self.places) if (place.row, place.column) <= position), None)

    def _is_where_it_jumped(self):
        """At the top, or as far up as the end of the list lets it."""

        adjustment = self.scrolled.get_vadjustment()

        if adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - 1:
            return True

        index = self._get_top_row(self.jumped_place)

        if not index:
            return adjustment.get_value() < 1

        row = self._find_row(index)
        success, point = row.compute_point(self.scrolled, Graphene.Point()) if row is not None else (False, None)
        return success and abs(point.y - self._get_jump_margin(index)) <= 2

    def _show_place(self, place):

        self.shown_place = place

        if len(self.places) < 2 or place not in self.places:
            return

        shown = self.places.index(place)

        is_hidden = shown >= len(self.place_buttons)
        self.more_label.set_label(self.places[shown].title if is_hidden else self._get_more_text())

        for index, button in enumerate((*self.place_buttons, self.more_button)):
            button.set_active(index == shown or (is_hidden and button is self.more_button))

    def jump_to(self, place):

        self._go_to_row(self._get_top_row(place), place)
        self.places_box.set_pace()
        self._show_place(place)

    def _go_to_row(self, index, place=None):

        distance = self._get_distance(index)
        is_moving = animations_enabled() and self.list_box.get_mapped() and abs(distance) >= 1
        self.motion.finish()

        if is_moving:
            self.jump_motion.hold()
        else:
            self.jump_motion.finish()

        # Instead of to where it was going
        self._num_resizes += 1
        self._held_place = None
        self.jumped_place = place
        self.jump(index)

        if is_moving:
            self._num_jumps += 1
            jump = self._num_jumps
            self._after_paint(lambda: self._settle_jump(jump, index, distance))

    def _get_distance(self, index):
        """How far down this row is from where a jump leaves it. The rows that aren't on the page are far away."""

        row = self._find_row(index)

        if row is None:
            in_sight = [row.index for row in self._get_rows()]
            return inf if in_sight and index > min(in_sight) else -inf

        success, point = row.compute_point(self.scrolled, Graphene.Point())
        return point.y - (self._get_jump_margin(index) if index else 0) if success else 0

    def _settle_jump(self, jump, index, distance, num_tries=JUMP_TRIES):
        """Once the list is where it goes and its covers are made, the movement starts."""

        if jump != self._num_jumps or not self.jump_motion.is_held:
            return

        left = self._get_distance(index)
        adjustment = self.scrolled.get_vadjustment()
        is_at_the_end = adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - 1
        is_there = abs(left) < 1 or (is_at_the_end and 0 < left < adjustment.get_page_size())

        if not is_there and num_tries:
            self.jump(index)
            self._after_paint(lambda: self._settle_jump(jump, index, distance, num_tries - 1))
            return

        for row in self._get_rows():
            row.update_now()

        self.jump_motion.go(distance - left if is_there else distance)

    def _get_top_row(self, place):
        """Its title, or without one, its covers."""

        has_title = place.row > 0 and isinstance(self.rows[place.row - 1][0], Divider)
        return place.row - 1 if has_title else place.row

    def _get_jump_margin(self, index):
        """What is left over the row: a title brings a part of its margin."""

        return MARGIN - TITLE_MARGIN if isinstance(self.rows[index][0], Divider) else JUMP_MARGIN

    def _find_row(self, index):
        return next((row for row in self._get_rows() if row.index == index), None)

    def _queue_place_update(self, *_args):
        """The rows move in the next frame, and until then they are still where they were."""

        if self.motion.is_moving():
            # You are scrolling already
            self.motion.finish()

        if self.jump_motion.is_moving() and not self.jump_timer_id:
            self.jump_motion.finish()

        if not self.is_place_queued:
            self.is_place_queued = True
            self._after_paint(self._update_place)

    def _update_place(self):

        self.is_place_queued = False
        place = self._get_place_in_sight()

        if place is not None and place != self.shown_place:
            self.places_box.set_pace(SCROLLED_PLACE_TIME)
            self._show_place(place)

    def _stop_jump(self):
        if self.jump_timer_id:
            GLib.source_remove(self.jump_timer_id)
            self.jump_timer_id = 0

    def jump(self, index, num_tries=JUMP_TRIES):
        """This row at the top. scroll_to() only moves until the row is in sight, and the height of the rows that were
        never seen is a guess: it's aimed again until it's right."""

        self._stop_jump()

        if index <= 0:
            self.scrolled.get_vadjustment().set_value(0)
            self.view.scroll_to(0, Gtk.ListScrollFlags.NONE, None)
            return

        if index >= len(self.rows):
            return

        row = self._find_row(index)

        if row is None:
            self.view.scroll_to(index, Gtk.ListScrollFlags.NONE, None)
        else:
            success, point = row.compute_point(self.scrolled, Graphene.Point())

            if success:
                adjustment = self.scrolled.get_vadjustment()
                adjustment.set_value(adjustment.get_value() + point.y - self._get_jump_margin(index))

        def aim():
            self.jump_timer_id = 0
            self.jump(index, num_tries - 1)
            return GLib.SOURCE_REMOVE

        if num_tries > 0:
            self.jump_timer_id = GLib.timeout_add(JUMP_WAIT_MS, aim)
        else:
            # The last rows may have come after the last move, and nothing else would look at which section is in sight
            self._after_paint(self._update_place)

    def on_show_places(self, *_args):

        if self.grouping == NAME:
            self._popup_letters()
            return

        if self.genres:
            self.genre_panel.popup(self.header, self.more_button, self.genres, self.shown_place,
                                   self._get_width() - 2 * MARGIN * get_ui_scale() - 2, families=self.families)
            return

        menu = Gio.Menu()

        for index, place in enumerate(self.places):
            if index < len(self.place_buttons):
                continue

            item = Gio.MenuItem.new(place.title.replace("_", "__"), None)
            item.set_action_and_target_value("sdcollection.jump", GLib.Variant("i", index))
            menu.append_item(item)

        popup_menu_at(self.more_button, menu)

    def popup_genres(self, title_box, tools):
        """The piles of songs aren't sections, but there can be as many genres as there are among the albums."""

        self.genre_panel.popup(title_box, tools.genres_button, self.genres, None,
                               self._get_width() - 2 * MARGIN * get_ui_scale() - 2, gap=4)

    def on_genre_chosen(self, genre):

        if isinstance(genre.target, PileItem):
            self.open_item(genre.target)

        elif genre.target is not None:
            self.jump_to(genre.target)

        else:
            # Among others: the first of its covers, that is under its name
            item = genre.items[0]
            index = next((index for index, row in enumerate(self.rows) if any(other is item for other in row)), None)
            place = next((place for place in self.places if place.row == index), None) if self.families else None

            if place is not None and self.rows[index][0] is item:
                self.jump_to(place)  # with the title over it

            elif index is not None:
                self._point_at(item, index)

    def _popup_letters(self):
        """The letters side by side, as the jump list of Windows: one under the other wouldn't fit in a low window."""

        grid = Gtk.Grid(row_spacing=4, column_spacing=4)
        popover = Gtk.Popover(child=grid, has_arrow=False, position=Gtk.PositionType.BOTTOM, halign=Gtk.Align.START)
        num_letters = sum(1 for place in self.places if len(place.title) <= 3)
        index = 0

        for place in self.places:
            is_letter = len(place.title) <= 3
            button = Gtk.Button(label=place.title)
            add_css_class(button, "flat")
            add_css_class(button, "sd-collection-letter")
            button.connect("clicked", self.on_letter_clicked, popover, place)

            if is_letter:
                grid.attach(button, index % LETTER_COLUMNS, index // LETTER_COLUMNS, 1, 1)
                index += 1
            else:
                last_row = (num_letters + LETTER_COLUMNS - 1) // LETTER_COLUMNS
                grid.attach(button, 0, last_row, LETTER_COLUMNS, 1)

        popover.set_parent(self.more_button)
        popover.connect("closed", lambda popover: GLib.idle_add(popover.unparent))
        popover.popup()

    def on_letter_clicked(self, _button, popover, place):
        popover.popdown()
        self.jump_to(place)

    def on_key_pressed(self, _controller, keyval, _keycode, state):
        """The arrows go from cover to cover. Home, End and Page Up and Down, as in any list."""

        steps = {Gdk.KEY_Left: (0, -1), Gdk.KEY_Right: (0, 1), Gdk.KEY_Up: (-1, 0), Gdk.KEY_Down: (1, 0)}

        if (keyval not in steps and keyval not in LONG_STEP_KEYS) or state & (
                Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False

        focus = self.view.get_root().get_focus()
        row = focus.get_ancestor(CollectionRow) if isinstance(focus, (CollectionCell, SongCell, ArtistCell)) else None

        if row is None:
            return False

        if keyval in LONG_STEP_KEYS:
            self._focus_far_cell(keyval, row, row.cells.index(focus))
            return True

        row_step, column_step = steps[keyval]
        index = row.index
        column = row.cells.index(focus)

        if self.is_beside_row(index):
            next_column = self._step_beside(len(self.rows[index]), column, row_step, column_step)

            if next_column is not None:
                self._focus_cell(index, next_column)
                return True

            if row_step:
                # Up to the cover that is over it
                column = 0 if not column else BESIDE_COLUMNS + (column - 1) // MAX_BESIDE_ROWS * (
                    self.num_columns - BESIDE_COLUMNS) // self.num_beside_columns

            elif column_step > 0:
                column = len(self.rows[index]) - 1

        column += column_step

        if column < 0:
            row_step = -1
        elif column >= len(self.rows[index]):
            row_step = 1

        if row_step:
            index += row_step

            while 0 <= index < len(self.rows) and isinstance(self.rows[index][0], Divider):
                # Over the title of a section, or of the first part of it
                index += row_step

            if not 0 <= index < len(self.rows):
                return True

            if column_step:
                column = 0 if column_step > 0 else len(self.rows[index]) - 1

            elif self.is_beside_row(index):
                # Down from a cover, to what is under it
                song_column = max(0, column - BESIDE_COLUMNS) * self.num_beside_columns // max(
                    1, self.num_columns - BESIDE_COLUMNS)
                column = 0 if column < BESIDE_COLUMNS else 1 + song_column * MAX_BESIDE_ROWS

        column = min(column, len(self.rows[index]) - 1)
        self._focus_cell(index, column)
        return True

    @staticmethod
    def _step_beside(num_cells, index, row_step, column_step):
        """From the artist to their songs, and among them. The index of the next cell, or None if it's in another row
        of the list."""

        if not index:
            return 1 if column_step > 0 else None

        column, row = divmod(index - 1, MAX_BESIDE_ROWS)

        if column_step < 0 and not column:
            return 0

        column += column_step
        row += row_step
        last_column, last_row = divmod(num_cells - 2, MAX_BESIDE_ROWS)

        if not 0 <= row < MAX_BESIDE_ROWS or column > last_column or (row_step and column == last_column
                                                                      and row > last_row):
            return None

        return min(1 + column * MAX_BESIDE_ROWS + row, num_cells - 1)

    def _focus_far_cell(self, keyval, row, column):

        if keyval in {Gdk.KEY_Home, Gdk.KEY_KP_Home}:
            self.focus_first()
            return

        last_index = len(self.rows) - 1

        if keyval in {Gdk.KEY_End, Gdk.KEY_KP_End}:
            self._focus_cell(last_index, len(self.rows[last_index]) - 1)
            return

        step = 1 if keyval in {Gdk.KEY_Page_Down, Gdk.KEY_KP_Page_Down} else -1
        index = target = row.index
        height = self.scrolled.get_vadjustment().get_page_size() / get_ui_scale()

        while 0 <= index + step <= last_index:
            index += step

            if isinstance(self.rows[index][0], Divider):
                height -= self.get_row_height(index)
                continue

            height -= self.get_row_height(index)

            if height < 0 and target != row.index:
                break

            target = index

        self._focus_cell(target, min(column, len(self.rows[target]) - 1))

    def focus_found(self):
        """From the field, which waits a moment for the next letter before it searches."""
        self.on_search_changed(self.search_entry, can_wait=False)
        return self.focus_first()

    def focus_left_item(self, item, num_tries=FOCUS_TRIES):
        """With the keyboard, you go on from the album or the artist you come back from. It's in sight, where you left
        it, once its row is there; if you do something else meanwhile, nothing takes the focus from it."""

        window = self.view.get_root()
        focus = window.get_focus()

        def look():

            if self.own_profile.page_id != "collection" or window.get_focus() is not focus:
                return False

            if self.is_only_found_shown() or self.is_listened_shown():
                self.focus_first()
                window.set_focus_visible(True)
                return False

            index = next((index for index, row in enumerate(self.rows) if not isinstance(row[0], Divider)
                          and any(shown.key == item.key for shown in row)), None)
            row = self._find_row(index) if index is not None else None
            cell = next((cell for cell in row.cells if cell.item is not None and cell.item.key == item.key),
                        None) if row is not None else None

            if cell is not None and cell.get_mapped() and self._is_whole(cell, RING_MARGIN + 4):
                cell.grab_focus()
                window.set_focus_visible(True)
                return False

            nonlocal num_tries
            num_tries -= 1
            return num_tries > 0

        GLib.timeout_add(JUMP_WAIT_MS, look)

    def get_left_item(self):
        """The one that is open, as it's in the list."""

        if self.own_profile.page_id == "album":
            return self.album

        sort_name = fold(self.artist or "")[0]
        return next((item for item in self.items[ARTISTS] if item.sort_name == sort_name), None)

    def _on_realize(self, *_args):

        if self.letters is None:
            # After whatever has the focus, that may want them
            self.letters = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.BUBBLE)
            self.letters.connect("key-pressed", self.on_type)
            self.view.get_root().add_controller(self.letters)

    def on_type(self, controller, keyval, _keycode, state):
        """What you write goes to the field, wherever you are in the list. Not Space, that pauses the song."""

        window = self.view.get_root()

        if (window is None or not self.search_entry.get_mapped() or not self.search_entry.is_sensitive()
                or state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK)
                or not chr(Gdk.keyval_to_unicode(keyval)).isalnum()):
            return False

        focus = window.get_focus()

        if isinstance(focus, Gtk.Editable) or focus is not None and focus.get_ancestor(Gtk.Popover) is not None:
            return False

        self.search_entry.grab_focus()
        self.search_entry.set_position(-1)  # after what you had written
        return controller.forward(self.search_entry.get_delegate())

    def focus_first(self):
        """The first cover, or what comes first of what was found. False if there's nothing."""

        if self.is_only_found_shown():
            return self.found_page.focus_first()

        if self.is_listened_shown():
            return self.listened_page.focus_first()

        index = next((index for index, row in enumerate(self.rows) if not isinstance(row[0], Divider)), None)

        if index is None or not self.list_box.get_mapped():
            return False

        self._focus_cell(index, 0, top_index=0)  # with its title in sight
        return True

    def _focus_cell(self, index, column, num_tries=JUMP_TRIES, top_index=None):

        self.view.scroll_to(index if top_index is None else top_index, Gtk.ListScrollFlags.NONE, None)
        row = self._find_row(index)

        if row is not None:
            row.update_now()
            row.cells[column].grab_focus()

            if top_index is not None:
                # In a list that has just been filled, the focus leaves its row at the top
                self.call_when_painted(lambda: self.view.scroll_to(top_index, Gtk.ListScrollFlags.NONE, None))

        elif num_tries:
            GLib.timeout_add(JUMP_WAIT_MS, lambda: self._focus_cell(index, column, num_tries - 1, top_index) or False)

    # What you choose #

    def go_to_kind(self, kind):
        """From another page of the collection."""

        self.trail.clear()
        self.reset()
        self._set_kind(SONGS if kind == LISTS else kind)
        self.has_chosen_kind = True
        self.own_profile.show("collection")

    def show_kind(self, kind):
        """From a title of the page: what you clicked is what changes first."""

        button = self.listened_button if kind == LISTENED else self.kind_buttons[SONGS if kind == LISTS else kind]
        button.set_active(True)
        self._open_next_kind()
        self._is_kind_new = False

    def on_kind_toggled(self, button, _pspec, kind):

        if button.get_active() and not self._setting:
            self._is_kind_new = True
            # Making a page of covers takes several frames, and the piece of the selector would leave late
            self._next_kind = kind
            self.kind_box.call_when_there(self._open_next_kind)

    def on_listened_toggled(self, button, _pspec):
        """And again, back to the tab you came from."""

        if self._setting:
            return

        if not button.get_active():
            self.show_kind(self._kind_before_listened)
            return

        self._open_next_kind()
        self._kind_before_listened = self.kind
        self._next_kind = LISTENED
        self._open_next_kind()

    def _open_next_kind(self):
        """Now, if it was still waiting: what makes the page again meanwhile makes the one that you chose."""

        kind = self._next_kind

        if kind is None:
            return

        has_places = not self.query and not self.is_reviewing

        if LISTENED in {kind, self.kind}:
            # It isn't a place of the list
            self._left_place = None

        if has_places and self.kind != LISTENED:
            self._kind_places[self.kind] = (self.grouping, *self._get_first_in_sight(is_exact=True))

        self._set_kind(kind)
        self.has_chosen_kind = True
        self.is_reviewing = False
        self.fill()
        grouping, first_item, top = self._kind_places.get(kind, (None, None, 0))

        if has_places and kind != LISTENED and first_item is not None and grouping == self.grouping:
            self._put_in_place(first_item, top)

    def on_kind_clicked(self, _button):
        """The tab you were in already: to its top."""

        if not self._is_kind_new and self.rows and not self.kind_box.is_sliding():
            self._go_to_row(0, self.places[0] if self.places else None)

        self._is_kind_new = False

    def on_grouping_selected(self, dropdown, _pspec):

        if not self._setting and dropdown.get_selected() < len(self.groupings):
            self.choose_grouping(self.groupings[dropdown.get_selected()])

    def choose_grouping(self, grouping):

        self._open_next_kind()
        self.grouping = grouping
        self._update_groupings()
        self.fill()

    def on_various_toggled(self, button, *_args):
        """Only the compilations, or all the albums, in the genre or the decade that you were looking at."""

        if self._setting:
            return

        title = self.shown_place.title if self.shown_place is not None else None
        self.is_various = button.get_active()

        if not self.is_various and self.place_without_various is not None:
            # There were none in yours: back to it, if you are still where the list left you
            old_title, new_title = self.place_without_various
            title = old_title if title == new_title else title

        self.fill()
        place = next((place for place in self.places if place.title == title), None)
        self.place_without_various = ((title, self.places[0].title) if self.is_various and place is None
                                      and title and self.places else None)

        if place is not None and place is not self.places[0]:
            self.jump_to(place)

    def on_wheel(self, controller, _step_x, step_y):
        """Ctrl and the wheel, as in File Explorer: larger or smaller covers."""

        if not controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            self._stop_jump()
            self.jump_motion.finish()
            return False

        if step_y and self.has_covers:
            button = self.size_box.get_first_child() if step_y < 0 else self.size_box.get_last_child()
            button.set_active(True)

        return True

    def on_covers_toggled(self, button, _pspec, name):

        if button.get_active() and not self._setting:
            self.covers_name = config.sections["souldigger"]["collection_covers"] = name
            config.write_configuration()
            self._fit_covers(self.adaptive.width)
            self._change_size()

    # Larger or smaller covers #

    def _change_size(self):
        """The covers go to their new place, and the first one in sight stays where it is."""

        if not self.list_box.get_mapped():
            self.fill()
            return

        first_item, top = self._get_held_place()

        if animations_enabled():
            self.motion.hold(*self._get_pieces())

        self._is_resizing = True
        self.fill()
        self._is_resizing = False
        self._put_in_place(first_item, top)

    def _get_held_place(self):
        """While you drag the edge of the window, one change comes before the last one is over: it's still the cover
        that was there when you began, not the one that each change leaves first."""

        return self._held_place or self._get_first_in_sight()

    def _put_in_place(self, first_item, top):
        """The row of this cover, this far from the top."""

        if self.kind == LISTENED:
            self.listened_page.show_from_value(top)
            return

        self._held_place = (first_item, top)
        # Read again, an album may have another date or another year, and it's still the same one
        key = first_item.key if first_item is not None else None
        index = next((index for index, row in enumerate(self.rows)
                      if not isinstance(row[0], Divider) and any(item.key == key for item in row)), 0)

        if index:
            self._num_first_rows = None
            self.view.scroll_to(index, Gtk.ListScrollFlags.NONE, None)
        else:
            self.scrolled.get_vadjustment().set_value(0)

        self._num_resizes += 1
        resize = self._num_resizes
        shown = self._shown
        self._after_paint(lambda: self._settle(resize, shown, index, top))

    def _settle(self, resize, shown, index, top, num_tries=JUMP_TRIES):
        """After the change of size: this row where the old one was, and then the covers go there. The place of the rows
        is only known once they are painted, and with the first try it can still be a few pixels off."""

        if resize != self._num_resizes:
            # Another one came right after
            return

        if shown != self._shown:
            # Another list, or another order, was chosen meanwhile: it starts at the top
            index = 0

        row = self._find_row(index) if index else None

        if index and num_tries:
            is_there = False

            if row is None:
                self.view.scroll_to(index, Gtk.ListScrollFlags.NONE, None)
            else:
                success, point = row.compute_point(self.scrolled, Graphene.Point())
                adjustment = self.scrolled.get_vadjustment()
                old_value = adjustment.get_value()
                adjustment.set_value(old_value + point.y - top)
                is_there = not success or abs(adjustment.get_value() - old_value) < 1

            if not is_there:
                self._after_paint(lambda: self._settle(resize, shown, index, top, num_tries - 1))
                return

        self._held_place = None

        if self.motion.is_held:
            for row in self._get_rows():
                row.update_now()

            # The covers get their size in the next frame
            self._after_paint(self._start_motion)

    def _start_motion(self):
        if self.motion.is_held and not self.motion.is_moving():
            self.motion.go(*self._get_pieces())

    def _get_first_in_sight(self, is_exact=False):
        """The first cover that is whole, and how far its row is from the top; from the very top, (None, 0).
        is_exact: also when a part of it is over the top, to leave it just there."""

        if self.scrolled.get_vadjustment().get_value() < 1:
            return None, 0

        found = []

        for row in self._get_rows():
            success, bounds = row.compute_bounds(self.scrolled)

            if (success and row.index < len(self.rows) and not isinstance(self.rows[row.index][0], Divider)
                    and bounds.get_y() + bounds.get_height() / 2 > 0):
                found.append((bounds.get_y(), row.index))

        if not found:
            return None, 0

        top, index = min(found)
        return self.rows[index][0], top if is_exact else max(0, top)

    def _get_pieces(self):
        """For the motion: ({what it is: Piece}, {(what it is, its place): the node of its texts}), of what is in
        sight."""

        pieces = {}
        texts = {}
        height = self.scrolled.get_height()

        for row in self._get_rows():
            success, bounds = row.compute_bounds(self.scrolled)

            if not success or bounds.get_y() >= height or bounds.get_y() + bounds.get_height() <= 0:
                continue

            items = self.rows[row.index] if row.index < len(self.rows) else ()

            if items:
                is_title = isinstance(items[0], Divider)
                name = items[0]._replace(album=None, beside=None) if is_title else items[0].key
                self._add_texts(texts, ("title", name), bounds, lambda snapshot, row=row: row.paint_titles(
                    snapshot, self.scrolled))

                if is_title:
                    continue

            for item, cell in zip(items, row.cells):
                success, point = cell.cell.compute_point(self.scrolled, Graphene.Point())
                width = cell.get_painted_width()

                if not success or not width:
                    continue

                pieces[item.key] = Piece((point.x, point.y, width), width, cell.paint_cover)
                cell_bounds = Graphene.Rect().init(point.x, point.y, cell.cell.get_width(), cell.cell.get_height())
                self._add_texts(texts, item.key, cell_bounds, lambda snapshot, cell=cell, point=point: (
                    snapshot.translate(point), cell.paint_texts(snapshot)))

        return pieces, texts

    @staticmethod
    def _add_texts(texts, name, bounds, paint):

        snapshot = Gtk.Snapshot()
        paint(snapshot)
        node = snapshot.to_node()

        if node is not None:
            place = (bounds.get_x(), bounds.get_y(), bounds.get_width(), bounds.get_height())
            texts[name, tuple(round(value) for value in place)] = node

    def on_search_changed(self, entry, can_wait=True):
        """can_wait: you may still be typing."""

        query = entry.get_text().strip()

        if self._found_timer_id:
            GLib.source_remove(self._found_timer_id)
            self._found_timer_id = 0

        if self._setting or query == self.query:
            return

        if can_wait and query and self.has_music() and not self.found_page.widget.get_visible():
            found = self._find(query)
            self._found_ahead = (query, self.items[ALBUMS], found)

            if (item := self._get_only_found(found)) is not None:
                # The whole page would change between one letter and the next. Its songs are read meanwhile
                self.found_page.read_ahead(item)
                self._found_timer_id = GLib.timeout_add(FOUND_WAIT_MS, self._on_typed)
                return

        if not self.query:
            self._before_search = (self.kind, self.grouping, *self._get_first_in_sight())

        is_first = not self.query
        self.query = query

        if is_first:
            # Whatever you were looking at: you may not know what it is
            self._set_kind(ALL)

        if not query and self._before_search is not None:
            self._return_from_search(*self._before_search)
        else:
            self.fill()

    def _on_typed(self):
        self._found_timer_id = 0
        self.on_search_changed(self.search_entry, can_wait=False)
        return GLib.SOURCE_REMOVE

    def _return_from_search(self, kind, grouping, first_item, top):
        """Without the search, the list is as you left it: what it showed, its order and its place."""

        self._before_search = None
        self._set_kind(kind)

        if grouping != self.grouping:
            self.grouping = grouping
            self._update_groupings()

        self.fill()
        self._put_in_place(first_item, top)

    # Opening and playing #

    def show_large_cover(self, cover, album, size):
        cover.show_album(album.key, album, self.covers)
        self.sharpen_cover(cover, album, size)

    def sharpen_cover(self, cover, album, size):
        """Where the screen needs more pixels than the cover that shows has, a sharper one comes in its place."""

        num_pixels = round(size * get_ui_scale()) * self.own_profile.widget.get_scale_factor()

        if num_pixels <= READ_COVER_SIZE:
            return

        if num_pixels not in self.sharp_covers:
            self.sharp_covers[num_pixels] = CoverLoader(max_covers=10, size=num_pixels)

        sharp_covers = self.sharp_covers[num_pixels]

        def on_read(textures):
            if textures and cover.picture is not None and cover.key == album.key:
                cover.picture.texture = textures[0]
                cover.picture.queue_draw()

        self.covers.get(album.key, album, lambda _textures: sharp_covers.get(album.key, album, on_read))

    def open_item(self, item, song_path=None):
        """song_path: the one that an album is opened for. It lights up."""

        if item.is_song:
            self.play_song(item.file_path)
            return

        if isinstance(item, ArtistItem):
            self.show_artist(item.name)
            return

        if song_path is not None:
            self.album_page.awaited_path = song_path
            self.album_page.is_awaited_here = True

        self.show_album(item)

    def get_player(self):
        return getattr(self.own_profile.users_view.window, "sd_player", None)

    def get_playing(self):
        """The file that is in the player, or None, and whether it sounds or is paused."""

        player = self.get_player()
        return (player.file_path, player.is_playing) if player is not None else (None, False)

    def is_in_player(self, item):
        """Whether a song of it is there. A list, only if it's the one you are listening to: the same song can be in all
        of them."""

        if self.get_playing()[0] not in item.file_paths:
            return False

        return not isinstance(item, ListItem) or (item.name, self.get_player().given_queue) == self._played_list

    def get_playing_artist(self):
        """The sort_name of who is in the player, or None."""

        file_path = self.get_playing()[0]

        if file_path != self._playing_artist[0]:
            artist = self.song_artists.get(file_path)
            self._playing_artist = (
                file_path, fold(pick_artist(artist, self.song_artists))[0] if artist else None)

        return self._playing_artist[1]

    def _listen(self):
        """To mark what is playing."""

        player = self.get_player()

        if player is not None and not self.is_listening:
            self.is_listening = True
            player.file_callbacks.append(self._update_playing)

    def _get_all_rows(self):
        """Also the ones that wait out of sight."""

        child = self.view.get_first_child()

        while child is not None:
            row = child.get_first_child()

            if isinstance(row, CollectionRow):
                yield row

            child = child.get_next_sibling()

    def _get_cells(self):
        for row in self._get_all_rows():
            yield from row.cells

    def _update_playing(self):

        if self.is_listened_shown() and not self._listened_timer_id:
            # The one that has just ended is written down by now, or in a moment
            self._listened_timer_id = GLib.timeout_add(LISTENED_WAIT_MS, self.update_listened)

        for cell in self._get_cells():
            cell.update_playing()

        for row in self._get_all_rows():
            if row.album_header is not None and row.album_header.album is not None:
                row.album_header.update_playing()

    def choose_song(self, file_path):
        """A loose song, as in a list: only one at a time, and it doesn't sound for it."""

        self.chosen_path = file_path

        for cell in self._get_cells():
            if isinstance(cell, SongCell):
                cell.update_chosen()

    def unselect_all(self):
        self.choose_song(None)

    def play_song(self, file_path, can_pause=True):
        """A loose song of the list, and from there to its end."""

        songs = self.found_songs or [
            item for row in self.rows for item in row if not isinstance(item, Divider) and item.is_song]
        self.play_album([item.file_path for item in songs], file_path, can_pause)

    def show_album(self, album):
        """From the covers, from your profile, from an artist or from another album: that is where Back goes."""

        if self.own_profile.page_id in {"album", "artist"}:
            if self.own_profile.page_id == "album" and album.key == self.album.key:
                # The same one, maybe read again
                pass

            elif self.trail and self.trail[-1][:2] == ("album", album):
                self.go_back()
                return

            else:
                self._add_to_trail()
        else:
            self.trail.clear()
            self.is_album_from_profile = self.own_profile.page_id == "profile"
            self._forget_entry()

        self.album = album
        self.own_profile.show("album")

    def _add_to_trail(self):

        page_id = self.own_profile.page_id
        self.trail.append((page_id, self.album if page_id == "album" else self.artist, self.get_position()))

    def get_position(self):
        """Of the album or the artist in sight, or None."""

        page_id = self.own_profile.page_id

        if page_id not in {"album", "artist"}:
            return None

        return (self.album_page if page_id == "album" else self.artist_page).get_position()

    def take_awaited_position(self):
        """Where the page that is about to be shown was left, or its start if it's opened now."""
        position, self.awaited_position = self.awaited_position, None
        return position or PagePosition()

    def _forget_entry(self):
        """From the covers, Back goes to them again, whatever the player had opened before."""

        if self.own_profile.entry_page != "collection":
            self.own_profile.entry_page = None

    def show_artist(self, text, is_here=False):
        """text: the artist, as it's written in an album or in a song. is_here: from the player, with this page already
        in sight. If it's the one of the artist, they say so."""

        artist = pick_artist(text, self.song_artists)

        if self.own_profile.page_id == "artist":
            if artist == self.artist:
                if is_here:
                    self.artist_page.point_at_picture()

                return

            if self.trail and self.trail[-1][:2] == ("artist", artist):
                self.go_back()
                return

            self._add_to_trail()

        elif self.own_profile.page_id == "album":
            if self.trail and self.trail[-1][:2] == ("artist", artist):
                self.go_back()
                return

            self._add_to_trail()
        else:
            self.trail.clear()
            self.is_album_from_profile = False
            self._forget_entry()

        self.artist = artist
        self.own_profile.show("artist")

    def is_artist_shown(self, text):
        """Whether you are in the page of this artist: "Go to artist" would do nothing there."""
        return self.own_profile.page_id == "artist" and pick_artist(text, self.song_artists) == self.artist

    def get_album_artist(self, album=None):
        """Whose album it is (the open one, if none is given), or None if it's from several or from nobody known."""

        album = album or self.album

        if album is None or not album.sort_name or album.is_compilation:
            return None

        return pick_artist(album.artist, self.song_artists)

    def go_up_to_artist(self):
        """From the path of an album, to whose it is: as you left the page if you come from it, even some albums ago."""

        artist = self.get_album_artist()
        steps = [step[:2] for step in self.trail]

        if ("artist", artist) in steps:
            del self.trail[len(steps) - steps[::-1].index(("artist", artist)):]
            self.go_back()
            return

        self.show_artist(self.album.artist)

    def get_neighbor_artist(self, step):
        """The artist before (-1) or after (1) the one that is open, in the order of the list, or None."""

        # Those of a search, one after another
        query = self.query if self.kind == ARTISTS else ""
        items, small_items = self._split_artists(find_items(self.items[ARTISTS], query))
        ordered = [item for section in (*arrange_items(items, self.artist_order, is_flat=bool(query)),
                                        *arrange_items(small_items, self.artist_order, is_flat=True))
                   for item in section.items]
        sort_name = fold(self.artist or "")[0]
        index = next((index for index, item in enumerate(ordered) if item.sort_name == sort_name), None)

        if index is None or not 0 <= index + step < len(ordered):
            return None

        return ordered[index + step].name

    def show_neighbor_artist(self, step):
        """In its place: Back still goes to where you came from."""

        artist = self.get_neighbor_artist(step)

        if artist is not None:
            self.artist = artist
            self.own_profile.show("artist")

    def go_back(self):
        """To the album or the artist you come from. False if there's none."""

        if not self.trail:
            return False

        page_id, value, self.awaited_position = self.trail.pop()

        if page_id == "album":
            self.album = value
        else:
            self.artist = value

        self.own_profile.show(page_id)
        return True

    def show_folder(self, folder_path):
        """The page of the album in this folder. False if there's none."""

        album = self.get_folder_album(folder_path)

        if album is None:
            return False

        self.show_album(album)
        return True

    def get_folder_album(self, folder_path):
        """The album in this folder. None if its songs aren't one, or if the tags are still being read."""

        if not self.load_items():
            return None

        folder_path = os.path.normpath(folder_path)
        albums = [item for item in self.items[ALBUMS]
                  if folder_path in map(os.path.normpath, item.folder_paths)]
        return albums[0] if len(albums) == 1 else None

    def show_file(self, file_path, is_here=False):
        """Goes to a song: in its album, or among the loose ones. False if it isn't known yet, or not at all.
        is_here: with a page of yours already in sight. If it's the one of the song, the song says so."""

        if not self.load_items():
            self._awaited_path = file_path
            self.own_profile.show("collection")
            return False

        album = next((item for item in self.items[ALBUMS] if file_path in item.file_paths), None)

        if album is None and not (is_here and self.own_profile.page_id == "collection"
                                  and (self.is_song_list or self.row_kinds is not None)
                                  and any(
                                      item.key == (True, file_path) for row in self.rows for item in row
                                      if not isinstance(item, Divider))):
            # A loose one, in its genre or its decade
            album = next((pile for pile in self.get_piles() if file_path in pile.file_paths), None)

        if album is not None:
            is_album_shown = self.own_profile.page_id == "album" and self.album is album
            self.album_page.awaited_path = file_path
            self.album_page.is_awaited_here = is_here and is_album_shown

            if is_album_shown:
                self.album_page.show_awaited_song()
            else:
                self.show_album(album)

            return True

        self.trail.clear()
        self._awaited_view = None
        song = next((item for item in self.items[SONGS] if item.file_path == file_path), None)
        is_here = is_here and self.own_profile.page_id == "collection"
        shown = self._shown
        is_in_search = is_here and any(song in row for row in self.rows)

        if song is not None and not is_in_search and (self.kind != SONGS or self.query):
            # Among all of them: a search could leave it out
            self.reset()
            self._set_kind(SONGS)
            self.has_chosen_kind = True

        if self.own_profile.page_id != "collection":
            self.own_profile.show("collection")
        else:
            self.fill()

        index = next((index for index, row in enumerate(self.rows) if song in row), None)

        if index is None:
            return False

        if is_here and shown == self._shown:
            self._point_at(song, index)
        else:
            self._go_to_row(index)

        return True

    def _find_cell(self, item, index):

        row = self._find_row(index)
        return next((cell for cell in row.cells if cell.item is item), None) if row is not None else None

    def _is_whole(self, cell, tolerance=0):
        """With its ring and its texts, nothing of it is out of the list, or no more than these pixels."""

        success, bounds = cell.compute_bounds(self.scrolled)
        return (success and bounds.get_y() >= RING_MARGIN - tolerance
                and bounds.get_y() + bounds.get_height() <= self.scrolled.get_height() + tolerance)

    def _point_at(self, item, index):
        """It's in the list you are looking at: its cover beats, once it's in sight."""

        if self._pointing_timer_id:
            if item is self._pointed_item:
                # On its way
                return

            GLib.source_remove(self._pointing_timer_id)
            self._pointing_timer_id = 0

        cell = self._find_cell(item, index)

        if cell is not None and self._is_whole(cell):
            cell.point_out()
            return

        self._go_to_row(index)
        self._pointed_item = item
        num_tries = MAX_JUMP_TRIES

        def on_wait():

            nonlocal num_tries
            num_tries -= 1

            if (self.jump_motion.is_held or self.jump_timer_id) and num_tries:
                return GLib.SOURCE_CONTINUE

            self._pointing_timer_id = 0
            cell = self._find_cell(item, index)

            if cell is not None:
                cell.point_out()

            return GLib.SOURCE_REMOVE

        self._pointing_timer_id = GLib.timeout_add(JUMP_WAIT_MS, on_wait)

    def find_cover(self, album):
        """In the list, if it's in sight."""

        if self.kind == LISTENED:
            return self.listened_page.find_cover(album)

        if self.found_page.widget.get_visible():
            return self.found_page.find_cover(album)

        for row in self._get_rows():
            if row.index < len(self.rows) and getattr(self.rows[row.index][0], "album", None) is album:
                row.update_now()
                return row.album_header.cover

            for item, cell in zip(self.rows[row.index] if row.index < len(self.rows) else (), row.cells):
                if item is album:
                    row.update_now()
                    return cell.cell.cover

        return None

    def find_album(self, key):
        return next((item for item in self.items[ALBUMS] if item.key == key), None)

    def play_album(self, file_paths, first_path=None, can_pause=True, list_id=None):
        """All its songs, one after the other, from the first one or this one. The one that is in the player already is
        paused, or goes on. list_id: the list of yours they are from."""

        step = 0 if first_path else 1  # the first one isn't a song you chose
        first_path = first_path or file_paths[0]

        if can_pause and self.get_playing()[0] == first_path:
            self.get_player().toggle()
            return

        self._played_list = (list_id, tuple(file_paths))
        sdopen.open_files(self.own_profile.users_view.window, [first_path], queue=file_paths, step=step)

    # A whole genre #

    def popup_genre_menu(self, widget, genre, pos_x, pos_y):

        if genre not in self.genre_albums:
            return False

        menu = Gio.Menu()
        self.own_profile.append_menu_item(menu, _("Play"), genre, "sdcollection.play-genre")
        self.own_profile.append_menu_item(menu, _("Shuffle"), genre, "sdcollection.shuffle-genre")
        popup_menu_at(widget, menu, pos_x, pos_y)
        return True

    def play_genre(self, genre):
        """Its albums as they are on the page, each one in its order."""

        self.genre_panel.close()
        albums = self.genre_albums.get(genre, ())

        def read():
            file_paths = [song.file_path for album in albums for song in get_album_songs(album)]
            call_from_thread(on_read, file_paths)

        def on_read(file_paths):
            if file_paths:
                self.play_album(file_paths, can_pause=False)

        threading.Thread(target=read, name="DigsikahGenreOrder", daemon=True).start()

    def shuffle_genre(self, genre):
        self.genre_panel.close()
        self.shuffle([file_path for album in self.genre_albums.get(genre, ()) for file_path in album.file_paths])

    # Next, or at the end of the queue #

    def append_next_items(self, menu, file_path, is_album=False):
        """Only after a song: without one, it would be the same as Play."""

        player = self.get_player()

        if player is None or not player.can_add(None if is_album else file_path):
            return

        kind = "-album" if is_album else ""
        self.own_profile.append_menu_item(menu, _("Play next"), file_path, f"sdcollection.next{kind}")
        self.own_profile.append_menu_item(menu, _("Add to queue"), file_path, f"sdcollection.last{kind}")

    def add_song(self, file_path, is_next):
        self._add_files([file_path], read_song_info(file_path).title, is_next)

    def add_album(self, file_path, is_next):

        album = self.find_album((False, file_path))

        if album is not None:
            read_album_songs(album, lambda songs: self._add_files(
                [song.file_path for song in songs], album.title, is_next))

    def _add_files(self, file_paths, title, is_next):

        undo = self.get_player().add_files(file_paths, is_next)

        if undo is not None:
            title = shorten(title, MAX_NOTE_LETTERS)

            if len(file_paths) > 1:
                title = f"{title} · {count_text(len(file_paths), SONGS)}"

            text = _("Playing next: %s") if is_next else _("Added to queue: %s")
            show_note(text % title, undo=undo)

    def popup_item_menu(self, widget, item, pos_x, pos_y, song_list=None, is_cover=False):
        """song_list: the ListItem that a song is in, in its page. is_cover: over the big cover of an album."""

        if item is None:
            return False

        menu = Gio.Menu()

        if isinstance(item, ArtistItem):
            self.own_profile.append_menu_item(menu, _("Play"), item.name, "sdcollection.play-artist")
            self.own_profile.append_menu_item(menu, _("Shuffle"), item.name, "sdcollection.shuffle-artist")
            pictures = Gio.Menu()
            self.artist_page.append_picture_items(pictures, item.name)
            popup_menu_at(widget, join_sections(menu, pictures), pos_x, pos_y)
            return True

        if isinstance(item, ListItem):
            if item.songs:
                self.own_profile.append_menu_item(menu, _("Play"), item.key[0] + str(item.name),
                                                  "sdcollection.play-pile")
                self.own_profile.append_menu_item(menu, _("Shuffle"), item.key[0] + str(item.name),
                                                  "sdcollection.shuffle-pile")

            whole_list = Gio.Menu()
            self.lists.append_list_items(whole_list, item)
            menu = join_sections(menu, whole_list)

            if not menu.get_n_items():
                return False

            popup_menu_at(widget, menu, pos_x, pos_y)
            return True

        if isinstance(item, PileItem):
            self.own_profile.append_menu_item(menu, _("Play"), item.title, "sdcollection.play-pile")
            self.own_profile.append_menu_item(menu, _("Shuffle"), item.title, "sdcollection.shuffle-pile")
            popup_menu_at(widget, menu, pos_x, pos_y)
            return True

        artist = item.artist if item.sort_name and not item.is_compilation else None
        in_list = Gio.Menu()

        if song_list is not None:
            self.lists.append_song_items(in_list, song_list, item.file_path)

        if item.is_song:
            menu = self.create_song_menu(item.file_path, artist, has_album=bool(item.album_title),
                                         except_id=song_list.name if song_list is not None else None)
        else:
            menu = self._create_item_menu(ALBUM, item.file_path, item.folder_path, artist)

        # Only over the big cover, the one it's about
        embed = Gio.Menu()

        if is_cover and not item.is_song and self.album_page.cover_finder.can_embed(item):
            self.own_profile.append_menu_item(embed, _("Embed the cover…"), item.file_path, "sdcollection.embed-cover")

        for section in (in_list, embed):
            if section.get_n_items():
                menu.append_section(None, section)

        popup_menu_at(widget, menu, pos_x, pos_y)
        return True

    def create_song_menu(self, file_path, artist=None, has_album=False, except_id=None):
        """The same for a song everywhere. artist and has_album: where else it can take you."""
        return self._create_item_menu(SONG, file_path, file_path, artist, has_album, except_id)

    def _create_item_menu(self, kind, file_path, shared_path, artist, has_album=False, except_id=None):
        """What to do with it | where it can take you."""

        append_item = self.own_profile.append_menu_item
        commands, places = Gio.Menu(), Gio.Menu()
        append_item(commands, _("Play"), file_path, "sdcollection.play" if kind == SONG else "sdcollection.play-album")
        self.append_next_items(commands, file_path, is_album=kind == ALBUM)
        self.lists.append_add_menu(commands, kind, file_path, except_id=except_id)

        if artist and not self.is_artist_shown(artist):
            append_item(places, _("Go to artist"), artist, "sdcollection.artist")

        if has_album:
            append_item(places, _("Go to album"), file_path, "sdcollection.album")

        append_item(places, _("Show in Shared folders"), shared_path, "sdcollection.show")
        return join_sections(commands, places)

    def add_actions(self, widget):
        """Those of its menus, for a widget where they open."""

        group = Gio.SimpleActionGroup()

        for name, callback, parameter_type in (
            ("jump", lambda _action, index: self.jump_to(self.places[index.get_int32()]), "i"),
            ("play", self.on_play, "s"), ("play-album", self.on_play_album, "s"), ("show", self.on_show, "s"),
            ("embed-cover", self.on_embed_cover, "s"),
            ("review-pictures", self.on_review_pictures, None), ("search-pictures", self.on_search_pictures, None),
            ("next", lambda _action, file_path: self.add_song(file_path.get_string(), is_next=True), "s"),
            ("last", lambda _action, file_path: self.add_song(file_path.get_string(), is_next=False), "s"),
            ("next-album", lambda _action, file_path: self.add_album(file_path.get_string(), is_next=True), "s"),
            ("last-album", lambda _action, file_path: self.add_album(file_path.get_string(), is_next=False), "s"),
            ("shuffle-artist", lambda _action, artist: self.artist_page.shuffle_artist(artist.get_string()), "s"),
            ("play-genre", lambda _action, genre: self.play_genre(genre.get_string()), "s"),
            ("shuffle-genre", lambda _action, genre: self.shuffle_genre(genre.get_string()), "s"),
            ("play-pile", self.on_play_pile, "s"), ("shuffle-pile", self.on_shuffle_pile, "s"),
            ("play-artist", lambda _action, artist: self.artist_page.play_artist(artist.get_string()), "s"),
            ("artist", lambda _action, artist: self.show_artist(artist.get_string()), "s"),
            ("album", lambda _action, file_path: self.show_file(file_path.get_string()), "s")
        ):
            action = Gio.SimpleAction(
                name=name, parameter_type=GLib.VariantType(parameter_type) if parameter_type else None)
            action.connect("activate", callback)
            group.add_action(action)

        self.lists.add_actions(group)
        widget.insert_action_group("sdcollection", group)

    def _find_artists_without_picture(self):
        return sdartistpass.find_artists_without_picture(self.items[ALBUMS], self.items[SONGS], self.song_artists)

    def on_pictures(self, button):
        """With nothing to review, what the button does is the only thing in its menu."""

        if not self.num_unseen:
            self.on_search_pictures()
            return

        menu = Gio.Menu()
        menu.append(ngettext("Review %(num)s picture", "Review %(num)s pictures", self.num_unseen) % {
            "num": humanize(self.num_unseen)}, "sdcollection.review-pictures")

        if num_missing := len(self._find_artists_without_picture()):
            menu.append(ngettext("Search for the one that is missing…", "Search for the %(num)s missing ones…",
                                 num_missing) % {"num": humanize(num_missing)}, "sdcollection.search-pictures")

        popup_menu_at(button, menu)

    def on_search_pictures(self, *_args):
        """With the genre you're looking at, if they're by genres."""

        genre = self.shown_place.title if self.grouping == GENRES and self.shown_place is not None else None
        sdartistpass.start(
            self.own_profile.users_view.window.application, self._find_artists_without_picture(),
            genre, self.filler, self.on_picture_changed)

    # Pictures added without you #

    @staticmethod
    def _find_unseen(artists):

        file_names = read_list(UNSEEN)
        return [item for item in artists if ArtistPicture(item.name).file_name in file_names] if file_names else []

    def _update_picture_tools(self, num_unseen):

        is_shown = self.kind == ARTISTS and sdartistpass.is_available()
        is_running = self.filler.is_running
        self.pictures_button.set_visible(is_shown and not is_running and not self.is_reviewing)
        self.num_unseen = num_unseen
        self.filling_box.set_visible(is_shown and is_running)
        self._show_progress()

    def _show_progress(self):

        if self.filling_box.get_visible():
            self.filling_spinner.start()
            self.filling_label.set_label(_("Searching for pictures: %(num)s of %(total)s") % {
                "num": humanize(self.filler.number), "total": humanize(self.filler.num_total)})
        else:
            self.filling_spinner.stop()

    def _update_filling(self):
        """Another artist is being searched for."""

        if self.kind == ARTISTS and not self.filling_box.get_visible():
            self._update_picture_tools(0)

            if self.adaptive.width:
                self._fit_bar(self.adaptive.width)
        else:
            self._show_progress()

    def on_picture_added(self, artist):
        """Only the one of this artist is read again: the others stay as they are."""

        key = get_picture_key(artist)

        for loader in CoverLoader.loaders:
            loader.forget(key)  # your profile has them too

        if self.artist is not None and get_picture_key(self.artist) == key:
            self.artist_page.update_picture()

        self.found_page.update_picture()

        for row in self._get_rows():
            for cell in row.cells if self.kind == ARTISTS and not row.is_outdated else ():
                if cell.cell.cover.key == key and cell.item is not None:
                    cell.cell.cover.clear()
                    cell.show_item(cell.item, self.get_item_note(cell.item))

    def on_filled(self, num_added, is_yours):

        if self.own_profile.page_id == "collection":
            self._refill()

        if num_added and is_yours:
            sdartistpass.show_num_added(num_added)
        elif is_yours:
            show_note(_("No new pictures found"), INFO_ICON)

    def _refill(self):
        """The list where it was."""

        place = self._get_first_in_sight() if self._shown is not None and self.list_box.get_mapped() else None
        shown = self._shown
        self.fill()

        if place is not None and self._shown not in {None, shown}:
            self._put_in_place(*place)

    def _set_reviewing(self, is_reviewing):
        self.is_reviewing = is_reviewing
        self.fill()

    def on_review_pictures(self, *_args):
        self._set_reviewing(True)

    def on_change_pictures(self, file_names, on_done):
        """on_done(): of those with these file names, the ones you wanted have another picture, or none."""

        artists = [artist for artist in list_artists(self.items[ALBUMS], self.items[SONGS], self.song_artists)
                   if ArtistPicture(artist.name).file_name in file_names]

        def on_closed():
            self.on_picture_changed()
            on_done()

        sdartistpass.change(self.own_profile.users_view.window.application, artists, on_closed)

    def open_artist(self, _cell, item):
        self.open_item(item)

    def on_picture_changed(self):
        """Of one artist or of many: read again, wherever they are."""

        if self.own_profile.page_id == "collection":
            self._refill()

        self.pictures = CoverLoader(max_covers=MAX_PICTURES)
        self.review.update()
        self.artist_page.update_picture()
        self.found_page.update_picture()

        for row in self._get_rows():
            if self.kind == ARTISTS and not row.is_outdated:
                for cell in row.cells:
                    cell.cell.cover.clear()

                row.bind(row.index)

    def on_play(self, _action, parameter):

        file_path = parameter.get_string()

        if self.own_profile.page_id == "album":
            self.play_album(self.album_page.get_file_paths(), file_path, can_pause=False,
                            list_id=self.album_page.get_list_id())
        elif self.own_profile.page_id == "artist":
            self.artist_page.play_songs(file_path)
        elif self.is_only_found_shown():
            self.play_album(self.found_page.get_file_paths(), file_path, can_pause=False)
        else:
            self.play_song(file_path, can_pause=False)

    def on_play_album(self, _action, parameter):

        if (album := self.find_album((False, parameter.get_string()))) is not None:
            self.play_whole_album(album)

    def play_whole_album(self, album):
        read_album_songs(album, lambda songs: self.play_album([song.file_path for song in songs], can_pause=False))

    def _find_pile(self, name):
        """By the title of a genre or a decade, or by the id of a list: two things could be called the same."""

        return next((pile for pile in [*self.items[LISTS], *self.get_piles()]
                     if name == (f"list{pile.name}" if isinstance(pile, ListItem) else pile.title)), None)

    def on_play_pile(self, _action, parameter):
        if (pile := self._find_pile(parameter.get_string())) is not None:
            self.play_album(list(pile.file_paths), can_pause=False, list_id=get_list_id(pile))

    def on_shuffle_pile(self, _action, parameter):
        if (pile := self._find_pile(parameter.get_string())) is not None:
            self.shuffle(pile.file_paths, get_list_id(pile))

    def on_embed_cover(self, _action, parameter):

        album = self.find_album((False, parameter.get_string()))

        if album is not None:
            self.album_page.cover_finder.embed_own(album)

    def on_show(self, _action, parameter):
        self.own_profile.show_shares(parameter.get_string())


class AlbumSong(NamedTuple):
    file_path: str
    title: str
    artist: str
    number: int
    disc: int
    duration: "float | None"
    size: int
    attributes: FileAttributes


def _get_number(value):
    found = NUMBER_PATTERN.match(str(value or ""))
    return int(found.group()) if found else 0


def read_song(file_path):

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        size = os.stat(encode_path(file_path)).st_size
        tag = TinyTag.get(encode_path(file_path), tags=True, duration=True, image=False)

    except Exception:  # pylint: disable=broad-except
        # Gone, or not what its name says: its name still tells where it goes
        name = os.path.basename(file_path)
        title = get_song_title(file_path)
        number = 0 if name.startswith(title) else _get_number(name)
        return AlbumSong(file_path, title, "", number, 0, None, 0, FileAttributes())

    is_lossless = bool(tag.bitdepth)
    attributes = FileAttributes(bitrate=round(tag.bitrate) if tag.bitrate and not is_lossless else None,
                                sample_rate=tag.samplerate if is_lossless else None, bit_depth=tag.bitdepth)
    artist = format_artist(tidy_tag(tag.artist))
    return AlbumSong(file_path, get_song_title(file_path, artist, tidy_tag((tag.title or "").strip())), artist,
                     _get_number(tag.track), _get_number(tag.disc), tag.duration, size, attributes)


def _is_same_songs(songs, other_songs):
    """What the page says of them. The attributes have no equality of their own."""
    return [song[:-1] for song in songs] == [song[:-1] for song in other_songs]


def _fill_discs(songs):
    """When only some songs say which disc they are in, the others are in the one of their folder ("CD2") or, all
    together, in the first one: apart, there would be two "Disc 1"."""

    discs = {}

    for song in songs:
        if song.disc:
            discs.setdefault(os.path.dirname(song.file_path), set()).add(song.disc)

    def get_disc(song):

        folder_path = os.path.dirname(song.file_path)
        found = discs.get(folder_path)

        if song.disc or not found:
            return song.disc

        return min(found) if get_album_folder(folder_path) != folder_path else 1

    return [song._replace(disc=get_disc(song)) for song in songs]


def get_album_songs(album):
    """[AlbumSong], in the order of the album. It reads the files."""

    songs = [read_song(file_path) for file_path in album.file_paths]

    if isinstance(album, PileItem):
        return songs

    return sort_album_songs(songs)


def sort_album_songs(songs):
    return sorted(_fill_discs(songs), key=lambda song: (
        song.disc, os.path.dirname(song.file_path), song.number, song.file_path.casefold()))


def read_album_songs(album, callback):
    """callback([AlbumSong]). In a thread: the disk may be slow."""

    threading.Thread(target=lambda: call_from_thread(callback, get_album_songs(album)), name="DigsikahAlbum",
                     daemon=True).start()


class AlbumPage:
    """One of your albums: its cover and what it is, its songs, and the others you have by the artist.
    Or a pile of loose songs, that is one more of them."""

    def __init__(self, collection_page, max_width=None):

        self.collection_page = collection_page
        self.own_profile = collection_page.own_profile
        max_width = max_width or self.own_profile.CONTENT_WIDTH
        self.album = None
        self.songs = []
        self.song_list = None
        self.play_icon = self.play_label = self.play_button = None
        self.add_button = self.order_dropdown = None  # of a list
        self.add_flyout = AddSongsFlyout(self)
        self.box = Gtk.Box(spacing=12, valign=Gtk.Align.START, hexpand=True)
        self.adaptive = AdaptiveWidth(self.box, 480, self.on_width)
        self.is_stacked = False
        self.scrolled = Gtk.ScrolledWindow(child=Clamp(self.adaptive, max_width),
                                           hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.widget = self.scrolled
        add_unselect_on_empty_click(self.scrolled, self)
        self.is_listening = False
        self.width = max_width
        self.other_cells = []
        self.cover = None
        self.cover_finder = CoverFinder(lambda: self.own_profile.users_view.window, self._get_shown_album,
                                        self._on_cover_placed)
        self.is_showing_all = False  # the songs of a pile, if there are many
        self.is_filled = False       # with its songs, or tired of waiting for them
        self.selected_path = None
        self.awaited_path = None     # the song to go to, once it's there
        self.is_awaited_here = False  # asked for with its album already in sight
        self._read_songs = {}        # album key: [AlbumSong], of the last ones and those you can open from here

    def on_width(self, width):

        self.width = width / get_ui_scale()

        if self._update_layout() and self._is_shown() and self.album is not None:
            self._fill()

        for cell in self.other_cells:
            cell.cell.cover.set_size(self._get_other_size())

        return GLib.SOURCE_REMOVE

    def _update_layout(self):
        """Whether what fits side by side has changed."""

        was_stacked, self.is_stacked = self.is_stacked, self.width < self.own_profile.STACKED_WIDTH
        return self.is_stacked != was_stacked

    def _is_shown(self):
        return self.own_profile.page_id == "album"

    def refresh(self):

        album = self.collection_page.album

        if isinstance(album, ListItem):
            # As it is now: it may have other songs since you left it
            album = self.collection_page.album = self.collection_page.lists.lists.get_item(album.name) or album

        position = self.collection_page.take_awaited_position()
        self.is_showing_all = position.is_showing_all
        self._open(album, position.value)

    def _open(self, album, value=0):

        self._listen()

        if album is self.album and self.songs:
            self._fill()
            scroll_to_value(self.scrolled, value)
            return

        self.album = album
        self.songs = self._read_songs.get(album.key, [])
        self.selected_path = None
        self.is_filled = False
        self.scrolled.get_vadjustment().set_value(0)

        if value:
            scroll_to_value(self.scrolled, value)

        def on_read(songs):

            self._keep_songs(album, songs)
            self.collection_page.keep_durations(songs)

            if self.album is album:
                if not self.is_filled or not _is_same_songs(songs, self.songs):
                    self.songs = songs
                    self._fill()

                self._read_others()

        def on_late():
            if self.album is album and not self.is_filled:
                self._fill()

            return GLib.SOURCE_REMOVE

        if self.songs or not self.own_profile.page_motion.is_held:
            self._fill()
        else:
            # The page you come from is still in sight: this one is made once, with its songs
            GLib.timeout_add(SONGS_WAIT_MS, on_late)

        read_album_songs(album, on_read)

    def update_list(self, album):
        """The same list, with a change: you are still where you were in it."""

        value = self.scrolled.get_vadjustment().get_value()
        focus = self.own_profile.users_view.window.widget.get_focus()
        had_focus = focus is not None and self.song_list is not None and focus.is_ancestor(self.song_list)
        focused_index = focus.get_index() if had_focus and isinstance(focus, Gtk.ListBoxRow) else 0
        self.album = album
        self._fill()
        self.add_flyout.update()
        scroll_to_value(self.scrolled, value)

        if had_focus and self.song_list is not None and album.songs:
            # On the song that moved, or on the one after the song that is gone
            row = self.song_list.song_rows.get(self.selected_path) or self.song_list.get_row_at_index(
                min(focused_index, self.song_list.num_songs - 1))
            row.grab_focus()

        if any(song.file_path not in {song.file_path for song in self.songs} for song in album.songs):
            read_album_songs(album, lambda songs: self._on_list_read(album, songs))

    def _on_list_read(self, album, songs):

        self.collection_page.keep_durations(songs)

        if self.album is album:
            self.songs = songs
            self._keep_songs(album, songs)
            self.update_list(album)

    def choose_song(self, file_path):
        self.selected_path = file_path

    def get_position(self):
        return PagePosition(self.scrolled.get_vadjustment().get_value(), self.is_showing_all)

    def get_file_paths(self):
        """In the order of the page. Those of a pile are known before they are read."""
        return list(self.album.file_paths) if self._is_pile() else [song.file_path for song in self.songs]

    def get_list_id(self):
        return get_list_id(self.album)

    def _is_pile(self):
        return isinstance(self.album, PileItem)

    def _keep_songs(self, album, songs):

        self._read_songs.pop(album.key, None)
        self._read_songs[album.key] = songs

        while len(self._read_songs) > MAX_READ_ALBUMS:
            del self._read_songs[next(iter(self._read_songs))]

    def _read_others(self):
        """The ones that are a click away, so that they open at once."""

        for album in self._get_others():
            if album.key not in self._read_songs:
                read_album_songs(album, lambda songs, album=album: self._keep_songs(album, songs))

    def find_cover(self, album):

        if album is self.album:
            return self.cover

        return next((cell.cell.cover for cell in self.other_cells if cell.item is album), None)

    def _get_shown_album(self):
        return self.album if self._is_shown() and self.widget.get_mapped() else None

    def _on_cover_placed(self, album):

        if self.album is not None and self.album.key == album.key:
            self._fill()

    def _listen(self):
        """To mark the song that is playing."""

        player = self.collection_page.get_player()

        if player is not None and not self.is_listening:
            self.is_listening = True
            player.file_callbacks.append(self._update_playing)

    def _fill(self):

        self.is_filled = True
        self.add_button = self.order_dropdown = None
        release_children(self.box)
        self.box.set_orientation(Gtk.Orientation.VERTICAL if self.is_stacked else Gtk.Orientation.HORIZONTAL)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.START)
        left.append(self._build_card())
        self.box.append(left if self.is_stacked else FixedColumn(left))
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        right.append(self._build_songs())
        self.box.append(right)
        others = self._get_others()
        self.other_cells = []

        if others:
            self._add_others(others, right)

        self._update_playing()
        self.show_awaited_song()

    def _add_others(self, others, column):
        column.append(self._build_others(others))

    def show_awaited_song(self):
        """In a long album it can be below what is in sight."""

        row = self.song_list.song_rows.get(self.awaited_path) if self.song_list is not None else None

        if row is None and self._is_pile() and not self.is_showing_all and self.awaited_path in self.album.file_paths:
            self.on_show_all()
            return

        if row is None:
            return

        is_here, self.is_awaited_here = self.is_awaited_here, False
        self.awaited_path = None

        def show():
            if row.get_mapped():
                self.scrolled.get_child().scroll_to(row, None)

                if is_here:
                    sdhere.light_up(row)

            return GLib.SOURCE_REMOVE

        # With the new songs in their place
        GLib.timeout_add(JUMP_WAIT_MS, show)

    def _build_card(self):

        album = self.album
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.START)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-dash-box")
        # In a narrow window, the texts beside the cover: under it, half of the card would be empty
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if self.is_stacked else Gtk.Orientation.VERTICAL,
                          spacing=MARGIN, margin_start=MARGIN, margin_end=MARGIN, margin_top=MARGIN,
                          margin_bottom=MARGIN)
        card.append(content)

        self.cover = cover = Cover(STACKED_COVER_SIZE if self.is_stacked else ALBUM_COVER_SIZE)

        if isinstance(album, ListItem):
            cover.set_icon_name(get_list_icon(album))

        cover.set_valign(Gtk.Align.START)
        self._show_cover(cover)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)

        # The cover itself lets the clicks through
        cover_box = Gtk.Overlay(child=cover) if self._is_pile() else self.cover_finder.wrap(
            cover, album, self.collection_page.covers)
        add_context_click(cover_box, lambda pos_x, pos_y: self.collection_page.popup_item_menu(
            cover_box, album, pos_x, pos_y, is_cover=True))
        content.append(cover_box)

        if self._is_pile():
            content.append(texts)
            self._fill_pile_texts(texts)
            return card

        content.append(texts)
        texts.append(self._build_names())
        buttons = self._build_play_button()
        # The icon of the section where it takes you; a plain folder is any folder
        icon_and_label = self.own_profile._icon_and_label  # pylint: disable=protected-access
        show_button = Gtk.Button(child=icon_and_label("sd-shared-folder-symbolic", _("Folders")),
                                 tooltip_text=_("Show in Shared folders"))
        set_name(show_button, _("Show in Shared folders"))
        show_button.connect("clicked", lambda *_args: self.own_profile.show_shares(self._get_path_to_show()))
        buttons.append(show_button)
        texts.append(buttons)
        self._add_details(texts)
        return card

    def _get_path_to_show(self):
        return self.album.folder_path

    def _build_names(self):
        """Whose it is and, under it, the album, its year and its genre, beside the photo of the artist: a button that
        opens the artist."""

        # The album is already the title of the page: what stands out here is whose it is
        album = self.album
        artist = get_artist_text(album)
        artist_name = self.collection_page.get_album_artist(album)
        artist_label = limit_lines(new_label(artist, css_classes=("sd-subtitle",), wrap=True))
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)

        if artist_name:
            artist_line = Gtk.Box(spacing=8)
            artist_line.append(artist_label)
            artist_line.append(
                Gtk.Image(icon_name="sd-chevron-right-symbolic", css_classes=["sd-album-artist-arrow"]))
            names.append(artist_line)
        else:
            names.append(artist_label)

            if album.is_compilation:
                artist_label.set_tooltip_text(_("Various artists"))
                set_name(artist_label, _("Various artists"))

        num_lines = 1

        if fold(album.title)[0] != fold(artist)[0]:
            names.append(tie_label_words(limit_lines(new_label(album.title, css_classes=("sd-body",), wrap=True))))
            num_lines += 1

        year_and_genre = " · ".join(part for part in (str(album.year or ""), album.genre) if part)

        if year_and_genre:
            names.append(limit_lines(new_label(year_and_genre, css_classes=("sd-body", "sd-t2"), wrap=True)))
            num_lines += 1

        if not artist_name:
            return names

        circle = ArtistCircle(ALBUM_ARTIST_SIZE)
        circle.show_artist(artist_name, self.collection_page.pictures)

        if num_lines == 1:
            circle.set_valign(Gtk.Align.CENTER)
        else:
            # Centred on the letters, that are 1 px under the middle of their lines. If a name takes more than one, the
            # photo stays by the first ones
            circle.set_valign(Gtk.Align.START)
            circle.set_margin_top(5 if num_lines == 2 else 15)

        content = Gtk.Box(spacing=12)
        content.append(circle)
        content.append(names)
        button = Gtk.Button(child=content, halign=Gtk.Align.START, tooltip_text=_("Go to artist"))
        add_css_class(button, "flat")
        add_css_class(button, "sd-album-artist")
        button.connect("clicked", lambda *_args: self.collection_page.show_artist(album.artist))
        return button

    def _get_details(self):
        """How its files are."""

        if not self.songs:
            return ""

        qualities = {format_quality(os.path.basename(song.file_path), song.attributes) for song in self.songs}

        if len(qualities) > 1:
            # Each song at its own bitrate: only the formats
            qualities = {format_quality(os.path.basename(song.file_path), None) for song in self.songs}

        size = sum(song.size for song in self.songs)
        # Without a size, when the disk isn't there
        return " · ".join(part for part in (", ".join(sorted(qualities)), human_size(size) if size else "") if part)

    def _add_details(self, texts):
        """Under a line, after what can be done with it."""

        details = self._get_details()

        if details:
            texts.append(Gtk.Separator(margin_top=MARGIN))
            label = new_label(details, css_classes=("sd-t2", "sd-small"), wrap=True)
            label.set_margin_top(12)
            texts.append(label)

    def focus_play(self, num_tries=FOCUS_TRIES):
        """An album that was opened with the keyboard: Enter plays it, once its card is there. If you do something else
        meanwhile, nothing takes the focus from it."""

        window = self.collection_page.own_profile.users_view.window.widget
        focus = window.get_focus()
        album = self.album

        def look():

            if (self.collection_page.own_profile.page_id != "album" or self.album is not album
                    or window.get_focus() is not focus):
                return False

            if self.is_filled and self.play_button is not None and self.play_button.get_mapped():
                self.play_button.grab_focus()
                window.set_focus_visible(True)
                return False

            nonlocal num_tries
            num_tries -= 1
            return num_tries > 0

        GLib.timeout_add(JUMP_WAIT_MS, look)

    def _build_play_button(self):
        """In a box, for what comes after it."""

        play_content = Gtk.Box(spacing=8)
        self.play_icon = Gtk.Image(icon_name="sd-play-filled-symbolic")
        self.play_label = Gtk.Label(label=_("Play"))
        play_content.append(self.play_icon)
        play_content.append(self.play_label)
        buttons = Gtk.Box(spacing=8, margin_top=16)
        play_button = self.play_button = Gtk.Button(child=play_content, sensitive=bool(self.get_file_paths()))
        add_css_class(play_button, "suggested-action")
        play_button.connect("clicked", self.on_play_clicked)
        buttons.append(play_button)
        return buttons

    def _fill_pile_texts(self, texts):

        # How many they are and how long is said over them, as of an album
        pile = self.album
        years = [song.year for song in pile.songs if song.year]
        buttons = self._build_play_button()

        if years and not isinstance(pile, ListItem):
            first, last = min(years), max(years)
            texts.append(new_label(
                str(first) if first == last else f"{first}–{last}", css_classes=("sd-body", "sd-t2")))
        else:
            buttons.set_margin_top(0)

        shuffle_button = Gtk.Button(child=self.own_profile._icon_and_label(  # pylint: disable=protected-access
            "sd-shuffle-symbolic", _("Shuffle")))
        shuffle_button.connect("clicked", lambda *_args: self.collection_page.shuffle(
            pile.file_paths, get_list_id(pile)))
        shuffle_button.set_sensitive(bool(pile.songs))
        buttons.append(shuffle_button)

        if isinstance(pile, ListItem) and (pile.name != FAVORITES or pile.songs):
            buttons.append(self.collection_page.lists.create_menu_button(pile))

        texts.append(buttons)

    def _show_cover(self, cover):
        """The one the collection has already read, at once."""

        album = self.album
        texture = self.own_profile.page_motion.texture if self.own_profile.page_id == "album" else None

        if texture is not None:
            cover.show_texture(album.key, texture)
        else:
            cover.show_album(album.key, album, self.collection_page.covers)

        self.collection_page.sharpen_cover(cover, album, ALBUM_COVER_SIZE)

    def _build_songs(self):

        if self._is_pile():
            return self._build_pile_songs()

        duration = sum(song.duration or 0 for song in self.songs)
        box = self._create_songs_box(
            count_text(len(self.album.file_paths), SONGS), format_duration(duration) if duration else "")
        self.song_list = AlbumSongs(self.collection_page, self.album, self.songs, is_narrow=self.is_stacked)
        box.append(self.song_list)
        self._listen_to_list()
        return box

    def _create_songs_box(self, count, duration, controls=()):
        return self.own_profile.create_dash_box(count, controls, duration)

    def _build_add_button(self):

        self.add_button = Gtk.Button(child=self.own_profile._icon_and_label(  # pylint: disable=protected-access
            "sd-add-symbolic", _("Add songs")))
        self.add_button.connect("clicked", self.add_flyout.open)
        return self.add_button

    def _build_list_controls(self):

        controls = []

        if len(self.album.songs) > 1:
            names = {OWN_ORDER: _("Your order"), NEWEST: _("Recently added"), ARTIST: _("Artist"), TITLE: _("Title"),
                     YEAR: _("Years")}
            self.order_dropdown = create_dropdown([names[order] for order in ORDERS], valign=Gtk.Align.CENTER)
            self.order_dropdown.set_selected(ORDERS.index(self.collection_page.lists.lists.get_order(self.album.name)))
            self.order_dropdown.update_property([Gtk.AccessibleProperty.LABEL], [_("Sort by")])
            self.order_dropdown.connect("notify::selected", self._on_order_selected)
            sort_box = Gtk.Box(spacing=8)

            if not self.is_stacked:
                sort_box.append(new_label(_("Sort by"), css_classes=("sd-t2",), ellipsize=False))

            sort_box.append(self.order_dropdown)
            controls.append(sort_box)

        controls.append(self._build_add_button())
        return controls

    def _on_order_selected(self, dropdown, _parameter):

        list_id, order = self.album.name, ORDERS[dropdown.get_selected()]

        def set_order():
            # Its list has closed: the page is made again, and it with it
            self.collection_page.lists.set_order(list_id, order)

            if self.order_dropdown is not None and self.order_dropdown.get_mapped():
                self.order_dropdown.grab_focus()

        idle_add(set_order)

    def _build_pile_songs(self):

        songs = self.album.songs
        duration = self.collection_page.get_duration(songs)
        is_list = isinstance(self.album, ListItem)
        box = self._create_songs_box(
            count_text(len(songs), SONGS) if songs else _("Songs"), format_duration(duration) if duration else "",
            self._build_list_controls() if is_list and songs else ())
        missing_line = self._build_missing_line()

        if missing_line is not None:
            box.append(missing_line)

        if not self.album.songs:
            self.song_list = None

            if missing_line is None:
                box.append(self._build_empty_list())

            return box

        self.song_list = PileSongs(
            self.collection_page, self.album, self.songs, is_showing_all=self.is_showing_all)
        box.append(self.song_list)

        if self.song_list.num_songs < len(self.album.songs):
            show_button = Gtk.Button(label=_("Show all %s") % humanize(len(self.album.songs)), halign=Gtk.Align.START,
                                     margin_start=MARGIN, margin_top=12, margin_bottom=MARGIN)
            show_button.connect("clicked", self.on_show_all)
            box.append(show_button)

        self._listen_to_list()
        return box

    def _build_empty_list(self):

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.own_profile.fill_empty_box(
            content, get_list_icon(self.album) if self.album.name == FAVORITES else "sd-music-note-symbolic",
            _("This list is empty"),
            _("Click the heart of the songs you like most.") if self.album.name == FAVORITES
            else _("Add songs from here, or by right-clicking any song or album."), self._build_add_button(),
            is_large=True)
        return content

    def _build_missing_line(self):
        """The songs of a list that can't be found: it remembers them, in case their disk is away."""

        lists = self.collection_page.lists
        num_songs = lists.lists.get_num_missing(self.album.name) if isinstance(self.album, ListItem) else 0

        if not num_songs:
            return None

        line = Gtk.Box(spacing=12)
        add_css_class(line, "sd-list-missing")
        line.append(Gtk.Image(icon_name=INFO_ICON, css_classes=["sd-t2"]))
        text = new_label(ngettext("%(num)s song isn't in your shared folders now.",
                                  "%(num)s songs aren't in your shared folders now.", num_songs) % {
                                      "num": humanize(num_songs)}, css_classes=("sd-body",), wrap=True)
        text.set_hexpand(True)
        line.append(text)
        button = Gtk.Button(label=_("Remove them from the list") if num_songs > 1 else _("Remove it from the list"),
                            valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda *_args: lists.remove_missing(self.album.name))
        line.append(button)
        return line

    def on_show_all(self, *_args):
        self.is_showing_all = True
        self._fill()

    def _listen_to_list(self):

        if self.selected_path in self.song_list.song_rows:
            self.song_list.select_row(self.song_list.song_rows[self.selected_path])

        self.song_list.connect("row-selected", self._on_song_selected)

    def _on_song_selected(self, _song_list, row):
        if row is not None:
            self.selected_path = row.sd_file_path

    def unselect_all(self):

        self.selected_path = None

        if self.song_list is not None:
            self.song_list.unselect_all()

    def on_play_clicked(self, *_args):
        """The whole album, or a pause in the song of it that is in the player."""

        file_path = self.collection_page.get_playing()[0]
        file_paths = self.get_file_paths()
        list_id = self.get_list_id()

        if list_id is not None and not self.collection_page.is_in_player(self.album):
            # Its song may be playing, but from somewhere else
            self.collection_page.play_album(file_paths, can_pause=False, list_id=list_id)
            return

        self.collection_page.play_album(
            file_paths, file_path if file_path in file_paths else None, list_id=list_id)

    def _update_playing(self):

        # Its other albums too: an album goes on with the one below, and one that was playing would stay marked
        for cell in self.other_cells:
            cell.update_playing()

        if self.song_list is None:
            return

        is_playing = self.collection_page.get_playing()[1]
        self.song_list.update_playing()

        if self.play_label is not None:
            is_playing = is_playing and self._is_in_player()
            self.play_label.set_label(_("Pause") if is_playing else _("Play"))
            self.play_icon.set_from_icon_name("sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic")

    def _is_in_player(self):
        """What the button plays, and pauses."""
        return self.collection_page.is_in_player(self.album)

    def _find_others(self):
        """The latest ones first."""

        if self.album.is_compilation or not self.album.sort_name:
            return []

        others = [item for item in self.collection_page.items[ALBUMS]
                  if item.sort_name == self.album.sort_name and item.key != self.album.key]
        others.sort(key=lambda item: (-(item.year or 0), item.title.casefold()))
        return others

    def _get_others(self):
        # With too many, the latest ones, and in the same order as in the page of the artist
        others = self._find_others()
        return sorted(others[:MORE_COLUMNS], key=lambda item: get_release_order(item.year, item.title))

    def _get_other_size(self):
        """As high as they are wide: the covers share the width of their box."""

        width = self.width if self.is_stacked else self.width - (ALBUM_COVER_SIZE + 2 * MARGIN) - 12
        return (width - 2 * MARGIN - (MORE_COLUMNS - 1) * 12) / MORE_COLUMNS

    def on_show_artist_songs(self, *_args):
        """All the albums of the artist, also this one, one under the other."""
        self.collection_page.artist_page.is_asked_for_songs = True
        self.collection_page.show_artist(self.album.artist)

    def _build_others(self, others):

        songs_button = Gtk.Button(label=_("Show all albums"))
        songs_button.connect("clicked", self.on_show_artist_songs)
        box = self.own_profile.create_dash_box(_("Other albums"), (songs_button,))
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=12, margin_start=MARGIN, margin_end=MARGIN,
                        margin_top=MARGIN, margin_bottom=MARGIN)

        for column in range(MORE_COLUMNS):
            if column >= len(others):
                grid.attach(Gtk.Box(hexpand=True), column, 0, 1, 1)
                continue

            cell = CollectionCell(self._get_other_size(), self.collection_page)
            self.other_cells.append(cell)
            # They are by the artist of this one, who is said above: only one with others too says so
            cell.show_item(others[column], str(others[column].year or ""), has_artist=others[column].is_compilation)
            grid.attach(cell, column, 0, 1, 1)

        box.append(grid)
        return box


class FoundPage(AlbumPage):
    """The only thing that a search has found, an album or a song of one, with what there is around it: its album, with
    the song chosen in it, and the others that you have by the artist. Under the tabs and the field, in the place of
    the list."""

    def __init__(self, collection_page):

        self.song = None  # None if it's an album
        self.has_side = False
        self.side_covers = []
        super().__init__(collection_page, collection_page.own_profile.WIDE_CONTENT_WIDTH)
        self.scrolled.set_vexpand(True)

    def _update_layout(self):
        had_side, self.has_side = self.has_side, self.width >= SIDE_ALBUMS_WIDTH
        return super()._update_layout() or self.has_side != had_side

    def _is_shown(self):
        return self.collection_page.is_only_found_shown()

    def _get_album(self, item):
        return self.collection_page.get_album_of(item) if item.is_song else item

    def read_ahead(self, item):
        """While you may still be typing."""

        album = self._get_album(item)

        if album.key not in self._read_songs:
            read_album_songs(album, lambda songs: self._keep_songs(album, songs))

    def show_item(self, item):

        album, song = self._get_album(item), item if item.is_song else None
        is_same_song = (song and song.file_path) == (self.song and self.song.file_path)

        if album is self.album and is_same_song:
            return

        width = self.collection_page.adaptive.width

        if width:
            # As it's going to be, so that it's made once
            self.width = min(width / get_ui_scale(), self.own_profile.WIDE_CONTENT_WIDTH)
            self._update_layout()

        self.song = song

        if not is_same_song:
            self.selected_path = None

        self._open(album)

    def update_picture(self):
        if self.album is not None:
            self._fill()

    def focus_first(self):

        if self.play_button is None or not self.play_button.get_mapped():
            # It has just taken the place of the list
            self.collection_page.call_when_painted(
                lambda: self.play_button is not None and self._is_shown() and self.play_button.grab_focus())
            return True

        return self.play_button.grab_focus()

    def find_cover(self, album):
        return super().find_cover(album) or next(
            (cover for item, cover in self.side_covers if item is album), None)

    def _get_path_to_show(self):
        return self.song.file_path if self.song is not None else super()._get_path_to_show()

    def _build_names(self):
        """The song and, under it, whose it is, its year and its genre."""

        if self.song is None:
            return super()._build_names()

        song, album = self.song, self.album
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        names.append(limit_lines(new_label(song.title, css_classes=("sd-subtitle",), wrap=True)))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        artist_name = pick_artist(song.artist, self.collection_page.song_artists) if song.artist else None
        artist_label = limit_lines(new_label(get_artist_text(song), css_classes=("sd-body",), wrap=True))

        if artist_name:
            artist_line = Gtk.Box(spacing=8)
            artist_line.append(artist_label)
            artist_line.append(
                Gtk.Image(icon_name="sd-chevron-right-symbolic", css_classes=["sd-album-artist-arrow"]))
            texts.append(artist_line)
        else:
            texts.append(artist_label)

        year_and_genre = " · ".join(filter(None, (str(song.year or album.year or ""), song.genre or album.genre)))

        if year_and_genre:
            texts.append(limit_lines(new_label(year_and_genre, css_classes=("sd-body", "sd-t2"), wrap=True)))

        if not artist_name:
            names.append(texts)
            return names

        circle = ArtistCircle(ALBUM_ARTIST_SIZE)
        circle.set_valign(Gtk.Align.CENTER)
        circle.show_artist(artist_name, self.collection_page.pictures)
        content = Gtk.Box(spacing=12)
        content.append(circle)
        content.append(texts)
        button = Gtk.Button(child=content, halign=Gtk.Align.START, tooltip_text=_("Go to artist"))
        add_css_class(button, "flat")
        add_css_class(button, "sd-album-artist")
        button.connect("clicked", lambda *_args: self.collection_page.show_artist(song.artist))
        names.append(button)
        return names

    def _get_details(self):

        if self.song is None:
            return super()._get_details()

        song = next((song for song in self.songs if song.file_path == self.song.file_path), None)

        if song is None:
            return ""

        return " · ".join(filter(None, (
            format_time(song.duration) if song.duration else "",
            format_quality(os.path.basename(song.file_path), song.attributes),
            human_size(song.size) if song.size else "")))

    def _create_songs_box(self, count, duration):

        if self.song is None:
            return super()._create_songs_box(count, duration)

        open_button = Gtk.Button(label=_("Go to album"))
        open_button.connect("clicked", lambda *_args: self.collection_page.open_item(self.album, self.song.file_path))
        note = " · ".join(filter(None, (count, duration)))
        box = self.own_profile.create_dash_box(self.album.title, (open_button,), note=note)
        # A long title gives way, not how much there is
        title_label = box.get_first_child().get_first_child()
        title_label.set_ellipsize(Pango.EllipsizeMode.END)
        full_text_when_cut(title_label)
        title_label.get_next_sibling().set_ellipsize(Pango.EllipsizeMode.NONE)
        return box

    def _listen_to_list(self):

        if self.selected_path is None and self.song is not None:
            self.selected_path = self.song.file_path

        super()._listen_to_list()

    def on_play_clicked(self, *_args):
        """From the song that was found to the end of its album."""

        if self.song is None:
            super().on_play_clicked()
            return

        self.collection_page.play_album(self.get_file_paths() or [self.song.file_path], self.song.file_path)

    def _is_in_player(self):
        return self.collection_page.is_in_player(self.album if self.song is None else self.song)

    def _get_others(self):
        return self._find_others()[:MAX_SIDE_ALBUMS] if self.has_side else super()._get_others()

    def _fill(self):
        self.side_covers = []
        super()._fill()

    def _add_others(self, others, column):

        if not self.has_side:
            super()._add_others(others, column)
            return

        box = self.own_profile.create_dash_box(_("Other albums"))
        box.set_size_request(ALBUM_COVER_SIZE + 2 * MARGIN, -1)
        album_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        set_name(album_list, _("Other albums"))

        for css_class in ("sd-rows", "sd-album-songs", "sd-artist-songs"):
            add_css_class(album_list, css_class)

        for album in others:
            album_list.append(self._build_side_album(album))

        album_list.connect("row-activated", lambda _list, row: self.collection_page.open_item(row.sd_album))
        box.append(album_list)
        self.box.append(FixedColumn(box))

    def _build_side_album(self, album):

        content = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8)
        cover = Cover(SIDE_COVER_SIZE)
        cover.show_album(album.key, album, self.collection_page.covers)
        self.side_covers.append((album, cover))
        content.append(cover)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        texts.append(full_text_when_cut(new_label(album.title, css_classes=("sd-body",))))

        if album.year:
            texts.append(new_label(str(album.year), css_classes=("sd-t2", "sd-small")))

        content.append(texts)
        row = Gtk.ListBoxRow(child=content)
        row.sd_album = album
        set_name(row, ", ".join(filter(None, (album.title, str(album.year or "")))))
        add_context_click(row, lambda pos_x, pos_y: self.collection_page.popup_item_menu(row, album, pos_x, pos_y))
        return row
