# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What Statistics and your profile count: the finished transfers, with what the tags of their files say."""

import os
import re
import sqlite3
import time

from collections import Counter
from datetime import date
from datetime import timedelta
from operator import attrgetter
from typing import NamedTuple

from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdquality import unpack_quality
from pynicotine.sdtastes import COMPILATION_WORD_PATTERN
from pynicotine.sdtastes import LEADING_YEAR_PATTERN
from pynicotine.sdtastes import is_artist_name
from pynicotine.sdtitles import format_artist
from pynicotine.sdtitles import split_folder_title
from pynicotine.shares import FileTypes
from pynicotine.utils import encode_path
from pynicotine.utils import human_percent

# "05 - ", "05. ", "1-05 ", "05 ": the number of a song in the name of its file. "99 Luftballons" and "7 Seconds" are
# titles
TRACK_NUMBER_PATTERN = re.compile(r"^(?:\d{1,2}[-.]\d{2}\s*[-.)]?\s*|\d{1,3}\s*[-.)]\s*|(?:0\d|1\d|20)\s+)(?=\S)")
# A tag that nobody filled in
_NO_TITLE_PATTERN = re.compile(
    r"^(?:(?:audio\s*)?(?:track|pista|piste|titel|traccia|title|untitled track)\s*[-_#.]?\s*\d+|\d{1,2}"
    r"|https?://.*|www\..*)$", re.IGNORECASE)
YEAR_PATTERN = re.compile(r"(?<!\d)(?:18|19|20)\d\d(?!\d)")
# "Artist feat. Someone", "Artist (ft. Someone)": a song of the artist's album
GUEST_PATTERN = re.compile(r"\s+[\[(]?(?:feat|ft|featuring)\b.*$", re.IGNORECASE)

# What counts as a country of the world: the 193 members of the United Nations, Vatican City and Palestine. The others
# Soulseek tells apart, such as Puerto Rico, are territories
WORLD_COUNTRIES = frozenset((
    # Europe
    "AL AD AT BY BE BA BG HR CZ DK EE FI FR DE GR HU IS IE IT LV LI LT LU MT MC MD ME NL MK NO PL PT RO RU SM RS SK SI "
    "ES SE CH UA GB VA "
    # America
    "AG AR BS BB BZ BO BR CA CL CO CR CU DM DO EC SV GD GT GY HT HN JM MX NI PA PY PE KN LC VC SR TT US UY VE "
    # Asia
    "AF AM AZ BH BD BT BN KH CN CY GE IN ID IR IQ IL JP JO KZ KW KG LA LB MY MV MN MM NP KP OM PK PH PS QA KR SA SG LK "
    "SY TJ TH TL TR TM AE UZ VN YE "
    # Oceania
    "AU FJ KI MH FM NR NZ PW PG WS SB TO TV VU "
    # Africa
    "DZ AO BJ BW BF BI CV CM CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG MW ML MR MU MA MZ NA NE "
    "NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW"
).split())

DONE_RESULTS = {"done"}
REFUSED_RESULTS = {"denied", "banned"}
# What is known of a request that was refused
REFUSED_FILTERS = {"username", "country"}


class FileTags(NamedTuple):
    genre: "str | None" = None
    artist: "str | None" = None
    album: "str | None" = None
    album_artist: "str | None" = None
    year: "int | None" = None
    title: "str | None" = None


NO_TAGS = FileTags()


def has_tags(file_tags):
    """A title alone doesn't say what the song is of."""
    return file_tags._replace(title=None) != NO_TAGS


class Album(NamedTuple):
    title: str
    artist: str         # "" for a compilation, or when the tags don't say it
    is_compilation: bool
    folder_paths: tuple  # where its songs are, the newest first, to find its cover
    file_path: str       # the newest of its songs
    year: "int | None" = None

    @property
    def cover_kind(self):
        return "album"


class Transfer(NamedTuple):
    """A finished file, with everything it can be counted by. None is "not known"."""

    username: str
    country: "str | None"
    day: int            # date.toordinal()
    weekday: int        # 0 is Monday
    hours: int          # blocks of two hours, 0 to 11
    is_song: bool       # it can have tags; a cover or a playlist can't
    artist: "str | None"
    genre: "str | None"
    album: "tuple | None"
    format: tuple       # (extension, bits or None)
    size: int
    decade: "int | None" = None  # 1990: the year its tags say, so a reissue counts by its own
    song: "str | None" = None    # its path, or None for what isn't a song
    moment: float = 0            # when it finished, in seconds


