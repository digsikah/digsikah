# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The songs of a record: telling them from the covers and other files that come with it, reading their quality from the
file, and which one speaks for the whole record."""

from typing import NamedTuple

from pynicotine.sdsources import quality_rank
from pynicotine.shares import FileTypes
from pynicotine.slskmessages import FileAttributes


def is_song(file_path):
    """False for the covers, logs and playlists that come with a record."""
    return file_path.rpartition(".")[2].lower() in FileTypes.AUDIO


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
    """What a whole record says of its quality. "attributes" are only given when every song of its main format has
    them: one MP3 known to be 320 says nothing about the other sixteen."""

    name: str                       # the song that speaks for the record
    attributes: FileAttributes | None
    others: list[str]               # the other formats ("FLAC")
    num_known: int = 0              # songs of the main format with a known quality…
    num_songs: int = 0              # …out of these
    known_attributes: FileAttributes | None = None  # the best quality known, also when it isn't that of all of them


def note_song(formats, name, attributes):
    """Counts a song in formats, {extension: [songs, songs with a known quality, rank, name, attributes]}, where the
    last three are those of the best one."""

    extension = name.rpartition(".")[2].lower()
    rank = quality_rank(extension, attributes)
    entry = formats.get(extension)

    if entry is None:
        entry = formats[extension] = [0, 0, rank, name, attributes]

    elif rank > entry[2]:
        entry[2:] = rank, name, attributes

    entry[0] += 1
    entry[1] += has_quality(attributes)


def summarize_songs(formats):
    """The AlbumQuality of what note_song() counted."""

    # The first format in alphabetical order wins a tie, so the row doesn't change with the order of the files
    (_extension, entry), *others = sorted(formats.items(), key=lambda item: (-item[1][0], item[0]))
    num_songs, num_known, _rank, name, attributes = entry
    return AlbumQuality(
        name, attributes if num_known == num_songs else None, [extension.upper() for extension, _entry in others],
        num_known, num_songs, attributes)


def get_album_quality(files):
    """The quality of an album from its (name, attributes): that of the best song of the format with most songs, if
    they're all known. Pictures don't count, unless there's nothing else."""

    formats = {}

    for name, attributes in files:
        if is_song(name):
            note_song(formats, name, attributes)

    if not formats:
        name, attributes = files[0]
        return AlbumQuality(name, attributes, [])

    return summarize_songs(formats)
