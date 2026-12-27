# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the details pane of Shared folders says of the things you selected: their covers, songs, quality and size."""

import colorsys
import os
import re
import sqlite3

from random import Random
from types import SimpleNamespace

from gi.repository import Gdk
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdrequestcard import BackgroundReader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import is_dark_mode
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sdcollection import group_albums
from pynicotine.sdcollectionitems import ARTISTS
from pynicotine.sdcollectionitems import arrange_items
from pynicotine.sdcollectionitems import create_folder_album
from pynicotine.sdcollectionitems import create_items
from pynicotine.sddb import DatabaseError
from pynicotine.sdquality import get_shared_file
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import is_song
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import update_file_tags
from pynicotine.utils import encode_path

COVER_SIZE = 120
ROW_COVER_SIZE = 32
MOSAIC_COVERS = 4
MAX_READ_COVERS = 16  # looking for four different ones
MAX_QUALITY_SONGS = 500
MAX_ALBUM_SONGS = 500  # more than these in a folder isn't an album: their tags aren't looked at
MAX_READ_SONGS = 1000  # of a folder with more, only the tags already known: reading them all would take too long
MAX_LISTED_SONGS = 10000
AMBIENT_HEIGHT = 232  # the header and the cover, where the colour fades out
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

    return ((title or os.path.basename(file_path)).strip(), (artist or "").strip(), (album or "").strip(),
            year.group() if year else "")


def read_title(file_path):
    """(title, artist) of a song, as read_song."""
    return read_song(file_path)[:2]


def read_full_title(file_path):
    """"Pulp — Common People", or only the title when its tags don't say whose it is."""

    title, artist = read_title(file_path)
    return f"{artist} — {title}" if artist and artist.casefold() not in title.casefold() else title


def _read_folder_album(folder_path, song_paths, database):
    """The album a folder is, or None, with the tags as they are now in the files. For a thread."""

    try:
        known = database.get_tags_of_files(song_paths)
        found = update_file_tags(
            database, {path: known[path][1] if path in known else None for path in song_paths})

    except (sqlite3.Error, DatabaseError):
        return None  # closed while quitting

    tags = {path: file_tags for path, (file_tags, _modified_at) in known.items()}
    return create_folder_album(folder_path, song_paths, {**tags, **found})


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
        album = create_folder_album(folder_path, song_paths, known) if len(known) == len(song_paths) else None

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
    albums, _loose = group_albums({path: (tags.get(path) or NO_TAGS).album for path in song_paths})
    items, _songs = create_items(albums, [], tags, {})
    return tuple(item for section in arrange_items(items, ARTISTS) for item in section.items)


class FolderContents(BackgroundReader):
    """The albums inside each folder. After a scan the ones that were known stay until they're read again."""

    def __init__(self):
        super().__init__(_read_folder_contents)
        self._old_items = {}
        self._asked = set()

    def forget(self):
        self._old_items = {**self._old_items, **self._items}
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

            self._asked.discard(folder_path)
            self._old_items.pop(folder_path, None)

            if found != albums:
                on_change()

        if folder_path not in self._asked:
            self._asked.add(folder_path)
            self.get(folder_path, song_paths, database, callback=on_read)

        return albums


