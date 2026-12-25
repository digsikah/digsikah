# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What someone asks for: which record or song it is, what's inside and where its cover may be. "[1996] Disco 2001"
alone doesn't say whose it is."""

import os

from collections import Counter
from typing import NamedTuple

from pynicotine.sdsongs import get_song_title
from pynicotine.sdsongs import is_song
from pynicotine.sdstats import get_year
from pynicotine.sdstats import read_file_tags
from pynicotine.sdtastes import LEADING_YEAR_PATTERN
from pynicotine.sdtastes import is_artist_name
from pynicotine.sdtitles import DISC_FOLDER_PATTERN
from pynicotine.sdtitles import get_folder_artist
from pynicotine.sdtitles import join_album_title
from pynicotine.utils import encode_path

MAX_TAGGED_SONGS = 40  # enough to tell a record from a folder of loose songs, and quick on a slow disk


class RequestedItem(NamedTuple):

    title: str
    artist: "str | None" = None  # "" for various artists, None when nothing says it
    year: "int | None" = None
    genre: "str | None" = None
    artists: tuple = ()          # of a compilation, those with most songs first: which one it is
    label: "str | None" = None   # who published a compilation, if the tags say it
    is_folder: bool = False
    exists: bool = False
    size: int = 0
    song_paths: tuple = ()
    num_files: int = 0
    num_albums: int = 0          # folders with songs, the discs of a record as one
    folder_paths: tuple = ()     # where its cover may be
    file_path: str = ""          # the song that may have the cover inside

    @property
    def full_title(self):
        """"Pulp — Different Class", or only the name when it's of nobody in particular."""

        is_named = self.artist and self.artist.casefold() != self.title.casefold()
        return join_album_title(self.artist, self.title) if is_named else self.title


def _most_common(values, num_songs):
    """The value of more than half of the songs, or None."""

    value, count = Counter(values).most_common(1)[0] if values else (None, 0)
    return value if count * 2 > num_songs else None


def _get_artist(tags, virtual_path, is_folder):
    """The artist, "" for various, or None. The names of the folders only count when no song has tags."""

    artists = [tag.album_artist or tag.artist for tag in tags if tag.album_artist or tag.artist]

    if not artists:
        return get_folder_artist(virtual_path if is_folder else virtual_path.rpartition("\\")[0])

    artist = _most_common(artists, len(artists))
    return artist if artist and is_artist_name(artist) else ""


def _get_artists(tags):
    """The artists of the songs of a compilation, those with most songs first."""
    return tuple(name for name, _count in Counter(tag.artist for tag in tags if tag.artist).most_common())


def _read_label(file_path):
    """Who published it. Each program writes it in a different tag."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        other_tags = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False).other

    except Exception:  # pylint: disable=broad-except
        return None

    values = {name.lower(): texts for name, texts in other_tags.items()}

    for name in ("label", "publisher", "organization"):
        text = next((str(text).strip() for text in values.get(name) or () if str(text).strip()), None)

        if text:
            return text

    return None


def _get_folder_name(path, artist):
    """The name of the folder without its year and its artist, which go apart."""

    name = os.path.basename(path)
    title = LEADING_YEAR_PATTERN.sub("", name).strip()
    first, separator, rest = title.partition(" - ")

    if separator and artist and first.strip().casefold() == artist.casefold():
        title = LEADING_YEAR_PATTERN.sub("", rest.strip()).strip()

    return title or name


def _walk(path):
    """(files with their sizes, by folder)"""

    folders = {}

    for folder_path, _folders, names in os.walk(encode_path(path, prefix=False)):
        files = []

        for name in names:
            try:
                size = os.path.getsize(os.path.join(folder_path, name))
            except OSError:
                continue

            files.append((os.path.join(os.fsdecode(folder_path), os.fsdecode(name)), size))

        folders[os.fsdecode(folder_path)] = sorted(files)

    return folders


def read_requested_item(path, virtual_path, name=None):
    """Reads the disk: not for the main thread. virtual_path: "Music\\Pulp\\[1995] Different Class"."""

    encoded_path = encode_path(path, prefix=False)
    name = name or os.path.basename(path)

    if os.path.isdir(encoded_path):
        return _read_folder(path, virtual_path)

    try:
        size = os.path.getsize(encoded_path)
    except OSError:
        return RequestedItem(name)

    if not is_song(path):
        return RequestedItem(name, exists=True, size=size, num_files=1)

    tags = read_file_tags(path)
    title = _read_song_title(path) or get_song_title(path)
    return RequestedItem(
        title, _get_artist([tags], virtual_path, is_folder=False), tags.year, tags.genre, exists=True, size=size,
        song_paths=(path,), num_files=1, num_albums=1, folder_paths=(os.path.dirname(path),), file_path=path)


def _read_song_title(path):

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        return (TinyTag.get(encode_path(path), tags=True, duration=False, image=False).title or "").strip()

    except Exception:  # pylint: disable=broad-except
        return ""


def _read_folder(path, virtual_path):

    folders = _walk(path)
    files = [file for folder_files in folders.values() for file in folder_files]
    songs = tuple(file_path for file_path, _size in files if is_song(file_path))
    song_folders = list(dict.fromkeys(os.path.dirname(file_path) for file_path in songs))
    albums = {os.path.dirname(folder) if folder != path and DISC_FOLDER_PATTERN.match(os.path.basename(folder))
              else folder for folder in song_folders}

    # Spread over the whole folder: the first ones could all be of the same record
    step = max(1, -(-len(songs) // MAX_TAGGED_SONGS))
    tags = [read_file_tags(file_path) for file_path in songs[::step]]
    artist = _get_artist(tags, virtual_path, is_folder=True) if songs else None
    year = None

    if albums == {path}:
        title = _most_common([tag.album for tag in tags if tag.album], len(tags)) or _get_folder_name(path, artist)
        year = (_most_common([tag.year for tag in tags if tag.year], len(tags))
                or (get_year(os.path.basename(path)) if LEADING_YEAR_PATTERN.match(os.path.basename(path)) else None))
    else:
        title = os.path.basename(path)  # the folder of an artist or a genre, with one record or many

    is_compilation = artist is not None and not artist
    return RequestedItem(
        title, artist, year, _most_common([tag.genre for tag in tags if tag.genre], len(tags)),
        _get_artists(tags) if is_compilation else (),
        _read_label(songs[0]) if is_compilation and len(albums) == 1 else None, is_folder=True, exists=True,
        size=sum(size for _path, size in files), song_paths=songs, num_files=len(files), num_albums=len(albums),
        folder_paths=(path, *song_folders[:2]),
        file_path=songs[0] if songs else "")
