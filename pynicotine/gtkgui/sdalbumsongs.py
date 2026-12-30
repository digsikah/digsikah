# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The songs of one of your albums, in its page and in the one of an artist of whom you only have that album, and the
loose ones, each with its own cover."""

import os

from itertools import groupby

from gi.repository import Gdk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import stand_on_line
from pynicotine.gtkgui.sdplayer import FailedMark
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdsonglists import RowKeys
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets import sdspace
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdclamp import StickyColumn
from pynicotine.gtkgui.widgets.sdheart import HeartButton
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars
from pynicotine.gtkgui.widgets.sdreorder import RowReorder
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdcollectionitems import YEARS
from pynicotine.sdcollectionitems import ListItem
from pynicotine.sdcollectionitems import get_song_artists
from pynicotine.sdcollectionitems import split_guests
from pynicotine.sdlists import FAVORITES
from pynicotine.sdlists import OWN_ORDER
from pynicotine.sdlists import YEAR

SONG_HEIGHT = 32
ARTIST_COLUMN_WIDTH = 200
SONG_COVER_SIZE = 32
BLOCK_COVER_SIZE = 96
DURATION_WIDTH = 24  # of most songs; those of a list grow together
MAX_SONGS = 200  # of a genre or a decade; the rest, with a click
PLAY_KEYS = {Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter}
CHOOSE_KEYS = {Gdk.KEY_space, Gdk.KEY_KP_Space}


class SongTile(Gtk.Box):
    """A loose song out of a list. As in one, a click chooses it, and a double click or Enter plays it."""

    __gtype_name__ = "DigsikahSongTile"

    def __init__(self, content):

        super().__init__(css_name="button", focusable=True, hexpand=True,
                         accessible_role=Gtk.AccessibleRole.LIST_ITEM)
        self.append(content)

        for css_class in ("flat", "sd-song-tile"):
            add_css_class(self, css_class)

        click = Gtk.GestureClick()
        click.connect("released", self._on_released)
        self.add_controller(click)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed)
        self.add_controller(keys)
        self.connect("notify::has-focus", self._on_focus)

    def choose(self):
        """The one that owns it chooses this song, and no other."""
        raise NotImplementedError

    def play(self):
        raise NotImplementedError

    def set_chosen(self, is_chosen):
        set_css_class(self, "sd-current", is_chosen)
        self.update_state([Gtk.AccessibleState.SELECTED], [int(is_chosen)])

    def _on_released(self, _click, num_press, pos_x, pos_y):

        if not self.contains(pos_x, pos_y):
            return

        self.grab_focus()
        self.choose()

        if num_press == 2:
            self.play()

    def _on_key_pressed(self, _controller, keyval, _keycode, state):

        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False

        if keyval in PLAY_KEYS:
            self.choose()
            self.play()
            return True

        if keyval in CHOOSE_KEYS:
            self.choose()
            return True

        return False

    def _on_focus(self, *_args):
        """The arrows choose too, as in a list, also the first one after a click."""

        if self.has_focus() and sdspace.is_keyboard():
            self.choose()


def only_choose_with_space(song_list):
    """Space plays the row of a GTK list, as Enter. With a song in the player it never gets here: it pauses it."""

    def on_key_pressed(_controller, keyval, _keycode, state):

        if keyval not in CHOOSE_KEYS or state & (
                Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False

        if isinstance(row := song_list.get_focus_child(), Gtk.ListBoxRow) and row.get_selectable():
            song_list.select_row(row)

        return True

    keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", on_key_pressed)
    song_list.add_controller(keys)


def update_playing_row(row, file_path, playing_path, is_playing, player):
    """Also a song of the page of an artist: whether it's the one in the player, and whether it can be played."""

    is_open = file_path == playing_path
    row.sd_bars.set_visible(is_open)
    row.sd_bars.set_playing(is_open and is_playing)
    set_css_class(row, "sd-playing", is_open)

    reason = row.sd_failed_mark.update(player, file_path)
    set_name(row, ", ".join(filter(None, (row.sd_name, reason))))


def update_hearts(song_rows, lists):
    """song_rows: {path: row}. lists: the ListActions."""

    for file_path, row in song_rows.items():
        row.sd_heart.set_on(lists.lists.is_favorite(file_path))


