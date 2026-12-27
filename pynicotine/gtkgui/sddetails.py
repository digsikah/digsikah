# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the details pane of Shared folders says of the things you selected: their covers, songs, quality and size."""

import os

from random import Random
from types import SimpleNamespace

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdquality import get_shared_file
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.utils import encode_path

COVER_SIZE = 144
MOSAIC_COVERS = 4
MAX_READ_COVERS = 16  # looking for four different ones
MAX_QUALITY_SONGS = 500


def read_title(file_path):
    """(title, artist) of a song, from its tags. Without a title in them, the name of the file without the extension."""

    title = artist = None

    if is_song(file_path):
        from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

        try:
            tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)
            title, artist = tag.title, tag.artist

        except Exception:  # pylint: disable=broad-except
            pass  # moved, or not really a song

        if not (title or "").strip():
            title = os.path.splitext(os.path.basename(file_path))[0]

    return (title or os.path.basename(file_path)).strip(), (artist or "").strip()


def read_full_title(file_path):
    """"Pulp — Common People", or only the title when its tags don't say whose it is."""

    title, artist = read_title(file_path)
    return f"{artist} — {title}" if artist and artist.casefold() not in title.casefold() else title


class SharedSongs:
    """The songs inside each folder, from the last scan, remembered until the next one."""

    def __init__(self):
        self._songs = {}
        self._qualities = {}
        self._is_old = False

    def forget(self):
        """After a scan. What was known stays until there's something to read it from again."""
        self._is_old = True

    def _forget_old(self):

        if self._is_old and core.shares is not None and any(core.shares.share_dbs.get("public_files") or ()):
            self._songs.clear()
            self._qualities.clear()
            self._is_old = False

    def get(self, folder_path):

        self._forget_old()

        if folder_path in self._songs:
            return self._songs[folder_path]

        prefix = folder_path.rstrip("\\/") + os.sep
        songs = []

        if core.shares is not None:
            for destination in ("public_files", "buddy_files", "trusted_files"):
                songs += [path for path in core.shares.share_dbs.get(destination) or ()
                          if path.startswith(prefix) and is_song(path)]

        songs.sort()

        if songs:
            # With none, maybe it's being scanned
            self._songs[folder_path] = songs

        return songs

    def get_quality(self, song_paths):
        """"MP3 320 kbps", or "" while it isn't known."""

        key = tuple(song_paths[:MAX_QUALITY_SONGS])

        if key not in self._qualities:
            files = [get_shared_file(core.shares.share_dbs, path) for path in key] if core.shares is not None else []

            if not files or not all(files):
                return ""

            self._qualities[key] = format_album_quality(get_album_quality(files))

        return self._qualities[key]


class DetailsCover(Gtk.Grid):
    """The cover of an album, four together for a folder with several, or a tile with an icon when there's none."""

    __gtype_name__ = "SdDetailsCover"

    def __init__(self, song_paths, icon_name, loader, is_of_songs=False, seed=0):
        """is_of_songs: the songs you selected, each with a cover of its own. Without it, one for each folder; with more
        of them than fit, the seed says which ones."""

        super().__init__(overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER, valign=Gtk.Align.START)
        add_css_class(self, "sd-details-cover")
        self.loader = loader
        self.is_of_songs = is_of_songs
        self.albums = {}  # {folder, or the song itself: a song of it}
        self.seed = None
        self.waiting = []
        self.found = []

        for path in song_paths:
            self.albums.setdefault(path if is_of_songs else os.path.dirname(path), path)

        self.tile = Cover(COVER_SIZE)
        self.tile.icon.set_from_icon_name(icon_name)
        self.tile.icon.set_visible(not self.albums)  # it would flash before each cover
        self.attach(self.tile, 0, 0, 1, 1)
        self.choose(seed)

    def choose(self, seed):
        """Other covers, when there are more than the ones that fit. The ones on screen stay until these are read."""

        has_more = len(self.albums) > MOSAIC_COVERS and not self.is_of_songs

        if not self.albums or (self.seed is not None and not has_more):
            return

        self.seed = seed
        self.found = []
        self.waiting = list(self.albums)

        if has_more:
            # The same ones for the same folder until the seed changes
            Random(f"{seed} {self.waiting[0]} {len(self.waiting)}").shuffle(self.waiting)

        del self.waiting[MAX_READ_COVERS:]
        self._read_next()

    def _read_next(self):

        if len(self.found) == MOSAIC_COVERS or not self.waiting:
            self._show_found()
            return

        key, seed = self.waiting.pop(0), self.seed

        def on_read(textures):

            if seed != self.seed:
                return  # others were chosen in the meantime

            # The songs of an album have the same one
            if textures is not None and not any(self.loader.is_same_cover(key, other_key) for other_key in self.found):
                self.found.append(key)

            self._read_next()

        self.loader.get(key, self._get_album(key), on_read)

    def _get_album(self, key):

        file_path = self.albums[key]
        return SimpleNamespace(folder_paths=(os.path.dirname(file_path),), file_path=file_path,
                               cover_kind="song" if self.is_of_songs else "folder")

    def _show_found(self):

        if not self.found:
            self.tile.icon.set_visible(True)
            return

        while (child := self.get_first_child()) is not None:
            self.remove(child)

        is_mosaic = len(self.found) == MOSAIC_COVERS

        if not is_mosaic:
            # Too few for four: always the first one
            self.found.sort(key=list(self.albums).index)

        for index, key in enumerate(self.found if is_mosaic else self.found[:1]):
            cover = Cover(COVER_SIZE // 2 if is_mosaic else COVER_SIZE)
            cover.show_album(key, self._get_album(key), self.loader)
            self.attach(cover, index % 2, index // 2, 1, 1)
