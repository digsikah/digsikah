# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the tags of the uploaded or downloaded files say, counted for Statistics and for your profile."""

import os

from collections import Counter
from typing import NamedTuple

from pynicotine.sdtastes import LEADING_YEAR_PATTERN
from pynicotine.sdtastes import is_artist_name
from pynicotine.shares import FileTypes


class FileTags(NamedTuple):
    genre: "str | None" = None
    artist: "str | None" = None
    album: "str | None" = None
    album_artist: "str | None" = None


class AlbumCount(NamedTuple):
    title: str
    artist: str  # "" for a compilation
    num_files: int
    num_bytes: int
    usernames: list


def is_audio_file(file_path):
    """Covers, playlists and logs have no tags: they aren't songs without an artist or a genre."""
    return os.path.splitext(file_path)[1].lstrip(".").lower() in FileTypes.AUDIO


def read_file_tags(file_path):
    """The tags as they are written, all None when the file has none or can't be read."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel
    from pynicotine.utils import encode_path  # pylint: disable=import-outside-toplevel

    try:
        tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)

    except Exception:  # pylint: disable=broad-except
        return FileTags()

    genre = (tag.genre or "").strip()

    if genre and genre == genre.lower():
        # As written in the tag ("UK Garage"); only a genre all in lower case gets capitals
        genre = " ".join(word[:1].upper() + word[1:] for word in genre.split())

    artist = next((value.strip() for value in (tag.artist, tag.albumartist)
                   if is_artist_name((value or "").strip())), None)
    album = LEADING_YEAR_PATTERN.sub("", (tag.album or "").strip()).strip()

    return FileTags(genre or None, artist, album or None, (tag.albumartist or "").strip() or None)


def count_spellings(names):
    """How many of each name, "Rock" and "rock" together under the most usual spelling. None isn't counted."""

    counts = Counter()
    spellings = {}

    for name, count in Counter(name for name in names if name).most_common():
        counts[spellings.setdefault(name.casefold(), name)] += count

    return counts


def count_albums(rows, tags, by_people):
    """Albums from the album tag (a folder name is never an album), most downloaded first: by how many people took
    something from them, or by how many of their files you have. A compilation is one album, not one per artist."""

    albums = {}

    for row in rows:
        local_path = row["local_path"]
        file_tags = tags[local_path]

        if not file_tags.album:
            continue

        # Two albums can have the same title: the album artist tells them apart, or else the folder
        owner = (file_tags.album_artist or "").casefold() or os.path.dirname(local_path)
        titles, artists, people, sizes = albums.setdefault(
            (file_tags.album.casefold(), owner), (Counter(), Counter(), set(), []))
        titles[file_tags.album] += 1
        artists[file_tags.artist or ""] += 1
        people.add(row["username"])
        sizes.append(row["size"] or 0)

    found = []

    for titles, artists, people, sizes in albums.values():
        artist, num_artist_files = artists.most_common(1)[0]

        if num_artist_files * 2 <= len(sizes):
            artist = ""

        found.append(AlbumCount(titles.most_common(1)[0][0], artist, len(sizes), sum(sizes), sorted(people)))

    return sorted(found, key=lambda album: (
        -len(album.usernames) if by_people else -album.num_files, -album.num_bytes, album.title))


def format_percent(count, total):
    """"<1 %" for something that is there but rounds to nothing, never "0 %"."""

    percent = round(100 * count / total) if total else 0
    return "<1 %" if count and not percent else f"{percent} %"
