# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The album that a folder of yours says it is, when its songs have no tags: "Miles Davis\\Kind of Blue (1959)" is one,
and not five loose songs. Only with a clear name: an album is never made up. Without GTK."""

import os
import re

from pynicotine.core import core
from pynicotine.sdcollection import AUDIO_EXTENSIONS
from pynicotine.sdcollection import get_album_folder
from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdprofiletext import get_shared_folder_roots
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import TRACK_NUMBER_PATTERN
from pynicotine.sdtastes import FORMAT_WORD_PATTERN
from pynicotine.sdtastes import NOT_ARTIST_WORDS
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import is_album_name
from pynicotine.sdtitles import is_same_artist
from pynicotine.sdtitles import without_artist

MIN_SONGS = 2
YEAR_IN_NAME_PATTERN = re.compile(r"\s*[\[(]\s*((?:19|20)\d{2})\s*[\])]\s*")
LEADING_YEAR_PATTERN = re.compile(r"^\s*((?:19|20)\d{2})\s*[-–.]\s+(?=\S)")
BRACKETS_AT_END_PATTERN = re.compile(r"\s*(?:\[[^\[\]]*\]|\([^()]*\)|\{[^{}]*\})\s*$")
# What someone keeps beside the albums of an artist, and isn't one
NOT_ALBUM_PATTERN = re.compile(r"^(?:.*\bdiscogra\w*.*|full albums?|loose.*|(?:the )?(?:rest|collection)|"
                               r"bonus(?: \w+)?|extras?|demos?|instrumentals?|acapp?ellas?)$", re.IGNORECASE)

_cache = {"key": None, "artists": {}}


def split_album_name(name, artist):
    """(title, year) from the name of a folder: ("Kind of Blue", 1959) for "Miles Davis - Kind of Blue (1959) [FLAC]"
    or for "1959 - Kind of Blue"."""

    year = None

    def take_year(name):
        nonlocal year
        match = LEADING_YEAR_PATTERN.match(name) or YEAR_IN_NAME_PATTERN.search(name)

        if match is None:
            return name

        rest = f"{name[:match.start()]} {name[match.end():]}".strip()

        if not rest:
            return name

        year = year or int(match.group(1))
        return rest

    title = take_year(without_artist(take_year(name.replace("_", " ").strip()), artist))

    while (match := BRACKETS_AT_END_PATTERN.search(title)) and FORMAT_WORD_PATTERN.search(match.group()):
        title = title[:match.start()].strip()

    return title.strip(" -–"), year


def _has_songs_of_many(file_paths, artist):
    """"01 - Abba - Waterloo" and "02 - Boney M - Sunny": a playlist, whatever its folder says."""

    names = set()

    for file_path in file_paths:
        title = TRACK_NUMBER_PATTERN.sub("", os.path.splitext(os.path.basename(file_path))[0].replace("_", " "))
        name, separator, _rest = title.partition(" - ")

        if separator and not is_same_artist(name, artist):
            names.add(name.strip().casefold())

    return len(names) > max(1, len(file_paths) // 3)


def _get_album(folder_path, file_paths, artists):
    """(artist, title, year), or None if the names don't say it clearly."""

    found = {artists.get(os.path.dirname(file_path)) for file_path in file_paths}
    artist = found.pop() if len(found) == 1 else None

    if not artist:
        return None

    parent_path, name = os.path.split(folder_path)
    parent_name = os.path.basename(parent_path)
    artist = artist.replace("_", " ").strip()
    title, year = split_album_name(name, artist)

    if is_same_artist(title, artist) and not is_same_artist(parent_name, artist) and year is None:
        # "Kormac" with loose songs is the artist, but "Portishead\Portishead" is an album
        return None

    if is_confusing_folder_name(title) and not (title.isdigit() and year):
        # "1984 (1984)" does say what it is
        return None

    if is_album_name(parent_name) or NOT_ALBUM_PATTERN.match(title) \
            or " ".join(title.casefold().split()) in NOT_ARTIST_WORDS or _has_songs_of_many(file_paths, artist):
        return None

    if " - " not in name and not is_album_name(name):
        # "Party\Summer" could be anything: the songs of an album have a number
        num_numbered = sum(1 for file_path in file_paths if TRACK_NUMBER_PATTERN.match(os.path.basename(file_path)))

        if num_numbered * 2 <= len(file_paths):
            return None

    return artist, title, year


def _get_folder_artists():
    """{folder with music: the artist its name says, or None}, of everything you share. Kept until it's scanned
    again."""

    shares = core.shares
    file_paths = shares.file_path_index
    key = (shares.num_file_path_indexes, id(file_paths), len(file_paths))

    if _cache["key"] != key:
        folder_paths = {os.path.dirname(file_path) for file_path in tuple(file_paths)
                        if file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS}
        _cache.update(artists=guess_folder_artists(folder_paths, get_shared_folder_roots()), key=key)

    return _cache["artists"]


def add_folder_tags(tags, artists=None):
    """{path: FileTags}, with the artist, the album and the year of the folder in the songs of those that have no artist
    or album in any of their tags. artists: {folder: the artist its name says}, or None to look at your shares."""

    folders = {}

    for file_path in tags:
        folders.setdefault(get_album_folder(os.path.dirname(file_path)), []).append(file_path)

    changed = {}

    for folder_path, file_paths in folders.items():
        if len(file_paths) < MIN_SONGS or any(
                file_tags is not None and (file_tags.artist or file_tags.album or file_tags.album_artist)
                for file_tags in map(tags.get, file_paths)):
            continue

        if artists is None:
            artists = _get_folder_artists()

        album = _get_album(folder_path, file_paths, artists)

        if album is None:
            continue

        artist, title, year = album

        for file_path in file_paths:
            file_tags = tags[file_path] or NO_TAGS
            changed[file_path] = file_tags._replace(artist=artist, album=title, year=file_tags.year or year)

    return {**tags, **changed} if changed else tags
