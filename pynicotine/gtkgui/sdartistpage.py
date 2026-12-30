# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The page of an artist of "Your collection": who it is and the albums you don't have at the left, and at the right
what you have by them, also the songs inside of compilations and of albums of others."""

import random
import threading

from collections import Counter
from datetime import date
from math import ceil

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdalbumsongs import AlbumBlock
from pynicotine.gtkgui.sdalbumsongs import AlbumSongs
from pynicotine.gtkgui.sdalbumsongs import ArtistSongs
from pynicotine.gtkgui.sdalbumsongs import update_hearts
from pynicotine.gtkgui.sdalbumsongs import update_playing_row
from pynicotine.gtkgui.sdartistcell import ArtistCell
from pynicotine.gtkgui.sdartistphotos import PhotoFinder
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import limit_lines
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import first_line_icon
from pynicotine.gtkgui.sdpicturedialog import PictureFrame
from pynicotine.gtkgui.sdmorealbums import MoreAlbums
from pynicotine.gtkgui.sdplacetag import PlaceTag
from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets.columnview import add_unselect_on_empty_click
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdclamp import StickyColumn
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdlinebreaks import LAST_WORD
from pynicotine.gtkgui.widgets.sdlinebreaks import NO_BREAK_SPACE
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.sdviewmotion import ViewMotion
from pynicotine.gtkgui.widgets.sdrelease import release_children
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistplaces import get_places
from pynicotine.sdcollectionitems import ArtistSong
from pynicotine.sdcollectionitems import ArtistTitles
from pynicotine.sdcollectionitems import find_artist_appearances
from pynicotine.sdcollectionitems import find_artist_music
from pynicotine.sdcollectionitems import find_artist_transfers
from pynicotine.sdcollectionitems import find_same_genre
from pynicotine.sdfind import fold
from pynicotine.sdfind import fold_text
from pynicotine.sdmissing import get_search_text
from pynicotine.search import SearchMode
from pynicotine.utils import humanize

LEFT_WIDTH = 290  # as the card of an album: its cover, 16 px at each side and its border
MARGIN = 16
GAP = 12
MAX_COLUMNS = 4
MIN_COLUMNS = 2
MIN_COVER_SIZE = 140
PICTURE_SIZE = LEFT_WIDTH - 2  # from edge to edge of the card
NARROW_PICTURE_SIZE = 224      # beside the texts
INITIAL_HEIGHT = 208
RELATED_COLUMNS = 5
RELATED_SIZE = 104
MAX_TITLE_LINES = 2      # two volumes with the same name are told apart by its end
MAX_ONLY_TITLE_LINES = 3  # of the only album: there is room under it
MAX_SONGS = 8  # the rest, with a click
MAX_FAVORITES = 5
MAX_FIRST_BLOCKS = 4  # albums with their songs: at least what fits in the window


class ArtistPoster(PictureFrame):
    """The picture, up to the edges of the card, that gives it its corners. Beside the texts, as high as them."""

    __gtype_name__ = "DigsikahArtistPoster"

    def __init__(self, child, width, height):

        super().__init__(child, size=width)
        self.height = height
        self.set_halign(Gtk.Align.FILL)
        self.remove_css_class("sd-profile-picture-frame")

    def do_measure(self, orientation, _for_size):
        size = round((self.size if orientation == Gtk.Orientation.HORIZONTAL else self.height) * get_ui_scale())
        return size, size, -1, -1


class ArtistPage:

    def __init__(self, collection_page):

        self.collection_page = collection_page
        self.own_profile = collection_page.own_profile
        self.artist = None
        self.albums = []
        self.songs = []              # [ArtistSong]
        self.appearances = []        # [(album, paths of their songs)], those that aren't theirs
        self.is_showing_all = False
        self.is_showing_related = False
        self.is_showing_songs = config.sections["souldigger"]["collection_artist_view"] == "songs"
        self.is_asked_for_songs = False
        self.is_newest_first = config.sections["souldigger"]["collection_artist_newest"]
        self.album_cells = []
        self.albums_box = self.albums_header = self.order_button = self.order_arrow = None
        self.view_motion = None      # from the covers to the albums with their songs, and back
        self.album_blocks = []       # with their songs
        self.appearance_cells = []
        self.song_rows = {}
        self.chosen_path = None      # the loose song that a click chose
        self.related_cells = []
        self.song_list = None        # of the only album
        self.loose_list = None
        self.favorites_box = None    # where your favorites go; it's there without any too
        self.favorites_list = None
        self.is_showing_favorites = False  # all of them
        self.picture_button = self.play_icon = self.play_label = None
        self.watch_button = None
        self.name_box = None         # under the picture, when it isn't over it
        self.facts_box = None
        self.duration = 0
        self.has_picture = False
        self.is_listening = False
        self.is_stacked = False
        self.width = self.own_profile.CONTENT_WIDTH
        self._read_songs = {}        # path: AlbumSong
        self._songs_by_album = {}    # album key: [AlbumSong]
        self._album_order = []       # the paths of the only album
        self._shown = None
        self._is_starting = False    # reading the order of the songs, to play them

        self.box = Gtk.Box(spacing=GAP, valign=Gtk.Align.START, hexpand=True)
        adaptive = AdaptiveWidth(self.box, 480, self.on_width)
        self.widget = Gtk.ScrolledWindow(child=Clamp(adaptive, self.own_profile.CONTENT_WIDTH),
                                         hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.widget.get_vadjustment().connect("value-changed", self._on_scrolled)
        add_unselect_on_empty_click(self.widget, self)
        self.photo_finder = PhotoFinder(collection_page, lambda: self.artist, self.on_picture_changed)
        self.create_actions(self.widget)
        self.more_albums = MoreAlbums(self.own_profile, self.widget, self._get_own_albums)
        events.connect("souldigger-watched-artist-lost", self._on_watched_artist_lost)

    def on_width(self, width):

        num_columns = self._get_num_columns()
        self.width = width / get_ui_scale()
        is_stacked = self.width < self.own_profile.STACKED_WIDTH

        if is_stacked != self.is_stacked or num_columns != self._get_num_columns():
            self.is_stacked = is_stacked

            if self.own_profile.page_id == "artist" and self.artist is not None:
                self._fill()

        for cell in self.album_cells:
            cell.width = self._get_cover_size()
            cell.cell.cover.set_size(cell.width)
            self._show_album(cell, cell.item)
            self._wrap_title(cell, MAX_ONLY_TITLE_LINES if len(self.albums) == 1 else MAX_TITLE_LINES)

            if len(self.albums) == 1:
                cell.set_size_request(int(cell.width), -1)

        for cell, appearance in zip(self.appearance_cells, self.appearances):
            cell.width = self._get_cover_size()
            cell.cell.cover.set_size(cell.width)
            self._show_appearance(cell, *appearance)
            self._wrap_title(cell, MAX_TITLE_LINES)

        return GLib.SOURCE_REMOVE

    def refresh(self):

        self._listen()
        from pynicotine.gtkgui.sdcollectionpage import scroll_to_value  # pylint: disable=import-outside-toplevel

        page = self.collection_page
        page.load_items()
        position = page.take_awaited_position()
        self.is_showing_all = position.is_showing_all
        self.is_showing_related = position.is_showing_related

        if page.artist != self.artist:
            self.artist = page.artist
            self.is_showing_songs = config.sections["souldigger"]["collection_artist_view"] == "songs"
            self.chosen_path = None
            self.is_showing_favorites = False
            self.duration = 0
            self._read_songs.clear()
            self._songs_by_album.clear()
            self.widget.get_vadjustment().set_value(0)

        value = position.value

        if self.is_asked_for_songs:
            # From one of the albums: this time, however you see the others
            self.is_asked_for_songs = False
            self.is_showing_songs = True
            value = 0

        elif position.is_showing_songs is not None:
            self.is_showing_songs = position.is_showing_songs

        if self._get_shown() != self._shown:
            # Back from an album, it's as you left it
            self._remember_shown()
            self.albums, self.songs = find_artist_music(
                self.artist, page.items["albums"], page.items["songs"], page.song_artists, page.song_titles)
            self._sort_albums()
            self.appearances = find_artist_appearances(self.artist, page.items["albums"], page.song_artists)
            self._fill()
            self._read_albums()
        else:
            self._update_facts()
            self._fill_favorites()
            self._update_hearts()
            self._update_playing()

        self.more_albums.show_artist(self.artist)
        scroll_to_value(self.widget, value)

    def _get_shown(self):
        return (self.artist, id(self.collection_page.items["albums"]), self.is_stacked, self.is_showing_songs,
                self.is_showing_all, self.is_showing_related)

    def _remember_shown(self):
        self._shown = self._get_shown()

    def get_position(self):
        """With all the songs and the artists that you asked for."""

        from pynicotine.gtkgui.sdcollectionpage import PagePosition  # pylint: disable=import-outside-toplevel

        return PagePosition(self.widget.get_vadjustment().get_value(), self.is_showing_all, self.is_showing_related,
                            self.is_showing_songs)

    def find_cover(self, album):
        cells = (*self.album_cells, *self.appearance_cells)
        covers = [(cell.item, cell.cell.cover) for cell in cells]
        covers += [(block.album, block.cover) for block in self.album_blocks]
        return next((cover for item, cover in covers if item is album), None)

    def _sort_albums(self):
        """They come with the oldest one first. Those without a year are always the last ones."""

        if self.is_newest_first:
            self.albums = [album for album in reversed(self.albums) if album.year] + [
                album for album in self.albums if not album.year]

    def _get_own_albums(self, _artist):
        return [(album.title, album.file_paths) for album in self.albums]

    def _get_loose_songs(self):
        """The others are inside of the albums where they appear."""
        return [song for song in self.songs if song.item.is_song]

    def _get_shown_songs(self):
        songs = self._get_loose_songs()
        return songs if self.is_showing_all else songs[:MAX_SONGS]

    # What it shows #

    def _fill(self):

        release_children(self.box)
        self.box.set_margin_bottom(0)
        self.album_cells = []
        self.album_blocks = []
        self.appearance_cells = []
        self.related_cells = []
        self.song_rows = {}
        self.song_list = self.loose_list = self.favorites_list = None
        self.box.set_orientation(Gtk.Orientation.VERTICAL if self.is_stacked else Gtk.Orientation.HORIZONTAL)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, valign=Gtk.Align.START)
        left.append(self._build_card())
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True, valign=Gtk.Align.START)

        self.view_motion = ViewMotion(self.widget)
        column = Gtk.Overlay(child=right, hexpand=True, valign=Gtk.Align.START)
        column.add_overlay(self.view_motion)

        if len(self.albums) == 1:
            right.append(self._build_only_album())

        elif self.albums:
            right.append(self._build_albums())

        self.favorites_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False)
        right.append(self.favorites_box)
        self._fill_favorites()

        if self._get_loose_songs():
            right.append(self._build_songs())

        if self.appearances:
            right.append(self._build_appearances())

        if (related_box := self._build_related()) is not None:
            right.append(related_box)

        if self.is_stacked:
            self.box.append(left)
        else:
            left.set_size_request(LEFT_WIDTH, -1)
            # Whose they are, and its commands, stay beside the albums that go by
            self.box.append(StickyColumn(left, self.widget))

        self.box.append(column)

        if (parent := self.more_albums.widget.get_parent()) is not None:
            parent.remove(self.more_albums.widget)

        # It comes a while later: at the end, where it moves nothing
        (self.box if self.is_stacked else left).append(self.more_albums.widget)
        self._update_playing()

    def _get_summary(self):
        """The genre, which is that of the albums if there is any. Not the years of what you have: under a name,
        "2010–2022" reads as those of a life."""

        items = self.albums or [song.item for song in self._get_loose_songs() or self.songs]
        genres = Counter(item.genre for item in items if item.genre).most_common(1)
        return genres[0][0] if genres else ""

    def _get_own_paths(self):
        return [file_path for album in self.albums for file_path in album.file_paths] + [
            song.file_path for song in self.songs]

    def _get_facts(self):
        """[(icon, text or the widget in its place)]. What isn't known isn't there."""

        from pynicotine.gtkgui.sdcollectionpage import format_duration  # pylint: disable=import-outside-toplevel

        facts = []
        place = get_places().get(fold_text(self.artist))

        if place is not None:
            line_width = None if self.is_stacked else int((PICTURE_SIZE - 2 * MARGIN) * get_ui_scale())
            facts.append(("sd-fl-location-symbolic", PlaceTag(
                self.artist, place, self._update_facts, line_width).widget))

        file_paths = self._get_own_paths()
        counts = []

        if self.albums:
            counts.append(ngettext("%(num)s album", "%(num)s albums", len(self.albums)) % {
                "num": humanize(len(self.albums))})

        counts.append(ngettext("%(num)s song", "%(num)s songs", len(file_paths)) % {"num": humanize(len(file_paths))})
        facts.append(("sd-fl-album-symbolic", " · ".join(counts)))

        if self.duration:
            facts.append(("sd-fl-clock-symbolic", _("%s of music") % format_duration(self.duration)))

        source = self.own_profile.source
        downloads, uploads = (
            find_artist_transfers(self.artist, file_paths, source.get_statistics(direction).transfers)
            for direction in ("down", "up"))

        if downloads:
            num_users = len({transfer.username for transfer in downloads})
            facts.append(("sd-arrow-download-symbolic", ngettext(
                "Downloaded from %(num)s user since %(year)s", "Downloaded from %(num)s users since %(year)s",
                num_users) % {"num": humanize(num_users),
                              "year": date.fromordinal(min(transfer.day for transfer in downloads)).year}))

        if uploads:
            num_users = len({transfer.username for transfer in uploads})
            facts.append(("sd-arrow-upload-symbolic", ngettext(
                "%(num)s user has downloaded songs of theirs from you",
                "%(num)s users have downloaded songs of theirs from you", num_users) % {"num": humanize(num_users)}))

        return facts

    def _update_facts(self):

        if self.facts_box is None:
            return

        release_children(self.facts_box)

        for icon_name, text in self._get_facts():
            row = Gtk.Box(spacing=GAP, css_classes=["sd-body"])  # the icon takes its height from this letter too
            icon = first_line_icon(icon_name)
            add_css_class(icon, "sd-t2")
            row.append(icon)
            row.append(text if isinstance(text, Gtk.Widget) else new_label(text, wrap=True))
            self.facts_box.append(row)

    def _build_name(self):
        """What is over the picture, or under the initial."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(limit_lines(new_label(self.artist, css_classes=("sd-title",), wrap=True)))

        if summary := self._get_summary():
            box.append(new_label(summary, css_classes=("sd-body", "sd-artist-summary"), wrap=True))

        return box

    def _build_card(self):

        # The corners of the card are those of the picture
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if self.is_stacked else Gtk.Orientation.VERTICAL,
                       overflow=Gtk.Overflow.HIDDEN)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-dash-box")

        self.picture_button = Gtk.Button()
        add_css_class(self.picture_button, "flat")
        add_css_class(self.picture_button, "sd-artist-picture")
        self.picture_button.connect("clicked", self.on_picture_clicked)
        add_context_click(self.picture_button, self._popup_picture_menu)
        card.append(self.picture_button)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.START)
        card.append(texts)
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=MARGIN, margin_start=MARGIN, margin_end=MARGIN,
                      margin_top=MARGIN, margin_bottom=MARGIN)
        texts.append(top)
        self.name_box = self._build_name()
        top.append(self.name_box)
        top.append(self._build_buttons())
        line = Gtk.Box()
        add_css_class(line, "sd-artist-line")
        texts.append(line)
        self.facts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=MARGIN,
                                 margin_end=MARGIN, margin_top=MARGIN, margin_bottom=MARGIN)
        texts.append(self.facts_box)
        self._update_facts()
        self.update_picture()
        return card

    def _build_buttons(self):

        buttons = Gtk.Box(spacing=8)
        play_content = Gtk.Box(spacing=8)
        self.play_icon = Gtk.Image(icon_name="sd-play-filled-symbolic")
        self.play_label = Gtk.Label(label=_("Play"))
        play_content.append(self.play_icon)
        play_content.append(self.play_label)
        play_button = Gtk.Button(child=play_content)
        add_css_class(play_button, "suggested-action")
        play_button.connect("clicked", self.on_play_clicked)
        buttons.append(play_button)

        for icon_name, text, callback in (
                ("sd-shuffle-symbolic", _("Shuffle"), self.on_shuffle_clicked),
                ("sd-search-symbolic", _("Search for “%s”") % self.artist, self.on_search_clicked)):
            button = Gtk.Button(icon_name=icon_name, tooltip_text=text)
            add_css_class(button, "sd-artist-command")
            set_name(button, text)
            button.connect("clicked", callback)
            buttons.append(button)

        if core.newmusic is not None and core.newmusic.is_available():
            text = _("Tell me about new music")
            self.watch_button = Gtk.ToggleButton(
                icon_name="sd-activity-symbolic", tooltip_text=text, active=core.newmusic.is_watching(self.artist))
            add_css_class(self.watch_button, "sd-artist-command")
            set_name(self.watch_button, text)
            self.watch_button.connect("toggled", self.on_watch_toggled)
            buttons.append(self.watch_button)

        return buttons

    def on_watch_toggled(self, button):

        is_watching = core.newmusic.is_watching(self.artist)

        if button.get_active() == is_watching:
            return

        if is_watching:
            core.newmusic.unwatch(self.artist)
        else:
            songs = [song.item for song in self.songs if song.item.is_song]
            core.newmusic.watch(ArtistTitles(
                self.artist, {item.genre for item in (*self.albums, *songs)}, [album.title for album in self.albums],
                [song.title for song in songs]))

        # As it was, when it can't be saved
        button.set_active(core.newmusic.is_watching(self.artist))

    def _on_watched_artist_lost(self, _artist):
        """MusicBrainz can't tell who it is."""

        if self.watch_button is not None and self.artist is not None:
            self.watch_button.set_active(core.newmusic.is_watching(self.artist))

    def update_picture(self):
        """The one you chose, with the name over it, or the initial of their name on its colour, as the people with no
        photo: a cover isn't the artist."""

        if self.picture_button is None:
            return

        for cell in self.related_cells:
            # From its menu, another one may have got theirs
            cell.cell.cover.clear()
            cell.show_item(cell.item)

        store = ArtistPicture(self.artist)
        is_searching = self.photo_finder.is_searching(self.artist)
        width = NARROW_PICTURE_SIZE if self.is_stacked else PICTURE_SIZE

        if is_searching:
            # As large as what it takes the place of, so that nothing moves
            content = Spinner(size=24, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            content.start()
            self._set_picture_text(_("Searching for pictures…"))
        else:
            content = self._load_picture(store, width)
            self.has_picture = content is not None

            if self.has_picture:
                self._set_picture_text(_("Change the picture…"), store.get_credit())
            else:
                content = self._create_initial()
                self._set_picture_text(_("Add a picture"), has_tooltip=False)

        has_name_over = self.has_picture and not self.is_stacked
        # A widget that isn't a container gives its child no room: the spinner and the initial go in a box
        poster = ArtistPoster(
            content if self.has_picture and not is_searching else Gtk.CenterBox(center_widget=content),
            width, width if self.has_picture or self.is_stacked else INITIAL_HEIGHT)

        if not self.has_picture:
            add_css_class(poster, f"sd-person-colour-{get_colour_index(self.artist)}")

        overlay = Gtk.Overlay(child=poster)

        if has_name_over:
            shade = self._build_name()
            shade.set_valign(Gtk.Align.END)
            add_css_class(shade, "sd-artist-shade")
            overlay.add_overlay(shade)

        self.picture_button.set_child(overlay)
        self.name_box.set_visible(not has_name_over)

    @staticmethod
    def _load_picture(store, width):
        """None if there isn't any, or if it's damaged: another one can be chosen."""

        picture_path = store.get_source_path()

        if picture_path is None:
            return None

        try:
            texture = Gdk.Texture.new_from_filename(picture_path)
        except GLib.Error:
            return None

        return Gtk.Picture(paintable=texture, can_shrink=True, content_fit=Gtk.ContentFit.COVER,
                           width_request=width)

    def _create_initial(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        initial = Gtk.Label(label=get_initial(self.artist))
        add_css_class(initial, "sd-artist-initial")
        box.append(initial)
        box.append(new_label(_("Add a picture"), css_classes=("sd-small",), xalign=0.5))
        return box

    def point_at_picture(self):
        """You asked for the artist that you are looking at."""

        self.widget.get_child().scroll_to(self.picture_button, None)
        sdhere.beat(self.picture_button)

    def _set_picture_text(self, text, credit="", has_tooltip=True):
        """Without a tooltip if the text can already be read inside the button."""

        self.picture_button.set_tooltip_text("\n".join(filter(None, (text, credit))) if has_tooltip else None)
        set_name(self.picture_button, text)

    def on_picture_changed(self):
        """Also in the list, and in the albums of the artist."""

        if self.photo_finder.is_searching(self.artist):
            self.update_picture()
        else:
            self.collection_page.on_picture_changed()

    def create_actions(self, widget):
        """Of the pictures, for this page and for the menus of the list."""

        group = Gio.SimpleActionGroup()

        for name, callback in (("search", self.on_search_picture), ("google", self.on_google_picture),
                               ("choose", self.on_choose_picture),
                               ("edit", self.on_edit_picture), ("remove", self.on_remove_picture)):
            action = Gio.SimpleAction(name=name, parameter_type=GLib.VariantType("s"))
            action.connect("activate", callback)
            group.add_action(action)

        widget.insert_action_group("sdartist", group)

    def append_picture_items(self, menu, artist):

        items = [(_("Choose a file…"), "sdartist.choose")]

        if self.photo_finder.is_available():
            items[:0] = [(_("Search for a picture…"), "sdartist.search"),
                         (_("Search on Google…"), "sdartist.google")]

        if ArtistPicture(artist).get_source_path() is not None:
            items.insert(0, (_("Edit the picture…"), "sdartist.edit"))
            items.append((_("Remove the picture"), "sdartist.remove"))

        for text, action in items:
            self.own_profile.append_menu_item(menu, text, artist, action)

    def on_picture_clicked(self, *_args):
        self._popup_picture_menu()

    def _popup_picture_menu(self, *position):

        if self.photo_finder.is_searching(self.artist):
            return False

        menu = Gio.Menu()
        self.append_picture_items(menu, self.artist)
        popup_menu_at(self.picture_button, menu, *position)
        return True

    def on_search_picture(self, _action, parameter):
        """In their page: it says how the search goes. From the list, or from the page of another one."""

        if self.own_profile.page_id != "artist" or parameter.get_string() != self.artist:
            self.collection_page.show_artist(parameter.get_string())

        self.photo_finder.search(
            self.artist, [album.title for album in self.albums],
            [song.item.title for song in self.songs if song.item.is_song])

    def on_google_picture(self, _action, parameter):
        self.photo_finder.search_in_browser(parameter.get_string())

    def on_choose_picture(self, _action, parameter):

        from pynicotine.gtkgui.sdpicturedialog import choose_picture  # pylint: disable=import-outside-toplevel

        choose_picture(self.own_profile.users_view.window.application, self.on_picture_changed,
                       ArtistPicture(parameter.get_string()))

    def on_edit_picture(self, _action, parameter):

        from pynicotine.gtkgui.sdpicturedialog import edit_picture  # pylint: disable=import-outside-toplevel

        edit_picture(self.own_profile.users_view.window.application, self.on_picture_changed,
                     ArtistPicture(parameter.get_string()))

    def on_remove_picture(self, _action, parameter):
        ArtistPicture(parameter.get_string()).remove_picture()
        self.on_picture_changed()

    def _get_num_columns(self):

        num_columns = int((self._get_music_width() + GAP) // (MIN_COVER_SIZE + GAP))
        return min(MAX_COLUMNS, max(MIN_COLUMNS, num_columns))

    def _get_music_width(self):
        """Inside of the box of the albums."""
        return self.width - (0 if self.is_stacked else LEFT_WIDTH + GAP) - 2 * MARGIN

    def _get_cover_size(self):

        num_columns = self._get_num_columns()
        return (self._get_music_width() - (num_columns - 1) * GAP) / num_columns

    def _build_albums(self):

        controls = Gtk.Box(spacing=8)
        controls.append(self._build_order_button())
        controls.append(self._build_view_box())
        self.albums_header = self.own_profile.create_dash_box(_("Albums"), (controls,))
        self.albums_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        self.albums_box.append(self.albums_header)
        self._fill_albums()
        return self.albums_box

    def _fill_albums(self):
        """The covers, in the box of their header, or the albums with their songs, under it. It stays: its buttons
        change this."""

        for box in (self.albums_header, self.albums_box):
            while (content := box.get_first_child().get_next_sibling()) is not None:
                box.remove(content)
                release_children(content)

        self.album_cells = []
        self.album_blocks = []

        if not self.is_showing_songs:
            remove_css_class(self.albums_header, "sd-only-header")
            self.albums_header.append(self._build_covers(self.albums, self.album_cells, self._show_album))
            return

        # A box for each one: the line between two albums was the same as the one between two songs
        add_css_class(self.albums_header, "sd-only-header")

        for album in self.albums:
            block = AlbumBlock(self, album)
            add_css_class(block, "sd-card")
            add_css_class(block, "sd-album-block")
            self.album_blocks.append(block)
            self.albums_box.append(block)

        self._fill_blocks()

    def _fill_blocks(self):
        """The first ones now, and the others one by one: of some artists you have hundreds of songs."""

        blocks = self.album_blocks

        if not self._songs_by_album:
            # Still being read
            return

        for block in blocks[:MAX_FIRST_BLOCKS]:
            block.show_songs(self._get_read_songs(block.album))

        waiting_blocks = iter(blocks[MAX_FIRST_BLOCKS:])

        def fill_next():

            block = next(waiting_blocks, None)

            if block is None or self.album_blocks is not blocks:
                return GLib.SOURCE_REMOVE

            block.show_songs(self._get_read_songs(block.album))
            return GLib.SOURCE_CONTINUE

        self.view_motion.call_when_still(lambda: idle_add(fill_next))

    def _build_order_button(self):
        """What they are sorted by and which way, as the columns of a table: the arrow up is from less to more."""

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Label(label=_("Year")))
        self.order_arrow = Gtk.Image(pixel_size=12)
        add_css_class(self.order_arrow, "sd-field-arrow")
        content.append(self.order_arrow)
        self.order_button = Gtk.Button(child=content)
        self.order_button.connect("clicked", self.on_order_clicked)
        self._update_order_button()
        return self.order_button

    def _update_order_button(self):

        text = _("Newest first") if self.is_newest_first else _("Oldest first")
        self.order_arrow.set_from_icon_name(
            "sd-arrow-down-symbolic" if self.is_newest_first else "sd-arrow-up-symbolic")
        self.order_button.set_tooltip_text(text)
        set_name(self.order_button, f"{_('Year')}, {text}")

    def _build_view_box(self):

        view_box = SelectorBar()
        add_css_class(view_box, "sd-segmented")
        add_css_class(view_box, "sd-collection-sizes")
        group_button = None

        for is_showing_songs, icon_name, text in ((False, "sd-fl-grid-symbolic", _("Covers")),
                                                  (True, "sd-fl-text-bullet-list-symbolic", _("With their songs"))):
            button = Gtk.ToggleButton(icon_name=icon_name, tooltip_text=text, group=group_button,
                                      active=is_showing_songs == self.is_showing_songs)
            group_button = group_button or button
            set_name(button, text)
            view_box.append(button)
            button.connect("notify::active", self.on_view_toggled, is_showing_songs)

        return view_box

    def on_order_clicked(self, *_args):

        self.is_newest_first = config.sections["souldigger"]["collection_artist_newest"] = not self.is_newest_first
        config.write_configuration()
        page = self.collection_page
        self.albums = find_artist_music(
            self.artist, page.items["albums"], page.items["songs"], page.song_artists, page.song_titles)[0]
        self._sort_albums()
        self._update_order_button()
        self.view_motion.finish()
        self._fill_albums()
        self._update_playing()

    def on_view_toggled(self, button, _pspec, is_showing_songs):

        if button.get_active() and is_showing_songs != self.is_showing_songs:
            self.is_showing_songs = is_showing_songs
            config.sections["souldigger"]["collection_artist_view"] = "songs" if is_showing_songs else "covers"
            config.write_configuration()
            self._remember_shown()
            self.view_motion.hold_view(self._get_view())
            self._fill_albums()
            self._update_playing()
            self.view_motion.go_to(self._get_view)

    def _get_view(self):
        """For the motion: the header of the albums, all the boxes of the column, and [(album, its cover)]."""

        if self.album_blocks:
            covers = [(block.album.key, block.cover) for block in self.album_blocks]
        else:
            covers = [(cell.item.key, cell.cover_box) for cell in self.album_cells]

        return self.albums_header.get_first_child(), list(self.albums_box.get_parent()), covers

    def _get_read_songs(self, album):
        return self._songs_by_album.get(album.key, [])

    def on_album_song_selected(self, song_list, row):
        if row is not None:
            self._unselect_others(song_list)
            self.chosen_path = None

    def _unselect_others(self, song_list):
        """Only one in all the page."""

        for other_list in (*(block.song_list for block in self.album_blocks), self.song_list, self.loose_list,
                           self.favorites_list):
            if other_list is not None and other_list is not song_list:
                other_list.unselect_all()

    def play_all(self, file_path, can_pause=False):
        """From this song on, down the page: also the albums under its own."""

        file_paths = [song.file_path for album in self.albums for song in self._get_read_songs(album)]
        self.collection_page.play_album(file_paths, file_path, can_pause)

    def play_from_album(self, album):

        if songs := self._get_read_songs(album):
            self.play_all(songs[0].file_path)

    def _build_appearances(self):
        """The compilations, and the albums of others: each one opens at their song."""

        box = self.own_profile.create_dash_box(_("Appears on"))
        appearances = dict(enumerate(self.appearances))
        box.append(self._build_covers(
            [album for album, _file_paths in self.appearances], self.appearance_cells,
            lambda cell, _album: self._show_appearance(cell, *appearances[len(self.appearance_cells)])))
        return box

    def _build_covers(self, albums, cells, show_album):
        """In the columns of the page. cells: where they are kept."""

        from pynicotine.gtkgui.sdcollectionpage import CollectionCell  # pylint: disable=import-outside-toplevel

        grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, row_spacing=MARGIN, margin_start=MARGIN,
                        margin_end=MARGIN, margin_top=MARGIN, margin_bottom=MARGIN)
        num_columns = self._get_num_columns()

        for index in range(max(num_columns, len(albums))):
            row, column = divmod(index, num_columns)

            if index >= len(albums):
                grid.attach(Gtk.Box(hexpand=True), column, row, 1, 1)
                continue

            size = self._get_cover_size()
            cell = CollectionCell(size, self.collection_page, width=size)
            show_album(cell, albums[index])
            self._wrap_title(cell, MAX_TITLE_LINES)
            cells.append(cell)
            grid.attach(cell, column, row, 1, 1)

        return grid

    @staticmethod
    def _wrap_title(cell, max_lines):
        """Only a name that doesn't fit, and in the lines it takes: with more, GTK keeps an empty one under the rest."""

        title_label = cell.cell.labels[0]
        layout = title_label.create_pango_layout(title_label.get_label())
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_width(int(cell.width * get_ui_scale()) * Pango.SCALE)
        num_lines = min(layout.get_line_count(), max_lines)

        if num_lines > 1:
            # Two words in the last line, if there it isn't longer than before nor is a word cut
            tied_title = LAST_WORD.sub(NO_BREAK_SPACE, title_label.get_label())
            last_words = title_label.create_pango_layout(tied_title.rsplit(" ", 1)[-1])
            num_all_lines = layout.get_line_count()
            layout.set_text(tied_title, -1)

            if last_words.get_size()[0] <= layout.get_width() and layout.get_line_count() == num_all_lines:
                title_label.set_label(tied_title)

        title_label.set_wrap(num_lines > 1)
        title_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        title_label.set_lines(num_lines if num_lines > 1 else -1)

    def _build_only_album(self):
        """One cover alone would leave the page empty: its songs beside it."""

        from pynicotine.gtkgui.sdcollectionpage import CollectionCell  # pylint: disable=import-outside-toplevel

        album = self.albums[0]
        box = self.own_profile.create_dash_box(_("Album"))
        content = Gtk.Box(spacing=MARGIN, margin_start=MARGIN, margin_top=MARGIN, margin_bottom=GAP)
        size = self._get_cover_size()
        cell = CollectionCell(size, self.collection_page, width=size)
        cell.set_hexpand(False)
        cell.set_valign(Gtk.Align.START)
        cell.shows_playing = False
        self._show_album(cell, album)
        self.album_cells.append(cell)
        self._wrap_title(cell, MAX_ONLY_TITLE_LINES)
        # With a long one, it would grow wider to be shorter, and the image of the cover would be cut
        cell.set_size_request(int(size), -1)
        content.append(FixedColumn(cell))

        songs = [self._read_songs[file_path] for file_path in self._album_order if file_path in self._read_songs]
        self.song_list = self._create_song_list(album, songs)
        content.append(self.song_list)
        box.append(content)
        return box

    def _create_song_list(self, album, songs):

        song_list = AlbumSongs(self.collection_page, album, songs, is_narrow=True)
        song_list.set_hexpand(True)
        song_list.set_valign(Gtk.Align.START)
        add_css_class(song_list, "sd-beside-cover")
        return song_list

    def _read_albums(self):
        """How long all of it is, and the songs of the only album. In a thread: the disk may be slow."""

        from pynicotine.gtkgui.sdcollectionpage import get_album_songs  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdcollectionpage import read_song  # pylint: disable=import-outside-toplevel

        artist, albums, songs = self.artist, self.albums, self.songs
        self._album_order = []

        def on_read(found, songs_by_album):

            if self.artist != artist or self.albums is not albums:
                return

            self._read_songs.update((song.file_path, song) for song in found)
            self.duration = sum(song.duration or 0 for song in found)
            self._songs_by_album = songs_by_album

            self._fill_blocks()

            self._update_facts()

            if self.loose_list is not None:
                self.loose_list.show_durations(self._get_durations())

            if self.favorites_list is not None:
                self.favorites_list.show_durations(self._get_durations())

            if len(albums) == 1:
                own_paths = set(albums[0].file_paths)
                self._album_order = [song.file_path for song in found if song.file_path in own_paths]
                self._show_only_album()

        def read():

            found = []
            songs_by_album = {}

            for album in albums:
                if self.artist != artist:
                    # Already in the next one
                    return

                songs_by_album[album.key] = album_songs = get_album_songs(album)
                found += album_songs

            call_from_thread(on_read, found + [read_song(song.file_path) for song in songs], songs_by_album)

        threading.Thread(target=read, name="DigsikahArtistAlbums", daemon=True).start()

    def _show_only_album(self):

        if self.song_list is None:
            return

        old_list = self.song_list
        content = old_list.get_parent()
        self.song_list = self._create_song_list(
            old_list.album, [self._read_songs[file_path] for file_path in self._album_order])
        content.remove(old_list)
        content.append(self.song_list)
        self._update_playing()

    def _build_related(self):
        """Other artists of yours, by their genre, to go on from here. None without any."""

        page = self.collection_page
        related = find_same_genre(self.artist, page.items["artists"])

        if not related:
            return None

        controls = []

        if len(related) > RELATED_COLUMNS and not self.is_showing_related:
            show_button = Gtk.Button(
                label=_("Show all %s artists") % humanize(len(related)), valign=Gtk.Align.CENTER)
            show_button.connect("clicked", self.on_show_related)
            controls.append(show_button)
            related = related[:RELATED_COLUMNS]

        box = self.own_profile.create_dash_box(_("In the same genre"), controls)
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, row_spacing=MARGIN, margin_start=MARGIN,
                        margin_end=MARGIN, margin_top=MARGIN, margin_bottom=MARGIN)

        for index in range(max(RELATED_COLUMNS, len(related))):
            row, column = divmod(index, RELATED_COLUMNS)

            if index >= len(related):
                grid.attach(Gtk.Box(hexpand=True), column, row, 1, 1)
                continue

            cell = ArtistCell(page, RELATED_SIZE)
            cell.show_item(related[index])
            self.related_cells.append(cell)
            grid.attach(cell, column, row, 1, 1)

        box.append(grid)
        return box

    def on_show_related(self, *_args):
        self.is_showing_related = True
        self._fill()

    def _show_album(self, cell, album):
        """The artist only when there are others too."""

        cell.show_item(album, str(album.year or ""))

        if album.sort_name == fold(self.artist)[0]:
            self._show_num_songs(cell, album, len(album.file_paths))

    def _show_appearance(self, cell, album, file_paths):
        """How many songs of theirs are there, not how many there are."""

        cell.show_item(album, str(album.year or ""))
        cell.song_path = file_paths[0]
        self._show_num_songs(cell, album, len(file_paths))

    @staticmethod
    def _show_num_songs(cell, album, num_songs):

        text = ngettext("%(num)s song", "%(num)s songs", num_songs) % {"num": humanize(num_songs)}
        _title_label, label, last_label = cell.cell.labels
        label.set_label(" · ".join(part for part in (str(album.year or ""), text) if part))
        label.set_tooltip_text(None)
        last_label.set_label("")

    def _build_songs(self):
        """In a list: smaller than the albums, which come first, and with their whole names."""

        songs = self._get_shown_songs()
        num_songs = len(self._get_loose_songs())
        controls = []

        if len(songs) < num_songs:
            show_button = Gtk.Button(label=_("Show all %s") % humanize(num_songs), valign=Gtk.Align.CENTER)
            show_button.connect("clicked", self.on_show_all)
            controls.append(show_button)

        box = self.own_profile.create_dash_box(_("Other songs"), controls)
        self.loose_list = ArtistSongs(self, songs, self._get_durations(), _("Other songs"))
        self.loose_list.choose_song(self.chosen_path)
        self.loose_list.connect("row-selected", self._on_song_selected)
        self.song_rows = self.loose_list.song_rows
        box.append(self.loose_list)
        return box

    # Your favorites #

    def _get_favorites(self):
        """[ArtistSong], in the order of the page. None when all of them can already be seen there: the loose ones and
        those of the only album have their heart."""

        lists = self.collection_page.lists.lists
        paths = [file_path for file_path in self._get_own_paths() if lists.is_favorite(file_path)]
        seen_paths = {song.file_path for song in self._get_loose_songs()}

        if len(self.albums) == 1:
            seen_paths.update(self.albums[0].file_paths)

        if len(self.albums) < 2 and seen_paths.issuperset(paths):
            return []

        items = {item.file_path: item for songs in self.collection_page.get_all_songs() for item in songs}
        return [ArtistSong(file_path, items[file_path].title, items[file_path].artist, items[file_path])
                for file_path in dict.fromkeys(paths) if file_path in items]

    def _fill_favorites(self):
        """After the albums, that stay where they are when there is a new one."""

        release_children(self.favorites_box)
        self.favorites_list = None
        songs = self._get_favorites()
        self.favorites_box.set_visible(bool(songs))

        if not songs:
            return

        controls = []

        if len(songs) > MAX_FAVORITES and not self.is_showing_favorites:
            show_button = Gtk.Button(label=_("Show all %s") % humanize(len(songs)), valign=Gtk.Align.CENTER)
            show_button.connect("clicked", self.on_show_favorites)
            controls.append(show_button)

        shown_songs = songs if self.is_showing_favorites else songs[:MAX_FAVORITES]
        box = self.own_profile.create_dash_box(_("Favorites"), controls)
        self.favorites_list = ArtistSongs(self, shown_songs, self._get_durations(), _("Favorites"))
        self.favorites_list.connect("row-selected", self._on_favorite_selected)
        box.append(self.favorites_list)
        self.favorites_box.append(box)

    def on_show_favorites(self, *_args):
        self.is_showing_favorites = True
        self._fill_favorites()
        self._update_playing()

    def _on_favorite_selected(self, _song_list, row):
        """One song chosen in the page, not one in each list."""

        if row is not None:
            self._unselect_others(self.favorites_list)
            self.chosen_path = None

    def _update_hearts(self):

        lists = self.collection_page.lists
        update_hearts(self.song_rows, lists)

        if self.song_list is not None:
            update_hearts(self.song_list.song_rows, lists)

        for block in self.album_blocks:
            update_hearts(block.song_list.song_rows, lists)

    def on_favorites_changed(self):
        """What you are pointing at stays under the pointer. When the block goes away, only if you had scrolled."""

        if self.favorites_box is None:
            return

        is_below = self.loose_list is not None and self.loose_list.get_state_flags() & Gtk.StateFlags.PRELIGHT
        height = self._get_favorites_height()
        self._fill_favorites()
        self._update_hearts()
        self._update_playing()

        if is_below:
            self._move_down(self._get_favorites_height() - height)

    def _get_favorites_height(self):

        if not self.favorites_box.get_visible():
            return 0

        column = self.favorites_box.get_parent()
        return self.favorites_box.measure(Gtk.Orientation.VERTICAL, column.get_width())[1] + column.get_spacing()

    def _get_missing_height(self, value):
        """For the page to be able to scroll that far, without what _move_down() has already given it. In real pixels:
        the setter of the margin would scale them."""

        if not value:
            return 0

        height = self.box.measure(Gtk.Orientation.VERTICAL, self.box.get_width())[1] - self.box.get_margin_bottom()
        return max(0, ceil(value + self.widget.get_vadjustment().get_page_size() - height))

    def _move_down(self, distance):
        """Scrolls as much as what is above has grown. A short page has nowhere to go: it's given the space it needs,
        that goes away as you scroll up."""

        adjustment = self.widget.get_vadjustment()
        value = max(0, adjustment.get_value() + distance)
        self.box.props.margin_bottom = self._get_missing_height(value)
        # Not from the adjustment's own signals: GTK is then giving everything its place, and doesn't do it again
        after_layout(self.widget, adjustment.set_value, value)

    def _on_scrolled(self, adjustment):

        if self.view_motion is not None and self.view_motion.is_moving():
            self.view_motion.finish()

        margin = self.box.get_margin_bottom()

        if margin:
            self.box.props.margin_bottom = min(margin, self._get_missing_height(adjustment.get_value()))

    def on_show_all(self, *_args):
        self.is_showing_all = True
        self._fill()

    def _get_durations(self):
        return {file_path: song.duration for file_path, song in self._read_songs.items()}

    def _on_song_selected(self, _song_list, row):

        if row is not None:
            # Not when the list goes away, to come back with all of them
            self.chosen_path = row.sd_file_path

            self._unselect_others(self.loose_list)

    def unselect_all(self):

        self.chosen_path = None

        for song_list in (self.song_list, self.loose_list, self.favorites_list,
                          *(block.song_list for block in self.album_blocks)):
            if song_list is not None:
                song_list.unselect_all()

    def popup_song_menu(self, row, song, pos_x, pos_y):

        popup_menu_at(row, self.collection_page.create_song_menu(song.file_path), pos_x, pos_y)
        return True

    # Playing #

    def play_songs(self, file_path, can_pause=False, song_list=None):
        """From this song to the end of its list: your favorites, the one of the only album, or the other songs."""

        if self.album_blocks and song_list is None and any(
                file_path in block.album.file_paths for block in self.album_blocks):
            self.play_all(file_path, can_pause)
            return

        is_favorite = song_list is not None and song_list is self.favorites_list
        songs = self._get_favorites() if is_favorite else self._get_loose_songs()
        file_paths = [song.file_path for song in songs]

        if file_path not in file_paths and self.song_list is not None:
            file_paths = [song.file_path for song in self.song_list.songs]

        self.collection_page.play_album(file_paths, file_path, can_pause)

    def _is_own_song(self, file_path):
        return any(file_path in album.file_paths for album in self.albums) or any(
            song.file_path == file_path for song in self.songs)

    def on_play_clicked(self, *_args):
        """All there is by the artist, as it's on the page, or a pause in the song by them that is in the player."""

        file_path = self.collection_page.get_playing()[0]

        if file_path is not None and self._is_own_song(file_path):
            self.collection_page.get_player().toggle()
            return

        if not self._is_starting:
            self._play(self.albums, self.songs)

    def on_shuffle_clicked(self, *_args):
        """All of it, in any order, this time only: the mode of the player stays as you have it."""

        file_paths = self._get_own_paths()
        random.shuffle(file_paths)
        self.collection_page.play_album(file_paths, can_pause=False)

    def on_search_clicked(self, *_args):
        core.search.do_search(get_search_text(self.artist), SearchMode.GLOBAL)

    def play_artist(self, artist):
        """From the list: all there is by them, as in their page."""

        page = self.collection_page

        if not self._is_starting:
            self._play(*find_artist_music(
                artist, page.items["albums"], page.items["songs"], page.song_artists, page.song_titles))

    def shuffle_artist(self, artist):

        page = self.collection_page
        albums, songs = find_artist_music(
            artist, page.items["albums"], page.items["songs"], page.song_artists, page.song_titles)
        page.shuffle([file_path for item in (*albums, *songs) for file_path in item.file_paths])

    def _play(self, albums, songs):

        from pynicotine.gtkgui.sdcollectionpage import get_album_songs  # pylint: disable=import-outside-toplevel

        self._is_starting = True
        last_paths = [song.file_path for song in songs]

        def read():
            file_paths = [song.file_path for album in albums for song in get_album_songs(album)]
            call_from_thread(on_read, file_paths + last_paths)

        def on_read(file_paths):
            self._is_starting = False
            self.collection_page.play_album(file_paths, can_pause=False)

        threading.Thread(target=read, name="DigsikahArtistOrder", daemon=True).start()

    def _listen(self):
        """To mark the song that is playing."""

        player = self.collection_page.get_player()

        if player is not None and not self.is_listening:
            self.is_listening = True
            player.file_callbacks.append(self._update_playing)

    def _update_playing(self):

        if self.play_label is None:
            return

        playing_path, is_playing = self.collection_page.get_playing()

        for file_path, row in self.song_rows.items():
            update_playing_row(row, file_path, playing_path, is_playing, self.collection_page.get_player())

        if self.favorites_list is not None:
            for file_path, row in self.favorites_list.song_rows.items():
                update_playing_row(row, file_path, playing_path, is_playing, self.collection_page.get_player())

        if self.song_list is not None:
            self.song_list.update_playing()

        for block in self.album_blocks:
            block.update_playing()

        for cell in (*self.album_cells, *self.appearance_cells, *self.related_cells):
            cell.update_playing()

        is_playing = is_playing and self._is_own_song(playing_path)
        self.play_label.set_label(_("Pause") if is_playing else _("Play"))
        self.play_icon.set_from_icon_name("sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic")
