# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Wishes.

The wishlist of Nicotine+ keeps doing the searches. This component keeps the state of each wish in Digsikah's
database (Pending, Found, Downloaded, Discarded), remembers who has it, downloads it automatically when the wish
says so, and searches once a day for wishes that we haven't found in 3 months. It ends when you have it, also if you
download it yourself, and if a download fails for good, it's tried from someone else.

A wish is a record you want (an album or a song, with its artist), not a search text. It is found when a folder
(or a file) is that record, in the version and quality you asked for and, if you want, without a
lock. Old wishes and imported lists stay as a search text, as in Soulseek.

A wish can also be a book, a series or anything else that isn't music, when you say so: then what counts is a file
that isn't a song, nor one of those that only go with others (a cover, subtitles, a list of songs…)."""

import csv
import io
import re
import statistics
import time

from dataclasses import dataclass
from dataclasses import field

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sddb import try_to_save
from pynicotine.sdsafety import is_skipped_in_folders
from pynicotine.sdowned import LOSSLESS_EXTENSIONS
from pynicotine.sdowned import get_quality_rank
from pynicotine.sdversions import distinctive_words
from pynicotine.sdversions import keep_version
from pynicotine.sdversions import says_version
from pynicotine.sdversions import split_version
from pynicotine.sdwishmatch import BOOK_EXTENSIONS
from pynicotine.sdwishmatch import NO
from pynicotine.sdwishmatch import SURE
from pynicotine.sdwishmatch import VIDEO_EXTENSIONS
from pynicotine.sdwishmatch import is_cut
from pynicotine.sdwishmatch import is_live_album
from pynicotine.sdwishmatch import keep_album_version
from pynicotine.sdwishmatch import match_album
from pynicotine.sdwishmatch import match_other_file
from pynicotine.sdwishmatch import match_other_folder
from pynicotine.sdwishmatch import match_song
from pynicotine.sdwishmatch import plain
from pynicotine.slskmessages import TransferRejectReason
from pynicotine.transfers import TransferStatus

PENDING = "pending"
FOUND = "found"
DOWNLOADED = "downloaded"
DISCARDED = "discarded"
ACTIVE_STATES = {PENDING, FOUND}

QUALITY_ANY = "any"
QUALITY_MP3_320 = "mp3_320"
QUALITY_FLAC = "flac"
QUALITIES = (QUALITY_ANY, QUALITY_MP3_320, QUALITY_FLAC)

AUDIO_EXTENSIONS = LOSSLESS_EXTENSIONS | {"mp3", "ogg", "opus", "m4a", "aac", "wma", "mpc"}

# What a wish is. Old wishes are a search text; new ones are a record you want.
KIND_TEXT = "text"    # Any folder with all its words (as Soulseek)
KIND_ALBUM = "album"  # A folder whose name has the title, with the artist somewhere in the path
KIND_TRACK = "track"  # A file whose name has the title, with the artist somewhere in the path
KIND_ANY = "any"      # Written by hand ("album or song"): either
KIND_OTHER = "other"  # Not music: a folder, or a file that isn't a song, with the title in its name
KINDS = (KIND_TEXT, KIND_ALBUM, KIND_TRACK, KIND_ANY, KIND_OTHER)

# On their own they aren't what someone looks for: a folder named as a book with only its cover isn't the book
COMPANION_EXTENSIONS = {
    "ass", "bmp", "cue", "db", "diz", "gif", "htm", "html", "ico", "idx", "ini", "jpeg", "jpg", "json", "lnk", "log",
    "lrc", "m3u", "m3u8", "md5", "nfo", "opf", "par2", "pls", "png", "sfv", "srt", "ssa", "sub", "svg", "tif", "tiff",
    "torrent", "txt", "url", "vtt", "webp", "xml"
}
_OTHER_AUDIO_EXTENSIONS = {"oga", "mka", "mid", "midi", "mod", "amr", "ac3", "dts"}

MIN_FILM_SIZE = 150 * 1024 * 1024  # a smaller video with the name of a film may be its trailer, or that of a song
# In a wish that is a search text, what isn't downloaded by itself if the text doesn't say it
UNASKED_WORDS = {"bootleg", "cover", "instrumental", "karaoke", "nightcore", "remix", "remixes", "tribute"}
MIN_ALBUM_PART = 0.7  # with fewer of its songs, an album isn't whole

_NOT_WORD = re.compile(r"[\W_]+")
_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_TRACK_NUMBER = re.compile(r"^\s*(?:[a-d]?\d{1,3})(?:\s*[.\-_)]\s*|\s+)")
_SONG_NUMBER = re.compile(r"^\s*(\d{1,3})(?=[\s.\-_)])")
_YEAR = re.compile(r"^\s*(?:19|20)\d\d\s*$")
# "Twin Peaks\\Season 1": the title is in the folder above
_SEASON_FOLDER = re.compile(
    r"^\s*(?:(?:s|seasons?|series|temporad[ae]s?|saisons?|staffeln?|stagion[ei]|denboraldia|vol(?:ume[ns]?)?|tomes?|"
    r"part[es]?|cd|dvd|disc|disk)[\s._\-]*\d+|\d+\S{0,2}\s+(?:season|temporada|saison|staffel|stagione|denboraldia))\b",
    re.IGNORECASE)
# "S01E03", "1x03", "Ep 3", "05": one of several
_NUMBERED_WORD = re.compile(r"^(?:s\d+)?(?:ep?|cap|vol|v|t)?\d{1,3}$|^\d{1,2}x\d{1,3}$")


def record_words(text):
    """The words that must be there, without what's in brackets ("(1970)", "[FLAC]")."""
    return frozenset(word for word in _NOT_WORD.split(plain(_BRACKETS.sub(" ", text))) if word)


def _path_words(text):
    return frozenset(word for word in _NOT_WORD.split(plain(text)) if word)


def _clean_name(name):
    return " ".join(_BRACKETS.sub(" ", name).split()).strip(" -_.")


def _folder_parts(folder_path):

    from pynicotine.sdcollection import DISC_FOLDER_PATTERN  # pylint: disable=import-outside-toplevel

    parts = [part for part in folder_path.replace("/", "\\").split("\\") if part and not part.startswith("@@")]

    if len(parts) >= 2 and DISC_FOLDER_PATTERN.match(parts[-1]):
        # "Album\\CD1": the album is the folder above
        return parts[:-1], parts[-1]

    return parts, None