class AlbumSongs(Gtk.ListBox):

    __gtype_name__ = "DigsikahAlbumSongs"

    def __init__(self, collection_page, album, songs, is_narrow=False, play=None):
        """songs: [AlbumSong], or none while they are read. is_narrow: no column for the artists.
        play(path): from this song on, if it isn't only to the end of the album."""

        super().__init__(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        self.collection_page = collection_page
        self.album = album
        self.songs = songs
        self.is_narrow = is_narrow
        self.play = play
        self.song_rows = {}
        self.duration_sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)  # the artists line up before them
        add_css_class(self, "sd-rows")
        add_css_class(self, "sd-album-songs")
        set_name(self, _("Songs"))

        if not songs:
            # Their room, so that nothing moves when they come
            self.set_size_request(-1, len(album.file_paths) * SONG_HEIGHT)

        self._fill()
        self.connect("row-activated", self.on_song_activated)
        only_choose_with_space(self)

    def _fill(self):

        discs = [list(songs) for _disc, songs in groupby(
            self.songs, key=lambda song: (song.disc, os.path.dirname(song.file_path)))]
        artists = {song.file_path: get_song_artists(song, self.album) for song in self.songs}
        # A column of their own when most songs have one; a few would float in it, far from their title
        has_artists = 2 * sum(bool(artist) for artist, _guests in artists.values()) > len(artists)

        for index, songs in enumerate(discs):
            if len(discs) > 1:
                self.append(Gtk.ListBoxRow(child=self._build_disc(songs[0].disc or index + 1, songs), selectable=False,
                                           activatable=False, focusable=False, can_target=False))

            for song in songs:
                self.append(self._build_song(song, *artists[song.file_path], has_artists))

    @staticmethod
    def _build_disc(number, songs):
        """Its title, as that of any group of a list, and how much of it there is, as the box says of the album."""

        from pynicotine.gtkgui.sdcollectionpage import count_text  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdcollectionpage import format_duration  # pylint: disable=import-outside-toplevel

        duration = sum(song.duration or 0 for song in songs)
        details = [count_text(len(songs), "songs")] + ([format_duration(duration)] if duration else [])
        header = Gtk.Box(spacing=12)
        add_css_class(header, "sd-album-disc")
        header.append(new_label(_("Disc %s") % number, css_classes=("sd-body-strong",), ellipsize=False))
        header.append(new_label(" · ".join(details), css_classes=("sd-t2", "sd-small")))
        stand_on_line(header)
        return header

    def _build_song(self, song, artist, guests, has_artists):

        content = Gtk.Box(spacing=12)
        number = new_label(str(song.number or ""), css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        number.set_size_request(20, -1)
        content.append(number)

        # After the title, however long it is: a cut one leaves it its place
        title = Gtk.Box(spacing=8, hexpand=True)
        title.append(full_text_when_cut(new_label(song.title, css_classes=("sd-body",))))
        credits_text = guests or artist

        if credits_text and not (artist and has_artists):
            # A dot and the name, which are right in any language
            title.append(new_label("·", css_classes=("sd-t2", "sd-small"), ellipsize=False))
            title.append(full_text_when_cut(new_label(credits_text, css_classes=("sd-t2", "sd-small"))))

        bars = PlayingBars(is_in_line=True, valign=Gtk.Align.BASELINE_CENTER, visible=False)
        add_css_class(bars, "sd-playing-bars")
        title.append(bars)
        failed_mark = FailedMark()
        title.append(failed_mark)
        content.append(title)

        if has_artists and not self.is_narrow:
            # In a column, so that the names line up
            label = full_text_when_cut(new_label(artist, css_classes=("sd-t2", "sd-small")))
            label.set_size_request(ARTIST_COLUMN_WIDTH, -1)
            label.set_max_width_chars(1)
            content.append(label)

        lists = self.collection_page.lists
        heart = HeartButton(lambda: lists.toggle_favorite(song.file_path))
        heart.set_on(lists.lists.is_favorite(song.file_path))
        # On the line of the letters, not in the middle of the row, that is over them. An icon stands on it by the size
        # of the letter it has
        heart.set_valign(Gtk.Align.BASELINE_CENTER)
        add_css_class(heart, "sd-small")
        content.append(heart)
        duration_label = new_label(format_time(song.duration) if song.duration else "",
                                   css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        self.duration_sizes.add_widget(duration_label)
        content.append(duration_label)

        stand_on_line(content)
        row = Gtk.ListBoxRow(child=content)
        row.sd_bars = bars
        row.sd_failed_mark = failed_mark
        row.sd_heart = heart
        row.sd_name = ", ".join(filter(None, (song.title, credits_text)))
        row.sd_file_path = song.file_path
        set_name(row, row.sd_name)
        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, song, pos_x, pos_y))
        self.song_rows[song.file_path] = row
        return row

    def _popup_song_menu(self, row, song, pos_x, pos_y):

        self.select_row(row)
        popup_menu_at(row, self.collection_page.create_song_menu(song.file_path, song.artist), pos_x, pos_y)
        return True

    def on_song_activated(self, _song_list, row):
        """From this song to the end of the album. With a double click or Enter, as every list of your files."""

        if self.play is not None:
            self.play(row.sd_file_path)
            return

        self.collection_page.play_album([song.file_path for song in self.songs], row.sd_file_path)

    def update_playing(self):

        playing_path, is_playing = self.collection_page.get_playing()

        for file_path, row in self.song_rows.items():
            update_playing_row(row, file_path, playing_path, is_playing, self.collection_page.get_player())


