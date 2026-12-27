# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums and the loose songs of "My collection", as its page shows them: what each one is, how they are put
together and how they are found. Without GTK, so it can be tested on its own; the page is in
gtkgui/sdcollectionpage."""

import os
import re

from collections import Counter
from typing import NamedTuple

from pynicotine.sdcollection import DISC_IN_TITLE_PATTERN
from pynicotine.sdcollection import group_albums
from pynicotine.sdfind import fold
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import get_album_artist
from pynicotine.sdstats import get_song_title
from pynicotine.sdstats import get_spellings

YEARS, GENRES, ARTISTS, RECENT = GROUPINGS = ("years", "genres", "artists", "recent")
MIN_GENRE_ITEMS = 3  # with fewer, a genre goes to "Other genres": rows of one cover are mostly gaps


class CollectionItem(NamedTuple):
    """An album, or a song that isn't of any."""

    file_paths: tuple
    folder_path: str
    title: str
    artist: str              # "" for a compilation, or when the tags don't say it
    is_compilation: bool
    year: "int | None"
    genre: str
    added_at: float
    is_song: bool
    sort_name: str           # the artist, without case or accents
    search_text: str

    @property
    def key(self):
        return self.is_song, self.file_paths[0]

    # What the cover is read from, as sdstats.Album

    @property
    def cover_kind(self):
        return "song" if self.is_song else "album"

    @property
    def file_path(self):
        return self.file_paths[0]

    @property
    def folder_paths(self):
        return tuple(sorted({os.path.dirname(file_path) for file_path in self.file_paths} | {self.folder_path}))


class Section(NamedTuple):
    """A decade, a genre... name: 2010, "Dub", None for what has no year or for the other genres."""

    name: object
    items: list


def format_artist(artist):
    """Several artists in one tag: "A; B" and "A/ B" as "A, B". "AC/DC" stays."""
    return ", ".join(part.strip() for part in re.split(r";|/(?=\s)|(?<=\s)/", artist or "") if part.strip())


def _get_names(artist):
    """Each of the names in "Mak & Sak, Xana" or "A feat. B"."""

    names = re.split(r"\s*[,;&]\s*|\s+(?:feat|ft|featuring|with|vs)\b\.?\s*", fold(artist or "")[0])
    return {name for name in names if name}


def get_other_artist(song, album):
    """The artist of a song of an album when it says something new, or "": not the one of the album, nor a guest that is
    already in the title. In a compilation, always."""

    if album.is_compilation or not album.artist:
        return song.artist or ""

    title = fold(song.title)[0]
    is_new = any(not re.search(rf"(?<!\w){re.escape(name)}(?!\w)", title)
                 for name in _get_names(song.artist) - _get_names(album.artist))
    return song.artist if is_new else ""


def _most_common(values):

    found = Counter(value for value in values if value).most_common(1)
    return found[0][0] if found else None


def _create_item(file_paths, folder_path, title, artist, is_compilation, tags, dates, genres, is_song):

    artist = format_artist(artist)
    year = _most_common(file_tags.year for file_tags in tags)
    genre = _most_common(file_tags.genre for file_tags in tags) or ""
    genre = genres.get(genre.casefold(), genre)
    known_dates = [dates[file_path] for file_path in file_paths if file_path in dates]

    return CollectionItem(
        tuple(file_paths), folder_path, title, artist, is_compilation, year, genre, min(known_dates, default=0),
        is_song, fold(artist)[0], fold(" ".join((title, artist, str(year or ""), genre)))[0])


def create_items(albums, loose, tags, dates):
    """(albums, loose songs), from what sdcollection.group_albums returned. tags: {path: FileTags}, dates: {path: when
    it got to this disk}."""

    genres = get_spellings(file_tags.genre for file_tags in tags.values())
    album_items = []
    song_items = []

    for folder_path, file_paths in albums:
        file_paths = sorted(file_paths)
        album_tags = [tags.get(file_path) or NO_TAGS for file_path in file_paths]
        titles = {file_tags.album for file_tags in album_tags if file_tags.album}
        title = _most_common(file_tags.album for file_tags in album_tags) or os.path.basename(folder_path)

        if len(titles) > 1:
            # "Title (CD 1)" and "Title (CD 2)"
            title = DISC_IN_TITLE_PATTERN.sub("", title).strip() or title

        album_items.append(_create_item(
            file_paths, folder_path, title, *get_album_artist(album_tags), album_tags, dates, genres, False))

    for file_path in loose:
        file_tags = tags.get(file_path) or NO_TAGS
        title = get_song_title(file_path, file_tags.artist)

        if file_tags.artist and " - " in title:
            # "A - Title" and "A, B - Title", when the tag says "A; B"
            start, _separator, rest = title.partition(" - ")
            words = set(re.findall(r"\w+", start.casefold()))

            if words and words.issubset(re.findall(r"\w+", file_tags.artist.casefold())):
                title = rest.strip() or title

        song_items.append(_create_item(
            (file_path,), os.path.dirname(file_path), title, file_tags.artist, False, [file_tags], dates, genres, True))

    return album_items, song_items


def create_folder_album(folder_path, file_paths, tags):
    """The album a folder is, when everything inside it is that album, in one folder or in one for each disc. None for a
    bit of everything, a folder of albums, one of the discs, or songs whose tags don't say it. As create_items."""

    albums, loose = group_albums({path: (tags.get(path) or NO_TAGS).album for path in file_paths})

    if loose or len(albums) != 1 or albums[0][0] != folder_path.rstrip("\\/"):
        return None

    return create_items(albums, loose, tags, {})[0][0]


def find_items(items, text):
    """Those with all the words, wherever they are, without case or accents."""

    words = fold(text)[0].split()
    return [item for item in items if all(word in item.search_text for word in words)] if words else items


def _by_artist(item):
    # Compilations at the end, and before them those whose artist isn't known
    return item.is_compilation, not item.sort_name, item.sort_name, item.year or 0, item.title.casefold()


def _by_year(item):
    return -(item.year or 0), item.is_compilation, item.sort_name, item.title.casefold()


def arrange_items(items, grouping, is_flat=False):
    """The sections of the page, in order. By artist and by date there's only one, without a name: their letters and
    their months only tell where you are (get_mark). is_flat: the results of a search, in the same order without
    sections."""

    if grouping == RECENT:
        return [Section(None, sorted(items, key=lambda item: (-item.added_at, item.title.casefold())))]

    if grouping == YEARS:
        items = sorted(items, key=_by_year)
    else:
        items = sorted(items, key=_by_artist)

    if is_flat or grouping == ARTISTS:
        return [Section(None, items)]

    sections = {}

    if grouping == YEARS:
        # By decades: year by year there would be more gaps than covers
        for item in items:
            sections.setdefault(item.year // 10 * 10 if item.year else None, []).append(item)

        return [Section(name, found) for name, found in sections.items()]

    counts = Counter(item.genre for item in items)
    small = {genre for genre, count in counts.items() if count < MIN_GENRE_ITEMS or not genre}

    if len(small) == 1 and "" not in small:
        small = set()  # one small genre keeps its name

    for genre, _count in sorted(counts.items(), key=lambda found: (-found[1], found[0].casefold())):
        if genre not in small:
            sections[genre] = []

    for item in items:
        sections.setdefault(None if item.genre in small else item.genre, []).append(item)

    return [Section(name, found) for name, found in sections.items()]
