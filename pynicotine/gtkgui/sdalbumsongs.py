# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The songs of one of your albums, in its page and in the one of an artist of whom you only have that album."""

import os

from itertools import groupby

from gi.repository import Gio
from gi.repository import Gtk

from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdplayer import FailedMark
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdcollectionitems import get_song_artists

SONG_HEIGHT = 32
ARTIST_COLUMN_WIDTH = 200


def update_playing_row(row, file_path, playing_path, is_playing, player):
    """Also a song of the page of an artist: whether it's the one in the player, and whether it can be played."""

    is_open = file_path == playing_path
    row.sd_bars.set_visible(is_open)
    row.sd_bars.set_playing(is_open and is_playing)
    set_css_class(row, "sd-playing", is_open)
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
        title.append(full_text_when_cut(new_label(song.title)))
        credits_text = guests or artist

        if credits_text and not (artist and has_artists):
            # A dot and the name, which are right in any language
            title.append(new_label("·", css_classes=("sd-t2", "sd-small"), ellipsize=False))
            title.append(full_text_when_cut(new_label(credits_text, css_classes=("sd-t2", "sd-small"))))

        bars = PlayingBars(valign=Gtk.Align.CENTER, visible=False)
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

        if song.artist:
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