def guess_record(folder_path):
    """(artist, album) from a folder: "Miles Davis - Bitches Brew (1970)" or "Miles Davis\\Bitches Brew"."""

    parts, _disc = _folder_parts(folder_path)

    if not parts:
        return "", ""

    name = _clean_name(parts[-1])
    parent = _clean_name(parts[-2]) if len(parts) >= 2 else ""
    artist, separator, title = name.partition(" - ")

    if separator and artist and not _YEAR.match(artist):
        # "Artist - 1970 - Album"
        year, separator, rest = title.partition(" - ")

        if separator and _YEAR.match(year):
            title = rest

        return artist.strip(), keep_album_version(parts[-1], title.strip())

    if separator:
        # "1970 - Album"
        name = title.strip()

    return parent, keep_album_version(parts[-1], name)


def guess_track(virtual_path):
    """(artist, song) from a file: "01 - So What.flac" in "Miles Davis - Kind of Blue", or "Artist - Song.mp3"."""

    folder_path, _separator, basename = virtual_path.replace("/", "\\").rpartition("\\")
    full_name = basename.rpartition(".")[0] or basename
    name = _clean_name(_TRACK_NUMBER.sub("", full_name, count=1))
    artist, separator, title = name.partition(" - ")

    if separator and artist and not artist.isdigit():
        artist = artist.strip()
        name = _clean_name(_TRACK_NUMBER.sub("", title, count=1))
    else:
        artist = guess_record(folder_path)[0]

    # "Song (Someone Remix)" is that remix, not the song
    title = keep_version(full_name, name)

    if is_live_album(folder_path) and not split_version(title)[1]:
        # Its songs seldom say it
        title += " (Live)"

    return artist, title


def record_query(artist, title):
    """What is searched for a record: its words, without brackets, in its own case. Someone's remix is searched with
    its name, but "Original Mix" isn't: many people don't write it."""

    base_title, version = split_version(title)
    words = []

    for word in _NOT_WORD.split(f"{_BRACKETS.sub(' ', f'{artist} {base_title}')} {distinctive_words(version)}"):
        if word and word.lower() not in (existing.lower() for existing in words):
            words.append(word)

    return " ".join(words)


def guess_wish_from_records(text, records):
    """A wish from a search and the folders it found: (kind, artist, title). The record whose artist and title are
    among the searched words; else, if the searched words hold an artist the results have ("papa gumbo" found
    folders of Papa Gumbo), that artist, and the other words as the title; else the text split at " - "."""

    text_words = record_words(text)
    artists = {}

    for folder_path in records:
        artist, title = guess_record(folder_path)
        words = record_words(artist) | record_words(title)

        if artist and title and words and words <= text_words:
            return KIND_ALBUM, artist, title

        artist_words = record_words(artist)

        if artist_words and artist_words <= text_words:
            found = artists.setdefault(frozenset(artist_words), [artist, 0])
            found[1] += 1

    if artists:
        artist_words, (artist, _count) = max(artists.items(), key=lambda item: (item[1][1], len(item[0])))
        rest = [word for word in text.split() if not record_words(word) <= artist_words]
        return KIND_ANY, artist, " ".join(rest)

    return (KIND_ANY,) + split_text(text)


def split_text(text):
    """A search text as (artist, title), for a wish written by hand: "Artist - Album", or all of it as the title."""

    # Pasted from a shop or a web page, the dash is often a long one
    artist, separator, title = re.sub(r"\s[–—]\s", " - ", text.strip()).partition(" - ")

    if separator and artist.strip() and title.strip():
        return artist.strip(), title.strip()

    return "", " ".join(text.split())


def record_label(artist, title):
    return f"{artist} — {title}" if artist and title else (title or artist)


def match_folder(folder_path, artist, title, is_album=False):
    """How sure it is that a folder is an album: NO, LIKELY or SURE."""

    parts, _disc = _folder_parts(folder_path)
    return match_album("\\".join(parts), artist, title, parts[-1], is_album) if parts else NO


def folder_matches(folder_path, artist, title):
    """An album: its title in the album folder's name, its artist anywhere in the path."""
    return match_folder(folder_path, artist, title) > NO


def file_matches(file_path, artist, title):
    """A song: its title in the file's name, in the version it asks for, its artist anywhere in the path."""
    return match_song(file_path, artist, title) > NO


def is_other_file(file_path):
    """A file that someone may look for and isn't music: a book, a chapter, a game…"""

    basename = file_path.replace("/", "\\").rpartition("\\")[2]
    name, _dot, extension = basename.rpartition(".")
    extension = extension.lower()

    return bool(name) and 0 < len(extension) <= 5 and extension.isalnum() and extension not in (
        AUDIO_EXTENSIONS | _OTHER_AUDIO_EXTENSIONS | COMPANION_EXTENSIONS)


def match_other(folder_path, artist, title):
    """How sure it is that a folder is a book, a series…: the title in its name, or in the one above if it's only a
    season of it."""

    name = folder_path.replace("/", "\\").rpartition("\\")[2]
    return match_other_folder(folder_path, artist, title, is_season=_SEASON_FOLDER.match(name) is not None)


def other_folder_matches(folder_path, artist, title):
    return match_other(folder_path, artist, title) > NO


def other_file_matches(file_path, artist, title):
    """A file that is a book, a film, a chapter…: the title in its name, the author anywhere in the path."""
    return is_other_file(file_path) and match_other_file(file_path, artist, title) > NO


def _is_one_of_several(file_path, artist, title):
    """A chapter or a volume, as its name says: having it isn't having the whole series."""

    name = file_path.replace("/", "\\").rpartition("\\")[2].rpartition(".")[0]
    return any(_NUMBERED_WORD.match(word) for word in _path_words(name) - record_words(f"{artist} {title}"))


def is_not_music(file_paths):
    """If what someone looks at has no songs and does have something else, to offer it as a wish that isn't music."""

    has_other = False

    for file_path in file_paths:
        if file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS:
            return False

        has_other = has_other or is_other_file(file_path)

    return has_other


def _is_folder_wish(kind, title):
    """If a whole folder can be the wish. A title with its version ("One Day (Original Mix)") is a song: the folder
    of the single also has the other ones."""
    return kind == KIND_ALBUM or (kind == KIND_ANY and not split_version(title)[1])


