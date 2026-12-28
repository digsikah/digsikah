# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

""""My collection" in your profile: how much you share, in which format, and your genres and artists. Only what anybody
can download: nothing of a folder or a file with a lock counts, not even in the totals. It never says anything about
who downloads from you. Without GTK; the tags are read in gtkgui/sdprofile."""

import os

from collections import Counter
from typing import NamedTuple

from pynicotine.core import core
from pynicotine.sdcollection import AUDIO_EXTENSIONS
from pynicotine.sdcollection import group_albums
from pynicotine.sdfoldertags import add_folder_tags
from pynicotine.sdtastes import guess_folder_artists

MAX_GENRES = 3
MAX_ARTISTS = 5

# Shared folder (real path): what the tags of one of its songs say, or None. "" as the artist is a compilation
FOLDER_ARTISTS = {}
FOLDER_GENRES = {}

# Song (real path): the album its tags say, or None. Only the ones that were read
SONG_ALBUMS = {}

_cache = {"files": None, "key": None, "collection": None}


def set_song_albums(titles):
    """What the tags of your songs say, just read. {real path: album or None}"""

    SONG_ALBUMS.clear()
    SONG_ALBUMS.update(titles)
    _cache["files"] = None


class PublicCollection(NamedTuple):

    num_files: int
    num_albums: int  # 0 while the tags of some song aren't read: a wrong number is never said
    num_bytes: int
    num_songs: int
    formats: tuple   # ((name, songs)), the most common first
    genres: tuple    # ((name, songs)), up to three
    artists: tuple   # up to five


def get_public_files(files, rules, normalize_path):
    """Of these real paths, the ones without a lock. rules: {normalized path: is public}: the closest one above decides,
    as in the locks themselves. They are looked up now: a folder may have got its lock after the last scan."""

    if all(rules.values()):
        return list(files)

    folders = {}

    def is_public(path):

        if path in rules:
            return rules[path]

        parent_path = os.path.dirname(path)
        return True if parent_path == path else is_public_folder(parent_path)

    def is_public_folder(path):

        if path not in folders:
            folders[path] = is_public(path)

        return folders[path]

    return [file_path for file_path in files if is_public(normalize_path(file_path))]


def summarize_public_collection(sizes, share_roots=()):
    """sizes: {real path: bytes} of what is public."""

    song_paths = []
    songs = Counter()    # folder: how many songs
    formats = Counter()

    for file_path in sizes:
        extension = os.path.splitext(file_path)[1].lstrip(".").lower()

        if extension in AUDIO_EXTENSIONS:
            folder_path = os.path.dirname(file_path)
            songs[folder_path] += 1
            formats[extension.upper()] += 1
            song_paths.append(file_path)

    albums = ()

    if all(file_path in SONG_ALBUMS for file_path in song_paths):
        albums, _loose = group_albums({file_path: SONG_ALBUMS[file_path] for file_path in song_paths})

    artists = Counter()
    genres = Counter()
    genre_names = {}
    from_names = guess_folder_artists(list(songs), share_roots) if songs else {}

    for folder_path, num_songs in songs.items():
        artist = FOLDER_ARTISTS.get(folder_path)

        if artist is None and folder_path in FOLDER_ARTISTS:
            # No tags, so the names of the folders, as in your own profile
            artist = from_names.get(folder_path)

        if artist:
            artists[artist] += num_songs

        genre = FOLDER_GENRES.get(folder_path)

        if genre:
            # "rock" and "Rock" are the same
            genres[genre_names.setdefault(genre.casefold(), genre)] += num_songs

    return PublicCollection(
        num_files=len(sizes), num_albums=len(albums), num_bytes=sum(sizes.values()), num_songs=sum(songs.values()),
        formats=tuple(formats.most_common()), genres=tuple(genres.most_common(MAX_GENRES)),
        artists=tuple(artist for artist, _num_songs in artists.most_common(MAX_ARTISTS)))


def get_public_collection():
    """Yours, or None when nothing public is shared, or while your folders are being scanned."""

    files = core.shares.share_dbs.get("public_files") if core.shares is not None else None
    database = core.souldigger.db if core.souldigger is not None else None

    if not files or database is None or not database.is_open:
        # Without the locks, nobody can tell what is public
        return None

    rules = {row["path"]: row["mode"] == "public" for row in database.get_path_rules()}
    key = (len(files), tuple(rules.items()), len(FOLDER_ARTISTS))

    if _cache["files"] is files and _cache["key"] == key:
        return _cache["collection"]

    paths = get_public_files(files, rules, database.normalize_path)

    if any(file_path not in SONG_ALBUMS for file_path in paths):
        # Your profile hasn't been opened since the program started: what was read the other times
        known = {file_path: tags for file_path, (tags, _modified_at) in database.get_file_tags().items()
                 if file_path in files}
        SONG_ALBUMS.update((file_path, tags.album) for file_path, tags in add_folder_tags(known).items())

    sizes = {file_path: files[file_path][1] or 0 for file_path in paths}
    roots = [folder_path for shares in core.shares.get_shared_folders() for _name, folder_path, *_unused in shares]
    collection = summarize_public_collection(sizes, roots) if sizes else None
    _cache.update(files=files, key=key, collection=collection)
    return collection
