# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The songs of a record: telling them from the covers and other files that come with it, reading their quality from the
file, and which one speaks for the whole record."""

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


def get_album_quality(files):
    """Which song speaks for an album, from its (name, attributes): the best one of the format with most songs. Returns
    its name, its attributes and the other formats ("FLAC"). Pictures don't count, unless there's nothing else."""

    formats = {}

    for name, attributes in files:
        if is_song(name):
            formats.setdefault(name.rpartition(".")[2].lower(), []).append((name, attributes))

    if not formats:
        name, attributes = files[0]
        return name, attributes, []

    # The first format wins a tie, so the row doesn't change with the order of the files
    (extension, songs), *others = sorted(formats.items(), key=lambda item: (-len(item[1]), item[0]))
    name, attributes = max(songs, key=lambda song: quality_rank(extension, song[1]))
    return name, attributes, [other_extension.upper() for other_extension, _songs in others]