@dataclass(slots=True)
class WishSource:
    """A folder of someone that has the wish."""

    username: str
    folder_path: str
    files: list = field(default_factory=list)  # (virtual path, size, attributes)
    rank: int = 0
    file_format: str = ""
    locked: bool = False
    slot_available: bool = False
    num_queued_uploads: int = 0
    upload_speed: int = 0
    says_version: bool = False  # "Original Mix" is in its name: surer than one that doesn't say it
    is_sure: bool = True        # If not, it's for you to say whether it's the wish: it isn't downloaded by itself
    is_cut: bool = False        # A radio edit or an extended mix of the song

    def sort_key(self):
        # Without lock first, then the surest, then free slot or shorter queue, then faster (as in search results)
        return (self.locked, not self.is_sure, not self.says_version, self.is_cut, not self.slot_available,
                self.num_queued_uploads, -self.upload_speed)

    def get_num_songs(self):
        return sum(path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS for path, *_rest in self.files)


def _has_missing_songs(file_paths):
    """If the numbers of the songs of a folder say that some aren't there: only "07 - Song", or 1, 2 and 9."""

    numbers = {}

    for path in file_paths:
        folder_path, _separator, basename = path.rpartition("\\")

        if basename.rpartition(".")[2].lower() in AUDIO_EXTENSIONS:
            match = _SONG_NUMBER.match(basename)
            numbers.setdefault(folder_path, []).append(int(match.group(1)) if match else None)

    # Not "103", the third one of the first disc
    return any(None not in found and max(found) < 100 and len(set(found)) < max(found) * MIN_ALBUM_PART
               for found in numbers.values())


def meets_quality(source: WishSource, min_quality: str) -> bool:

    if min_quality == QUALITY_FLAC:
        return source.rank >= 100000

    if min_quality == QUALITY_MP3_320:
        return source.rank >= 320

    return True


def quality_for_file(file_path, attributes=None):
    """The minimum quality that keeps what a file is: FLAC from a lossless file, 320 from a 320 MP3."""

    basename = file_path.rpartition("\\")[2]
    rank = get_quality_rank(
        basename, bitrate=attributes.bitrate if attributes else None,
        bit_depth=attributes.bit_depth if attributes else None,
        sample_rate=attributes.sample_rate if attributes else None)
    probe = WishSource(username="", folder_path="", rank=rank)

    for quality in (QUALITY_FLAC, QUALITY_MP3_320):
        if meets_quality(probe, quality):
            return quality

    return QUALITY_ANY


def best_quality(files):
    """The minimum quality that keeps the best of these (path, attributes)."""
    return max((quality_for_file(path, attributes) for path, attributes in files), key=QUALITIES.index,
               default=QUALITY_ANY)


def has_copy(files, kind, artist, title, min_quality):
    """If one of these (path, attributes) is already what a wish would look for."""

    if kind == KIND_OTHER:
        return any(is_other_file(path) and SURE in {
            match_other(path.rpartition("\\")[0], artist, title), match_other_file(path, artist, title)}
            for path, _attributes in files)

    folders = {}

    for path, attributes in files:
        folder_path, _separator, basename = path.rpartition("\\")

        if basename.rpartition(".")[2].lower() not in AUDIO_EXTENSIONS:
            continue

        if not _is_folder_wish(kind, title):
            matches = match_song(path, artist, title) == SURE
        else:
            if folder_path not in folders:
                folders[folder_path] = match_folder(folder_path, artist, title, kind == KIND_ALBUM) == SURE

            matches = folders[folder_path]

        if matches and QUALITIES.index(quality_for_file(path, attributes)) >= QUALITIES.index(min_quality):
            return True

    return False


def parse_wishes_text(text: str) -> list[str]:
    """"Artist - Album" lines, a Discogs CSV export or a Digsikah CSV export."""

    lines = text.lstrip("﻿").splitlines()

    if not lines:
        return []

    header = [column.strip().lower() for column in next(csv.reader([lines[0]]), [])]
    wishes = []

    if "artist" in header and "title" in header:
        # Discogs: Catalog#, Artist, Title, Label, Format, Rating, Released, ...
        artist_index = header.index("artist")
        title_index = header.index("title")

        for row in csv.reader(io.StringIO("\n".join(lines[1:]))):
            if len(row) <= max(artist_index, title_index):
                continue

            # Discogs adds a number to artists with the same name: "Broadcast (2)"
            artist = row[artist_index].strip()

            if artist.endswith(")") and " (" in artist and artist.rpartition(" (")[2][:-1].isdigit():
                artist = artist.rpartition(" (")[0]

            wish = f"{artist} {row[title_index].strip()}".strip()

            if wish:
                wishes.append(wish)

    elif header and header[0] == "wish":
        # Digsikah: wish, minimum quality, download automatically, state
        for row in csv.reader(io.StringIO("\n".join(lines[1:]))):
            if row and row[0].strip():
                wishes.append(row[0].strip())

    else:
        for line in lines:
            line = line.strip()

            if not line or line.startswith("#"):
                continue

            artist, separator, album = line.partition(" - ")
            wishes.append(f"{artist.strip()} {album.strip()}" if separator else line)

    # Without repeated ones, keeping the order
    return list(dict.fromkeys(wishes))


def get_kind(row):
    """Rows from older versions (or without the columns) are a search text."""

    if row is None:
        return KIND_TEXT

    try:
        kind = row["kind"]
    except (IndexError, KeyError):
        return KIND_TEXT

    return kind if kind in KINDS and row["title"] else KIND_TEXT


def is_unlocked_only(row):

    try:
        return bool(row["unlocked_only"])
    except (IndexError, KeyError, TypeError):
        return False


def get_label(row):
    """How a wish is called on screen: "Miles Davis — Bitches Brew", or its text."""

    if get_kind(row) == KIND_TEXT:
        return row["query"]

    return record_label(row["artist"], row["title"])