class Count:
    """How much there is of something: files, data, and different users, artists and days."""

    __slots__ = ("key", "num_files", "num_bytes", "usernames", "artists", "days")

    def __init__(self, key=None):

        self.key = key
        self.num_files = 0
        self.num_bytes = 0
        self.usernames = set()
        self.artists = set()
        self.days = set()

    def add(self, transfer):

        self.num_files += 1
        self.num_bytes += transfer.size
        self.usernames.add(transfer.username)
        self.days.add(transfer.day)

        if transfer.artist is not None:
            self.artists.add(transfer.artist)


def is_audio_file(file_path):
    """Covers, playlists and logs have no tags: they aren't songs without an artist or a genre."""
    return os.path.splitext(file_path)[1].lstrip(".").lower() in FileTypes.AUDIO


def clean_genre(text):
    """As written in the tag ("UK Garage"); only a genre all in lower case gets capitals. None if there isn't any."""

    genre = (text or "").strip()

    if genre and genre == genre.lower():
        genre = " ".join(word[:1].upper() + word[1:] for word in genre.split())

    return genre or None


def _is_title(text):
    """Not "Track 07", "07", an address or the name of a file: that one says more, or the same."""
    return bool(text) and not _NO_TITLE_PATTERN.search(text) and not is_audio_file(text)


def get_song_title(local_path, artist=None, title_tag=None):
    """What its tag says or, without it, the name of the file without its number, its extension or the name of the
    artist before the title."""

    if _is_title(title_tag):
        if artist and title_tag.casefold().startswith(f"{artist} - ".casefold()):
            return title_tag[len(artist) + 3:].strip() or title_tag

        return title_tag

    name = os.path.splitext(re.split(r"[\\/]", local_path)[-1])[0]
    title = TRACK_NUMBER_PATTERN.sub("", name.replace("_", " ")).strip()

    if artist and title.casefold().startswith(artist.casefold()):
        without_artist = re.sub(r"^\s*-\s*", "", title[len(artist):])

        if without_artist != title[len(artist):]:
            title = TRACK_NUMBER_PATTERN.sub("", without_artist).strip() or title

    return title or name


_LINE_CHARS = re.compile(r"\s*[\x00-\x1f\x7f-\x9f\u2028\u2029]+\s*")
_DIRECTION_CHARS = re.compile(r"[\u202a-\u202e\u2066-\u2069]")


def tidy_tag(text):
    """What a tag says, in one line: a line break in a title would push down what is under it. Without the characters
    that make the text after them go backwards either."""

    if not text or text.isalnum():
        return text

    return _LINE_CHARS.sub(" ", _DIRECTION_CHARS.sub("", text)).strip() or None


def tidy_tags(file_tags):
    """The same FileTags when there is nothing to change, as in nearly all."""

    tidy = FileTags(*(tidy_tag(text) for text in file_tags[:4]), file_tags.year, tidy_tag(file_tags.title))
    return file_tags if tidy == file_tags else tidy


def read_file_tags(file_path):
    """The tags as they are written, all None when the file has none or can't be read."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)

    except Exception:  # pylint: disable=broad-except
        return FileTags()

    genre = clean_genre(tag.genre)
    artist = next((value.strip() for value in (tag.artist, tag.albumartist)
                   if is_artist_name((value or "").strip())), None)
    album = (tag.album or "").strip()
    album = LEADING_YEAR_PATTERN.sub("", album).strip() or album  # "1984" is all its title

    return tidy_tags(FileTags(
        genre, artist, album or None, (tag.albumartist or "").strip() or None, get_year(tag.year),
        (tag.title or "").strip() or None))


def get_year(text):
    """The year of a tag ("1994", "1994-05-02", "02/05/1994"), or None. "0000" and "19" aren't years."""

    found = YEAR_PATTERN.search(str(text or ""))
    return int(found.group()) if found else None


