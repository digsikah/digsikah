# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums you don't have by artists you do, for the first page of Discover: which ones there are in someone's list
of shared files, the ones of several people put together, and what is kept from one day to the next. Without GTK, so it
can be tested on its own; the page is in gtkgui/sddiscoveralbums."""

import json
import os
import re
import time

from collections import Counter
from typing import NamedTuple

from pynicotine.config import config
from pynicotine.sdcollection import DISC_FOLDER_PATTERN
from pynicotine.sdfind import fold
from pynicotine.sdsources import AUDIO_EXTENSIONS
from pynicotine.sdsources import get_plain_title
from pynicotine.sdsources import get_record_key
from pynicotine.sdsources import group_copies
from pynicotine.sdsources import LOSSLESS_EXTENSIONS
from pynicotine.sdsources import quality_rank
from pynicotine.sdtastes import guess_library_artists
from pynicotine.slskmessages import FileAttributes
from pynicotine.utils import encode_path
from pynicotine.utils import load_file
from pynicotine.utils import write_file_and_backup

KEEP_DAYS = 30
LOOK_AGAIN_DAYS = 7       # their list isn't asked for again before
MAX_KEPT_PEOPLE = 40
MIN_SONGS = 4             # with fewer it's a single
MAX_FOLDER_SONGS = 60     # with more, everything they have by the artist in one folder

_NOT_WORD = re.compile(r"[\W_]+")
_BRACKETS = re.compile(r"[(\[{]([^)\]}]*)[)\]}]")
# In brackets, what makes it another record and not another edition of the same one
_OTHER_RECORD = re.compile(r"\b(?:remix\w*|rmx|live|directo|acoustic|unplugged|instrumental\w*|dub|vol|volume|part|pt|"
                           r"demos?|sessions?|mixtape)\b")
# Folders that people make inside the one of an artist
_NOT_ALBUMS = {
    "album", "albums", "compilations", "discografia", "discography", "ep", "eps", "eps singles", "live", "misc",
    "mixes", "other", "others", "remixes", "single", "singles", "singles eps", "songs", "tracks", "unreleased",
    "unsorted"
}


def _is_audio(name):
    return name.rpartition(".")[2].lower() in AUDIO_EXTENSIONS


class Song(NamedTuple):
    folder_path: str
    name: str
    size: int
    attributes: FileAttributes

    @property
    def virtual_path(self):
        return f"{self.folder_path}\\{self.name}"

    @property
    def is_audio(self):
        return _is_audio(self.name)


class FoundAlbum(NamedTuple):
    """An album as someone has it. songs: those of its first disc first; others: its cover and whatever else is in the
    folder, as Song too."""

    artist: str
    title: str
    year: str
    songs: tuple
    others: tuple = ()

    @property
    def quality(self):
        """The one of its worst song: higher is better."""
        return min(quality_rank(song.name.rpartition(".")[2].lower(), song.attributes) for song in self.songs)

    @property
    def is_lossless(self):
        return all(song.name.rpartition(".")[2].lower() in LOSSLESS_EXTENSIONS for song in self.songs)


class MissingAlbum(NamedTuple):
    """An album you don't have. sources: {username: FoundAlbum}."""

    key: tuple
    artist: str
    title: str
    year: str
    sources: dict


class ArtistAlbums(NamedTuple):
    key: str
    name: str
    albums: list


def get_name_key(name):
    """What is the same in "Chase & Status", "Chase and Status" and "chase_&_status"."""
    return " ".join(word for word in _NOT_WORD.split(fold(name.replace("&", " and "))[0]) if word)


def get_title_key(title):
    """The same for every edition of a record: "Hold Your Colour (Reissue)" is "Hold Your Colour", but its remixes
    aren't."""

    def replace(match):
        return match.group() if _OTHER_RECORD.search(match.group(1).casefold()) else " "

    title = get_plain_title(title)
    return get_name_key(_BRACKETS.sub(replace, title)) or get_name_key(title)


def _split_name(folder_path):
    """(name of the album, its disc or "")."""

    parts = [part for part in folder_path.split("\\") if part]

    if len(parts) > 2 and DISC_FOLDER_PATTERN.match(parts[-1]):
        return parts[-2], parts[-1]

    return (parts[-1] if parts else ""), ""


def _create_album(artist, title, year, files):
    return FoundAlbum(artist, title, year, tuple(song for song in files if song.is_audio),
                      tuple(song for song in files if not song.is_audio))


def find_albums(folders, own_artists):
    """The albums by your artists in someone's list, one copy of each, the best one. folders: [(path, files)];
    own_artists: {get_name_key: how you write it}. It can take a while with a long list, so it's for a thread."""

    music = {folder_path: files for folder_path, files in folders
             if any(_is_audio(file_data.path) for file_data in files)}

    artists = guess_library_artists(music)
    records = []

    for folder_path, files in music.items():
        artist = artists[folder_path]

        if not artist or get_name_key(artist) not in own_artists:
            continue

        files = [Song(folder_path, file_data.path, file_data.size, file_data.attributes) for file_data in files]

        if sum(1 for song in files if song.is_audio) <= MAX_FOLDER_SONGS:
            records.append((files, (*_split_name(folder_path), artist)))

    copies = {}  # (artist, title): {folder of the album: {disc: files}}
    names = {}

    for (files, (_name, disc, _artist)), (artist, title, year, key) in zip(
            records, group_copies([record for _files, record in records])):
        title = get_plain_title(title)
        title_key = get_title_key(title)

        if get_record_key(key) is None or not title_key or title_key in _NOT_ALBUMS:
            # Loose songs of the artist, or a name that says nothing
            continue

        album_key = get_name_key(artist), title_key
        folder_path = files[0].folder_path.rpartition("\\")[0] if disc else files[0].folder_path
        copies.setdefault(album_key, {}).setdefault(folder_path, {})[disc.casefold()] = files
        names.setdefault((album_key, folder_path), (own_artists[album_key[0]], title, year))

    albums = []

    for album_key, discs_of in copies.items():
        found = []

        for folder_path, discs in discs_of.items():
            files = [song for disc in sorted(discs) for song in sorted(
                discs[disc], key=lambda song: song.name.casefold())]
            album = _create_album(*names[album_key, folder_path], files)

            if len(album.songs) >= MIN_SONGS:
                found.append(album)

        if found:
            albums.append(max(found, key=lambda album: (album.is_lossless, len(album.songs), album.quality)))

    return albums


