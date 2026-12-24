# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the tags of the uploaded or downloaded files say, counted for Statistics and for your profile."""

import os
import re

from collections import Counter
from typing import NamedTuple

from pynicotine.sdtastes import COMPILATION_WORD_PATTERN
from pynicotine.sdtastes import LEADING_YEAR_PATTERN
from pynicotine.sdtastes import is_artist_name
from pynicotine.shares import FileTypes

# "Artist feat. Someone", "Artist (ft. Someone)": a song of the artist's album
GUEST_PATTERN = re.compile(r"\s+[\[(]?(?:feat|ft|featuring)\b.*$", re.IGNORECASE)


class FileTags(NamedTuple):
    genre: "str | None" = None
    artist: "str | None" = None
    album: "str | None" = None
    album_artist: "str | None" = None


class AlbumCount(NamedTuple):
    title: str
    artist: str  # "" for a compilation, or when the tags don't say it
    is_compilation: bool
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
        titles, files, people, sizes = albums.setdefault(
            (file_tags.album.casefold(), owner), (Counter(), {}, set(), []))
        titles[file_tags.album] += 1
        files[local_path] = file_tags  # Once each: a song many people took doesn't make the album its artist's
        people.add(row["username"])
        sizes.append(row["size"] or 0)

    found = [
        AlbumCount(titles.most_common(1)[0][0], *get_album_artist(list(files.values())), len(sizes), sum(sizes),
                   sorted(people))
        for titles, files, people, sizes in albums.values()
    ]

    return sorted(found, key=lambda album: (
        -len(album.usernames) if by_people else -album.num_files, -album.num_bytes, album.title))


def format_percent(count, total):
    """"<1 %" for something that is there but rounds to nothing, never "0 %"."""

    percent = round(100 * count / total) if total else 0
    return "<1 %" if count and not percent else f"{percent} %"
