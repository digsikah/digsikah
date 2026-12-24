# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The quality of a song as the history keeps it: only the numbers, so it can be written in any language later.
"16/44100" (bits and Hz), "320" (kbps) or "245v" (kbps, variable)."""

from pynicotine.slskmessages import FileAttributes


def pack_quality(attributes):
    """None if nobody said the quality (a picture, or a client that doesn't send it)."""

    if attributes is None:
        return None

    if attributes.bit_depth and attributes.sample_rate:
        return f"{attributes.bit_depth}/{attributes.sample_rate}"

    if attributes.bitrate:
        return f"{attributes.bitrate}v" if attributes.vbr else str(attributes.bitrate)

    return None


def unpack_quality(text):
    """The attributes back, or None if there's nothing we understand."""

    try:
        if "/" in (text or ""):
            bit_depth, sample_rate = (int(number) for number in text.split("/"))
            return FileAttributes(bit_depth=bit_depth, sample_rate=sample_rate)

        return FileAttributes(bitrate=int(text.rstrip("v")), vbr=int(text.endswith("v"))) if text else None

    except ValueError:
        return None


def get_shared_file(share_dbs, real_path):
    """(virtual path, FileAttributes) of one of your files, as they were when your folders were scanned, or None."""

    for destination in ("public_files", "buddy_files", "trusted_files"):
        share_db = share_dbs.get(destination)

        if share_db is None or real_path not in share_db:
            continue

        virtual_path, _size, quality, length = (list(share_db[real_path]) + [None] * 4)[:4]
        bitrate, is_vbr, sample_rate, bit_depth = quality or (None,) * 4
        return virtual_path, FileAttributes(
            bitrate=bitrate, length=length, vbr=is_vbr, sample_rate=sample_rate, bit_depth=bit_depth)

    return None


def get_shared_quality(share_dbs, real_path):

    shared_file = get_shared_file(share_dbs, real_path)
    return pack_quality(shared_file[1]) if shared_file is not None else None