class AlbumPlayButton(Gtk.Button):
    """The ▶ of an album among others, that pauses it when it's the one in the player."""

    __gtype_name__ = "DigsikahAlbumPlayButton"

    def __init__(self, collection_page, play, **properties):
        """play(): called when it isn't the one in the player."""

        super().__init__(icon_name="sd-play-filled-symbolic", **properties)
        self.collection_page = collection_page
        self.play = play
        self.album = None
        self.connect("clicked", self.on_play_clicked)

    def show_album(self, album):
        self.album = album
        self.update_playing()

    def on_play_clicked(self, *_args):

        if self.collection_page.get_playing()[0] in self.album.file_paths:
            self.collection_page.get_player().toggle()
        else:
            self.play()

    def update_playing(self):

        file_path, is_playing = self.collection_page.get_playing()
        is_playing = is_playing and file_path in self.album.file_paths
        self.set_icon_name("sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic")
        text = (_("Pause “%s”") if is_playing else _("Play “%s”")) % self.album.title
        self.set_tooltip_text(text)
        set_name(self, text)


class AlbumHeader(Gtk.Box):
    """What is over the songs of an album, among others: its cover and what it is, that open it, and a ▶ of its own."""

    __gtype_name__ = "DigsikahAlbumHeader"

    def __init__(self, collection_page, play):
        """play(): called when it isn't the one in the player."""

        super().__init__()
        self.collection_page = collection_page
        self.album = None
        self.cover = Cover(BLOCK_COVER_SIZE)
        self.title_label = full_text_when_cut(new_label(css_classes=("sd-large-strong",)))
        self.details_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.START)
        texts.append(self.title_label)
        texts.append(self.details_label)
        content = Gtk.Box(spacing=16)
        content.append(self.cover)
        content.append(texts)
        self.open_button = Gtk.Button(child=content, halign=Gtk.Align.START, hexpand=True)
        add_css_class(self.open_button, "flat")
        add_css_class(self.open_button, "sd-dash-album")
        self.open_button.connect("clicked", lambda *_args: collection_page.open_item(self.album))
        add_context_click(self.open_button, lambda pos_x, pos_y: collection_page.popup_item_menu(
            self.open_button, self.album, pos_x, pos_y))

        # Under its name: at the other end of the box, it was too far from what it plays
        self.play_button = AlbumPlayButton(collection_page, play, halign=Gtk.Align.START, valign=Gtk.Align.END,
                                           margin_start=BLOCK_COVER_SIZE + 16)
        add_css_class(self.play_button, "sd-artist-command")
        add_css_class(self, "sd-album-header")
        overlay = Gtk.Overlay(child=self.open_button, hexpand=True)
        overlay.add_overlay(self.play_button)
        self.append(overlay)

    def show_album(self, album, details):
        """details: the parts of its second line."""

        self.album = album
        self.cover.show_album(album.key, album, self.collection_page.covers)
        self.title_label.set_label(album.title)
        self.details_label.set_label(" · ".join(part for part in details if part))
        set_name(self.open_button, album.title)
        self.play_button.show_album(album)

    def update_playing(self):
        self.play_button.update_playing()


