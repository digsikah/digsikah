# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your own lists of songs, in Your collection. They only say which songs and in which order: no file is moved, copied
or shared because of them."""

import os
import re
import sqlite3

from pynicotine.sdcollectionitems import ListItem
from pynicotine.sddb import DatabaseError
from pynicotine.sddb import is_storage_error
from pynicotine.sddb import log_storage_error
from pynicotine.sdfind import fold
from pynicotine.sdfind import fold_text
from pynicotine.utils import encode_path

MAX_NAME_LENGTH = 100
LISTS = "lists"
FAVORITES = -1  # the id of the list of your favorite songs, that is always the first one
FAVORITES_NAME = "Favorites"  # in the database; it's shown in your language
OWN_ORDER, NEWEST, ARTIST, TITLE, YEAR = ORDERS = ("own", "newest", "artist", "title", "year")
_BAD_FILE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sort_songs(songs, order):
    """songs: in your order, where the last one is the last that was added. The most recent years go first, and the
    songs that don't say theirs, or who made them, at the end."""

    if order == NEWEST:
        return list(reversed(songs))

    def get_artist(song):
        return not song.sort_name, song.sort_name

    keys = {
        ARTIST: lambda song: (*get_artist(song), fold(song.title)[0]),
        TITLE: lambda song: (fold(song.title)[0], *get_artist(song)),
        YEAR: lambda song: (-(song.year or 0), *get_artist(song), fold(song.title)[0])
    }
    return sorted(songs, key=keys[order]) if order in keys else list(songs)