def _most_common(values):
    found = Counter(value for value in values if value).most_common(1)
    return found[0][0] if found else ""


def arrange_albums(people, own_titles):
    """[ArtistAlbums], those with more people first, and in each artist the latest album first. people: {username:
    [FoundAlbum]}; own_titles: {artist key: {title keys of the albums you have}}."""

    sources = {}

    for username, albums in people.items():
        for album in albums:
            key = get_name_key(album.artist), get_title_key(album.title)

            if key[1] not in own_titles.get(key[0], ()):
                sources.setdefault(key, {})[username] = album

    artists = {}

    for key, found in sources.items():
        # The shortest way it's written: without "(Deluxe Edition)"
        titles = Counter(album.title for album in found.values())
        title = min(titles, key=lambda title, titles=titles: (len(title), -titles[title]))
        artist = next(iter(found.values())).artist
        artists.setdefault(key[0], []).append(MissingAlbum(
            key, artist, title, _most_common(album.year for album in found.values()), found))

    for albums in artists.values():
        albums.sort(key=lambda album: (-int(album.year or 0), album.title.casefold()))

    arranged = [ArtistAlbums(key, albums[0].artist, albums) for key, albums in artists.items()]
    arranged.sort(key=lambda artist: (
        -len({username for album in artist.albums for username in album.sources}), artist.name.casefold()))
    return arranged


def rank_sources(sources, get_state):
    """The usernames that have an album, the one to download it from first: connected, without loss of quality, with a
    free slot, with more songs, better quality and faster. get_state(username): (whether they're connected, whether
    they have a free slot, speed), None for what isn't known."""

    def get_order(username):
        album = sources[username]
        is_connected, has_slot, speed = get_state(username)
        return (is_connected is not True, is_connected is False, not album.is_lossless, has_slot is False,
                has_slot is None, -len(album.songs), tuple(-value for value in album.quality), -(speed or 0),
                username.casefold())

    return sorted(sources, key=get_order)


class FoundAlbums:
    """What was found in the lists of other people, kept for 30 days, so the page opens with it. Only the albums by
    your artists are kept, not their lists. It lives in the data folder, so Delete my data takes it too."""

    def __init__(self):
        self.people = {}   # username: [FoundAlbum], also of those who have none
        self._days = {}    # username: day their list was looked at

    @staticmethod
    def get_path():
        return os.path.join(config.data_folder_path, "discover-albums.json")

    @staticmethod
    def _get_today():
        return int(time.time() // 86400)

    def load(self):

        if not os.path.exists(encode_path(self.get_path())):
            return

        def read_album(data):

            artist, title, year, folders = data
            files = [
                Song(str(folder_path), str(name), int(size), FileAttributes(
                    bitrate=bitrate, length=length, vbr=vbr, sample_rate=sample_rate, bit_depth=bit_depth))
                for folder_path, songs in folders
                for name, size, bitrate, length, vbr, sample_rate, bit_depth in songs]
            album = _create_album(str(artist), str(title), str(year), files)

            if not album.songs:
                raise ValueError("Album without songs")

            return album

        def read(path):
            with open(encode_path(path), encoding="utf-8") as file_handle:
                data = json.load(file_handle)

            return {str(username): (int(day), [read_album(album) for album in albums])
                    for username, (day, albums) in data["people"].items()}

        for username, (day, albums) in (load_file(self.get_path(), read) or {}).items():
            if day >= self._get_today() - KEEP_DAYS:
                self.people[username] = albums
                self._days[username] = day

    def save(self):

        def get_folders(album):

            folders = {}

            for song in (*album.songs, *album.others):
                attributes = song.attributes
                folders.setdefault(song.folder_path, []).append((
                    song.name, song.size, attributes.bitrate, attributes.length, attributes.vbr,
                    attributes.sample_rate, attributes.bit_depth))

            return list(folders.items())

        data = {"people": {
            username: (self._days[username],
                       [(album.artist, album.title, album.year, get_folders(album)) for album in albums])
            for username, albums in self.people.items()}}
        write_file_and_backup(self.get_path(), lambda file_handle: json.dump(data, file_handle, ensure_ascii=False))

    def add(self, username, albums):

        self.people.pop(username, None)
        self.people[username] = albums
        self._days[username] = self._get_today()

        # The oldest ones go first, and before them those who had nothing
        for old_username in sorted(self.people, key=lambda name: (bool(self.people[name]), self._days[name]))[
                :max(len(self.people) - MAX_KEPT_PEOPLE, 0)]:
            del self.people[old_username], self._days[old_username]

    def forget(self, username):
        self.people.pop(username, None)
        self._days.pop(username, None)

    def was_looked_at(self, username):
        return username in self._days and self._days[username] > self._get_today() - LOOK_AGAIN_DAYS

    def get_people(self):
        """Those who have some album by your artists."""
        return [username for username, albums in self.people.items() if albums]