class AlbumBlock(Gtk.Box):
    """An album with all its songs beside it, in the page of its artist: its cover, smaller than their picture, that
    comes first, and under it a ▶ and what it is. They stay in sight while its songs go by."""

    __gtype_name__ = "DigsikahAlbumBlock"

    COVER_SIZE = 232  # with less, how long the album is would be cut

    def __init__(self, page, album):
        """page: the ArtistPage. Its songs come with show_songs(); until then, there is their room."""

        super().__init__()
        self.page = page
        self.album = album
        self.song_list = None
        collection_page = page.collection_page
        self.cover = Cover(self.COVER_SIZE)
        # Only for the pointer: with the keyboard, its name does the same
        self.cover_button = Gtk.Button(child=self.cover, focusable=False)
        add_css_class(self.cover_button, "flat")
        add_css_class(self.cover_button, "sd-dash-album")

        self.title_label = full_text_when_cut(new_label(album.title, css_classes=("sd-large-strong",)))
        self.title_label.set_wrap(True)
        self.title_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.title_label.set_lines(2)
        self.details_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        texts.append(self.title_label)
        texts.append(self.details_label)
        self.name_button = Gtk.Button(child=texts, hexpand=True, valign=Gtk.Align.CENTER)
        add_css_class(self.name_button, "flat")
        add_css_class(self.name_button, "sd-album-artist")

        for button in (self.cover_button, self.name_button):
            set_name(button, album.title)
            button.connect("clicked", lambda *_args: collection_page.open_item(album))
            add_context_click(button, lambda pos_x, pos_y, button=button: collection_page.popup_item_menu(
                button, album, pos_x, pos_y))

        self.play_button = AlbumPlayButton(collection_page, lambda: page.play_from_album(album),
                                           valign=Gtk.Align.CENTER)
        add_css_class(self.play_button, "sd-album-play")
        self.play_button.show_album(album)
        names = Gtk.Box(spacing=12)
        add_css_class(names, "sd-album-names")
        names.append(self.play_button)
        names.append(self.name_button)

        self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.side.set_size_request(self.COVER_SIZE, -1)
        self.side.append(self.cover_button)
        self.side.append(names)
        self.append(StickyColumn(self.side, page.widget))
        collection_page.show_large_cover(self.cover, album, self.COVER_SIZE)
        self.show_songs([])

    def show_songs(self, songs):

        from pynicotine.gtkgui.sdcollectionpage import count_text  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdcollectionpage import format_duration  # pylint: disable=import-outside-toplevel

        if self.song_list is not None:
            self.remove(self.song_list)

        duration = sum(song.duration or 0 for song in songs)
        self.details_label.set_label(" · ".join(filter(None, (
            str(self.album.year or ""), count_text(len(self.album.file_paths), "songs"),
            format_duration(duration) if duration else ""))))
        self.song_list = AlbumSongs(
            self.page.collection_page, self.album, songs, is_narrow=True, play=self.page.play_all)
        add_css_class(self.song_list, "sd-beside-cover")
        self.song_list.set_hexpand(True)
        self.song_list.set_valign(Gtk.Align.START)
        self.song_list.connect("row-selected", self.page.on_album_song_selected)
        self.append(self.song_list)
        self.song_list.update_playing()

    def update_playing(self):
        self.play_button.update_playing()
        self.song_list.update_playing()