class SongLists:
    """All of them, read from the database each time that one changes. Those that change something return a function
    that undoes it, or None if it couldn't be saved."""

    def __init__(self, get_database, get_orders=None):
        """get_database: a function, since it isn't open yet when the pages are made. get_orders: another one, for the
        {list id: order} of those that you see in another one than yours, that is always kept."""

        self._get_database = get_database
        self._orders = {}
        self._get_orders = get_orders or (lambda: self._orders)
        self._songs = ()
        self._by_path = {}
        self._by_name = {}
        self._items = None
        self._missing = {}  # list id: how many of its songs aren't in your collection
        self._favorite_paths = None

    # What there is #

    def set_songs(self, songs):
        """[CollectionItem] of every song of the collection, loose or in an album."""

        if songs is self._songs:
            return

        self._songs = songs
        self._by_path = {}
        self._by_name = {}
        self._items = self._favorite_paths = None
        database = self._get_database()

        for song in songs if database is not None else ():
            self._by_path[database.normalize_path(song.file_path)] = song
            self._by_name.setdefault(self._get_name_key(song.artist, song.title), []).append(song)

    @staticmethod
    def _get_name_key(artist, title):
        return fold_text(artist or ""), fold_text(title)

    def find_song(self, path, artist, title):
        """The file it was, or the same song in another folder. None if it isn't in the collection now: its disk may be
        away, and the list remembers it."""

        song = self._by_path.get(path)

        if song is not None:
            return song

        others = self._by_name.get(self._get_name_key(artist, title), ()) if artist else ()
        name = fold_text(re.split(r"[\\/]", path)[-1])
        return next((song for song in others if fold_text(os.path.basename(song.file_path)) == name),
                    next(iter(others), None))

    def _resolve(self, rows):
        """[(index in rows, CollectionItem)], without the ones that aren't there, nor the same file twice."""

        found, paths = [], set()

        for index, row in enumerate(rows):
            song = self.find_song(*row)

            if song is not None and song.file_path not in paths:
                paths.add(song.file_path)
                found.append((index, song))

        return found

    def _read(self):
        database = self._get_database()
        return database.get_song_lists() if database is not None else []

    def get_items(self):
        """[ListItem], your favorites and then by name. The same ones until something changes."""

        if self._items is None:
            self._items = []
            self._missing = {}

            for list_id, name, rows in self._read():
                own_songs = tuple(song for _index, song in self._resolve(rows))
                songs = tuple(sort_songs(own_songs, self.get_order(list_id)))
                title = _("Favorites") if list_id == FAVORITES else name
                # Its cover stays the same in any order
                self._items.append(ListItem(
                    title, LISTS, list_id, songs, tuple(song.file_path for song in songs), own_songs))
                self._missing[list_id] = sum(self.find_song(*row) is None for row in rows)

            self._items.sort(key=lambda item: (item.name != FAVORITES, item.search_text, item.name))

        return self._items

    def get_item(self, list_id):
        return next((item for item in self.get_items() if item.name == list_id), None)

    def get_order(self, list_id):
        order = self._get_orders().get(list_id)
        return order if order in ORDERS else OWN_ORDER

    def set_order(self, list_id, order):
        """How it's shown and played."""

        orders = self._get_orders()
        orders.pop(list_id, None)

        if order != OWN_ORDER:
            orders[list_id] = order

        self._items = None

    def get_num_missing(self, list_id):
        self.get_items()
        return self._missing.get(list_id, 0)

    def find_name(self, name):
        """The id of the list with this name, or None."""

        name = fold_text(name.strip())

        if name == fold_text(_("Favorites")):
            # Also before there is any
            return FAVORITES

        return next((item.name for item in self.get_items() if fold_text(item.title) == name), None)

    # Your favorites #

    def _normalize(self, file_path):
        database = self._get_database()
        return database.normalize_path(file_path) if database is not None else file_path

    def is_favorite(self, file_path):
        """Also before the collection is read: the player asks it."""

        if self._favorite_paths is None:
            rows = self._get_rows(FAVORITES)[1]
            self._favorite_paths = {path for path, _artist, _title in rows} | {
                self._normalize(song.file_path) for _index, song in self._resolve(rows)}

        return bool(self._favorite_paths) and self._normalize(file_path) in self._favorite_paths

    def add_favorite(self, song):
        """At the end. song: anything with a file_path, an artist and a title."""

        name, rows = self._get_rows(FAVORITES)
        rows = rows + self._create_rows([song])

        if name is not None:
            return self._save_with_undo(FAVORITES, None, rows)

        if self._save(FAVORITES, FAVORITES_NAME, rows) is None:
            return None

        return lambda: self.remove(FAVORITES) is not None

    def remove_favorite(self, file_path):

        rows = self._get_rows(FAVORITES)[1]
        path = self._normalize(file_path)
        gone = {index for index, song in self._resolve(rows) if self._normalize(song.file_path) == path}
        return self._save_with_undo(FAVORITES, None, [
            row for index, row in enumerate(rows) if index not in gone and row[0] != path])

    # Changes #

    def _get_rows(self, list_id):
        """(name, rows) as they are saved."""
        return next(((name, rows) for other_id, name, rows in self._read() if other_id == list_id), (None, []))

    def _change(self, function, *args):
        """What the function returns, or None if there was no room for it."""

        self._items = self._favorite_paths = None

        try:
            return function(*args)

        except DatabaseError:
            return None

        except sqlite3.OperationalError as error:
            if not is_storage_error(error):
                raise

            log_storage_error(error)
            return None

    def _save(self, list_id, name, rows):
        database = self._get_database()
        return self._change(database.save_song_list, list_id, name, rows) if database is not None else None

    def _save_with_undo(self, list_id, name, rows):

        old_name, old_rows = self._get_rows(list_id)

        if old_name is None or self._save(list_id, name if name is not None else old_name,
                                          rows if rows is not None else old_rows) is None:
            return None

        return lambda: self._save(list_id, old_name, old_rows) is not None

    @staticmethod
    def _create_rows(songs):
        return [(song.file_path, song.artist or "", song.title) for song in songs]

    def create(self, name, songs=()):
        """Its id, or None."""
        return self._save(None, " ".join(name.split())[:MAX_NAME_LENGTH], self._create_rows(songs))

    def rename(self, list_id, name):
        return self._save_with_undo(list_id, " ".join(name.split())[:MAX_NAME_LENGTH], None)

    def remove(self, list_id):

        name, rows = self._get_rows(list_id)
        database = self._get_database()

        if name is None:
            return None

        def remove():
            database.remove_song_list(list_id)
            return True

        return (lambda: self._save(list_id, name, rows) is not None) if self._change(remove) else None

    def add_songs(self, list_id, songs):
        """At its end, those that it doesn't have yet. (how many are new, undo)."""

        _name, rows = self._get_rows(list_id)
        paths = {song.file_path for _index, song in self._resolve(rows)}
        new_songs = [song for song in songs if song.file_path not in paths]

        if not new_songs:
            return 0, None

        return len(new_songs), self._save_with_undo(list_id, None, rows + self._create_rows(new_songs))

    def remove_song(self, list_id, file_path):

        _name, rows = self._get_rows(list_id)
        gone = {index for index, song in self._resolve(rows) if song.file_path == file_path}
        return self._save_with_undo(list_id, None, [row for index, row in enumerate(rows) if index not in gone])

    def remove_missing(self, list_id):
        _name, rows = self._get_rows(list_id)
        return self._save_with_undo(list_id, None, [row for row in rows if self.find_song(*row) is not None])

    def move_song(self, list_id, file_path, target_path):
        """To the place of another one, which goes before it or after it, as when you drag it."""

        _name, rows = self._get_rows(list_id)
        indexes = {song.file_path: index for index, song in self._resolve(rows)}

        if file_path == target_path or not {file_path, target_path} <= set(indexes):
            return None

        target = indexes[target_path]
        rows.insert(target, rows.pop(indexes[file_path]))
        return self._save_with_undo(list_id, None, rows)


def get_file_name(name):
    """For the M3U file of a list."""
    return (_BAD_FILE_CHARS.sub("_", name).strip(" .") or LISTS) + ".m3u8"


def write_m3u(file_path, songs, durations):
    """For other players. songs: [CollectionItem]. durations: {path: seconds}, of the ones that are known."""

    lines = ["#EXTM3U"]

    for song in songs:
        duration = durations.get(song.file_path)
        # In one line, whatever the tags say: the next line is the path of a file to open
        text = " ".join(" - ".join(filter(None, (song.artist, song.title))).split())
        lines += [f"#EXTINF:{round(duration) if duration else -1},{text}", song.file_path]

    with open(encode_path(file_path), "w", encoding="utf-8", newline="\n") as file_handle:
        file_handle.write("\n".join(lines) + "\n")
