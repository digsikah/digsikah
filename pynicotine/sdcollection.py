# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your collection: how much there is, its latest albums, and the folder names that say nothing about the music in
them. Without GTK, so it can be tested on its own; the reading is in gtkgui/sdprofile."""

import os
import re
import sys

from collections import Counter
from typing import NamedTuple

from pynicotine.utils import encode_path

AUDIO_EXTENSIONS = {"mp3", "flac", "ogg", "oga", "opus", "m4a", "aac", "wav", "aif", "aiff", "wma", "ape", "wv", "mpc"}

# Folder names that say nothing about the music in them
GENERIC_FOLDER_NAMES = frozenset((
    "new folder", "untitled folder", "untitled", "unknown", "unknown album", "unknown artist", "nova carpeta",
    "sense títol", "desconegut", "nueva carpeta", "sin título", "sin titulo", "desconocido", "nouveau dossier",
    "sans titre", "neuer ordner", "unbenannt", "nuova cartella", "senza titolo", "karpeta berria", "album",
    "music", "música", "musica", "musique", "musik", "mp3", "flac", "audio", "misc", "temp", "tmp", "download",
    "downloads", "descargas", "baixades", "folder", "carpeta", "new", "copy", "track", "tracks"
))
# "New folder (2)", "Nova carpeta - còpia", "01", "2019-05-12", "___": no words at all, or a copy of a generic name
GENERIC_COPY_PATTERN = re.compile(
    r"^(|.*?\S)\s*+(?:\(\d+\)|[-–]?\s*+(?:copy|còpia|copia|kopie|copie)(?:\s*+\(\d+\))?)$", re.IGNORECASE)
NO_WORDS_PATTERN = re.compile(r"^[\W\d_]*$")
# What programs that sort music (Lidarr, Picard) call the discs of a record, with the names of MusicBrainz: "12 Vinyl
# 01" (12" without the quotes, that Windows doesn't allow), "Digital Media 01", "Hybrid SACD 02"
DISC_FORMATS = (
    r"(?:(?:7|10|12)\s*+(?:[\"”″_]|'{1,2}|in(?:ch)?)?\s*+vinyl|vinyl|(?:enhanced\s++)?cd(?:-r)?|(?:hybrid\s++)?sacd|"
    r"hdcd|(?:shm|blu-spec)-cd|dvd(?:-(?:audio|video))?|blu-?ray|cassette|digital\s++media)")
# "CD1", "CD 01", "Disc 2", "Disk 1 - Live": the name that counts is the album folder above
DISC_FOLDER_PATTERN = re.compile(
    rf"^\s*+(?:{DISC_FORMATS}|disc|disk|side|cara)\s*+(?:\d{{1,2}}|[a-d])\b", re.IGNORECASE)


def is_confusing_folder_name(name):
    """True for New folder, Untitled (2), 01 or ___: nobody can tell what's inside."""

    name = (name or "").strip()

    if NO_WORDS_PATTERN.match(name):
        return True

    match = GENERIC_COPY_PATTERN.match(name)

    if match is not None:
        name = match.group(1).strip()

    return name.lower() in GENERIC_FOLDER_NAMES


def album_folder_name(folder_path):
    """The name that says what the album is: for "…\\Album\\CD1", "Album"."""

    name = os.path.basename(folder_path.rstrip("\\/"))

    if DISC_FOLDER_PATTERN.match(name):
        parent_name = os.path.basename(os.path.dirname(folder_path.rstrip("\\/")))
        return parent_name or name

    return name


# "Title (CD 2)" is the same album as "Title"
DISC_IN_TITLE_PATTERN = re.compile(r"[\s,:([-]*\b(?:cd|dis[ck])\s*\d+\b[)\]]?", re.IGNORECASE)
MIN_MIXED_ALBUM_SONGS = 4  # to be an album in a folder that has other songs too


class CollectionAlbum(NamedTuple):
    """An album of your shares: its folder, or its folders if it has several discs."""

    folder_path: str
    folder_paths: tuple
    file_path: str       # its first song, for the tags and the cover inside it
    last_file_path: str
    added_at: float


def get_album_folder(folder_path):
    """The folder of the whole album: for "…\\Album\\CD1", "…\\Album"."""

    folder_path = folder_path.rstrip("\\/")
    return os.path.dirname(folder_path) if DISC_FOLDER_PATTERN.match(os.path.basename(folder_path)) else folder_path


def _get_title_key(title):

    title = (title or "").strip().casefold()
    return re.sub(r"\W+", "", DISC_IN_TITLE_PATTERN.sub("", title)) or re.sub(r"\s+", "", title)


def group_albums(titles):
    """Which songs make an album and which are loose, the only way "Your collection" counts them. titles: {path of a
    song: the album its tags say, or None}. Returns ([(folder, [paths])], [loose paths]).

    A folder is an album when it has two songs or more and all of them say the same one; its discs count together. The
    artist doesn't matter, so a compilation is one album. In a folder with a bit of everything, an album is what four
    songs or more agree on, and the rest are loose."""

    folders = {}

    for file_path, title in titles.items():
        folder_path = get_album_folder(os.path.dirname(file_path))
        folders.setdefault(folder_path, {}).setdefault(_get_title_key(title), []).append(file_path)

    albums = []
    loose = []

    for folder_path, groups in folders.items():
        min_songs = 2 if len(groups) == 1 else MIN_MIXED_ALBUM_SONGS

        for title_key, file_paths in groups.items():
            if title_key and len(file_paths) >= min_songs:
                albums.append((folder_path, file_paths))
            else:
                loose += file_paths

    return albums, loose


def get_size_and_date(file_path):
    """The size of a file and when it got to this disk. On Windows that is its creation date: copying a file keeps the
    date it was modified, which can be years old."""

    info = os.stat(encode_path(file_path))

    if sys.platform == "win32":
        return info.st_size, getattr(info, "st_birthtime", info.st_ctime)

    return info.st_size, info.st_mtime


def summarize_collection(file_paths, get_file_info=get_size_and_date):
    """Files and their size, folders, the folders with music as albums (the latest first) and the formats of the music
    files, the most common first. An album is as old as its first song here: one more song doesn't make it new. How many
    are really albums is said by their tags: group_albums."""

    folders = set()
    songs = {}
    dates = {}
    formats = Counter()
    num_bytes = 0

    for file_path in file_paths:
        folder_path = os.path.dirname(file_path)
        folders.add(folder_path)
        basename = os.path.basename(file_path)
        extension = basename.rpartition(".")[2].lower() if "." in basename else ""
        album_path = None

        if extension in AUDIO_EXTENSIONS:
            album_path = get_album_folder(folder_path)
            songs.setdefault(album_path, []).append(file_path)
            formats[extension.upper()] += 1

        try:
            size, date = get_file_info(file_path)
        except OSError:
            continue

        num_bytes += size

        if album_path is not None:
            dates[album_path] = min(date, dates.get(album_path, date))

    albums = []

    for album_path, album_songs in songs.items():
        album_songs.sort()
        albums.append(CollectionAlbum(
            album_path, tuple(sorted({os.path.dirname(file_path) for file_path in album_songs} | {album_path})),
            album_songs[0], album_songs[-1], dates.get(album_path, 0)))

    albums.sort(key=lambda album: (-album.added_at, album.folder_path))

    return {"files": len(file_paths), "bytes": num_bytes, "folders": len(folders), "albums": albums,
            "formats": formats.most_common()}