class SongLine(Gtk.Box):
    """A loose song in a list: its cover, what it is and whose, and how long it is."""

    __gtype_name__ = "DigsikahSongLine"

    def __init__(self, lists):
        """lists: the ListActions."""

        super().__init__(spacing=12)
        self.lists = lists
        self.file_path = None
        self.cover = Cover(SONG_COVER_SIZE)
        self.cover.set_icon_name("sd-music-note-symbolic")
        self.cover_box = Gtk.Box(valign=Gtk.Align.CENTER)
        self.cover_box.append(self.cover)
        self.append(self.cover_box)

        self.texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.title_label = new_label(css_classes=("sd-body",))
        self.artist_label = new_label(css_classes=("sd-t2", "sd-small"))

        self.bars = PlayingBars(is_in_line=True, valign=Gtk.Align.BASELINE_CENTER, visible=False)
        add_css_class(self.bars, "sd-playing-bars")
        title_line = Gtk.Box(spacing=8)
        title_line.append(full_text_when_cut(self.title_label))
        title_line.append(self.bars)
        stand_on_line(title_line)
        self.texts.append(title_line)
        self.texts.append(full_text_when_cut(self.artist_label))
        self.append(self.texts)
        self.failed_mark = FailedMark()
        self.append(self.failed_mark)
        self.rest = Gtk.Box(hexpand=True)
        self.append(self.rest)
        self.heart = HeartButton(lambda: self.lists.toggle_favorite(self.file_path))
        self.append(self.heart)
        self.duration_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        self.duration_label.set_size_request(DURATION_WIDTH, -1)
        self.append(self.duration_label)
        self.labels = (self.title_label, self.artist_label)

    def show_song(self, item, artist, duration, loader):
        """artist: all that the second line says. The year goes in it, if it matters there: in a column of its own it
        would be far from everything."""

        self.file_path = item.file_path
        self.heart.set_on(self.lists.lists.is_favorite(item.file_path))
        self.cover.show_album(item.key, item, loader)
        self.title_label.set_label(item.title)
        self.artist_label.set_label(artist)
        self.artist_label.set_visible(bool(artist))  # without it, the title alone in the middle
        self.show_duration(duration)

    def show_duration(self, duration):
        self.duration_label.set_label(format_time(duration) if duration else "")

    def give_room_to_texts(self):
        """In a side column: no duration, and the heart takes its room only when it's in sight (show_heart_of)."""

        self.texts.set_hexpand(True)
        self.rest.set_visible(False)
        self.duration_label.set_visible(False)
        self.heart.set_visible(False)


HEART_STATES = Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.SELECTED | Gtk.StateFlags.FOCUS_VISIBLE


def show_heart_of(row, *_args):
    """While you point at the row, or it's the chosen one."""
    row.sd_heart.set_visible(bool(row.get_state_flags() & HEART_STATES))


def create_song_row(line, item, artist):
    """With what update_playing_row() needs."""

    row = Gtk.ListBoxRow(child=line)
    row.sd_bars = line.bars
    row.sd_failed_mark = line.failed_mark
    row.sd_heart = line.heart
    row.sd_name = ", ".join(filter(None, (item.title, artist)))
    row.sd_file_path = item.file_path
    set_name(row, row.sd_name)
    return row


