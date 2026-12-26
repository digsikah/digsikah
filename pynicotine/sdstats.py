# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What Statistics and your profile count: the finished transfers, with what the tags of their files say."""

import os
import re
import time

from collections import Counter
from datetime import date
from datetime import timedelta
from operator import attrgetter
from typing import NamedTuple

from pynicotine.sdquality import unpack_quality
from pynicotine.sdtastes import COMPILATION_WORD_PATTERN
from pynicotine.sdtastes import LEADING_YEAR_PATTERN
from pynicotine.sdtastes import is_artist_name
from pynicotine.shares import FileTypes
from pynicotine.utils import encode_path
from pynicotine.utils import human_percent

# "05 - ", "05. ", "1-05 ", "05 ": the number of a song in the name of its file. "99 Luftballons" and "7 Seconds" are
# titles
TRACK_NUMBER_PATTERN = re.compile(r"^(?:\d{1,2}[-.]\d{2}\s*[-.)]?\s*|\d{1,3}\s*[-.)]\s*|(?:0\d|1\d|20)\s+)(?=\S)")
YEAR_PATTERN = re.compile(r"(?<!\d)(?:18|19|20)\d\d(?!\d)")
# "Artist feat. Someone", "Artist (ft. Someone)": a song of the artist's album
GUEST_PATTERN = re.compile(r"\s+[\[(]?(?:feat|ft|featuring)\b.*$", re.IGNORECASE)

REFUSED_RESULTS = {"denied", "banned"}
# What is known of a request that was refused
REFUSED_FILTERS = {"username", "country", "day", "month", "weekday", "hours"}


class FileTags(NamedTuple):
    genre: "str | None" = None
    artist: "str | None" = None
    album: "str | None" = None
    album_artist: "str | None" = None
    year: "int | None" = None


NO_TAGS = FileTags()


class Album(NamedTuple):
    title: str
    artist: str         # "" for a compilation, or when the tags don't say it
    is_compilation: bool
    folder_paths: tuple  # where its songs are, the newest first, to find its cover
    file_path: str       # the newest of its songs
    year: "int | None" = None


class Transfer(NamedTuple):
    """A finished file, with everything it can be counted by. None is "not known"."""

    username: str
    country: "str | None"
    day: int            # date.toordinal()
    month: int          # year * 12 + month (0-11): the same month of two years isn't the same one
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


def get_song_title(local_path, artist=None):
    """The name of the file without its number, its extension or the name of the artist before the title."""

    name = os.path.splitext(re.split(r"[\\/]", local_path)[-1])[0]
    title = TRACK_NUMBER_PATTERN.sub("", name.replace("_", " ")).strip()

    if artist and title.casefold().startswith(artist.casefold()):
        without_artist = re.sub(r"^\s*-\s*", "", title[len(artist):])

        if without_artist != title[len(artist):]:
            title = TRACK_NUMBER_PATTERN.sub("", without_artist).strip() or title

    return title or name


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
    album = LEADING_YEAR_PATTERN.sub("", (tag.album or "").strip()).strip()

    return FileTags(genre, artist, album or None, (tag.albumartist or "").strip() or None, get_year(tag.year))


def get_year(text):
    """The year of a tag ("1994", "1994-05-02", "02/05/1994"), or None. "0000" and "19" aren't years."""

    found = YEAR_PATTERN.search(str(text or ""))
    return int(found.group()) if found else None


def update_file_tags(database, known, batch_size=200):
    """Reads and saves the tags of the files that changed since they were read. known: {path: the date the file had, or
    None if it was never read}. A file that isn't there any more keeps what was saved. Returns {path: FileTags} of the
    ones read. For a thread: the disk may be slow."""

    found = {}
    pending = {}

    for local_path, modified_at in known.items():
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
            database.set_file_tags(pending)
            pending = {}

    if pending:
        database.set_file_tags(pending)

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


def get_album_artist(files):
    """The artist of an album and whether it's a compilation, from the tags of its files. ("", False) when the tags
    don't say it: it's never guessed."""

    album_artists = Counter(tags.album_artist for tags in files if tags.album_artist)

    if any(COMPILATION_WORD_PATTERN.search(name) for name in album_artists):
        return "", True

    album_artists = count_spellings(name for name in album_artists.elements() if is_artist_name(name))

    if album_artists:
        return album_artists.most_common(1)[0][0], False

    artists = count_spellings(GUEST_PATTERN.sub("", tags.artist) for tags in files if tags.artist)

    if not artists:
        return "", False

    artist, num_files = artists.most_common(1)[0]

    if num_files * 2 > len(files):
        return artist, False

    return "", len(artists) > 1


