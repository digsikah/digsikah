# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The songs of a record: telling them from the covers and other files that come with it, reading their quality from the
file, and which one speaks for the whole record."""

import re

from typing import NamedTuple

from pynicotine.sdsources import quality_rank
from pynicotine.sdsources import split_path
from pynicotine.shares import FileTypes
from pynicotine.slskmessages import FileAttributes

# "01 - 07 - ", "3. " or, with the number of the disc, "1-14. ". Not "7 " alone, which can be the title ("7 Rings")
TRACK_NUMBERS_PATTERN = re.compile(r"^(?:(?:\d{1,2}-)?\d{1,3}(?:\.|\s*-)\s+)+")

MAX_OTHER_FORMATS = 2  # of a folder without songs, after its main one


def is_song(file_path):
    """False for the covers, logs and playlists that come with a record."""
    return file_path.rpartition(".")[2].lower() in FileTypes.AUDIO


def count_songs(file_paths):
    return sum(is_song(file_path) for file_path in file_paths)


def count_folder_songs(file_paths):
    """The songs of a whole folder or, when it has none (a series, a book, a program), its files."""

    file_paths = list(file_paths)
    return count_songs(file_paths) or len(file_paths)


def get_song_title(file_path):
    """"Album\\01 - 07 - Boy on a String.flac" → "Boy on a String"."""

    basename = file_path.replace("\\", "/").rpartition("/")[2]
    title, _dot, _extension = basename.rpartition(".")
    return TRACK_NUMBERS_PATTERN.sub("", title) or basename


def has_quality(attributes):
    return attributes is not None and bool(attributes.bitrate or (attributes.bit_depth and attributes.sample_rate))


def read_quality(file_path):
    """The attributes of a song on the disk, from its header. None if it can't be read."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        tag = TinyTag.get(file_path, tags=False, duration=True, image=False, check_magic_bytes=False)

        attributes = FileAttributes(
            bitrate=int(tag.bitrate + 0.5) if tag.bitrate else None,
            length=int(tag.duration) if tag.duration else None,
            vbr=int(tag.is_vbr),
            sample_rate=int(tag.samplerate) if tag.samplerate else None,
            bit_depth=int(tag.bitdepth) if tag.is_lossless and tag.bitdepth else None)

    except Exception:  # pylint: disable=broad-except
        # A cut or odd file: its quality stays unknown, nothing else depends on it
        return None

    return attributes if has_quality(attributes) else None


class AlbumQuality(NamedTuple):
    """What a whole record says of its quality. It's only given when that of every song of its main format is known:
    one MP3 known to be 320 says nothing about the other sixteen."""

    name: str                       # the song that speaks for the record
    attributes: FileAttributes | None  # the quality that all its songs have
    others: list[str]               # the other formats ("FLAC")
    num_known: int = 0              # songs of the main format with a known quality…
    num_songs: int = 0              # …out of these
    known_attributes: FileAttributes | None = None  # the best quality known, also when it isn't that of all of them
    mixed: dict[tuple, int] | None = None  # get_quality_key(): songs, when all are known and they aren't the same


def get_quality_key(attributes):
    """What tells two qualities apart: (bit depth, sample rate) or (None, bitrate, is VBR). The bitrate of a lossless
    file says nothing, as each song has its own."""

    if attributes.bit_depth and attributes.sample_rate:
        return attributes.bit_depth, attributes.sample_rate

    return None, attributes.bitrate, bool(attributes.vbr)


def note_song(formats, name, attributes):
    """Counts a song in formats, {extension: [songs, {quality key: songs}, rank, name, attributes]}, where the last
    three are those of the best one."""

    extension = name.rpartition(".")[2].lower()
    rank = quality_rank(extension, attributes)
    entry = formats.get(extension)

    if entry is None:
        entry = formats[extension] = [0, {}, rank, name, attributes]

    elif rank > entry[2]:
        entry[2:] = rank, name, attributes

    entry[0] += 1

    if has_quality(attributes):
        key = get_quality_key(attributes)
        entry[1][key] = entry[1].get(key, 0) + 1


def summarize_songs(formats):
    """The AlbumQuality of what note_song() counted."""

    # The first format in alphabetical order wins a tie, so the row doesn't change with the order of the files
    (_extension, entry), *others = sorted(formats.items(), key=lambda item: (-item[1][0], item[0]))
    num_songs, counts, _rank, name, attributes = entry
    num_known = sum(counts.values())
    is_known = num_known == num_songs
    return AlbumQuality(
        name, attributes if is_known and len(counts) == 1 else None,
        [extension.upper() for extension, _entry in others], num_known, num_songs, attributes,
        counts if is_known and len(counts) > 1 else None)


def get_album_quality(files):
    """The quality of an album from its (name, attributes): that of the format with most songs. Other files don't count,
    unless there are no songs."""

    formats = {}

    for name, attributes in files:
        if is_song(name):
            note_song(formats, name, attributes)

    return summarize_songs(formats) if formats else _summarize_files(files)


def _summarize_files(files):
    """The formats of a folder without songs, the one with most files first: "EPUB · PDF". The covers and the notes that
    come with a book or a program only count when there's nothing else."""

    formats = {}

    for name, attributes in files:
        formats.setdefault(split_path(name)[2], []).append((name, attributes))

    main_formats = [
        extension for extension in formats
        if extension and extension not in FileTypes.IMAGE and extension not in FileTypes.TEXT] or list(formats)
    main_format, *others = sorted(main_formats, key=lambda extension: (-len(formats[extension]), extension))
    name, attributes = formats[main_format][0]
    return AlbumQuality(
        name, attributes, [extension.upper() for extension in others if extension][:MAX_OTHER_FORMATS])
