# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the details pane of Shared folders says of the things you selected: their covers, songs, quality and size."""

import os
import re
import sqlite3

from collections import Counter
from random import Random
from types import SimpleNamespace

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.sdartistcell import get_picture_item
from pynicotine.gtkgui.sdartistcell import get_picture_key
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdrequestcard import BackgroundReader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdcollection import group_albums
from pynicotine.sdcollectionitems import NAME
from pynicotine.sdcollectionitems import arrange_items
from pynicotine.sdcollectionitems import create_folder_album
from pynicotine.sdcollectionitems import create_items
from pynicotine.sddb import DatabaseError
from pynicotine.sdartistnames import apply_artist_names
from pynicotine.sdartistnames import is_same_artist
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdfoldertags import add_folder_tags
from pynicotine.sdquality import get_shared_file
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import update_file_tags
from pynicotine.sdtitles import format_artist
from pynicotine.utils import encode_path

COVER_SIZE = 120
ROW_COVER_SIZE = 32
MOSAIC_COVERS = 4
MAX_READ_COVERS = 16  # looking for four different ones
MAX_QUALITY_SONGS = 500
MAX_ALBUM_SONGS = 500  # more than these in a folder isn't an album: their tags aren't looked at
MAX_READ_SONGS = 1000  # of a folder with more, only the tags already known: reading them all would take too long
MAX_LISTED_SONGS = 10000
ARTIST_SONGS = 50  # looked at to know if a folder is all of one artist
TRACK_PATTERN = re.compile(r"^\d{1,3}(\s*[-._]\s*|\s+)(?=\S)")


def read_song(file_path):
    """(title, artist, album, year) of a song, from its tags, with "" for what they don't say. Without a title in them,
    the name of the file without the extension."""

    title = artist = album = year = None

    if is_song(file_path):
        from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

        try:
            tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)
            title, artist, album = tag.title, tag.artist, tag.album
            year = re.search(r"(?:19|20)\d\d", str(tag.year or ""))

        except Exception:  # pylint: disable=broad-except
            pass  # moved, or not really a song

        if not (title or "").strip():
            title = os.path.splitext(os.path.basename(file_path))[0]

    return ((title or os.path.basename(file_path)).strip(), format_artist(artist), (album or "").strip(),
            year.group() if year else "")


def read_title(file_path):
    """(title, artist) of a song, as read_song."""
    return read_song(file_path)[:2]


def read_full_title(file_path):
    """"Pulp — Common People", or only the title when its tags don't say whose it is."""

    title, artist = read_title(file_path)
    return f"{artist} — {title}" if artist and artist.casefold() not in title.casefold() else title


def _with_folder_tags(song_paths, tags):
    """The tags of these songs. Where they say nothing, what the name of their folder says."""
    return apply_artist_names(add_folder_tags({path: tags.get(path) or NO_TAGS for path in song_paths}))