def _get_luminance(colour):
    return sum(weight * (value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
               for weight, value in zip((0.2126, 0.7152, 0.0722), colour))


def read_cover_colour(texture):
    """(hue, saturation) of the colour that stands out the most in a cover, from 0 to 1. A black and white one has no
    saturation, even with a few letters in red."""

    downloader = Gdk.TextureDownloader.new(texture)
    downloader.set_format(Gdk.MemoryFormat.R8G8B8)
    data, stride = downloader.download_bytes()
    data = data.get_data()
    width, height = texture.get_width(), texture.get_height()
    step = max(1, min(width, height) // 32)
    weights = [0.0] * 24
    sums = [[0.0, 0.0, 0.0] for _index in weights]
    num_seen = num_coloured = 0

    for pos_y in range(0, height, step):
        for pos_x in range(0, width, step):
            start = pos_y * stride + pos_x * 3
            colour = [value / 255 for value in data[start:start + 3]]
            chroma = max(colour) - min(colour)
            num_seen += 1

            if chroma < 0.12:
                continue

            num_coloured += 1
            index = int(colorsys.rgb_to_hsv(*colour)[0] * len(weights)) % len(weights)
            weights[index] += chroma
            sums[index] = [total + value * chroma for total, value in zip(sums[index], colour)]

    if num_coloured < num_seen * 0.08:
        return 0.0, 0.0

    best = max(range(len(weights)), key=weights.__getitem__)
    hue, _lightness, saturation = colorsys.rgb_to_hls(*(total / weights[best] for total in sums[best]))
    return hue, saturation


def get_ambient_colour(hue, saturation, is_dark):
    """(red, green, blue, alpha) behind the header of the pane. Only the hue is from the cover: how light it is, it's
    ours, so that the small grey text over it can always be read (4.5:1), whatever the cover."""

    alpha = 0.42 if is_dark else 0.34
    colour = colorsys.hls_to_rgb(hue, 0.42 if is_dark else 0.62, min(saturation, 0.55))

    if is_dark:
        ground = (0.17, 0.18, 0.2)  # the pane, with Mica too

        while _get_luminance([below * (1 - alpha) + value * alpha for below, value in zip(ground, colour)]) > 0.0475:
            colour = [value * 0.97 for value in colour]

    return (*colour, alpha)


class AmbientCard(Gtk.Box):
    """The box of the pane, with the colour of the cover softly behind its top."""

    __gtype_name__ = "SdAmbientCard"

    def __init__(self, **properties):
        super().__init__(**properties)
        self.texture = None
        self.colour = None

    def set_colour(self, texture):
        """From this cover. None: no colour."""

        if texture is self.texture:
            return

        self.texture = texture
        self.colour = read_cover_colour(texture) if texture is not None else None

        if texture is not None:
            add_css_class(self, "sd-ambient")
        else:
            remove_css_class(self, "sd-ambient")

        self.queue_draw()

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        width, height = self.get_width(), self.get_height()

        if self.colour is not None and width > 0 and height > 0:
            red, green, blue, alpha = get_ambient_colour(*self.colour, is_dark_mode())
            stops = []

            for offset, stop_alpha in ((0, alpha), (1, 0)):
                stop = Gsk.ColorStop()
                stop.offset = offset
                stop.color = Gdk.RGBA(red=red, green=green, blue=blue, alpha=stop_alpha)
                stops.append(stop)

            bounds = Graphene.Rect().init(0, 0, width, min(height, AMBIENT_HEIGHT))
            corners = Gsk.RoundedRect()
            corners.init_from_rect(Graphene.Rect().init(0, 0, width, height), 3)  # inside the 1 px edge
            snapshot.push_rounded_clip(corners)
            snapshot.append_linear_gradient(
                bounds, Graphene.Point().init(0, 0), Graphene.Point().init(0, AMBIENT_HEIGHT), stops)
            snapshot.pop()

        Gtk.Box.do_snapshot(self, snapshot)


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
    lines.append(_create_label(item.title, "sd-body-strong"))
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
    """The cover of an album, four together for a folder with several, or a tile with an icon when there's none."""

    __gtype_name__ = "SdDetailsCover"

    def __init__(self, song_paths, icon_name, loader, is_of_songs=False, seed=0, on_cover=None):
        """is_of_songs: the songs you selected, each with a cover of its own. Without it, one for each folder; with more
        of them than fit, the seed says which ones. on_cover(this, texture): the one it shows, or None with none or with
        four."""

        super().__init__(overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.START, valign=Gtk.Align.START)
        add_css_class(self, "sd-details-cover")
        self.loader = loader
        self.is_of_songs = is_of_songs
        self.on_cover = on_cover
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
            if self.seed is None:
                self._tell_cover(None)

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
            self._tell_cover(None)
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

        if is_mosaic:
            self._tell_cover(None)
        else:
            self.loader.get(self.found[0], self._get_album(self.found[0]),
                            lambda textures: self._tell_cover(textures[0] if textures else None))

    def _tell_cover(self, texture):
        if self.on_cover is not None:
            self.on_cover(self, texture)