class PileSongs(Gtk.ListBox):
    """The songs of a genre, of a decade or of one of your lists, in its page. It's asked the same as AlbumSongs."""

    __gtype_name__ = "DigsikahPileSongs"

    def __init__(self, collection_page, pile, songs, is_showing_all=False):
        """songs: [AlbumSong], or none while their durations are read."""

        super().__init__(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        self.collection_page = collection_page
        self.pile = pile
        self.song_rows = {}
        self.duration_sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)  # the hearts line up before them

        for css_class in ("sd-rows", "sd-album-songs", "sd-artist-songs"):
            add_css_class(self, css_class)

        set_name(self, _("Songs"))
        self.num_songs = len(pile.songs) if is_showing_all else min(MAX_SONGS, len(pile.songs))
        durations = {**collection_page.get_durations(), **{song.file_path: song.duration for song in songs}}
        self.row_keys = RowKeys(collection_page.lists, pile) if isinstance(pile, ListItem) else None
        # In any other order, the place where a song is dropped would mean nothing
        can_move = self.row_keys is not None and collection_page.lists.lists.get_order(pile.name) == OWN_ORDER
        self.reorder = RowReorder(self, self._on_song_dragged) if can_move else None
        # Only where the order is by it: anywhere else, nothing says what it's there for
        self.has_years = (collection_page.lists.lists.get_order(pile.name) == YEAR if self.row_keys is not None
                          else pile.grouping == YEARS)

        if self.row_keys is not None and pile.name == FAVORITES:
            # All of them have it
            add_css_class(self, "sd-favorites")

        for item in pile.songs[:self.num_songs]:
            self.append(self._build_row(item, durations.get(item.file_path)))

        self.connect("row-activated", self.on_song_activated)
        only_choose_with_space(self)

    def _build_row(self, item, duration):

        artist = self.collection_page.get_item_text(item)
        line = SongLine(self.collection_page.lists)
        self.duration_sizes.add_widget(line.duration_label)
        year = str(item.year or "") if self.has_years else ""
        line.show_song(item, " · ".join(filter(None, (artist, year))), duration,
                       self.collection_page.get_song_covers())
        row = create_song_row(line, item, artist)
        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, item, pos_x, pos_y))

        if self.row_keys is not None:
            self.row_keys.add_to(row)

        self.song_rows[item.file_path] = row
        return row

    def _popup_song_menu(self, row, item, pos_x, pos_y):
        self.select_row(row)
        return self.collection_page.popup_item_menu(
            row, item, pos_x, pos_y, song_list=self.pile if self.row_keys is not None else None)

    def do_snapshot(self, snapshot):
        if self.reorder is None or not self.reorder.paint(snapshot):
            Gtk.ListBox.do_snapshot(self, snapshot)

    def _on_song_dragged(self, index, goal_index):
        self.collection_page.lists.move(
            self.pile.name, *(self.get_row_at_index(position).sd_file_path for position in (index, goal_index)))

    def on_song_activated(self, _song_list, row):
        """From this song to the end of the pile, with a double click or Enter."""
        self.collection_page.play_album(
            list(self.pile.file_paths), row.sd_file_path, list_id=self.pile.name if self.row_keys is not None else None)

    update_playing = AlbumSongs.update_playing


class ArtistSongs(Gtk.ListBox):
    """Songs of an artist, in their page, as those of a genre: the loose ones, with their year and who else made them,
    or your favorite ones, also with their album."""

    __gtype_name__ = "DigsikahArtistSongs"

    def __init__(self, page, songs, durations, name, is_narrow=False):
        """songs: [ArtistSong]. durations: {path: seconds}, of those that are known. is_narrow: your favorites, in the
        column of the left, where their names need all the room."""

        super().__init__(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        self.page = page
        self.songs = songs
        self.is_narrow = is_narrow
        self.song_rows = {}
        self.duration_sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

        for css_class in ("sd-rows", "sd-album-songs", "sd-artist-songs"):
            add_css_class(self, css_class)

        if is_narrow:
            add_css_class(self, "sd-favorites")

        set_name(self, name)

        for song in songs:
            self.append(self._build_row(song, durations.get(song.file_path)))

        self.connect("row-activated", self.on_song_activated)
        only_choose_with_space(self)

    def _build_row(self, song, duration):

        # Whose page it is, it's already known
        guests = split_guests(song.artist, self.page.artist)
        others = song.artist or "" if guests is None else guests
        line = SongLine(self.page.collection_page.lists)
        self.duration_sizes.add_widget(line.duration_label)
        line.show_song(song.item, " · ".join(filter(None, (
            song.item.album_title, "" if self.is_narrow else str(song.item.year or ""), others))), duration,
                       self.page.collection_page.get_song_covers())
        row = create_song_row(line, song.item, others)

        if self.is_narrow:
            line.give_room_to_texts()
            row.connect("state-flags-changed", show_heart_of)

        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, song, pos_x, pos_y))
        self.song_rows[song.file_path] = row
        return row

    def _popup_song_menu(self, row, song, pos_x, pos_y):
        self.select_row(row)
        return self.page.popup_song_menu(row, song, pos_x, pos_y)

    def choose_song(self, file_path):
        self.select_row(self.song_rows.get(file_path))

    def show_durations(self, durations):
        for file_path, row in self.song_rows.items():
            row.get_child().show_duration(durations.get(file_path))

    def on_song_activated(self, _song_list, row):
        """From this song to the last one, with a double click or Enter."""
        self.page.play_songs(row.sd_file_path, can_pause=True, song_list=self)
