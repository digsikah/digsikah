# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums you don't have by an artist you do, out of what several people answer to a search for the artist. Without
GTK, so it can be tested on its own; what you see is in gtkgui/sdmorealbums. They're kept in the folder of data, to see
them at once the next time."""

import hashlib
import json
import os
import re
import time

from collections import Counter
from typing import NamedTuple

from pynicotine.config import config
from pynicotine.sdcollection import DISC_FOLDER_PATTERN
from pynicotine.sdcollectionitems import get_release_order
from pynicotine.sdfind import fold
from pynicotine.sdfind import fold_text
from pynicotine.sdsources import AUDIO_EXTENSIONS
from pynicotine.sdsources import get_plain_title
from pynicotine.sdsources import get_record_key
from pynicotine.sdsources import group_copies
from pynicotine.sdsources import split_path
from pynicotine.sdsources import title_words
from pynicotine.sdtastes import guess_library_artists
from pynicotine.utils import encode_path

MIN_SONGS = 4             # with fewer it's a single
MAX_FOLDER_SONGS = 60     # with more, everything they have by the artist in one folder
FOLDER_NAME = "missing-albums"
KEPT_TIME = 7 * 24 * 3600  # seconds until they're searched for again
SAME_SONGS = 0.8          # with this part of its songs in one of your albums, it's that album under another name

_NOT_WORD = re.compile(r"[\W_]+")
_BRACKETS = re.compile(r"[(\[{]([^)\]}]*)[)\]}]")
# In brackets, what makes it another record and not another edition of the same one
_OTHER_RECORD = re.compile(r"\b(?:remix\w*|rmx|live|directo|acoustic|unplugged|instrumental\w*|dub|vol|volume|part|pt|"
                           r"demos?|sessions?|mixtape)\b")
# At the end of a name and not in brackets, what doesn't make it another record: "Clash EP", "Between The Lines 320kbps"
_COPY_WORDS = re.compile(r"\s(?:ep|lp|cds?|flac|mp3|web|vinyl|320|v0|\d{3} ?kbps)$")
# After a dash, with spaces, at the end: "Revelation - - CD - FLAC", "Aylian - WEB". Without a dash it can be the title
# ("Black Vinyl", "Dark Web"), but not the name of a format
_COPY_TAIL = re.compile(
    r"\s+[-–—][\s\-–—]*(?:\d{0,2}\s?cd[rs]?|cdda|sacd|dvd|\d{0,2}\s?lp|vinyl|web(?:[\s-]?(?:dl|rip))?|"
    r"flac|mp3|m4a|aac|alac|wav|lossless|v0|(?:128|192|256|320)(?:\s?kbps)?|"
    r"(?:16|24)(?:\s?bits?|[\s-]\d{2,3}(?:[.,]\d)?(?:\s?khz)?))"
    r"(?:[\s,/+&]+(?:web|cd|vinyl|flac|mp3|lossless|v0|320))*\s*$|"
    r"[\s\-–—]+(?:flac|mp3|\d{3}\s?kbps)\s*$", re.IGNORECASE)
# What it is, before or after its name: "Album - Racine carree", "Racine Carrée - Album". Only with a dash and spaces:
# without them it's the title ("Album of the Year")
_KIND_AT_START = re.compile(
    r"^\s*(?:(?:full|studio)\s+)?(?:albums?|àlbums?|álbum(?:es)?|lp|ep|cd|mixtape)\s+[-–—]+\s+(?=.*\w)", re.IGNORECASE)
_KIND_AT_END = re.compile(r"\s+[-–—]+\s+(?:(?:full|studio)\s+)?(?:album|àlbum|álbum)\s*$", re.IGNORECASE)
# Out of brackets, another edition of the same record: "Racine Carrée - Deluxe Edition", "Racine Carrée Deluxe"
_EDITION_WORDS = re.compile(
    r"\s(?:(?:super )?deluxe|(?:(?:super )?deluxe|expanded|special|limited|collector s|collectors|anniversary|"
    r"bonus track) (?:edition|version))$")
# "The Wall (Disc 1)", "The Wall CD1": a part of the album, with its number in the same name
_DISC_AT_END = re.compile(
    r"(?<![\s\-–,])[\s\-–,]*+(?:[(\[]\s*+)?\b(?:cd|disc|disk)\s*+"
    r"\d{1,2}(?:\s*+of\s*+\d{1,2})?\s*+(?:[)\]]\s*+)?$", re.IGNORECASE)
_OPEN_BRACKET = re.compile(r"\s*[(\[{][^)\]}]*$")
# Someone else playing their songs
_IMITATIONS = {"karaoke", "tribute", "tributo", "lullaby", "lullabies"}
# Folders that people make inside the one of an artist
_NOT_ALBUMS = {
    "album", "albums", "compilations", "discografia", "discography", "ep", "eps", "eps singles", "live", "misc",
    "mixes", "other", "others", "remixes", "single", "singles", "singles eps", "songs", "tracks", "unreleased",
    "unsorted"
}


def _is_audio(path):
    return path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS


class MissingAlbum(NamedTuple):
    title: str
    year: str
    num_people: int


def get_search_text(name):
    """The words of a name, for a search: a sign alone ("Chase & Status") would find nothing."""
    return " ".join(word for word in _NOT_WORD.split(name) if word)


def get_name_key(name):
    """What is the same in "Chase & Status", "Chase and Status" and "chase_&_status"."""
    return " ".join(word for word in _NOT_WORD.split(fold(name.replace("&", " and "))[0]) if word)


def get_artist_key(name):
    """"The Beatles", "Beatles, The" and "Beatles" are the same."""

    words = get_name_key(name).split()
    return " ".join(word for word in words if word != "the") or " ".join(words)


def _read_folder_name(name):
    """"Pink_Floyd-Animals-1977-GRP" as "Pink Floyd - Animals - 1977": without who made the copy."""

    if " " in name or "_" not in name or name.count("-") < 2:
        return name

    parts = [part.replace("_", " ").strip() for part in name.split("-")]

    if parts[-1].isalnum() and not parts[-1].isdigit():
        parts.pop()

    return " - ".join(part for part in parts if part)


def _strip_copy(title):
    """"Revelation" from "Revelation - - CD - FLAC": how it was copied, once and again while something is left."""

    while _NOT_WORD.sub("", shorter := _COPY_TAIL.sub("", title)) and shorter != title:
        title = shorter

    return title


def _strip_kind(title):
    """"Racine carree" from "Album - Racine carree"."""
    return _KIND_AT_END.sub("", _KIND_AT_START.sub("", title)) or title


def _clean_title(title):
    """How it's written on screen: "The Dark Side of the Moon", without "(2011 Remaster) [FLAC 24-96]"."""

    def replace(match):
        return match.group() if _OTHER_RECORD.search(match.group(1).casefold()) else " "

    title = _strip_kind(title)
    title = _DISC_AT_END.sub("", _OPEN_BRACKET.sub("", _strip_copy(title))) or title
    # Again: "Aylian - WEB [FLAC]"
    return _strip_copy(" ".join(_BRACKETS.sub(replace, title).split())).strip(" -–—") or title


