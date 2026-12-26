# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the details pane of Shared folders says of the things you selected: their covers, songs, quality and size."""

import os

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
MAX_COVER_FOLDERS = 8  # a folder with more albums shows the covers of the first ones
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

    def __init__(self, song_paths, icon_name, loader):

        super().__init__(overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER, valign=Gtk.Align.START)
        add_css_class(self, "sd-details-cover")
        self.loader = loader
        self.albums = {}  # {folder: a song of it}
        self.found = {}

        for path in song_paths:
            self.albums.setdefault(os.path.dirname(path), path)

            if len(self.albums) == MAX_COVER_FOLDERS:
                break

        tile = Cover(COVER_SIZE)
        tile.icon.set_from_icon_name(icon_name)
        self.attach(tile, 0, 0, 1, 1)

        for folder_path in self.albums:
            loader.get(folder_path, self._get_album(folder_path),
                       lambda textures, folder_path=folder_path: self._on_read(folder_path, textures))

    def _get_album(self, folder_path):
        return SimpleNamespace(folder_paths=(folder_path,), file_path=self.albums[folder_path])

    def _on_read(self, folder_path, textures):

        self.found[folder_path] = textures is not None

        if len(self.found) < len(self.albums):
            return

        with_cover = [path for path in self.albums if self.found[path]]

        if not with_cover:
            return

        self.remove(self.get_first_child())
        is_mosaic = len(with_cover) >= MOSAIC_COVERS

        for index, path in enumerate(with_cover[:MOSAIC_COVERS if is_mosaic else 1]):
            cover = Cover(COVER_SIZE // 2 if is_mosaic else COVER_SIZE)
            cover.show_album(path, self._get_album(path), self.loader)
            self.attach(cover, index % 2, index // 2, 1, 1)
