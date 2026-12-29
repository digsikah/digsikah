# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""You already have it and better quality in search results.

What you have = your shares (all of them, also locked and invisible) and the downloads that finished. A result is
yours when a file with the same title has the same length (2 seconds either way) or, without lengths, the same
size. If yours is worse (e.g. MP3 and the result is FLAC), it's "better quality"."""

import os
import re

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.transfers import TransferStatus

OWNED = "owned"
BETTER = "better"

LOSSLESS_EXTENSIONS = {"flac", "wav", "aif", "aiff", "aifc", "ape", "wv", "alac", "dsf", "dff"}
TRACK_NUMBER_PATTERN = re.compile(r"^\s*(?:(?:cd|disc)?\s*\d{1,2}[\s.\-_]+)?\d{1,3}\s*[\s.\-_)]+\s*")
NOT_WORD_PATTERN = re.compile(r"[\W_]+")
MAX_LENGTH_DIFFERENCE = 2


def normalize_title(basename):
    """"03 - The Flower Called Nowhere.flac" → "the flower called nowhere"."""

    title, _dot, _extension = basename.rpartition(".")
    title = TRACK_NUMBER_PATTERN.sub("", title or basename)
    return NOT_WORD_PATTERN.sub(" ", title.lower()).strip()


# ALAC lives in .m4a, like AAC: only its bitrate tells them apart. AAC never goes past 512 kbps
ALAC_MIN_BITRATE = 600


def is_lossless(basename, bitrate=None):
    """FLAC, WAV, AIFF, ALAC... An .m4a only counts if its bitrate says it's ALAC."""

    _name, dot, extension = basename.rpartition(".")
    extension = extension.lower() if dot else ""

    if extension in LOSSLESS_EXTENSIONS:
        return True

    return extension == "m4a" and (bitrate or 0) >= ALAC_MIN_BITRATE


def get_quality_rank(basename, bitrate=None, bit_depth=None, sample_rate=None):
    """Bigger is better: lossless over lossy, then bits and kHz, or kbps."""

    if is_lossless(basename, bitrate):
        return 100000 + (bit_depth or 16) * 1000 + (sample_rate or 44100) // 1000

    return bitrate or 0


class OwnedFiles:
    __slots__ = ("_titles", "_dirty")

    def __init__(self):

        self._titles = {}
        self._dirty = True

        for event_name in ("shares-ready", "souldigger-download-finished"):
            events.connect(event_name, self._mark_dirty)

    def _mark_dirty(self, *_args):
        self._dirty = True

    def _add(self, basename, size, length, rank, path=None):

        title = normalize_title(basename)

        if title:
            self._titles.setdefault(title, []).append((size, length, rank, path))

    def _rebuild(self):

        self._titles = {}
        self._dirty = False

        if core.shares is not None:
            for destination in ("public_files", "buddy_files", "trusted_files"):
                share_db = core.shares.share_dbs.get(destination)

                if share_db is None:
                    continue

                for real_path in share_db:
                    size, quality, duration = (list(share_db[real_path]) + [None] * 4)[1:4]
                    bitrate = sample_rate = bit_depth = None

                    if quality:
                        bitrate, _vbr, sample_rate, bit_depth = quality

                    basename = os.path.basename(real_path)
                    self._add(basename, size, duration, get_quality_rank(basename, bitrate, bit_depth, sample_rate),
                              real_path)

        if core.downloads is not None:
            for transfer in core.downloads.transfers.values():
                if transfer.status != TransferStatus.FINISHED:
                    continue

                basename = transfer.virtual_path.rpartition("\\")[2]
                attributes = transfer.file_attributes
                length = bitrate = sample_rate = bit_depth = None

                if attributes is not None:
                    length = attributes.length
                    bitrate = attributes.bitrate
                    sample_rate = attributes.sample_rate
                    bit_depth = attributes.bit_depth

                self._add(basename, transfer.size, length,
                          get_quality_rank(basename, bitrate, bit_depth, sample_rate))

    @staticmethod
    def _is_same_song(size, length, my_size, my_length):

        if length and my_length:
            return abs(length - my_length) <= MAX_LENGTH_DIFFERENCE

        return size == my_size

    def find_folder_file(self, files):
        """One of your shared files from the folder of yours that has more of these, or None: to go to your copy.
        files: [(basename, size, attributes)]."""

        folders = {}
        titles = self.get_titles()

        for basename, size, attributes in files:
            length = getattr(attributes, "length", None)
            paths = {os.path.dirname(path): path
                     for my_size, my_length, _rank, path in titles.get(normalize_title(basename), ())
                     if path and self._is_same_song(size, length, my_size, my_length)}

            for folder_path, path in paths.items():
                folders.setdefault(folder_path, []).append(path)

        return max(folders.values(), key=len)[0] if folders else None

    def find_copy(self, basename, size, attributes=None):
        """Your best copy of a song, in your shared folders. None if you don't share it: a download has no path here."""

        length = getattr(attributes, "length", None)
        mine = self.get_titles().get(normalize_title(basename), ())
        copies = [(rank, path) for my_size, my_length, rank, path in mine
                  if path and self._is_same_song(size, length, my_size, my_length)]

        return max(copies, key=lambda copy: copy[0])[1] if copies else None

    def describe_owned(self, basename, size, attributes=None):
        """The words of the mark of a song you have: "you have it", with the format of yours if it's another one."""

        extension = basename.rpartition(".")[2].lower()
        path = self.find_copy(basename, size, attributes)
        my_extension = os.path.splitext(path)[1][1:].lower() if path else ""

        if not my_extension or my_extension == extension:
            return _("you have it")

        return _("you have it, in %s") % my_extension.upper()

    def get_missing_files(self, item):
        """The files of a record or folder of someone that you don't have, if you have some of the others: what
        downloading it asks for. None: the whole folder. item: with its "files", and "audio_files" if they were told
        apart; the ones of a folder of Browse aren't, and there it's always the folder."""

        if item.get("is_owned"):
            return None

        files = item.get("audio_files")

        if not files:
            files = [file_data for file_data in item["files"] if file_data.path] if files is not None else []

        missing = [file_data for file_data in files if self.check(
            file_data.path.rpartition("\\")[2], file_data.size, file_data.attributes) != OWNED]
        return missing if 0 < len(missing) < len(files) else None

    def get_titles(self):
        """What you have now, for check() in a thread: there it can't be read again from the database."""

        if self._dirty:
            self._rebuild()

        return self._titles

    def check(self, basename, size, attributes=None, titles=None):
        """OWNED, BETTER or None. titles: from get_titles(), for many files or in a thread."""

        if titles is None:
            titles = self.get_titles()

        mine = titles.get(normalize_title(basename))

        if not mine:
            return None

        length = bitrate = sample_rate = bit_depth = None

        if attributes is not None:
            length = attributes.length
            bitrate = attributes.bitrate
            sample_rate = attributes.sample_rate
            bit_depth = attributes.bit_depth

        rank = get_quality_rank(basename, bitrate, bit_depth, sample_rate)
        best_rank = None

        for my_size, my_length, my_rank, _path in mine:
            if self._is_same_song(size, length, my_size, my_length) and (best_rank is None or my_rank > best_rank):
                best_rank = my_rank

        if best_rank is None:
            return None

        return BETTER if rank > best_rank else OWNED