def update_file_tags(database, known, batch_size=200, on_progress=None):
    """Reads and saves the tags of the files that changed since they were read. known: {path: the date the file had, or
    None if it was never read}. A file that isn't there any more keeps what was saved. Returns {path: FileTags} of the
    ones read, also if there's no room to save them. on_progress(files looked at, files in all). For a thread: the disk
    may be slow."""

    from pynicotine.sddb import is_storage_error  # pylint: disable=import-outside-toplevel
    from pynicotine.sddb import log_storage_error  # pylint: disable=import-outside-toplevel

    def save():

        nonlocal is_full

        if is_full:
            return

        try:
            database.set_file_tags(pending)

        except sqlite3.OperationalError as error:
            if not is_storage_error(error):
                raise

            is_full = True
            log_storage_error(error)

    is_full = False
    found = {}
    pending = {}
    num_seen = 0

    for local_path, modified_at in known.items():
        num_seen += 1

        if on_progress is not None and not num_seen % 20:
            on_progress(num_seen, len(known))

        if not is_audio_file(local_path):
            continue

        try:
            file_modified_at = int(os.stat(encode_path(local_path)).st_mtime)

        except (OSError, ValueError):
            continue

        if file_modified_at == modified_at:
            continue

        found[local_path] = read_file_tags(local_path)
        pending[local_path] = (found[local_path], file_modified_at)

        if len(pending) >= batch_size:
            # Little by little, so that quitting halfway doesn't lose it
            save()
            pending = {}

    if pending:
        save()

    return found


def get_spellings(names):
    """The most usual spelling of each name without case: "rock" and "Rock" are the same. None isn't a name."""

    spellings = {}

    for name, _count in Counter(name for name in names if name).most_common():
        spellings.setdefault(name.casefold(), name)

    return spellings


def count_spellings(names):
    """How many of each name, "Rock" and "rock" together under the most usual spelling. None isn't counted."""

    names = [name for name in names if name]
    spellings = get_spellings(names)
    return Counter(spellings[name.casefold()] for name in names)


def _get_majority(names, num_files):
    """The name more than half of the files agree on, or None."""

    name, count = names.most_common(1)[0] if names else (None, 0)
    return name if count * 2 > num_files else None


def _count_artists(files):
    return count_spellings(GUEST_PATTERN.sub("", tags.artist) for tags in files if tags.artist)


def get_album_artist(files):
    """The artist of an album and whether it's a compilation, from the tags of its files. ("", False) when the tags
    don't say it: it's never guessed. What most songs say wins: programs that fill in tags by the title of the song
    leave the album artist of another record in one or two of them."""

    album_artists = Counter(tags.album_artist for tags in files if tags.album_artist)
    num_various = sum(count for name, count in album_artists.items() if COMPILATION_WORD_PATTERN.search(name))

    if num_various * 2 > len(files):
        return "", True

    album_artists = count_spellings(name for name in album_artists.elements() if is_artist_name(name))
    artists = _count_artists(files)
    artist = _get_majority(album_artists, len(files)) or _get_majority(artists, len(files))

    if artist:
        return artist, False

    if num_various:
        return "", True

    if album_artists:
        return album_artists.most_common(1)[0][0], False

    return "", len(artists) > 1


def get_album_owners(songs):
    """{path: the album artist in lower case, or "" if there's none}, for the songs of a folder whose tags say the same
    album. One that most of the songs by the same artist don't have is a mistake of its tag, not another album. Two
    albums with the same title, by different artists, are still two."""

    files = list(songs.values())
    artist = (_get_majority(_count_artists(files), len(files)) or "").casefold()
    own_files = [tags for tags in files if artist and GUEST_PATTERN.sub("", tags.artist or "").casefold() == artist]
    names = Counter((tags.album_artist or "").casefold() for tags in own_files)
    owner = _get_majority(names, len(own_files))
    owners = {}

    for path, tags in songs.items():
        is_own = owner is not None and GUEST_PATTERN.sub("", tags.artist or "").casefold() == artist
        owners[path] = owner if is_own else (tags.album_artist or "").casefold()

    return owners


def format_percent(count, total):
    """"<1 %" for something that is there but rounds to nothing, never "0 %". As each language writes it."""

    percent = round(100 * count / total) if total else 0
    return human_percent("<1" if count and not percent else percent)