class Wishes:
    __slots__ = ("sources", "_syncing", "_auto_timers", "_downloaded_folders", "_failed_sources")

    SLOW_AFTER = 90 * 24 * 60 * 60   # Not found in 3 months...
    SLOW_INTERVAL = 24 * 60 * 60     # ...searched once a day
    AUTO_DOWNLOAD_DELAY = 10         # Seconds to wait for more results before choosing
    MAX_SOURCES = 30
    DOWNLOADED_VISIBLE = 7 * 24 * 60 * 60  # How long a downloaded wish stays in sight, in case it isn't the one
    # Statuses that may still end well by themselves. Any other is a no from the other side
    HOPEFUL_STATUSES = frozenset(TransferStatus) | {
        TransferRejectReason.PENDING_SHUTDOWN, TransferRejectReason.FILE_READ_ERROR,
        TransferRejectReason.TOO_MANY_FILES, TransferRejectReason.TOO_MANY_MEGABYTES}
    JUST_DOWNLOADED = 5              # The folder's notice comes right after

    def __init__(self):

        self.sources: dict[str, dict[tuple[str, str], WishSource]] = {}
        self._syncing = False
        self._auto_timers = {}
        self._downloaded_folders = {}  # (username, folder) of the wishes that have just been downloaded: when
        self._failed_sources = set()   # (query, username, folder) that didn't work out, not to try them again

        for event_name, callback in (
            ("add-wish", self._wish_added),
            ("file-search-response", self._file_search_response),
            ("remove-wish", self._wish_removed),
            ("rename-wish", self._wish_renamed),
            ("souldigger-download-finished", self._download_finished),
            ("start", self._start)
        ):
            events.connect(event_name, callback)

    @property
    def db(self):

        souldigger = core.souldigger

        if souldigger is None or souldigger.db is None or not souldigger.db.is_open:
            return None

        return souldigger.db

    def _emit_changed(self, query=None):
        events.emit("souldigger-wishes-changed", query)

    # Keeping the wishlist of Nicotine+ and the database together #

    def _start(self):

        db = self.db

        if db is None or core.search is None:
            return

        self._syncing = True

        try:
            for term, search in list(core.search.wishlist.items()):
                db.add_wish(term, created_at=search.time_added)

            for row in db.get_wishes():
                query = row["query"]
                is_wish = core.search.is_wish(query)

                if row["state"] in ACTIVE_STATES and not is_wish:
                    core.search.add_wish(query)

                elif row["state"] not in ACTIVE_STATES and is_wish:
                    core.search.remove_wish(query)
        finally:
            self._syncing = False

        self._emit_changed()

    def _wish_added(self, wish, _search):

        db = self.db

        if self._syncing or db is None:
            return

        if not db.add_wish(wish):
            row = db.get_wish(wish)

            if row is not None and row["state"] not in ACTIVE_STATES:
                # Added again: we look for it again
                db.set_wish_state(wish, PENDING)
                db.set_wish_source(wish, None, None)

        self._emit_changed(wish)

    def _wish_removed(self, wish):

        db = self.db

        if self._syncing or db is None:
            return

        db.remove_wish(wish)
        self.sources.pop(wish, None)
        config.sections["souldigger"]["wish_rejected"].pop(wish, None)
        self._emit_changed(wish)

    def _wish_renamed(self, current_wish, new_wish, _search):

        db = self.db

        if db is None:
            return

        row = db.get_wish(current_wish)
        db.remove_wish(current_wish)
        db.add_wish(new_wish, auto_download=bool(row["auto_download"]) if row else False)
        self.sources.pop(current_wish, None)
        self._emit_changed()

    # What the screen does #

    def add(self, query, auto_download=False, min_quality=QUALITY_ANY, search_now=True):
        """A search text as a wish (as in Soulseek; old wishes and imports). Returns False if it was already one."""
        return self._add(query, auto_download, min_quality, search_now)

    def add_record(self, artist, title, kind=KIND_ANY, min_quality=QUALITY_ANY, unlocked_only=False,
                   auto_download=False, search_now=True, search_text=None):
        """A record you want (an album or a song). Returns its query, or None. search_text: the search it comes from,
        kept as what is searched if it has every word of the record (so its tab becomes the wish's)."""

        if kind == KIND_OTHER:
            # The qualities are those of the songs
            min_quality = QUALITY_ANY

        artist = " ".join(artist.split())
        title = " ".join(title.split())
        query = record_query(artist, title)

        if not query or not title or kind not in KINDS:
            return None

        if search_text and search_text.strip() and \
                (record_words(artist) | record_words(title)) <= _path_words(search_text):
            query = search_text.strip()

        self._add(query, auto_download, min_quality, search_now,
                  record=(artist, title, kind, unlocked_only))
        return query

    def _add(self, query, auto_download, min_quality, search_now, record=None):

        query = query.strip()
        db = self.db

        if not query or db is None:
            return False

        row = db.get_wish(query)
        is_new = row is None or row["state"] not in ACTIVE_STATES

        if row is None:
            db.add_wish(query, auto_download=auto_download)
            db.set_wish_min_quality(query, min_quality)

        elif record is not None:
            # Wished again with its conditions: the new ones count
            db.set_wish_min_quality(query, min_quality)
            db.set_wish_auto_download(query, auto_download)

        if record is not None:
            db.set_wish_record(query, *record)
            self.sources.pop(query, None)

        core.search.add_wish(query)

        if is_new and search_now:
            self.search_now(query)

        self._emit_changed(query)
        return is_new

    def remove(self, query):
        """Returns what put_back() needs to undo it, or None if there was no such wish."""

        db = self.db
        row = db.get_wish(query) if db is not None else None
        search = core.search.wishlist.get(query)
        rejected = config.sections["souldigger"]["wish_rejected"].get(query)
        sources = self.sources.get(query)

        if search is not None:
            core.search.remove_wish(query)
        else:
            self._wish_removed(query)

        return (dict(row), search, rejected, sources) if row is not None else None

    def put_back(self, removed):

        row, search, rejected, sources = removed
        query = row["query"]
        db = self.db

        if db is None or db.get_wish(query) is not None:
            # Wished again in the meantime
            return

        db.put_back_wish(row)

        if sources is not None:
            self.sources[query] = sources

        if rejected:
            config.sections["souldigger"]["wish_rejected"][query] = rejected
            config.write_configuration()

        if search is not None:
            self._syncing = True

            try:
                core.search.add_wish(query, auto_search=search.auto_search)
                new_search = core.search.wishlist[query]
                new_search.filter_mode = search.filter_mode
                new_search.custom_filters = search.custom_filters
                new_search.ignored_users = search.ignored_users
                new_search.time_added = search.time_added
            finally:
                self._syncing = False

        self._emit_changed(query)

    def discard(self, query):
        self._set_inactive(query, DISCARDED)

    def restore(self, query):
        """A discarded or downloaded wish, back to the active ones."""

        db = self.db

        if db is None:
            return

        db.set_wish_state(query, PENDING)
        db.set_wish_source(query, None, None)
        self._syncing = True

        try:
            core.search.add_wish(query)
        finally:
            self._syncing = False

        self.search_now(query)
        self._emit_changed(query)

    def keep_searching(self, query):
        """What a wish downloaded wasn't it: search again, with the same conditions, and leave out those files, from
        anyone who has the same ones."""

        db = self.db
        row = db.get_wish(query) if db is not None else None

        if row is None or row["state"] != DOWNLOADED:
            return

        if row["source_user"] and row["source_folder"]:
            files = [[row["source_user"], download["virtual_path"], download["size"] or 0]
                     for download in db.get_folder_downloads(row["source_user"], row["source_folder"])
                     if self._is_song_of(row, download["virtual_path"])]
            rejected = config.sections["souldigger"]["wish_rejected"]
            rejected[query] = rejected.get(query, []) + [file for file in files if file not in rejected.get(query, [])]
            config.write_configuration()

        self.restore(query)

    @staticmethod
    def _is_song_of(row, virtual_path):
        """If a file of the folder a wish came from is what was downloaded for it: all the songs of an album, but only
        the song of a song. From an older version it can be another version of it."""

        if get_kind(row) == KIND_OTHER:
            return has_copy([(virtual_path, None)], KIND_OTHER, row["artist"], row["title"], QUALITY_ANY)

        if virtual_path.rpartition(".")[2].lower() not in AUDIO_EXTENSIONS:
            return False

        if get_kind(row) in {KIND_TEXT, KIND_ALBUM}:
            return True

        base_title = split_version(row["title"])[0]
        return record_words(base_title) <= _path_words(virtual_path)

    @staticmethod
    def _is_rejected(row, source):

        files = config.sections["souldigger"]["wish_rejected"].get(row["query"])

        if not files:
            return False

        paths = {(username, path) for username, path, _size in files}
        sizes = {size for _username, _path, size in files if size}
        is_other = (get_kind(row) == KIND_OTHER)
        return any((source.username, path) in paths or size in sizes for path, size, *_rest in source.files
                   if (is_other_file(path) if is_other else path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS))

    def get_recent_downloaded(self, rows):
        """The wishes among these that were downloaded these days, the newest first."""

        since = time.time() - self.DOWNLOADED_VISIBLE
        return sorted((row for row in rows if row["state"] == DOWNLOADED and (row["done_at"] or 0) >= since),
                      key=lambda row: -row["done_at"])

    def _set_inactive(self, query, state):

        db = self.db

        if db is None:
            return

        db.set_wish_state(query, state)
        self.sources.pop(query, None)
        self._syncing = True

        try:
            core.search.remove_wish(query)
        finally:
            self._syncing = False

        self._emit_changed(query)

    def set_auto_download(self, query, auto_download):

        db = self.db

        if db is None:
            return

        db.set_wish_auto_download(query, auto_download)

        if auto_download:
            self._schedule_auto_download(query, delay=0)

        self._emit_changed(query)

    def set_min_quality(self, query, min_quality):

        db = self.db

        if db is None or min_quality not in QUALITIES:
            return

        row = db.get_wish(query)
        db.set_wish_min_quality(query, min_quality)

        if row is not None and row["min_quality"] != min_quality:
            self._check_found(query)

            # The ones with less quality than you asked for weren't kept: ask again, as with a new wish
            self.search_now(query)

        self._emit_changed(query)

    def _check_found(self, query):
        """After changing what a wish asks for: whether someone we know of has it as you want it now."""

        row = self.db.get_wish(query)

        if row is None or row["source_user"] or query not in self.sources:
            # Already downloading it, or found before the program was opened: we don't know who has it
            return

        has_sources = bool(self.get_sources(query, row["min_quality"], usable_for=row))

        if row["state"] == PENDING and has_sources:
            self.db.set_wish_state(query, FOUND)

        elif row["state"] == FOUND and not has_sources:
            self.db.set_wish_state(query, PENDING)

    def set_unlocked_only(self, query, unlocked_only):

        db = self.db

        if db is None:
            return

        db.set_wish_unlocked_only(query, unlocked_only)
        self._check_found(query)
        self._emit_changed(query)

    def get_status(self, row):
        """(users who have it as asked, users who only have it with a lock)."""

        sources = self.get_sources(row["query"], row["min_quality"])
        users = {source.username for source in sources if not source.locked}
        locked_users = {source.username for source in sources if source.locked} - users

        if not is_unlocked_only(row):
            return len(users | locked_users), 0

        return len(users), len(locked_users)

    def search_now(self, query):

        search = core.search.wishlist.get(query)

        if search is None:
            return

        core.search.search_wish_now(search)

    def get_sources(self, query, min_quality=None, usable_for=None):
        """usable_for: a wish's row, to leave out locked ones when it only wants it without a lock."""

        sources = self.sources.get(query, {}).values()

        if min_quality:
            sources = [source for source in sources if meets_quality(source, min_quality)]

        if usable_for is not None and is_unlocked_only(usable_for):
            sources = [source for source in sources if not source.locked]

        return sorted(sources, key=WishSource.sort_key)

    def get_progress(self, row):
        """How much of the automatic download is done, from 0 to 1, or None."""

        username = row["source_user"]
        folder_path = row["source_folder"]

        if not username or not folder_path or core.downloads is None:
            return None

        prefix = folder_path + "\\"
        size = current_size = 0

        for transfer in core.downloads.transfers.values():
            if transfer.username != username or not transfer.virtual_path.startswith(prefix):
                continue

            if transfer.status == TransferStatus.FILTERED:
                # Your filters skip it, so it never arrives
                continue

            size += transfer.size or 0
            current_size += (transfer.size or 0) if transfer.status == TransferStatus.FINISHED \
                else (transfer.current_byte_offset or 0)

        if size <= 0:
            return None

        return current_size / size

    def download(self, query, source):
        """Download a folder that has the wish. When it's whole, the wish is Downloaded."""

        db = self.db

        if db is None or source.locked:
            return

        for virtual_path, size, attributes in source.files:
            # An album may have a folder for each disc
            destination = core.downloads.get_folder_destination(
                source.username, virtual_path.rpartition("\\")[0], root_folder_path=source.folder_path)
            core.downloads.enqueue_download(
                source.username, virtual_path, folder_path=destination, size=size, file_attributes=attributes,
                from_folder=True)

        db.set_wish_source(query, source.username, source.folder_path)

        if db.get_wish(query)["state"] == PENDING:
            db.set_wish_state(query, FOUND)

        log.add_transfer(_("Downloading wish %(wish)s from user %(user)s"), {"wish": query, "user": source.username})
        self._emit_changed(query)

    # Slow wishes #

    def should_search(self, query, now=None):
        """Wishes we haven't found in 3 months are searched once a day."""

        db = self.db

        if db is None:
            return True

        row = db.get_wish(query)

        if row is None:
            return True

        if row["state"] not in ACTIVE_STATES:
            return False

        if self.is_slow(row, now):
            last_search_at = row["last_search_at"]
            now = now or time.time()
            return not last_search_at or now - last_search_at >= self.SLOW_INTERVAL

        return True

    def is_slow(self, row, now=None):
        now = now or time.time()
        return row["state"] == PENDING and now - row["created_at"] >= self.SLOW_AFTER

    def searched(self, query):

        db = self.db

        if db is None:
            return

        db.set_wish_searched(query)
        row = db.get_wish(query)

        if row is not None and row["state"] == FOUND and row["source_user"]:
            self._check_source(row)

    # Results #

    def _file_search_response(self, msg):

        from pynicotine.search import WishSearchRequest

        search = core.search.searches.get(msg.token) if core.search is not None else None
        db = self.db

        if db is None or not isinstance(search, WishSearchRequest):
            return

        query = search.term
        row = db.get_wish(query)

        if row is None or row["state"] not in ACTIVE_STATES:
            return

        sources = self.sources.setdefault(query, {})
        added = usable = False
        unlocked_only = is_unlocked_only(row)
        unlocked_folders = set()

        for files, locked in ((msg.public_files, False), (msg.private_files, True)):
            for source in self._get_folders(msg, search, files, locked, row=row):
                if not meets_quality(source, row["min_quality"]):
                    continue

                if (query, source.username, source.folder_path) in self._failed_sources \
                        or self._is_rejected(row, source):
                    continue

                if not locked:
                    unlocked_folders.add(source.folder_path)

                elif source.folder_path in unlocked_folders:
                    # A disc of the album has a lock, and the others don't
                    continue

                if len(sources) >= self.MAX_SOURCES and (source.username, source.folder_path) not in sources:
                    # A better one takes the place of the worst
                    worst = max(sources, key=lambda key: sources[key].sort_key()[:2])

                    if source.sort_key()[:2] >= sources[worst].sort_key()[:2]:
                        continue

                    del sources[worst]

                sources[source.username, source.folder_path] = source
                added = True
                usable = usable or not (unlocked_only and locked)

        if not added:
            return

        if not usable:
            # Only with a lock, and it was wanted without one: we keep searching, and say who has it
            self._emit_changed(query)
            return

        if row["state"] == PENDING:
            db.set_wish_state(query, FOUND)
            events.emit("souldigger-wish-found", query)

        if row["auto_download"] and not row["source_user"]:
            self._schedule_auto_download(query)

        self._emit_changed(query)

    @staticmethod
    def _get_folders(msg, search, files, locked, row=None):

        folders = {}
        kind = get_kind(row)

        if kind == KIND_OTHER:
            # Not music
            return Wishes._get_other_folders(msg, search, files, locked, row)

        if kind == KIND_TEXT:
            return Wishes._get_text_folders(msg, search, files, locked)

        artist, title = row["artist"], row["title"]
        albums = {}  # folder: (folder of the album, how sure it is)
        songs = []

        for file_data in files:
            file_path = file_data.path
            file_path_lower = file_path.lower()

            if any(word in file_path_lower for word in search.excluded_words):
                continue

            folder_path = file_path.rpartition("\\")[0]

            # The record itself, not any folder with its words ("pink floyd" isn't The Wall)
            if folder_path not in albums:
                level = match_folder(folder_path, artist, title, is_album=kind == KIND_ALBUM) \
                    if _is_folder_wish(kind, title) else NO
                _parts, disc = _folder_parts(folder_path)
                albums[folder_path] = (folder_path.rpartition("\\")[0] if disc else folder_path, level)

            album_path, level = albums[folder_path]

            if level:
                source = folders.get(album_path)

                if source is None:
                    source = folders[album_path] = Wishes._create_source(
                        msg, album_path, locked, is_sure=level == SURE)

                source.files.append((file_path, file_data.size, file_data.attributes))
                Wishes._add_quality(source, file_data)

            if kind != KIND_ALBUM and file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS:
                # Not its video, nor the picture or the words with the same name
                level = match_song(file_path, artist, title)

                if level:
                    songs.append((file_data, level, album_path))

        for source in folders.values():
            paths = [path for path, *_rest in source.files]
            source.is_sure = source.is_sure and not _has_missing_songs(paths) and not (
                kind == KIND_ALBUM and source.get_num_songs() == 1)

        whole_albums = dict(folders)

        for file_data, level, album_path in songs:
            album = whole_albums.get(album_path)

            if album is not None and (album.is_sure or level != SURE):
                # The whole record, with its song
                continue

            if folders.get(album_path) is album:
                # A folder that isn't sure to be the record, with a song that is
                folders.pop(album_path, None)

            Wishes._add_song(folders, msg, file_data, locked, level, row)

        return [source for source in folders.values() if source.file_format]

    @staticmethod
    def _create_source(msg, folder_path, locked, **kwargs):
        return WishSource(
            username=msg.username, folder_path=folder_path, locked=locked, slot_available=bool(msg.slot_available),
            num_queued_uploads=msg.num_queued_uploads or 0, upload_speed=msg.upload_speed or 0, **kwargs)

    @staticmethod
    def _add_quality(source, file_data):
        """A folder is as good as its worst file."""

        basename = file_data.path.rpartition("\\")[2]
        extension = basename.rpartition(".")[2].lower()

        if extension not in AUDIO_EXTENSIONS:
            return

        attributes = file_data.attributes
        rank = get_quality_rank(
            basename, bitrate=attributes.bitrate if attributes else None,
            bit_depth=attributes.bit_depth if attributes else None,
            sample_rate=attributes.sample_rate if attributes else None)

        if not source.file_format or rank < source.rank:
            source.rank = max(rank, 0)
            source.file_format = extension.upper()

    @staticmethod
    def _add_song(folders, msg, file_data, locked, level, row):
        """A wish for a song is for one file: of the ones in a folder (an MP3 and a FLAC, a radio edit…), the best."""

        folder_path, _separator, basename = file_data.path.rpartition("\\")
        name = basename.rpartition(".")[0]
        source = Wishes._create_source(
            msg, folder_path, locked, is_sure=level == SURE, says_version=says_version(basename, row["title"]),
            is_cut=is_cut(name, row["title"]))
        source.files.append((file_data.path, file_data.size, file_data.attributes))
        Wishes._add_quality(source, file_data)

        def get_goodness(song):
            return (
                meets_quality(song, row["min_quality"]), song.is_sure, song.says_version, not song.is_cut, song.rank)

        if folder_path not in folders or get_goodness(source) > get_goodness(folders[folder_path]):
            folders[folder_path] = source

    @staticmethod
    def _get_text_folders(msg, search, files, locked):

        folders = {}
        wanted_words = _path_words(search.term)

        for file_data in files:
            file_path = file_data.path
            file_path_lower = file_path.lower()
            folder_path, _separator, basename = file_path.rpartition("\\")
            name, _dot, extension = basename.rpartition(".")

            if (extension.lower() in VIDEO_EXTENSIONS
                    or any(word in file_path_lower for word in search.excluded_words)
                    or not all(word in file_path_lower for word in search.included_words)):
                continue

            source = folders.get(folder_path)

            if source is None:
                source = folders[folder_path] = Wishes._create_source(msg, folder_path, locked)

            source.files.append((file_path, file_data.size, file_data.attributes))
            Wishes._add_quality(source, file_data)

            if extension.lower() in AUDIO_EXTENSIONS and (
                    _path_words(folder_path.rpartition("\\")[2]) | _path_words(name)) & UNASKED_WORDS - wanted_words:
                # A search text doesn't say which version it wants
                source.is_sure = False

        return [source for source in folders.values() if source.file_format]

    @staticmethod
    def _get_other_folders(msg, search, files, locked, row):
        """The folders that have a wish that isn't music, with all their files if it's the folder that has its name."""

        artist, title = row["artist"], row["title"]
        folders = {}
        levels = {}
        own_files = {}
        num_songs = {}

        for file_data in files:
            file_path = file_data.path
            file_path_lower = file_path.lower()

            if any(word in file_path_lower for word in search.excluded_words):
                continue

            folder_path, _separator, basename = file_path.rpartition("\\")

            if folder_path not in levels:
                levels[folder_path] = match_other(folder_path, artist, title)

            folder_level = levels[folder_path]
            file_level = match_other_file(file_path, artist, title) if is_other_file(file_path) else NO

            if not folder_level and not file_level:
                continue

            source = folders.get(folder_path)

            if source is None:
                # A folder of its own goes before a loose file: of a series, that may be a single chapter
                source = folders[folder_path] = Wishes._create_source(
                    msg, folder_path, locked, says_version=bool(folder_level), is_sure=False)

            extension = basename.rpartition(".")[2]
            source.files.append((file_path, file_data.size, file_data.attributes))
            source.is_sure = source.is_sure or SURE in {folder_level, file_level}

            if is_other_file(file_path):
                source.file_format = source.file_format or extension.upper()

                if file_level and not _is_one_of_several(file_path, artist, title):
                    own_files.setdefault(folder_path, set()).add(file_path)

            elif extension.lower() in AUDIO_EXTENSIONS:
                num_songs[folder_path] = num_songs.get(folder_path, 0) + 1

        for folder_path, own_paths in own_files.items():
            Wishes._keep_own_files(folders[folder_path], own_paths, artist)

        # The music of a film, with its booklet as a PDF, isn't the film
        return [source for folder_path, source in folders.items() if source.file_format
                and sum(is_other_file(path) for path, *_rest in source.files) >= num_songs.get(folder_path, 0)]

    @staticmethod
    def _keep_own_files(source, own_paths, artist):
        """When the book or the film itself is in its folder, without the other ones beside it: in a folder called
        "Dune", all the books of the series. And what may be only the video of a song isn't sure."""

        sizes = {path: size for path, size, *_rest in source.files}

        for extensions in (BOOK_EXTENSIONS, VIDEO_EXTENSIONS):
            if any(path.rpartition(".")[2].lower() in extensions for path in own_paths):
                source.files = [file for file in source.files if file[0] in own_paths
                                or file[0].rpartition(".")[2].lower() not in extensions]

        videos = [path for path in own_paths if path.rpartition(".")[2].lower() in VIDEO_EXTENSIONS]

        if videos and not artist and max(sizes[path] or 0 for path in videos) < MIN_FILM_SIZE:
            source.is_sure = False

    def _schedule_auto_download(self, query, delay=None):

        if query in self._auto_timers:
            return

        self._auto_timers[query] = events.schedule(
            delay=self.AUTO_DOWNLOAD_DELAY if delay is None else delay,
            callback=self._auto_download, callback_args=(query,))

    def _get_source_transfers(self, row):

        prefix = row["source_folder"] + "\\"
        return [transfer for transfer in core.downloads.transfers.values()
                if transfer.username == row["source_user"] and transfer.virtual_path.startswith(prefix)]

    def _check_source(self, row):
        """How the download of a wish is going, every time it's searched again: if it won't arrive (they said no, or
        you removed it from Downloads), it's free to come from someone else."""

        query = row["query"]
        transfers = [transfer for transfer in self._get_source_transfers(row)
                     if transfer.status != TransferStatus.FILTERED]

        if transfers and all(transfer.status == TransferStatus.FINISHED for transfer in transfers):
            # It was already on this computer, so there was no notice of its end
            self._set_downloaded(row)
            return

        if transfers and all(not transfer.status or transfer.status in self.HOPEFUL_STATUSES
                             for transfer in transfers):
            return

        self._failed_sources.add((query, row["source_user"], row["source_folder"]))
        self.sources.get(query, {}).pop((row["source_user"], row["source_folder"]), None)
        self.db.set_wish_source(query, None, None)

        if self.get_sources(query, row["min_quality"], usable_for=row):
            if row["auto_download"]:
                self._schedule_auto_download(query)
        else:
            self.db.set_wish_state(query, PENDING)

        self._emit_changed(query)

    def _auto_download(self, query):

        self._auto_timers.pop(query, None)
        db = self.db

        if db is None:
            return

        row = db.get_wish(query)

        if row is None or not row["auto_download"] or row["source_user"] or row["state"] != FOUND:
            return

        all_sources = self.get_sources(query, row["min_quality"])
        sources = [source for source in all_sources if not source.locked and source.is_sure]

        if get_kind(row) == KIND_ALBUM and sources:
            # Someone who only has a few of its songs isn't enough
            num_songs = statistics.median(source.get_num_songs() for source in all_sources if source.is_sure)
            sources = [source for source in sources if source.get_num_songs() >= num_songs * MIN_ALBUM_PART]

        if get_kind(row) == KIND_OTHER:
            # Programs are only downloaded when you pick them yourself, and without them it wouldn't be whole
            sources = [source for source in sources
                       if not any(is_skipped_in_folders(path) for path, *_rest in source.files)]

        if sources:
            self.download(query, sources[0])

    def _download_finished(self, username, virtual_path, *_args):
        if self.db is not None:
            try_to_save(self._mark_downloaded, username, virtual_path)

    def _mark_downloaded(self, username, virtual_path):

        db = self.db

        for row in db.get_wishes(FOUND):
            folder_path = row["source_folder"]

            if row["source_user"] != username or not folder_path:
                continue

            prefix = folder_path + "\\"

            if not virtual_path.startswith(prefix):
                continue

            unfinished = any(
                transfer.username == username and transfer.virtual_path.startswith(prefix)
                and transfer.status not in {TransferStatus.FINISHED, TransferStatus.FILTERED}
                for transfer in core.downloads.transfers.values()
            )

            if not unfinished:
                self._set_downloaded(row)

        # Downloaded by yourself, from its results or from anywhere else: you have it too
        for row in db.get_wishes():
            if row["state"] in ACTIVE_STATES and self._is_fulfilled(row, username, virtual_path):
                db.set_wish_source(row["query"], username, virtual_path.rpartition("\\")[0])
                self._set_downloaded(db.get_wish(row["query"]))

    def _set_downloaded(self, row):

        self._downloaded_folders[(row["source_user"], row["source_folder"])] = time.monotonic()
        self._set_inactive(row["query"], DOWNLOADED)
        events.emit("souldigger-wish-downloaded", row["query"])

    def _is_fulfilled(self, row, username, virtual_path):
        """If a file that has just arrived is a wish, as it was asked for. An album, only when all of it is here. A
        search text doesn't say what you want, so it's never sure."""

        kind = get_kind(row)
        min_quality = row["min_quality"] if row["min_quality"] in QUALITIES else QUALITY_ANY

        if kind == KIND_OTHER:
            return self._is_other_fulfilled(row, username, virtual_path)

        if kind == KIND_TEXT or virtual_path.rpartition(".")[2].lower() not in AUDIO_EXTENSIONS:
            return False

        artist, title = row["artist"], row["title"]
        folder_path = virtual_path.rpartition("\\")[0]
        _parts, disc = _folder_parts(folder_path)
        album_path = folder_path.rpartition("\\")[0] if disc else folder_path
        prefix = album_path + "\\"
        transfers = {transfer.virtual_path: transfer for transfer in core.downloads.transfers.values()
                     if transfer.username == username and transfer.virtual_path.startswith(prefix)}

        def is_good(path):
            attributes = transfers[path].file_attributes if path in transfers else None
            return QUALITIES.index(quality_for_file(path, attributes)) >= QUALITIES.index(min_quality)

        if not is_good(virtual_path):
            return False

        if kind != KIND_ALBUM and match_song(virtual_path, artist, title) == SURE:
            return True

        if not _is_folder_wish(kind, title) or match_folder(folder_path, artist, title, kind == KIND_ALBUM) != SURE:
            return False

        songs = {path for path in transfers if path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS}

        if any(transfers[path].status != TransferStatus.FINISHED or not is_good(path) for path in songs):
            return False

        # How many songs it has: what they told us in the results, or when you asked for each whole folder
        source = self.sources.get(row["query"], {}).get((username, album_path))
        num_folder_songs = {}

        for path in songs:
            folder = path.rpartition("\\")[0]
            num_folder_songs[folder] = max(num_folder_songs.get(folder, 0), transfers[path].num_folder_songs)

        num_songs = max(sum(num_folder_songs.values()), source.get_num_songs() if source is not None else 0)
        return 0 < num_songs <= len(songs)

    def _is_other_fulfilled(self, row, username, virtual_path):
        """The same for a wish that isn't music. A chapter counts when the rest of its folder is here too, which is only
        known if the folder came in the results of the wish."""

        artist, title = row["artist"], row["title"]

        if not has_copy([(virtual_path, None)], KIND_OTHER, artist, title, QUALITY_ANY):
            return False

        if other_file_matches(virtual_path, artist, title) and not _is_one_of_several(virtual_path, artist, title):
            return True

        source = self.sources.get(row["query"], {}).get((username, virtual_path.rpartition("\\")[0]))

        if source is None:
            return False

        # Only of the same type: a book in three formats is enough in one
        extension = virtual_path.rpartition(".")[2].lower()
        finished_paths = {transfer.virtual_path for transfer in core.downloads.transfers.values()
                          if transfer.username == username and transfer.status == TransferStatus.FINISHED}
        finished_paths.add(virtual_path)
        return all(path in finished_paths for path, *_rest in source.files
                   if path.rpartition(".")[2].lower() == extension)

    def is_wish_download(self, username, virtual_paths):
        """Whether these files are of a wish that you chose where to download from. It has a notice of its own, a
        moment before or after the folder's."""

        db = self.db

        if db is None:
            return False

        folders = {(row["source_user"], row["source_folder"]) for row in db.get_wishes(FOUND) if row["source_folder"]}
        self._downloaded_folders = {
            folder: downloaded_at for folder, downloaded_at in self._downloaded_folders.items()
            if time.monotonic() - downloaded_at < self.JUST_DOWNLOADED}
        folders |= self._downloaded_folders.keys()

        if any(row["state"] in ACTIVE_STATES and self._is_fulfilled(row, username, path)
               for row in db.get_wishes() for path in virtual_paths):
            return True

        return any(source_user == username and self._is_inside(virtual_paths, folder_path)
                   for source_user, folder_path in folders)

    @staticmethod
    def _is_inside(virtual_paths, folder_path):
        return bool(virtual_paths) and all(path.startswith(folder_path + "\\") for path in virtual_paths)

    # Import and export #

    def import_wishes(self, wishes, auto_download=False):
        """Only adds what's missing. Returns how many were added."""

        db = self.db

        if db is None:
            return 0

        num_added = 0

        for wish in wishes:
            if db.get_wish(wish) is not None:
                continue

            db.add_wish(wish, auto_download=auto_download)
            core.search.add_wish(wish)
            num_added += 1

        self._emit_changed()
        return num_added

    def export_wishes(self):

        db = self.db
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("wish", "min_quality", "auto_download", "state"))

        for row in db.get_wishes() if db is not None else ():
            writer.writerow((row["query"], row["min_quality"], int(row["auto_download"]), row["state"]))

        return output.getvalue()