def format_percent(count, total):
    """"<1 %" for something that is there but rounds to nothing, never "0 %". As each language writes it."""

    percent = round(100 * count / total) if total else 0
    return human_percent("<1" if count and not percent else percent)


class Period:
    """The days that are counted: whole days until today, in local time. A year goes by whole months, so that no bar of
    the chart is half empty; everything, by days while it's short."""

    MAX_DAYS_BY_DAY = 45
    MIN_BUCKETS = 7

    def __init__(self, period_id, today, first_day=None):
        """first_day: when the history begins, or None when it's empty."""

        self.period_id = period_id
        self.today = today
        self.first_day = first_day
        self.previous = None  # (first day, last day) of what it's compared with
        self.by_month = False

        if period_id in {"7", "30"}:
            num_days = int(period_id)
            self.start = today - timedelta(days=num_days - 1)
            self.previous = (self.start - timedelta(days=num_days), self.start - timedelta(days=1))

        elif period_id == "365":
            month = today.year * 12 + today.month - 1 - 11
            self.start = date(month // 12, month % 12 + 1, 1)
            # With a few weeks of history, a bar for each month would be only one or two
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

    @property
    def bucket_kind(self):
        """What each bar of the chart is."""
        return "month" if self.by_month else "day"

    def get_buckets(self):
        """Since the history begins: before, half of the chart could be empty."""

        first_day = max(self.start, self.first_day or self.start)

        if self.by_month:
            first_month = min(first_day.year * 12 + first_day.month - 1,
                              self.today.year * 12 + self.today.month - self.MIN_BUCKETS)
            return list(range(max(first_month, self.start.year * 12 + self.start.month - 1),
                              self.today.year * 12 + self.today.month))

        first = min(first_day.toordinal(), self.today.toordinal() + 1 - self.MIN_BUCKETS)
        return list(range(max(first, self.start.toordinal()), self.today.toordinal() + 1))

    def count_buckets_with_history(self):
        """How many bars there are since the history begins, for the averages."""

        first_day = max(self.start, self.first_day or self.start)

        if self.by_month:
            return (self.today.year - first_day.year) * 12 + self.today.month - first_day.month + 1

        return (self.today - first_day).days + 1


class Statistics:
    """The finished transfers of one direction, to count them by anything, with any filter."""

    MILESTONES = (10, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000)
    MAX_LOOSE_SONGS = 3  # of an album: whoever takes more of them wants the album

    def __init__(self, rows, tags, get_country):
        """rows: the whole history of the direction, newest first, not only of a period: a user is new the first time
        ever. tags: {local path: FileTags}, what is known of them so far."""

        self.albums = {}         # key: Album
        self.first_days = {}     # username: the day of their first file
        self.main_genres = {}    # artist: the genre most of their files have
        self.artist_first_days = {}  # artist: the day of the first file of theirs
        self.transfers = []
        self.with_bits = set()   # extensions with some file whose bits are known
        self._formats = {}       # (extension, quality text): (extension, bits)
        done = [row for row in rows if row["result"] == "done"]
        artists = get_spellings(self._get_tags(row, tags).artist for row in done)
        genres = get_spellings(self._get_tags(row, tags).genre for row in done)
        countries = {}
        album_songs = {}
        artist_genres = {}

        for row in done:
            username = row["username"]
            local_path = row["local_path"]
            file_tags = self._get_tags(row, tags)
            moment = time.localtime(row["finished_at"] or 0)
            day = date(moment.tm_year, moment.tm_mon, moment.tm_mday).toordinal()
            album_key = None

            if username not in countries:
                countries[username] = get_country(username)

            if file_tags.album:
                # Two albums can have the same title: the album artist tells them apart, or else the folder. A folder
                # name is never an album
                owner = (file_tags.album_artist or "").casefold() or os.path.dirname(local_path)
                album_key = (file_tags.album.casefold(), owner)
                # Once each: a song many people took doesn't make the album its artist's
                album_songs.setdefault(album_key, {})[local_path] = file_tags

            artist = artists.get((file_tags.artist or "").casefold())
            self.transfers.append(Transfer(
                username=username, country=countries[username], day=day,
                month=moment.tm_year * 12 + moment.tm_mon - 1, weekday=moment.tm_wday, hours=moment.tm_hour // 2,
                is_song=bool(local_path) and is_audio_file(local_path),
                artist=artist,
                genre=genres.get((file_tags.genre or "").casefold()),
                album=album_key, format=self._get_format(row), size=row["size"] or 0,
                decade=file_tags.year // 10 * 10 if file_tags.year else None,
                song=local_path if local_path and is_audio_file(local_path) else None))
            self.first_days[username] = min(day, self.first_days.get(username, day))

            if artist is not None:
                artist_genres.setdefault(artist, Counter())[self.transfers[-1].genre] += 1
                self.artist_first_days[artist] = min(day, self.artist_first_days.get(artist, day))

        for artist, found_genres in artist_genres.items():
            del found_genres[None]

            if found_genres:
                self.main_genres[artist] = found_genres.most_common(1)[0][0]

        for album_key, songs in album_songs.items():
            title = Counter(file_tags.album for file_tags in songs.values()).most_common(1)[0][0]
            years = Counter(file_tags.year for file_tags in songs.values() if file_tags.year).most_common(1)
            self.albums[album_key] = Album(
                title, *get_album_artist(list(songs.values())),
                folder_paths=tuple(dict.fromkeys(os.path.dirname(local_path) for local_path in songs)),
                file_path=next(iter(songs)), year=years[0][0] if years else None)

    @staticmethod
    def _get_tags(row, tags):
        return tags.get(row["local_path"]) or NO_TAGS

    def _get_format(self, row):
        """Lossless ones by bits (FLAC 16-bit, FLAC 24-bit), which is what sets them apart; the rest only by name, as
        their kbps are too many."""

        extension = os.path.splitext(row["virtual_path"])[1].lstrip(".").upper()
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

    def is_new(self, username, period):
        """The first file ever of this user is of the period."""
        return self.first_days[username] >= period.start.toordinal()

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

    def select(self, transfers, filters, period, skip=None):
        """The transfers that pass the filters, {kind: value}. skip: the kind of the list they are for, which shows
        what the others leave and not only its chosen row, or several of them."""

        skipped = skip if isinstance(skip, tuple) else (skip,)

        for kind, value in filters.items():
            if kind in skipped:
                continue

            if kind == "new":
                transfers = [transfer for transfer in transfers if self.is_new(transfer.username, period)]
                continue

            get_value = attrgetter(kind)
            transfers = [transfer for transfer in transfers if get_value(transfer) == value]

        return transfers

    def sort_albums(self, counts, by_people):
        """Albums most downloaded first: by how many people took something from them, or by how many of their files you
        have. A compilation is one album, not one per artist."""

        return sorted((count for count in counts if count.key is not None), key=lambda count: (
            -len(count.usernames) if by_people else -count.num_files, -count.num_bytes,
            self.albums[count.key].title))

    @staticmethod
    def get_biggest_visit(transfers):
        """Who took most files in one day: (username, day, how many), the last time if it was twice, or None."""

        visits = Counter((transfer.username, transfer.day) for transfer in transfers)
        return max(((username, day, num_files) for (username, day), num_files in visits.items()),
                   key=lambda visit: (visit[2], visit[1], visit[0]), default=None)

    def get_last_new_country(self, transfers):
        """Of the countries of these transfers, the one that came last for the first time ever: (country, day)."""

        first_days = {}

        for transfer in self.transfers:
            if transfer.country is not None:
                first_days[transfer.country] = min(transfer.day, first_days.get(transfer.country, transfer.day))

        countries = {transfer.country for transfer in transfers if transfer.country is not None}
        return max(((country, first_days[country]) for country in countries),
                   key=lambda found: (found[1], found[0]), default=None)

    def get_last_milestone(self):
        """The last round number of files that was reached, and when: (number, day), or None."""

        reached = [number for number in self.MILESTONES if number <= len(self.transfers)]

        if not reached:
            return None

        days = sorted(transfer.day for transfer in self.transfers)
        return reached[-1], days[reached[-1] - 1]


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

        moment = time.localtime(row["finished_at"] or 0)
        values = {
            "username": row["username"],
            "country": get_country(row["username"]) if "country" in filters else None,
            "day": date(moment.tm_year, moment.tm_mon, moment.tm_mday).toordinal(),
            "month": moment.tm_year * 12 + moment.tm_mon - 1,
            "weekday": moment.tm_wday,
            "hours": moment.tm_hour // 2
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


def get_change(value, value_before):
    """How much more or less than before, in percent, or None if there was nothing before."""
    return round(100 * (value / value_before - 1)) if value_before else None