def get_pictured_artist(folder_path, song_paths):
    """The artist a folder is of, when there's a picture of them, or None. It has to have their name, and most of its
    songs too: a folder of a genre may have only one album today."""

    database = get_database()

    if database is None or not song_paths:
        return None

    some_paths = song_paths[::-(-len(song_paths) // ARTIST_SONGS)]

    try:
        known = database.get_tags_of_files(some_paths)
    except (sqlite3.Error, DatabaseError):
        return None  # closed while quitting

    tags = _with_folder_tags(some_paths, {path: file_tags for path, (file_tags, _modified_at) in known.items()})
    folder_name = os.path.basename(folder_path)
    artists = Counter(artist for file_tags in tags.values()
                      if (artist := file_tags.album_artist or file_tags.artist) and is_same_artist(artist, folder_name))

    if artists.total() * 2 <= len(some_paths):
        return None

    artist = artists.most_common(1)[0][0]
    return artist if ArtistPicture(artist).get_source_path() is not None else None


def _read_folder_album(folder_path, song_paths, database):
    """The album a folder is, or None, with the tags as they are now in the files. For a thread."""

    try:
        known = database.get_tags_of_files(song_paths)
        found = update_file_tags(
            database, {path: known[path][1] if path in known else None for path in song_paths})

    except (sqlite3.Error, DatabaseError):
        return None  # closed while quitting

    tags = {path: file_tags for path, (file_tags, _modified_at) in known.items()}
    return create_folder_album(folder_path, song_paths, _with_folder_tags(song_paths, {**tags, **found}))


class FolderAlbums(BackgroundReader):
    """Which album each folder is, remembered until your folders are scanned again."""

    def __init__(self):
        super().__init__(_read_folder_album)

    def get_album(self, folder_path, song_paths, on_change):
        """What is known of it now, or None. on_change(): when its files turn out to say something else."""

        if folder_path in self._items:
            return self._items[folder_path]

        database = get_database()

        if database is None or not 1 < len(song_paths) <= MAX_ALBUM_SONGS:
            return None

        # What was saved of them, so that the name of the folder doesn't flash before the one of the album
        known = {path: file_tags for path, (file_tags, _modified_at) in database.get_tags_of_files(song_paths).items()}
        album = (create_folder_album(folder_path, song_paths, _with_folder_tags(song_paths, known))
                 if len(known) == len(song_paths) else None)

        def on_read(found):
            if found != album:
                on_change()

        self.get(folder_path, song_paths, database, callback=on_read)
        return album


def _read_folder_contents(_folder_path, song_paths, database):
    """The albums inside a folder, by artist and year. For a thread."""

    try:
        known = database.get_tags_of_files(song_paths)
        found = {}

        if len(song_paths) <= MAX_READ_SONGS:
            found = update_file_tags(
                database, {path: known[path][1] if path in known else None for path in song_paths})

    except (sqlite3.Error, DatabaseError):
        return ()  # closed while quitting

    tags = {**{path: file_tags for path, (file_tags, _modified_at) in known.items()}, **found}
    tags = _with_folder_tags(song_paths, tags)
    albums, _loose = group_albums({path: (tags.get(path) or NO_TAGS).album for path in song_paths})
    items, _songs = create_items(albums, [], tags, {})
    return tuple(item for section in arrange_items(items, NAME) for item in section.items)


class FolderContents(BackgroundReader):
    """The albums inside each folder. After a scan the ones that were known stay until they're read again."""

    def __init__(self):
        super().__init__(_read_folder_contents)
        self._old_items = {}
        self._reading = set()

    def forget(self):
        self._old_items = {**self._old_items, **self._items}
        self._reading.clear()  # with the files it had: they're asked for again with the new ones
        super().forget()

    def get_albums(self, folder_path, song_paths, on_change):
        """What is known now: a list, which may be empty, or None. on_change(): when they've been read and they're
        others."""

        if folder_path in self._items:
            return self._items[folder_path]

        database = get_database()

        if database is None or len(song_paths) > MAX_LISTED_SONGS:
            return None

        albums = self._old_items.get(folder_path)

        def on_read(found):

            self._reading.discard(folder_path)
            self._old_items.pop(folder_path, None)

            if found != albums:
                on_change()

        if folder_path not in self._reading:
            self._reading.add(folder_path)
            self.get(folder_path, song_paths, database, callback=on_read)

        return albums


def _create_label(text, *css_classes, hexpand=False):
    return Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, hexpand=hexpand, css_classes=css_classes)


def create_song_row(file_path, number, length, reader):
    """"1  Common People  5:51", to click. reader: a BackgroundReader of read_song."""

    box = Gtk.Box(spacing=12)
    number_label = _create_label(str(number), "sd-t2", "sd-small")
    number_label.set_size_request(16, -1)
    title_label = _create_label(TRACK_PATTERN.sub("", os.path.splitext(os.path.basename(file_path))[0]), hexpand=True)
    box.append(number_label)
    box.append(title_label)
    box.append(_create_label(length, "sd-t2", "sd-small"))
    reader.get(file_path, callback=lambda song: title_label.set_label(song[0]))
    return Gtk.Button(child=box, css_classes=["sd-details-song"])


def create_album_row(item, text, loader):
    """A small cover with the title of an album and one line under it, to click."""

    box = Gtk.Box(spacing=12)
    cover = Cover(ROW_COVER_SIZE)
    cover.set_valign(Gtk.Align.CENTER)
    cover.show_album(("album", item.file_paths[0]), item, loader)
    lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
    lines.append(_create_label(item.title, "sd-body", "sd-t00"))
    lines.append(_create_label(text, "sd-t2", "sd-small"))
    box.append(cover)
    box.append(lines)
    return Gtk.Button(child=box, css_classes=["sd-details-album"])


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

    @staticmethod
    def get_duration(song_paths):
        """In seconds, or None if it isn't known for all of them: part would say less than there is."""

        files = [get_shared_file(core.shares.share_dbs, path) for path in song_paths] if core.shares is not None else []
        lengths = [attributes.length for _name, attributes in filter(None, files)]
        return sum(lengths) if lengths and all(lengths) and len(lengths) == len(song_paths) else None


class DetailsCover(Gtk.Grid):
    """The cover of an album, four together for a folder with several, or a tile with an icon when there's none.
    For the folder of an artist, their picture: square, as it stands for a folder. The circles are for people."""

    __gtype_name__ = "SdDetailsCover"

    def __init__(self, song_paths, icon_name, loader, is_of_songs=False, seed=0, artist=None, is_own_icon=False):
        """is_of_songs: the songs you selected, each with a cover of its own. Without it, one for each folder; with more
        of them than fit, the seed says which ones. artist: from get_pictured_artist.
        is_own_icon: the icon is its picture, not what shows where a cover is missing, so it's seen better."""

        super().__init__(overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.START, valign=Gtk.Align.START)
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
        self.tile.set_icon_name(icon_name)
        self.tile.icon.set_visible(not self.albums)  # it would flash before each cover

        if is_own_icon:
            add_css_class(self.tile, "sd-own-icon")

        self.attach(self.tile, 0, 0, 1, 1)
        self.artist = artist

        if artist is None:
            self.choose(seed)
        else:
            self._show_artist(seed)

    def _show_artist(self, seed):

        key, item = get_picture_key(self.artist), get_picture_item(self.artist)

        def on_read(textures):

            if textures is None:
                # A damaged file
                self.artist = None
                self.choose(seed)
                return

            self.remove(self.tile)
            cover = Cover(COVER_SIZE)
            cover.show_album(key, item, self.loader)
            self.attach(cover, 0, 0, 1, 1)

        self.loader.get(key, item, on_read)

    def choose(self, seed):
        """Other covers, when there are more than the ones that fit. The ones on screen stay until these are read."""

        has_more = len(self.albums) > MOSAIC_COVERS and not self.is_of_songs

        if self.artist is not None or not self.albums or (self.seed is not None and not has_more):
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
