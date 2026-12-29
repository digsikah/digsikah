# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The songs of one of your albums, in its page and in the one of an artist of whom you only have that album, and the
loose ones, each with its own cover."""

import os

from itertools import groupby
from time import monotonic

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import Gtk

from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdplayer import FailedMark
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets import sdspace
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdcollectionitems import get_song_artists

SONG_HEIGHT = 32
ARTIST_COLUMN_WIDTH = 200
SONG_COVER_SIZE = 32
YEAR_WIDTH = 48
DURATION_WIDTH = 48
MAX_SONGS = 200  # of a genre or a decade; the rest, with a click
PLAY_KEYS = {Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter}
CHOOSE_KEYS = {Gdk.KEY_space, Gdk.KEY_KP_Space}


class SongCover(Gtk.Overlay):
    """The cover of a loose song. Under the pointer it has a ▶ that plays it with one click; the rest of the cover
    only chooses the song, as its name does."""

    __gtype_name__ = "DigsikahSongCover"

    def __init__(self, size, on_play):

        super().__init__(valign=Gtk.Align.CENTER)
        self.on_play = on_play
        self._clicked_at = 0
        self.cover = Cover(size)
        self.cover.set_icon_name("sd-music-note-symbolic")
        self.set_child(self.cover)

        # Enter plays the song that has the focus: this one would only be another stop
        self.play_button = Gtk.Button(icon_name="sd-play-filled-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.END,
                                      focusable=False, focus_on_click=False)
        add_css_class(self.play_button, "sd-song-play")
        self.play_button.connect("clicked", self._on_play_clicked)
        self.add_overlay(self.play_button)
        self.set_playing(False)

    def show_album(self, *args):
        self.cover.show_album(*args)

    def set_playing(self, is_playing):

        text = _("Pause") if is_playing else _("Play")
        self.play_button.set_icon_name("sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic")
        self.play_button.set_tooltip_text(text)
        set_name(self.play_button, text)

    def _on_play_clicked(self, *_args):

        last_click, self._clicked_at = self._clicked_at, monotonic()

        if self._clicked_at - last_click < self.get_settings().get_property("gtk-double-click-time") / 1000:
            # A double click, as on the rest of the song: the second one would pause it
            return

        self.on_play()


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

    if row.sd_cover is not None:
        row.sd_cover.set_playing(is_open and is_playing)

    reason = row.sd_failed_mark.update(player, file_path)
    set_name(row, ", ".join(filter(None, (row.sd_name, reason))))


class AlbumSongs(Gtk.ListBox):

    __gtype_name__ = "DigsikahAlbumSongs"

    def __init__(self, collection_page, album, songs, is_narrow=False):
        """songs: [AlbumSong], or none while they are read. is_narrow: no column for the artists."""

        super().__init__(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        self.collection_page = collection_page
        self.album = album
        self.songs = songs
        self.is_narrow = is_narrow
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
                disc_label = new_label(_("Disc %s") % (songs[0].disc or index + 1), css_classes=("sd-list-strong",))
                add_css_class(disc_label, "sd-album-disc")
                self.append(Gtk.ListBoxRow(child=disc_label, selectable=False, activatable=False,
                                           focusable=False, can_target=False))

            for song in songs:
                self.append(self._build_song(song, *artists[song.file_path], has_artists))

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

        bars = PlayingBars(is_in_line=True, valign=Gtk.Align.CENTER, visible=False)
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

        duration_label = new_label(format_time(song.duration) if song.duration else "",
                                   css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        self.duration_sizes.add_widget(duration_label)
        content.append(duration_label)

        row = Gtk.ListBoxRow(child=content)
        row.sd_cover = None
        row.sd_bars = bars
        row.sd_failed_mark = failed_mark
        row.sd_name = ", ".join(filter(None, (song.title, credits_text)))
        row.sd_file_path = song.file_path
        set_name(row, row.sd_name)
        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, song, pos_x, pos_y))
        self.song_rows[song.file_path] = row
        return row

    def _popup_song_menu(self, row, song, pos_x, pos_y):

        self.select_row(row)
        own_profile = self.collection_page.own_profile
        menu = Gio.Menu()
        own_profile.append_menu_item(menu, _("Play"), song.file_path, "sdcollection.play")
        self.collection_page.append_next_items(menu, song.file_path)

        if song.artist and not self.collection_page.is_artist_shown(song.artist):
            own_profile.append_menu_item(menu, _("Go to artist"), song.artist, "sdcollection.artist")

        own_profile.append_menu_item(menu, _("Show in Shared folders"), song.file_path, "sdcollection.show")
        popup_menu_at(row, menu, pos_x, pos_y)
        return True

    def on_song_activated(self, _song_list, row):
        """From this song to the end of the album. With a double click or Enter, as every list of your files."""
        self.collection_page.play_album([song.file_path for song in self.songs], row.sd_file_path)

    def update_playing(self):

        playing_path, is_playing = self.collection_page.get_playing()

        for file_path, row in self.song_rows.items():
            update_playing_row(row, file_path, playing_path, is_playing, self.collection_page.get_player())


class SongLine(Gtk.Box):
    """A loose song of a genre or a decade: its cover, what it is and whose, its year and how long it is."""

    __gtype_name__ = "DigsikahSongLine"

    def __init__(self, is_narrow=False):
        """is_narrow: the year after the artist, without a column of its own."""

        super().__init__(spacing=12)
        self.is_narrow = is_narrow
        self.cover = Cover(SONG_COVER_SIZE)
        self.cover.set_icon_name("sd-music-note-symbolic")
        self.cover_box = Gtk.Box(valign=Gtk.Align.CENTER)
        self.cover_box.append(self.cover)
        self.append(self.cover_box)

        self.texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.title_label = new_label(css_classes=("sd-body",))
        self.artist_label = new_label(css_classes=("sd-t2", "sd-small"))

        for label in (self.title_label, self.artist_label):
            self.texts.append(full_text_when_cut(label))

        self.append(self.texts)
        self.bars = PlayingBars(valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.bars, "sd-playing-bars")
        self.append(self.bars)
        self.failed_mark = FailedMark()
        self.append(self.failed_mark)
        self.append(Gtk.Box(hexpand=True))
        self.year_label, self.duration_label = (
            new_label(css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False) for _index in range(2))

        for label, width, is_shown in ((self.year_label, YEAR_WIDTH, not is_narrow),
                                       (self.duration_label, DURATION_WIDTH, True)):
            label.set_size_request(width, -1)
            label.set_visible(is_shown)
            self.append(label)

        self.labels = (self.title_label, self.artist_label, self.year_label)

    def show_song(self, item, artist, duration, loader):

        self.cover.show_album(item.key, item, loader)
        self.title_label.set_label(item.title)
        year = str(item.year or "")
        self.artist_label.set_label(" · ".join(filter(None, (artist, year if self.is_narrow else ""))))
        self.year_label.set_label(year)
        self.show_duration(duration)

    def show_duration(self, duration):
        self.duration_label.set_label(format_time(duration) if duration else "")


class PileSongs(Gtk.ListBox):
    """The songs of a genre or of a decade, in its page. It's asked the same as AlbumSongs."""

    __gtype_name__ = "DigsikahPileSongs"

    def __init__(self, collection_page, pile, songs, is_narrow=False, is_showing_all=False):
        """songs: [AlbumSong], or none while their durations are read."""

        super().__init__(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)
        self.collection_page = collection_page
        self.pile = pile
        self.song_rows = {}

        for css_class in ("sd-rows", "sd-album-songs", "sd-artist-songs"):
            add_css_class(self, css_class)

        set_name(self, _("Songs"))
        self.num_songs = len(pile.songs) if is_showing_all else min(MAX_SONGS, len(pile.songs))
        durations = {song.file_path: song.duration for song in songs}

        for item in pile.songs[:self.num_songs]:
            self.append(self._build_row(item, durations.get(item.file_path), is_narrow))

        self.connect("row-activated", self.on_song_activated)
        only_choose_with_space(self)

    def _build_row(self, item, duration, is_narrow):

        artist = self.collection_page.get_item_text(item)
        line = SongLine(is_narrow)
        line.show_song(item, artist, duration, self.collection_page.covers)
        row = Gtk.ListBoxRow(child=line)
        row.sd_cover = None  # as the songs of an album: a ▶ would leave nothing of the cover to choose it with
        row.sd_bars = line.bars
        row.sd_failed_mark = line.failed_mark
        row.sd_name = ", ".join(filter(None, (item.title, artist)))
        row.sd_file_path = item.file_path
        set_name(row, row.sd_name)
        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, item, pos_x, pos_y))
        self.song_rows[item.file_path] = row
        return row

    def _popup_song_menu(self, row, item, pos_x, pos_y):
        self.select_row(row)
        return self.collection_page.popup_item_menu(row, item, pos_x, pos_y)

    def on_song_activated(self, _song_list, row):
        """From this song to the end of the pile, with a double click or Enter."""
        self.collection_page.play_album(list(self.pile.file_paths), row.sd_file_path)

    update_playing = AlbumSongs.update_playing