def get_title_key(title):
    """The same for every edition of a record: "Hold Your Colour (Reissue)" is "Hold Your Colour", but its remixes
    aren't."""

    def replace(match):
        return match.group() if _OTHER_RECORD.search(match.group(1).casefold()) else " "

    title = _strip_copy(_strip_kind(get_plain_title(title)))
    title = _DISC_AT_END.sub("", _OPEN_BRACKET.sub("", title)) or title
    key = get_name_key(_BRACKETS.sub(replace, title)) or get_name_key(title)

    while (shorter := _EDITION_WORDS.sub("", _COPY_WORDS.sub("", key))) != key:
        key = shorter

    return key


def _get_song_keys(file_paths, artist):
    """The songs by their name, without the number and the artist that some people write in the file, nor the accents
    that others leave out."""

    artist_words = title_words(fold_text(artist))
    songs = {frozenset(title_words(fold_text(split_path(file_path)[1]))) for file_path in file_paths}
    return {frozenset(words - artist_words) or words for words in songs if words}


def _is_own_album(title, songs, own_songs):
    """One of yours, called something else: "Robot Face" is "<|°_°|>". A live record has the same songs and is another
    one, so there only the name counts."""

    if not songs or _OTHER_RECORD.search(title.casefold()):
        return False

    return any(len(songs & album_songs) >= SAME_SONGS * len(songs) for album_songs in own_songs)


def _split_name(folder_path):
    """(name of the album, its disc or "")."""

    parts = [part for part in folder_path.split("\\") if part]

    if len(parts) > 2 and DISC_FOLDER_PATTERN.match(parts[-1]):
        return _read_folder_name(parts[-2]), parts[-1]

    return (_read_folder_name(parts[-1]) if parts else ""), ""