class Period:
    """The days that are counted: whole days until today, in local time. A year goes by whole months, and its
    dates are said by month too, as those of everything once it's long."""

    MAX_DAYS_BY_DAY = 45

    def __init__(self, period_id, today, first_day=None):
        """first_day: when the history begins, or None when it's empty."""

        self.period_id = period_id
        self.today = today
        self.first_day = first_day
        self.previous = None  # (first day, last day) of what it's compared with
        self.by_month = False  # how its dates are said

        if period_id in {"7", "30"}:
            num_days = int(period_id)
            self.start = today - timedelta(days=num_days - 1)
            self.previous = (self.start - timedelta(days=num_days), self.start - timedelta(days=1))

        elif period_id == "365":
            month = today.year * 12 + today.month - 1 - 11
            self.start = date(month // 12, month % 12 + 1, 1)
            # With a few weeks of history, one or two months wouldn't say much
            self.by_month = first_day is None or (today - max(self.start, first_day)).days > self.MAX_DAYS_BY_DAY
            last_day = date(today.year - 1, today.month, min(today.day, 28) if today.month == 2 else today.day)
            self.previous = (date(self.start.year - 1, self.start.month, 1), last_day)

        else:
            self.start = first_day or today
            self.by_month = (today - self.start).days > self.MAX_DAYS_BY_DAY

        if first_day is None or self.previous is not None and first_day > self.previous[0]:
            # The history doesn't cover all of it: it would always look as if it had grown
            self.previous = None

    @property
    def covers_everything(self):
        return self.first_day is None or self.start <= self.first_day


class Statistics:
    """The finished transfers of one direction, to count them by anything, with any filter."""

    MAX_LOOSE_SONGS = 3  # of an album: whoever takes more of them wants the album
    VISIT_SECONDS = 24 * 60 * 60
    NIGHT_BLOCKS = 3     # of two hours, from midnight

    def __init__(self, rows, tags, get_country, is_down=False):
        """rows: the whole history of the direction, newest first, not only of a period: a user is new the first time
        ever. tags: {local path: FileTags}, what is known of them so far. is_down: your downloads. An
        album whose files were gone before their tags were read is called as its folder, and a format whose bits are
        mostly unknown isn't split by them: Soulseek often doesn't say them."""

        self.albums = {}         # key: Album
        self.main_genres = {}    # artist: the genre most of their files have
        self.artist_first_days = {}  # artist: the day of the first file of theirs
        self.transfers = []
        self.song_titles = {}    # path: what its tag says
        self.with_bits = set()   # extensions with some file whose bits are known
        self._formats = {}       # (extension, quality text): (extension, bits)
        done = [row for row in rows if row["result"] == "done"]
        artists = get_spellings(format_artist(self._get_tags(row, tags).artist) for row in done)
        genres = get_spellings(self._get_tags(row, tags).genre for row in done)
        folder_albums = self._get_folder_albums(done, tags) if is_down else {}
        self.albums.update(folder_albums.values())
        self.countries = countries = {}  # of who is in the history
        album_songs = {}
        artist_genres = {}
        album_owners = self._get_album_owners(done, tags)

        for row in done:
            username = row["username"]
            local_path = row["local_path"]
            file_tags = self._get_tags(row, tags)

            if file_tags.title:
                self.song_titles[local_path] = file_tags.title

            moment = time.localtime(row["finished_at"] or 0)
            day = date(moment.tm_year, moment.tm_mon, moment.tm_mday).toordinal()
            album_key = None

            if username not in countries:
                countries[username] = get_country(username)

            if file_tags.album:
                # Two albums can have the same title: the album artist tells them apart, or else the folder. A folder
                # name is never an album
                owner = album_owners[local_path] or os.path.dirname(local_path)
                album_key = (file_tags.album.casefold(), owner)
                # Once each: a song many people took doesn't make the album its artist's
                album_songs.setdefault(album_key, {})[local_path] = file_tags

            elif local_path and is_audio_file(local_path):
                album_key, _album = folder_albums.get(self._get_source_folder(row), (None, None))

            artist = artists.get(format_artist(file_tags.artist).casefold())
            self.transfers.append(Transfer(
                username=username, country=countries[username], day=day,
                weekday=moment.tm_wday, hours=moment.tm_hour // 2,
                is_song=bool(local_path) and is_audio_file(local_path),
                artist=artist,
                genre=genres.get((file_tags.genre or "").casefold()),
                album=album_key, format=self._get_format(row), size=row["size"] or 0,
                decade=file_tags.year // 10 * 10 if file_tags.year else None,
                song=local_path if local_path and is_audio_file(local_path) else None,
                moment=row["finished_at"] or 0))

            if artist is not None:
                artist_genres.setdefault(artist, Counter())[self.transfers[-1].genre] += 1
                self.artist_first_days[artist] = min(day, self.artist_first_days.get(artist, day))

        if is_down:
            self._join_unknown_bits()

        for artist, found_genres in artist_genres.items():
            del found_genres[None]

            if found_genres:
                self.main_genres[artist] = found_genres.most_common(1)[0][0]

        for album_key, songs in album_songs.items():
            title = Counter(file_tags.album for file_tags in songs.values()).most_common(1)[0][0]
            years = Counter(file_tags.year for file_tags in songs.values() if file_tags.year).most_common(1)
            artist, is_compilation = get_album_artist(list(songs.values()))
            self.albums[album_key] = Album(
                title, format_artist(artist), is_compilation,
                folder_paths=tuple(dict.fromkeys(os.path.dirname(local_path) for local_path in songs)),
                file_path=next(iter(songs)), year=years[0][0] if years else None)

    def _join_unknown_bits(self):

        formats = Counter(transfer.format for transfer in self.transfers)

        for extension in sorted(self.with_bits):
            num_files = sum(count for (other, _bits), count in formats.items() if other == extension)

            if formats[(extension, None)] * 2 > num_files:
                self.with_bits.discard(extension)
                self.transfers = [transfer._replace(format=(extension, None))
                                  if transfer.format[0] == extension else transfer for transfer in self.transfers]

    def _get_album_owners(self, rows, tags):
        """{path: the album artist that tells its album apart from others with the same title, or ""}"""

        folders = {}
        owners = {}

        for row in rows:
            file_tags = self._get_tags(row, tags)

            if file_tags.album:
                key = (file_tags.album.casefold(), os.path.dirname(row["local_path"]))
                folders.setdefault(key, {})[row["local_path"]] = file_tags

        for songs in folders.values():
            owners.update(get_album_owners(songs))

        return owners

    @staticmethod
    def _get_source_folder(row):
        return row["username"], row["virtual_path"].rpartition("\\")[0]

    def _get_folder_albums(self, rows, tags):
        """{(username, folder): (key, Album)} of the folders someone gave you whole, when nothing is known of any of
        their songs. With some tag, a folder that isn't an album ("Hits") would look like one."""

        folders = {}

        for row in rows:
            if row["local_path"] and is_audio_file(row["local_path"]):
                folders.setdefault(self._get_source_folder(row), {})[row["local_path"]] = self._get_tags(row, tags)

        albums = {}

        for source, songs in folders.items():
            if len(songs) <= self.MAX_LOOSE_SONGS or any(has_tags(file_tags) for file_tags in songs.values()):
                continue

            artist, title = split_folder_title(source[1])

            if not is_confusing_folder_name(title):
                albums[source] = (title.casefold(), "\\".join(source)), Album(
                    title, artist, is_compilation=False,
                    folder_paths=tuple(dict.fromkeys(os.path.dirname(local_path) for local_path in songs)),
                    file_path=next(iter(songs)))

        return albums

    def get_song_title(self, song, artist=None):
        return get_song_title(song, artist, self.song_titles.get(song))

    @staticmethod
    def _get_tags(row, tags):
        return tags.get(row["local_path"]) or NO_TAGS

    def _get_format(self, row):
        """Lossless ones by bits (FLAC 16-bit, FLAC 24-bit), which is what sets them apart; the rest only by name, as
        their kbps are too many."""

        extension = os.path.splitext(row["virtual_path"].rpartition("\\")[2])[1].lstrip(".").upper()
        key = (extension, row["quality"])

        if key not in self._formats:
            attributes = unpack_quality(row["quality"])
            bits = attributes.bit_depth if attributes is not None else None
            self._formats[key] = (extension, bits or None)

            if bits:
                self.with_bits.add(extension)

        return self._formats[key]

    def get_period_transfers(self, period, previous=False):

        if previous:
            if period.previous is None:
                return []

            first, last = (moment.toordinal() for moment in period.previous)
            return [transfer for transfer in self.transfers if first <= transfer.day <= last]

        start = period.start.toordinal()
        return [transfer for transfer in self.transfers if transfer.day >= start]

    def get_new_artists(self, counts, period):
        """Of these counts of artists, the ones whose first file ever is of the period, the latest first. With the whole
        history all of them are, and what it says is who came last."""

        start = period.start.toordinal()
        found = [count for count in counts
                 if count.key is not None and self.artist_first_days[count.key] >= start]
        return sorted(found, key=lambda count: (
            -self.artist_first_days[count.key], -count.num_files, count.key.casefold()))

    def get_last_new_artists(self, period, max_artists=5):
        """The ones that came last before the period, for when there is none in it."""

        start = period.start.toordinal()
        found = [artist for artist, day in self.artist_first_days.items() if day < start]
        return sorted(found, key=lambda artist: (-self.artist_first_days[artist], artist.casefold()))[:max_artists]

    def select_loose_songs(self, transfers, all_transfers):
        """The songs taken one by one. When someone takes a whole album all of its songs count the same, and the list
        would only repeat the albums. all_transfers: without filters, as one can leave few songs of an album."""

        songs = {}

        for transfer in all_transfers:
            if transfer.album is not None and transfer.song is not None:
                songs.setdefault((transfer.username, transfer.album), set()).add(transfer.song)

        return [transfer for transfer in transfers if transfer.song is not None and (
            transfer.album is None
            or len(songs[(transfer.username, transfer.album)]) <= self.MAX_LOOSE_SONGS)]

    def get_oldest_album(self, counts):
        """The count of the album whose tags say the earliest year, or None."""

        dated = [count for count in counts if count.key is not None and self.albums[count.key].year]
        return min(dated, key=lambda count: (
            self.albums[count.key].year, -count.num_files, self.albums[count.key].title), default=None)

    def select(self, transfers, filters, skip=None):
        """The transfers that pass the filters, {kind: value}. skip: the kind of the list they are for, which shows
        what the others leave and not only its chosen row."""

        for kind, value in filters.items():
            if kind == skip:
                continue

            get_value = attrgetter(kind)
            transfers = [transfer for transfer in transfers if get_value(transfer) == value]

        return transfers

    def sort_albums(self, counts):
        """Of your uploads: the ones most people took something from, first. A compilation is one album, not one per
        artist."""

        return sorted((count for count in counts if count.key is not None), key=lambda count: (
            -len(count.usernames), -count.num_bytes, self.albums[count.key].title))

    def get_latest(self, transfers, all_transfers):
        """What you downloaded, the last one first: [(kind, key, newest transfer, how many files)]. A "song" is one you
        took on its own, by its path, and an "album" is all that you took of it. all_transfers: without filters."""

        loose = {transfer.song for transfer in self.select_loose_songs(all_transfers, all_transfers)}
        songs = {}
        newest = {}

        for transfer in transfers:
            if transfer.song is None:
                continue

            key = ("song", transfer.song) if transfer.song in loose else ("album", transfer.album)
            newest.setdefault(key, transfer)
            songs.setdefault(key, set()).add(transfer.song)

        return [(kind, key, transfer, len(songs[(kind, key)])) for (kind, key), transfer in newest.items()]

    @classmethod
    def get_biggest_visit(cls, transfers):
        """Who took most files in 24 hours, and those files: (username, transfers), the last time if it was twice, or
        None. Not in one day of the calendar: a visit at midnight would be two."""

        by_user = {}

        for transfer in sorted(transfers, key=attrgetter("moment")):
            by_user.setdefault(transfer.username, []).append(transfer)

        best = None

        for username, taken in by_user.items():
            first = 0

            for last, transfer in enumerate(taken):
                while transfer.moment - taken[first].moment >= cls.VISIT_SECONDS:
                    first += 1

                found = (last - first + 1, transfer.moment, username, first, last)

                if best is None or found > best:
                    best = found

        if best is None:
            return None

        _num_files, _moment, username, first, last = best
        return username, by_user[username][first:last + 1]

    @staticmethod
    def get_countries(transfers):
        """The countries of these transfers, the one that came first at the beginning."""

        return list(dict.fromkeys(transfer.country for transfer in sorted(transfers, key=attrgetter("moment"))
                                  if transfer.country is not None))

    def get_world_countries(self):
        """The countries of the world in the whole history, the one that came first at the beginning, and the day each
        one came: {country: day}. The whole history, because it can only grow."""

        first_days = {}

        for transfer in sorted(self.transfers, key=attrgetter("moment")):
            if transfer.country in WORLD_COUNTRIES:
                first_days.setdefault(transfer.country, transfer.day)

        return first_days

    def get_farthest_song(self, transfers):
        """The song that went to most countries: (its last transfer, countries), or None."""

        songs = {}

        for transfer in transfers:
            if transfer.song is not None and transfer.country is not None:
                songs.setdefault(transfer.song, []).append(transfer)

        if not songs:
            return None

        found = max(songs.values(), key=lambda taken: (
            len({transfer.country for transfer in taken}), len(taken), taken[0].song))
        return max(found, key=attrgetter("moment")), self.get_countries(found)

    def get_country_debut(self, transfers):
        """The first song that ever went to the last country to come, or None if none came in these transfers."""

        first_moments = {}

        for transfer in self.transfers:
            if transfer.country is not None:
                first_moments[transfer.country] = min(
                    transfer.moment, first_moments.get(transfer.country, transfer.moment))

        debuts = {transfer.country for transfer in transfers
                  if transfer.country is not None and transfer.moment == first_moments[transfer.country]}

        if not debuts:
            return None

        country = max(debuts, key=lambda country: (first_moments[country], country))
        return min((transfer for transfer in transfers if transfer.country == country and transfer.song is not None),
                   key=attrgetter("moment"), default=None)

    @staticmethod
    def get_same_day_song(transfers, skip_song=None):
        """Two users from different countries who took the same song the same day, the last time it happened:
        (transfer, transfer), or None. skip_song: one that is already talked about, only if there's no other."""

        first_takers = {}
        pairs = []

        for transfer in sorted(transfers, key=attrgetter("moment")):
            if transfer.song is None or transfer.country is None:
                continue

            other = first_takers.setdefault((transfer.song, transfer.day), transfer)

            if other.country != transfer.country and other.username != transfer.username:
                pairs.append((other, transfer))

        return max(pairs, key=lambda pair: (pair[0].song != skip_song, pair[1].moment), default=None)

    def get_night_transfers(self, transfers):
        """From midnight to six in the morning."""
        return [transfer for transfer in transfers if transfer.hours < self.NIGHT_BLOCKS]

    @staticmethod
    def get_most_faithful(transfers):
        """Who came on most different days: (username, days), or None."""

        days = {}

        for transfer in transfers:
            days.setdefault(transfer.username, set()).add(transfer.day)

        return max(((username, len(found)) for username, found in days.items()),
                   key=lambda user: (user[1], user[0]), default=None)


def count_refused(rows, filters=None, get_country=None):
    """How many requests were refused for each reason, {reason: number}, of these rows of the history. None if there is
    a filter of what isn't known of them: nobody reads the tags of a file that wasn't sent."""

    filters = filters or {}

    if not REFUSED_FILTERS.issuperset(filters):
        return None

    reasons = Counter()

    for row in rows:
        if row["result"] not in REFUSED_RESULTS:
            continue

        values = {
            "username": row["username"],
            "country": get_country(row["username"]) if "country" in filters else None
        }

        if all(values[kind] == value for kind, value in filters.items()):
            reasons[row["reason"]] += 1

    return reasons


def count_by(transfers, kind):
    """A Count for each value of a kind ("artist", "country"...), the most files first. None counts what isn't known."""

    counts = {}
    get_value = attrgetter(kind)

    for transfer in transfers:
        value = get_value(transfer)
        count = counts.get(value)

        if count is None:
            count = counts[value] = Count(value)

        count.add(transfer)

    return sorted(counts.values(), key=lambda count: (-count.num_files, -count.num_bytes, str(count.key)))


def get_total(transfers):

    total = Count()

    for transfer in transfers:
        total.add(transfer)

    return total
