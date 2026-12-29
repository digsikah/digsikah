# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The page of an artist of "Your collection": who it is and the albums you don't have at the left, and at the right
what you have by them, also the songs inside of compilations and of albums of others."""

import random
import threading

from collections import Counter
from datetime import date

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdalbumsongs import AlbumSongs
from pynicotine.gtkgui.sdalbumsongs import SongTile
from pynicotine.gtkgui.sdalbumsongs import update_playing_row
from pynicotine.gtkgui.sdartistcell import ArtistCell
from pynicotine.gtkgui.sdartistphotos import PhotoFinder
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import limit_lines
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import first_line_icon
from pynicotine.gtkgui.sdpicturedialog import PictureFrame
from pynicotine.gtkgui.sdmorealbums import MoreAlbums
from pynicotine.gtkgui.sdmorealbums import create_two_lines
from pynicotine.gtkgui.sdplayer import FailedMark
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdsonglists import SONG
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdlinebreaks import LAST_WORD
from pynicotine.gtkgui.widgets.sdlinebreaks import NO_BREAK_SPACE
from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.sdrelease import release_children
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistplaces import get_places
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
SONG_COVER_SIZE = 48
SONG_PADDING = 8        # around it, for when the pointer is over it
MIN_SONG_WIDTH = 240    # with less, one under the other
PICTURE_SIZE = LEFT_WIDTH - 2  # from edge to edge of the card
NARROW_PICTURE_SIZE = 224      # beside the texts
INITIAL_HEIGHT = 208
RELATED_COLUMNS = 5
RELATED_SIZE = 104
MAX_TITLE_LINES = 2      # two volumes with the same name are told apart by its end
MAX_ONLY_TITLE_LINES = 3  # of the only album: there is room under it
MAX_SONGS = 8  # the rest, with a click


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


class ArtistSongTile(SongTile):

    __gtype_name__ = "DigsikahArtistSongTile"

    def __init__(self, content, page, file_path):
        super().__init__(content)
        self.page = page
        self.sd_file_path = file_path
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_arrow_pressed)
        self.add_controller(keys)

    def _on_arrow_pressed(self, _controller, keyval, _keycode, state):
        """To the song beside it, over or under it: GTK leaves the songs, or stays."""

        steps = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}

        if keyval not in steps or state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                                           | Gdk.ModifierType.SHIFT_MASK):
            return False

        step_x, step_y = steps[keyval]
        nearest = None
        _success, own_bounds = self.compute_bounds(self)

        for tile in self.page.song_rows.values():
            success, bounds = tile.compute_bounds(self)
            pos_x, pos_y = bounds.get_x() - own_bounds.get_x(), bounds.get_y() - own_bounds.get_y()

            # In the same row or column, and in that direction
            if not success or abs(pos_x * step_y + pos_y * step_x) > 1 or pos_x * step_x + pos_y * step_y < 1:
                continue

            if nearest is None or abs(pos_x + pos_y) < nearest[0]:
                nearest = (abs(pos_x + pos_y), tile)

        if nearest is not None:
            nearest[1].grab_focus()

        return nearest is not None or bool(step_x)

    def choose(self):
        self.page.choose_song(self.sd_file_path)

    def play(self):
        self.page.play_songs(self.sd_file_path, can_pause=True)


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
        self.album_cells = []
        self.appearance_cells = []
        self.song_rows = {}
        self.chosen_path = None      # the loose song that a click chose
        self.related_cells = []
        self.song_list = None        # of the only album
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
        self._album_order = []       # the paths of the only album
        self._shown = None
        self._is_starting = False    # reading the order of the songs, to play them

        self.box = Gtk.Box(spacing=GAP, valign=Gtk.Align.START, hexpand=True)
        adaptive = AdaptiveWidth(self.box, 480, self.on_width)
        self.widget = Gtk.ScrolledWindow(child=Clamp(adaptive, self.own_profile.CONTENT_WIDTH),
                                         hscrollbar_policy=Gtk.PolicyType.NEVER)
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
            self.chosen_path = None
            self.duration = 0
            self._read_songs.clear()
            self.widget.get_vadjustment().set_value(0)

        shown = (self.artist, id(page.items["albums"]), self.is_stacked, self.is_showing_all, self.is_showing_related)

        if shown != self._shown:
            # Back from an album, it's as you left it
            self._shown = shown
            self.albums, self.songs = find_artist_music(
                self.artist, page.items["albums"], page.items["songs"], page.song_artists, page.song_titles)
            self.appearances = find_artist_appearances(self.artist, page.items["albums"], page.song_artists)
            self._fill()
            self._read_albums()
        else:
            self._update_facts()

        self.more_albums.show_artist(self.artist)
        scroll_to_value(self.widget, position.value)

    def get_position(self):
        """With all the songs and the artists that you asked for."""

        from pynicotine.gtkgui.sdcollectionpage import PagePosition  # pylint: disable=import-outside-toplevel

        return PagePosition(self.widget.get_vadjustment().get_value(), self.is_showing_all, self.is_showing_related)

    def find_cover(self, album):
        cells = (*self.album_cells, *self.appearance_cells)
        return next((cell.cell.cover for cell in cells if cell.item is album), None)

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
        self.album_cells = []
        self.appearance_cells = []
        self.related_cells = []
        self.song_rows = {}
        self.song_list = None
        self.box.set_orientation(Gtk.Orientation.VERTICAL if self.is_stacked else Gtk.Orientation.HORIZONTAL)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, valign=Gtk.Align.START)
        left.append(self._build_card())
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True, valign=Gtk.Align.START)

        if len(self.albums) == 1:
            right.append(self._build_only_album())

        elif self.albums:
            right.append(self._build_albums())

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
            self.box.append(FixedColumn(left))

        self.box.append(right)

        if (parent := self.more_albums.widget.get_parent()) is not None:
            parent.remove(self.more_albums.widget)

        # It comes a while later: at the end, where it moves nothing
        (self.box if self.is_stacked else left).append(self.more_albums.widget)
        self._update_playing()

    def _get_summary(self):
        """The genre, which is that of the albums if there is any, and the years of all that is theirs. An album of
        others says neither."""

        songs = [song.item for song in self._get_loose_songs()]
        items = self.albums or songs or [song.item for song in self.songs]
        years = [item.year for item in (*self.albums, *songs) or items if item.year]
        genres = Counter(item.genre for item in items if item.genre).most_common(1)
        details = [genres[0][0]] if genres else []

        if years:
            first, last = min(years), max(years)
            details.append(str(first) if first == last else f"{first}–{last}")

        return " · ".join(details)

    def _get_own_paths(self):
        return [file_path for album in self.albums for file_path in album.file_paths] + [
            song.file_path for song in self.songs]

    def _get_facts(self):
        """[(icon, text)]. What isn't known isn't there."""

        from pynicotine.gtkgui.sdcollectionpage import format_duration  # pylint: disable=import-outside-toplevel

        facts = []
        place = get_places().get(fold_text(self.artist))

        if place is not None:
            facts.append(("sd-fl-location-symbolic", ", ".join(filter(None, (
                place.city, get_country_name(place.country))))))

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
            row.append(new_label(text, wrap=True))
            self.facts_box.append(row)

    def _build_name(self):
        """What is over the picture, or under the initial."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(limit_lines(new_label(self.artist, css_classes=("sd-subtitle",), wrap=True)))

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

        box = self.own_profile.create_dash_box(_("Albums"))
        box.append(self._build_covers(self.albums, self.album_cells, self._show_album))
        return box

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

        def on_read(found):

            if self.artist != artist or self.albums is not albums:
                return

            self._read_songs.update((song.file_path, song) for song in found)
            self.duration = sum(song.duration or 0 for song in found)
            self._update_facts()

            if len(albums) == 1:
                own_paths = set(albums[0].file_paths)
                self._album_order = [song.file_path for song in found if song.file_path in own_paths]
                self._show_only_album()

        def read():

            found = []

            for album in albums:
                if self.artist != artist:
                    # Already in the next one
                    return

                found += get_album_songs(album)

            call_from_thread(on_read, found + [read_song(song.file_path) for song in songs])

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
        """Smaller than the albums, which come first, and with their names in sight."""

        songs = self._get_shown_songs()
        num_songs = len(self._get_loose_songs())
        controls = []

        if len(songs) < num_songs:
            show_button = Gtk.Button(label=_("Show all %s") % humanize(num_songs), valign=Gtk.Align.CENTER)
            show_button.connect("clicked", self.on_show_all)
            controls.append(show_button)

        box = self.own_profile.create_dash_box(_("Loose songs"), controls)
        # A song alone has all the width: its name isn't cut beside an empty column
        num_columns = 2 if len(songs) > 1 and self._get_music_width() >= 2 * MIN_SONG_WIDTH else 1
        margin = MARGIN - SONG_PADDING
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, row_spacing=4, margin_start=margin,
                        margin_end=margin, margin_top=GAP, margin_bottom=GAP)

        for index in range(max(num_columns, len(songs))):
            row, column = divmod(index, num_columns)
            grid.attach(self._build_song(songs[index]) if index < len(songs) else Gtk.Box(hexpand=True),
                        column, row, 1, 1)

        box.append(grid)
        return box

    def on_show_all(self, *_args):
        self.is_showing_all = True
        self._fill()

    def _build_song(self, song):
        """Its cover, its name and its year."""

        item = song.item
        content = Gtk.Box(spacing=GAP)
        cover = Cover(SONG_COVER_SIZE)
        cover.set_icon_name("sd-music-note-symbolic")
        cover.set_valign(Gtk.Align.CENTER)
        cover.show_album(item.key, item, self.collection_page.get_song_covers())
        content.append(cover)

        # Who else made it
        artist = song.artist if item.sort_name != fold(self.artist)[0] else ""
        bars = PlayingBars(is_in_line=True, valign=Gtk.Align.CENTER, visible=False)
        add_css_class(bars, "sd-playing-bars")
        content.append(create_two_lines(
            item.title, " · ".join(part for part in (artist, str(item.year or "")) if part), after_title=bars))
        failed_mark = FailedMark()
        content.append(failed_mark)

        tile = ArtistSongTile(content, self, song.file_path)
        tile.sd_bars = bars
        tile.sd_failed_mark = failed_mark
        tile.sd_name = item.title
        set_name(tile, item.title)
        tile.set_chosen(song.file_path == self.chosen_path)
        add_context_click(tile, lambda pos_x, pos_y: self._popup_song_menu(tile, song, pos_x, pos_y))
        self.song_rows[song.file_path] = tile
        return tile

    def choose_song(self, file_path):

        self.chosen_path = file_path

        for song_path, tile in self.song_rows.items():
            tile.set_chosen(song_path == file_path)

    def _popup_song_menu(self, tile, song, pos_x, pos_y):

        tile.choose()
        menu = Gio.Menu()
        self.own_profile.append_menu_item(menu, _("Play"), song.file_path, "sdcollection.play")
        self.collection_page.append_next_items(menu, song.file_path)
        self.collection_page.lists.append_add_menu(menu, SONG, song.file_path)
        self.own_profile.append_menu_item(menu, _("Show in Shared folders"), song.file_path, "sdcollection.show")
        popup_menu_at(tile, menu, pos_x, pos_y)
        return True

    # Playing #

    def play_songs(self, file_path, can_pause=False):
        """From this song to the end of its list: the one of the only album, or the other songs."""

        file_paths = [song.file_path for song in self._get_loose_songs()]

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

        if self.song_list is not None:
            self.song_list.update_playing()

        for cell in (*self.album_cells, *self.appearance_cells, *self.related_cells):
            cell.update_playing()

        is_playing = is_playing and self._is_own_song(playing_path)
        self.play_label.set_label(_("Pause") if is_playing else _("Play"))
        self.play_icon.set_from_icon_name("sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic")