def find_albums(file_paths, artist, own_songs=()):
    """{title key: (title, year)} of the albums by that artist among the files someone has answered with, without the
    ones that have the songs of one of yours. own_songs: the songs (_get_song_keys) of each of your albums."""

    folders = {}
    paths = {}

    for file_path in file_paths:
        folder_path, _separator, name = file_path.rpartition("\\")

        if _is_audio(name):
            folders[folder_path] = folders.get(folder_path, 0) + 1
            paths.setdefault(folder_path, []).append(file_path)

    artists = guess_library_artists(folders)
    artist_key = get_artist_key(artist)
    records = [
        (folder_path, (*_split_name(folder_path), artists[folder_path])) for folder_path, num_songs in folders.items()
        if num_songs <= MAX_FOLDER_SONGS and artists[folder_path]
        and get_artist_key(artists[folder_path]) == artist_key
        and not _IMITATIONS & set(title_words(folder_path)) - set(title_words(artist))]

    names = {}
    num_songs = Counter()  # an album in several discs has a folder for each
    songs = {}

    for (folder_path, (_name, disc, _artist)), (_found_artist, title, year, key) in zip(
            records, group_copies([record for _folder_path, record in records])):
        title = get_plain_title(title)
        title_key = get_title_key(title)

        if (get_record_key(key) is None or not title_key or title_key in _NOT_ALBUMS
                or get_artist_key(title_key) == artist_key):
            # Other songs of the artist, or a name that says nothing
            continue

        album_path = folder_path.rpartition("\\")[0] if disc else folder_path
        num_songs[title_key, album_path] += folders[folder_path]
        names.setdefault((title_key, album_path), (title, year))

        if own_songs:
            songs.setdefault((title_key, album_path), []).extend(paths[folder_path])

    return {
        title_key: names[title_key, album_path]
        for (title_key, album_path), number in sorted(num_songs.items(), key=lambda item: bool(names[item[0]][1]))
        if number >= MIN_SONGS and not _is_own_album(
            names[title_key, album_path][0], _get_song_keys(songs.get((title_key, album_path), ()), artist), own_songs)}


def pick_missing(answers, artist, own_albums, max_albums):
    """[MissingAlbum], from the first to the latest: the ones most people have, without those you have. answers:
    {username: file paths}; own_albums: [(title, file paths)]. What only one person has is often a badly named folder,
    so it's only for when there is nothing else. It can take a while with many answers, so it's for a thread."""

    own_keys = {get_title_key(title) for title, _file_paths in own_albums}
    own_songs = [_get_song_keys(file_paths, artist) for _title, file_paths in own_albums]
    found = {}

    for file_paths in answers.values():
        for title_key, names in find_albums(file_paths, artist, own_songs).items():
            if title_key not in own_keys:
                found.setdefault(title_key, []).append(names)

    albums = []

    for names in found.values():
        # The shortest way it's written: without "(Deluxe Edition)"
        titles = Counter(_clean_title(title) for title, _year in names)
        title = min(titles, key=lambda title, titles=titles: (len(title), -titles[title]))
        years = Counter(year for _title, year in names if year).most_common(1)
        albums.append(MissingAlbum(title, years[0][0] if years else "", len(names)))

    if any(album.num_people > 1 for album in albums):
        albums = [album for album in albums if album.num_people > 1]

    albums.sort(key=lambda album: (-album.num_people, album.title.casefold()))
    return sorted(albums[:max_albums], key=lambda album: get_release_order(album.year, album.title))


def _get_kept_path(artist):
    name = hashlib.sha256(get_artist_key(artist).encode("utf-8", "replace")).hexdigest()[:32]
    return os.path.join(config.data_folder_path, FOLDER_NAME, f"{name}.json")


def keep_albums(artist, albums):

    path = _get_kept_path(artist)

    try:
        os.makedirs(encode_path(os.path.dirname(path)), exist_ok=True)

        with open(encode_path(f"{path}.part"), "w", encoding="utf-8") as file_handle:
            json.dump(albums, file_handle)

        os.replace(encode_path(f"{path}.part"), encode_path(path))

    except (OSError, ValueError):
        pass  # they're searched for again


def read_kept_albums(artist):
    """([MissingAlbum], whether they're recent) from the last time."""

    path = encode_path(_get_kept_path(artist))

    try:
        with open(path, encoding="utf-8") as file_handle:
            # Clean too the ones that an older version kept
            albums = [MissingAlbum(_clean_title(str(title)), str(year), int(num_people))
                      for title, year, num_people in json.load(file_handle)]

        # Cleaned, two of them can be the same
        albums = list({get_title_key(album.title): album for album in reversed(albums)}.values())[::-1]
        return albums, 0 <= time.time() - os.path.getmtime(path) < KEPT_TIME

    except (OSError, TypeError, ValueError):
        return [], False
