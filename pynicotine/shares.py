# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2016 Mutnick <muhing@yahoo.com>
# SPDX-FileCopyrightText: 2009-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2009 daelstorm <daelstorm@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import gc
import multiprocessing
import os
import pickle
import re
import sys
import time

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from mmap import ACCESS_READ, mmap
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from os import (
    DirEntry,
    SEEK_END,
    SEEK_SET,
    stat_result
)
from stat import FILE_ATTRIBUTE_HIDDEN
from struct import Struct
from threading import Thread
from types import SimpleNamespace
from typing import Literal, NoReturn, TypeAlias

from pynicotine import rename_process
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import StopEventPropagation, events
from pynicotine.external.tinytag import TinyTag, UnsupportedFormatError
from pynicotine.logfacility import log
from pynicotine.sddb import normalize_path
from pynicotine.sddb import path_is_inside
from pynicotine.sdembed import COPY_SUFFIX
from pynicotine.slskmessages import (
    FolderContentsRequest,
    FolderContentsResponse,
    GetUserStats,
    Login,
    ServerDisconnect,
    SharedFileListRequest,
    SharedFileListResponse,
    SharedFoldersFiles,
    UserStats,
    pack_file_info,
    pack_uint32
)
from pynicotine.utils import (
    TRANSLATE_PUNCTUATION,
    UINT32_LIMIT,
    encode_path,
    humanize
)

AudioQuality: TypeAlias = tuple[int | None, int, int | None, int | None]  # (bitrate, is_vbr, samplerate, bitdepth)
FileInfo: TypeAlias = list[str | int | AudioQuality | None]               # [virtual_file_path, size, quality, duration]


class FileTypes:
    ARCHIVE = {
        "7z", "br", "bz2", "gz", "iso", "lz", "lzma", "rar", "tar", "tbz", "tbz2", "tgz", "xz", "zip", "zst"
    }
    AUDIO = {
        "aac", "ac3", "afc", "aifc", "aif", "aiff", "ape", "au", "bwav", "bwf", "dff", "dsd", "dsf", "dts", "flac",
        "gbs", "gym", "it", "m4a", "m4b", "mid", "midi", "mka", "mod", "mp1", "mp2", "mp3", "mp+", "mpc", "nsf", "nsfe",
        "ofr", "ofs", "oga", "ogg", "opus", "psf", "psf1", "psf2", "s3m", "sid", "spc", "spx", "ssf", "tak", "tta",
        "wav", "vgm", "vgz", "wma", "vqf", "wv", "xm"
    }
    EXECUTABLE = {
        "apk", "appimage", "bat", "deb", "dmg", "flatpak", "exe", "jar", "msi", "pkg", "rpm", "sh"
    }
    IMAGE = {
        "apng", "avif", "bmp", "gif", "heic", "heif", "ico", "jfif", "jp2", "jpg", "jpe", "jpeg", "jxl", "png", "psd",
        "raw", "svg", "svgz", "tif", "tiff", "webp"
    }
    DOCUMENT = {
        "doc", "docx", "epub", "mobi", "odp", "ods", "odt", "opf", "oxps", "pdf", "ppt", "pptx", "rtf", "xls", "xlsx",
        "xps"
    }
    TEXT = {
        "cue", "csv", "htm", "html", "m3u", "m3u8", "md5", "log", "lrc", "md", "mks", "nfo", "ps", "rst", "sfv",
        "sha1", "sha256", "srt", "txt"
    }
    VIDEO = {
        "3gp", "amv", "asf", "avi", "f4v", "flv", "m2ts", "m2v", "m4p", "m4v", "mov", "mp4", "mpe", "mpeg", "mpg",
        "mkv", "mts", "ogv", "ts", "vob", "webm", "wmv"
    }


# Files that may be personal if someone shares a folder by mistake (ID scans, bills, work).
# Books (epub, mobi) are left out: sharing them is normal on Soulseek.
PERSONAL_DOCUMENTS = frozenset({
    "csv", "doc", "docx", "odp", "ods", "odt", "oxps", "pdf", "ppt", "pptx", "rtf", "xls", "xlsx", "xps"
})


def count_personal_documents(folder_path, max_entries=20000):
    """How many personal-looking documents a folder has, looking at no more than max_entries
    entries so a huge folder doesn't freeze the window. Hidden files and folders are skipped,
    as when scanning."""

    num_documents = 0
    num_entries = 0
    folder_paths = [folder_path]

    while folder_paths and num_entries < max_entries:
        try:
            with os.scandir(folder_paths.pop()) as entries:
                for entry in entries:
                    num_entries += 1

                    if entry.name.startswith(".") or num_entries > max_entries:
                        continue

                    if entry.is_dir(follow_symlinks=False):
                        folder_paths.append(entry.path)

                    elif entry.name.rpartition(".")[2].lower() in PERSONAL_DOCUMENTS:
                        num_documents += 1

        except OSError:
            continue

    return num_documents


def get_share_filters():
    """The share filters of the settings, plus personal documents if you don't share them."""

    share_filters = list(config.sections["transfers"]["share_filters"])

    if not config.sections["souldigger"].get("share_documents", True):
        share_filters += [f"*.{extension}" for extension in sorted(PERSONAL_DOCUMENTS)]

    return share_filters


# Digsikah: locked files that live in a folder that also has unlocked files are
# sent to strangers in a sibling folder with this suffix. Other clients
# (e.g. Nicotine+) only show one copy of a folder path, and would otherwise hide
# the locked files of mixed folders.
LOCKED_FOLDER_SUFFIX = " [locked]"

# Locked files ("buddy" database) are shown to everyone as private folders, and invisible files ("trusted" database) are
# never shown to people without access. These replace the "reveal" options of Nicotine+.
REVEAL_LOCKED_FILES = True
REVEAL_INVISIBLE_FILES = False

# At most this part of what you share, counted in bytes, can be locked (any degree).
# It only stops new locks.
LOCK_LIMIT = 0.5

# Permission level of the scanner -> mode of the database (pynicotine.sddb.PathMode)
PATH_MODES = {
    "public": "public",
    "buddy": "locked",
    "trusted": "invisible"
}


def is_folder_available(folder_path: str) -> bool:
    """False if a shared folder can't be read now, such as one in an unplugged disk. It can take a while with a network
    drive, so never in the main thread."""

    try:
        with os.scandir(encode_path(folder_path, prefix=False)):
            return True

    except NotADirectoryError:
        return True

    except OSError:
        return False


class PermissionLevel(StrEnum):
    PUBLIC = "public"
    BUDDY = "buddy"
    TRUSTED = "trusted"
    BANNED = "banned"


class ScannerState(StrEnum):
    INITIALIZED = "initialized"
    SUCCESS = "success"


class KnownEntry:
    """A file or folder that can't be read now, as the last scan saw it. Used like an entry of os.scandir()."""

    __slots__ = ("name", "_is_dir", "_file_stat")

    def __init__(self, basename: str, is_dir: bool, size: int = 0, mtime: float = 0):

        self.name = basename.encode("utf-8", "replace")
        self._is_dir = is_dir
        self._file_stat = SimpleNamespace(st_size=size, st_mtime=mtime, st_file_attributes=0)

    def is_dir(self) -> bool:
        return self._is_dir

    def stat(self):
        return self._file_stat


@dataclass(slots=True, eq=False)
class ScannerUnavailableFolders:
    folder_paths: list[str]


@dataclass(slots=True, eq=False)
class ScannerLogMessage:
    msg: str
    msg_args: dict | None = None


class RestrictedUnpickler(pickle.Unpickler):
    """Don't allow code execution from pickles."""

    def find_class(self, module: str, name: str) -> NoReturn:
        # Forbid all globals
        raise pickle.UnpicklingError(f"global '{module}.{name}' is forbidden")


class DatabaseError(Exception):
    pass


class DatabaseVersionError(DatabaseError):
    pass


class Database:
    """Custom key-value database format for Nicotine+ shares."""

    __slots__ = ("_value_offsets", "_file_handle", "_file_offset", "_overwrite")

    FILE_SIGNATURE = b"DBN+"
    VERSION = 3
    LENGTH_DATA_SIZE = 8
    PACK_LENGTHS = Struct("!II").pack
    UNPACK_LENGTHS = Struct("!II").unpack_from
    PICKLE_PROTOCOL = min(pickle.HIGHEST_PROTOCOL, 5)  # Use version 5 when available

    def __init__(self, file_path: bytes, overwrite: bool = True):

        folder_path = os.path.dirname(file_path)
        mode = "ab+" if overwrite else "rb"

        if not os.path.exists(folder_path):
            os.makedirs(folder_path)

        if overwrite and os.path.exists(file_path):
            os.remove(file_path)

        self._value_offsets = self._load_value_offsets(file_path, mode)

        if overwrite:
            self._file_handle = open(file_path, mode)  # pylint: disable=consider-using-with
        else:
            with open(file_path, mode) as file_handle:
                self._file_handle = mmap(file_handle.fileno(), length=0, access=ACCESS_READ)

        self._file_offset = self._file_handle.seek(0, SEEK_END)
        self._overwrite = overwrite

    def _parse_content(self, content: memoryview, total_size: int) -> dict[str, int]:

        value_offsets: dict[str, int] = {}
        file_signature_length = len(self.FILE_SIGNATURE)

        if content[:file_signature_length] != self.FILE_SIGNATURE:
            raise DatabaseError("Not a database file")

        if content[file_signature_length:file_signature_length + 1][0] != self.VERSION:
            raise DatabaseVersionError("Incompatible version")

        current_offset = (file_signature_length + 1)

        while current_offset < total_size:
            key_offset = (current_offset + self.LENGTH_DATA_SIZE)
            key_length, value_length = self.UNPACK_LENGTHS(content[current_offset:key_offset])
            value_offset = (key_offset + key_length)
            key = content[key_offset:value_offset].tobytes().decode("utf-8")

            value_offsets[key] = value_offset
            current_offset = (value_offset + value_length)

        return value_offsets

    def _load_value_offsets(self, file_path: bytes, mode: Literal["ab+", "rb"]) -> dict[str, int]:

        value_offsets: dict[str, int] = {}

        with open(file_path, mode) as file_handle:  # pylint: disable=unspecified-encoding
            file_size = os.fstat(file_handle.fileno()).st_size

            if not file_size:
                file_handle.write(self.FILE_SIGNATURE)
                file_handle.write(bytes([self.VERSION]))
                return value_offsets

            file_handle.seek(0)

            with mmap(file_handle.fileno(), length=0, access=ACCESS_READ) as content:
                value_offsets = self._parse_content(memoryview(content), file_size)

        return value_offsets

    def __contains__(self, key: str):
        return key in self._value_offsets

    def __iter__(self):
        yield from self._value_offsets

    def __len__(self):
        return len(self._value_offsets)

    def __getitem__(self, key: str) -> object:

        value_offset = self._value_offsets[key]

        self._file_handle.seek(value_offset, SEEK_SET)
        return RestrictedUnpickler(self._file_handle).load()

    def __setitem__(self, key: str, value):

        encoded_key = key.encode("utf-8")
        pickled_value = pickle.dumps(value, protocol=self.PICKLE_PROTOCOL)

        key_length = len(encoded_key)
        length_data = self.PACK_LENGTHS(key_length, len(pickled_value))
        item_data = (length_data + encoded_key + pickled_value)

        self._file_handle.write(item_data)

        self._value_offsets[key] = self._file_offset + self.LENGTH_DATA_SIZE + key_length
        self._file_offset += len(item_data)

    def get(self, key: str, default=None) -> object:

        if key in self._value_offsets:
            return self[key]

        return default

    def update(self, obj) -> None:
        for key, value in obj.items():
            self[key] = value

    def close(self) -> None:

        if self._overwrite:
            self._file_handle.flush()
            os.fsync(self._file_handle.fileno())

        self._file_handle.close()


class Scanner:
    """Separate process responsible for building shares.

    It handles scanning of folders and files, as well as building
    databases and writing them to disk.
    """

    __slots__ = ("writer", "share_groups", "share_dbs", "share_db_paths", "init",
                 "rescan", "rebuild", "reveal_buddy_shares", "reveal_trusted_shares",
                 "files", "streams", "mtimes", "word_index", "processed_share_names",
                 "processed_share_paths", "current_file_index", "current_folder_count",
                 "lowercase_paths", "share_filters", "file_filter_regex", "folder_filter_regex",
                 "num_previous_folders", "path_levels", "casefold_paths", "keep_unavailable",
                 "unavailable_folders", "known_files", "known_folders", "is_metadata_unread")

    # Added to the name of the new databases until the scan ends: if it's stopped halfway, the previous ones are whole
    NEW_FILE_SUFFIX = ".new"

    def __init__(self, writer, share_groups, share_db_paths: dict[str, str], init: bool = False, rescan: bool = True,
                 rebuild: bool = False, reveal_buddy_shares: bool = False, reveal_trusted_shares: bool = False,
                 num_previous_folders: int = 0, share_filters=None, path_levels=None, casefold_paths=False,
                 keep_unavailable: bool = True):

        self.writer = writer
        self.share_groups = share_groups
        self.share_dbs: dict[str, Database] = {}
        self.share_db_paths = share_db_paths
        self.init = init
        self.rescan = rescan
        self.rebuild = rebuild
        self.reveal_buddy_shares = reveal_buddy_shares
        self.reveal_trusted_shares = reveal_trusted_shares
        self.num_previous_folders = num_previous_folders
        self.share_filters = share_filters
        # path_levels come from the rules of the database, already normalized.
        # On Windows, paths are compared without case (casefold_paths).
        self.casefold_paths = casefold_paths
        self.path_levels = {
            normalize_path(path, casefold_paths): level for path, level in (path_levels or {}).items()
            if level in {PermissionLevel.PUBLIC, PermissionLevel.BUDDY, PermissionLevel.TRUSTED}
        }
        # Shared folders that can't be read now (an unplugged disk, a network drive): what the last scan knew of them
        # stays shared, with the locks of now. Without this, one missing disk would stop every scan, also those that
        # lock something, or its files would disappear
        self.keep_unavailable = keep_unavailable
        self.unavailable_folders: list[str] = []
        self.known_files: dict[str, tuple[FileInfo, float]] = {}  # {path: (file info, modification time)}
        self.known_folders: dict[str, dict[str, bool]] = {}       # {folder path: {name inside: is it a folder?}}
        self.is_metadata_unread = False                           # the disk failed while reading the last file
        self.files = {}
        self.streams = {}
        self.mtimes = {}
        self.lowercase_paths = defaultdict(dict)
        self.word_index = defaultdict(list)
        self.processed_share_names = set()
        self.processed_share_paths = set()
        self.current_file_index = 0
        self.current_folder_count = 0
        self.file_filter_regex = None
        self.folder_filter_regex = None

    def run(self) -> None:

        try:
            rename_process(b"nicotine-scan")

            if self.init:
                try:
                    self.create_compressed_shares()
                    self.create_file_path_index()

                    # Attempt to load remaining dbs
                    Shares.load_shares(self.share_dbs, self.share_db_paths, destinations={"words", "lowercase_paths"})

                except DatabaseVersionError:
                    # Database version mismatch, rebuild
                    self.rescan = self.rebuild = True

                except Exception:
                    # Failed to load shares, rescan
                    self.rescan = True

                finally:
                    Shares.close_shares(self.share_dbs)

                self.writer.send(ScannerState.INITIALIZED)

            if self.rescan:
                self.writer.send(
                    ScannerLogMessage(
                        ngettext(
                            "%(num)s folder found previously, %(action)s…",
                            "%(num)s folders found previously, %(action)s…",
                            self.num_previous_folders
                        ),
                        {
                            "num": self.num_previous_folders,
                            "action": _("rebuilding shares") if self.rebuild else _("rescanning shares")
                        }
                    )
                )
                self.load_filters()

                for folder_path, _permission_level in self.get_root_folders():
                    if self.keep_unavailable and not is_folder_available(folder_path):
                        self.keep_known(folder_path, is_root=True)

                # Scan shares
                for permission_level in (
                    PermissionLevel.PUBLIC,
                    PermissionLevel.BUDDY,
                    PermissionLevel.TRUSTED
                ):
                    self.rescan_dirs(permission_level)

                self.set_shares(word_index=self.word_index, lowercase_paths=self.lowercase_paths)
                self.word_index.clear()
                self.lowercase_paths.clear()
                self.known_files.clear()
                self.known_folders.clear()
                self.replace_databases()

                self.create_compressed_shares()
                self.create_file_path_index()

                self.writer.send(
                    ScannerLogMessage(
                        ngettext(
                            "Rescan complete: %(num)s folder found",
                            "Rescan complete: %(num)s folders found",
                            self.current_folder_count
                        ),
                        {"num": humanize(self.current_folder_count)}
                    )
                )

                self.writer.send(ScannerUnavailableFolders(self.unavailable_folders))

            self.writer.send(ScannerState.SUCCESS)

        except Exception:
            from traceback import format_exc

            self.writer.send(
                ScannerLogMessage(
                    _("Serious error occurred while rescanning shares. If this problem persists, "
                      "delete %(dir)s/*.dbn and try again. If that doesn't help, please file a bug "
                      "report with this stack trace included: %(trace)s"), {
                        "dir": os.path.dirname(next(iter(self.share_db_paths.values()))),
                        "trace": "\n" + format_exc()
                    }
                )
            )

        finally:
            Shares.close_shares(self.share_dbs)
            self.writer.close()

    def load_filters(self) -> None:

        if not self.share_filters:
            return

        file_filters = []
        folder_filters = []

        for sfilter in sorted(self.share_filters):
            escaped_filter = re.escape(sfilter).replace("\\*", ".*")

            if escaped_filter.endswith(("\\", "\\.*")):
                folder_filters.append(escaped_filter)
                continue

            file_filters.append(escaped_filter)

        if file_filters:
            self.file_filter_regex = re.compile("(\\\\(" + "|".join(file_filters) + ")$)", flags=re.IGNORECASE)

        if folder_filters:
            self.folder_filter_regex = re.compile("(\\\\(" + "|".join(folder_filters) + ")$)", flags=re.IGNORECASE)

    def create_compressed_shares_message(self, permission_level: PermissionLevel) -> None:
        """Create a message that will later contain a compressed list of our
        shares."""

        public_streams = self.share_dbs["public_streams"]
        buddy_streams = self.share_dbs["buddy_streams"]
        trusted_streams = self.share_dbs["trusted_streams"]

        if permission_level == PermissionLevel.PUBLIC and not self.reveal_buddy_shares:
            buddy_streams = None

        if permission_level in {PermissionLevel.PUBLIC, PermissionLevel.BUDDY} and not self.reveal_trusted_shares:
            trusted_streams = None

        compressed_shares = SharedFileListResponse(
            public_shares=public_streams, buddy_shares=buddy_streams, trusted_shares=trusted_streams,
            permission_level=permission_level
        )
        compressed_shares.pack()
        compressed_shares.public_shares = compressed_shares.buddy_shares = compressed_shares.trusted_shares = None

        self.writer.send(compressed_shares)

    def create_compressed_shares(self) -> None:

        destinations = {"public_streams", "buddy_streams", "trusted_streams"}
        Shares.load_shares(self.share_dbs, self.share_db_paths, destinations=destinations)

        for permission_level in (PermissionLevel.PUBLIC, PermissionLevel.BUDDY, PermissionLevel.TRUSTED):
            self.create_compressed_shares_message(permission_level)

        self.num_previous_folders = sum(len(self.share_dbs[destination]) for destination in destinations)
        Shares.close_shares(self.share_dbs)

    def create_file_path_index(self) -> None:

        Shares.load_shares(
            self.share_dbs, self.share_db_paths, destinations={"public_files", "buddy_files", "trusted_files"}
        )

        file_path_index = (
            *self.share_dbs["public_files"],
            *self.share_dbs["buddy_files"],
            *self.share_dbs["trusted_files"]
        )
        self.writer.send(file_path_index)

        Shares.close_shares(self.share_dbs)

    def real2virtual(self, real_path: str):

        real_path = real_path.replace("/", "\\")

        for shared_folder_paths in self.share_groups:
            for virtual_name, folder_path, *_unused in shared_folder_paths:
                folder_path = folder_path.replace("/", "\\")

                if real_path == folder_path:
                    return virtual_name

                # Use rstrip to remove trailing separator from root folders
                folder_path = folder_path.rstrip("\\") + "\\"

                if real_path.startswith(folder_path):
                    real_path_no_prefix = real_path[len(folder_path):]
                    virtual_path = f"{virtual_name}\\{real_path_no_prefix}"
                    return virtual_path

        raise ValueError(f"Cannot find virtual path for {real_path}")

    def set_shares(self, permission_level=None, files=None, streams=None, mtimes=None, word_index=None,
                   lowercase_paths=None) -> None:

        for source, destination in (
            (files, "files"),
            (streams, "streams"),
            (mtimes, "mtimes"),
            (word_index, "words"),
            (lowercase_paths, "lowercase_paths")
        ):
            if source is None:
                continue

            if destination not in {"words", "lowercase_paths"}:
                destination = f"{permission_level}_{destination}"

            share_db = None

            try:
                share_db_path = self.share_db_paths[destination]
                share_db = Shares.create_db_file(share_db_path + self.NEW_FILE_SUFFIX)
                share_db.update(source)

            finally:
                if share_db is not None:
                    share_db.close()

    def replace_databases(self) -> None:
        """The scan has ended: the new databases take the place of the previous ones."""

        indexes = ("words", "lowercase_paths")

        # Delete previous word index and lowercase path databases. This ensures that we don't
        # end up with inconsistent data in case the scanner process is terminated. A rescan
        # will also be attempted on startup due to the missing databases.
        for destination in indexes:
            Shares.remove_db_file(self.share_db_paths[destination])

        for destination in (*(name for name in self.share_db_paths if name not in indexes), *indexes):
            share_db_path = self.share_db_paths[destination]
            os.replace(encode_path(share_db_path + self.NEW_FILE_SUFFIX), encode_path(share_db_path))

    # Folders that can't be read now #

    def keep_known(self, folder_path: str, is_root: bool = False) -> None:
        """From now on, what's inside this folder comes from the last scan instead of the disk."""

        if is_root and folder_path not in self.unavailable_folders:
            self.unavailable_folders.append(folder_path)
            self.writer.send(
                ScannerLogMessage(
                    _("Shared folder %s isn't available now. What was in it is still in your shares."),
                    (folder_path,)
                )
            )

        self.known_folders.setdefault(folder_path, {})
        path_start = os.path.join(folder_path, "")

        # A file can have changed level since then, so it's looked for in all of them
        for permission_level in (PermissionLevel.PUBLIC, PermissionLevel.BUDDY, PermissionLevel.TRUSTED):
            databases = {}

            try:
                for name in ("files", "mtimes"):
                    db_path = self.share_db_paths[f"{permission_level}_{name}"]
                    databases[name] = Database(encode_path(db_path), overwrite=False)

                for path in databases["files"]:
                    if path.startswith(path_start):
                        self.add_known_file(folder_path, path[len(path_start):], path,
                                            databases["files"][path], databases["mtimes"].get(path, 0))

            except (OSError, ValueError, DatabaseError, pickle.UnpicklingError):
                # Nothing is known of this level
                continue

            finally:
                Shares.close_shares(databases)

    def add_known_file(self, folder_path: str, inner_path: str, path: str, file_data, mtime: float) -> None:

        *folder_names, basename = inner_path.split(os.sep)

        for folder_name in folder_names:
            self.known_folders.setdefault(folder_path, {})[folder_name] = True
            folder_path = os.path.join(folder_path, folder_name)

        self.known_folders.setdefault(folder_path, {})[basename] = False
        self.known_files[path] = (file_data, mtime)

    def keep_unreadable(self, folder_path: str, root_path: str, error: OSError) -> bool:
        """A folder couldn't be read: True if what the last scan knew of it has to be used."""

        if not self.keep_unavailable:
            return False

        if folder_path in self.known_folders:
            return True

        if not is_folder_available(root_path):
            # The disk went away during the scan
            self.keep_known(root_path, is_root=True)

        elif not isinstance(error, PermissionError) and os.path.isdir(encode_path(folder_path, prefix=False)):
            # It's there, so it wasn't deleted: a network drive that failed for a moment
            self.keep_known(folder_path)

        return folder_path in self.known_folders

    def get_entries(self, folder_path: str, root_path: str):
        """What's directly inside a folder."""

        if folder_path not in self.known_folders:
            try:
                with os.scandir(encode_path(folder_path, prefix=False)) as entries:
                    yield from entries

                return

            except OSError as error:
                if not self.keep_unreadable(folder_path, root_path, error):
                    raise

        for basename, is_dir in self.known_folders[folder_path].items():
            yield KnownEntry(basename, is_dir)

    def get_file_stat(self, entry, path: str, folder_path: str, root_path: str):

        try:
            return entry.stat()

        except OSError as error:
            if path not in self.known_files and not (
                    self.keep_unreadable(folder_path, root_path, error) and path in self.known_files):
                raise

            return KnownEntry("", is_dir=False).stat()

    def rescan_dirs(self, permission_level: PermissionLevel) -> None:

        shared_public_folders, shared_buddy_folders, shared_trusted_folders = self.share_groups

        if permission_level == PermissionLevel.TRUSTED:
            shared_folder_paths = sorted(shared_trusted_folders)

        elif permission_level == PermissionLevel.BUDDY:
            shared_folder_paths = sorted(shared_buddy_folders)

        else:
            shared_folder_paths = sorted(shared_public_folders)

        try:
            Shares.load_shares(
                self.share_dbs, self.share_db_paths,
                destinations={f"{permission_level}_files", f"{permission_level}_mtimes"})

        except Exception:
            # No previous share databases, create them later
            pass

        old_files = self.share_dbs.get(f"{permission_level}_files")
        old_mtimes = self.share_dbs.get(f"{permission_level}_mtimes")

        for virtual_name, folder_path, *_unused in shared_folder_paths:
            if virtual_name in self.processed_share_names:
                # No duplicate names
                continue

            if folder_path in self.processed_share_paths:
                # No duplicate folder paths
                continue

            self.scan_shared_folder(folder_path, old_mtimes, old_files, permission_level, permission_level)

            self.processed_share_names.add(virtual_name)
            self.processed_share_paths.add(folder_path)

        # Files and folders locked (or unlocked) to this permission level inside
        # shared folders that belong to another permission level
        for start_path, root_path, root_level, recursive in self.get_locked_scan_paths(permission_level):
            self.scan_shared_folder(
                start_path, old_mtimes, old_files, permission_level, root_level,
                root_path=root_path, recursive=recursive
            )

        # Save data to databases
        Shares.close_shares(self.share_dbs)
        self.set_shares(permission_level, files=self.files, streams=self.streams, mtimes=self.mtimes)

        for dictionary in (self.files, self.streams, self.mtimes):
            dictionary.clear()

        gc.collect()

    @classmethod
    def is_hidden(cls, entry: DirEntry[bytes]) -> bool:
        """Stop sharing any hidden folders/files, and the copy of a song whose tags are being changed."""

        if entry.name.endswith(COPY_SUFFIX.encode()):
            return True

        if sys.platform == "win32":
            return bool(entry.stat().st_file_attributes & FILE_ATTRIBUTE_HIDDEN)

        return False

    def get_root_folders(self):
        """Yield (folder path, permission level) for every shared root folder."""

        for permission_level, shared_folder_paths in zip(
            (PermissionLevel.PUBLIC, PermissionLevel.BUDDY, PermissionLevel.TRUSTED), self.share_groups
        ):
            for _virtual_name, folder_path, *_unused in shared_folder_paths:
                yield folder_path, permission_level

    def get_locked_scan_paths(self, permission_level):
        """Return folders to scan for files locked to a permission level that live
        inside a shared folder of another permission level."""

        if not self.path_levels:
            return []

        folder_starts = []
        file_parent_starts = []

        for path, level in sorted(self.path_levels.items()):
            if level != permission_level:
                continue

            for root_path, root_level in self.get_root_folders():
                normalized_root_path = normalize_path(root_path, self.casefold_paths)

                if path == normalized_root_path or not path_is_inside(path, normalized_root_path, self.casefold_paths):
                    continue

                if root_level == permission_level:
                    # Already scanned as part of its root folder
                    break

                real_path = self.get_real_case_path(root_path, path[len(normalized_root_path):])

                if real_path is None:
                    # The locked file or folder doesn't exist anymore
                    break

                if real_path in self.known_folders or (
                        real_path not in self.known_files and os.path.isdir(real_path)):
                    folder_starts.append((real_path, root_path, root_level, True))
                else:
                    file_parent_starts.append((os.path.dirname(real_path), root_path, root_level, False))
                break

        # Recursive folder scans go first, since a folder that was already scanned is skipped later
        return folder_starts + file_parent_starts

    def get_real_case_path(self, root_path, normalized_suffix):
        """Rules are stored without case on Windows. Find the real name of each
        part of the path, so that virtual paths keep their case."""

        if not self.casefold_paths:
            return os.path.join(root_path, normalized_suffix.lstrip(os.sep))

        real_path = root_path

        for part in normalized_suffix.replace("/", "\\").split("\\"):
            if not part:
                continue

            try:
                names = [entry.name.decode("utf-8", "replace") for entry in self.get_entries(real_path, root_path)]

            except OSError:
                return None

            for name in names:
                if name.casefold() == part:
                    real_path = os.path.join(real_path, name)
                    break
            else:
                return None

        return real_path

    def get_path_level(self, path, root_path, root_level):
        """Return the permission level of a path, using the closest locked
        parent folder, or the permission level of the shared root folder."""

        if not self.path_levels:
            return root_level

        path = normalize_path(path, self.casefold_paths)
        root_path = normalize_path(root_path, self.casefold_paths)

        while True:
            if path == root_path:
                return root_level

            level = self.path_levels.get(path)

            if level is not None:
                return level

            parent_path = os.path.dirname(path)

            if parent_path == path:
                return root_level

            path = parent_path

    def scan_shared_folder(self, shared_folder_path: str, old_mtimes, old_files, permission_level=None,
                           root_level=None, root_path=None, recursive=True) -> None:
        """Scan a shared folder for all subfolders, files and their metadata.

        Only files that end up in permission_level are added. Files can have a
        different permission level than their shared root folder (root_level)
        when they, or one of their parent folders, are locked.
        """

        if root_path is None:
            root_path = shared_folder_path

        folder_paths = [shared_folder_path]

        while folder_paths:
            folder_path = folder_paths.pop()
            virtual_folder_path = self.real2virtual(folder_path)

            if virtual_folder_path in self.streams:
                # Sharing a folder twice, no go
                continue

            folder_level = self.get_path_level(folder_path, root_path, root_level)
            has_locked_paths = bool(self.path_levels)

            # Skip root folder when applying filters
            if (self.folder_filter_regex and folder_path != shared_folder_path
                    and self.folder_filter_regex.search(f"\\{virtual_folder_path}\\") is not None):
                continue

            self.writer.send(self.current_folder_count)

            file_list = []
            virtual_folder_path_lower = virtual_folder_path.lower()
            virtual_folder_words = virtual_folder_path_lower.translate(TRANSLATE_PUNCTUATION).split()

            try:
                for entry in self.get_entries(folder_path, root_path):
                    if self.is_hidden(entry):
                        continue

                    basename = basename_escaped = entry.name.decode("utf-8", "replace")

                    if "\\" in basename:
                        # Substitute backslashes with backslash sentinels in basenames. This is necessary
                        # due to the Soulseek network using backslashes as path separators, conflicting
                        # with non-Windows systems where backslashes are valid (but uncommon) file name
                        # characters. We restore the original backslash later when a user downloads the file.
                        basename_escaped = basename.replace("\\", Shares.BACKSLASH_SENTINEL)

                    path = os.path.join(folder_path, basename)

                    if entry.is_dir():
                        if recursive:
                            folder_paths.append(path)
                        continue

                    if has_locked_paths:
                        file_level = self.path_levels.get(normalize_path(path, self.casefold_paths), folder_level)

                        if file_level != permission_level:
                            # File belongs to another permission level
                            continue

                    try:
                        if path in self.files:
                            # Two files with slightly different names, but utf-8 decoded paths become
                            # identical. Only process one of the files to prevent corrupting the file index.
                            continue

                        virtual_file_path = f"{virtual_folder_path}\\{basename_escaped}"

                        if (self.file_filter_regex
                                and self.file_filter_regex.search("\\" + virtual_file_path) is not None):
                            continue

                        file_stat = self.get_file_stat(entry, path, folder_path, root_path)
                        self.mtimes[path] = file_mtime = file_stat.st_mtime
                        known_file = self.known_files.get(path)

                        if known_file is not None:
                            # It can't be read now. With its old time, so that it's read again if it has changed
                            file_data, self.mtimes[path] = known_file
                            full_path_file_data = file_data[:]
                            full_path_file_data[0] = virtual_file_path

                        elif (not self.rebuild and old_mtimes and old_files
                                and file_mtime == old_mtimes.get(path) and path in old_files):
                            full_path_file_data = old_files[path]
                            full_path_file_data[0] = virtual_file_path  # Virtual name might have changed
                        else:
                            full_path_file_data = self.get_file_info(virtual_file_path, path, file_stat)

                            if self.is_metadata_unread:
                                # The next scan tries it again, even if the file is the same
                                self.mtimes[path] = 0

                        basename_file_data = full_path_file_data[:]
                        basename_file_data[0] = basename_escaped
                        file_list.append(basename_file_data)

                        file_index = self.current_file_index
                        basename_escaped_lower = basename_escaped.lower()

                        for k in set(
                            virtual_folder_words + basename_escaped_lower.translate(TRANSLATE_PUNCTUATION).split()
                        ):
                            self.word_index[k].append(file_index)

                        self.files[path] = full_path_file_data
                        self.lowercase_paths[virtual_folder_path_lower][basename_escaped_lower] = file_index

                        self.current_file_index += 1

                    except OSError as error:
                        self.writer.send(
                            ScannerLogMessage(
                                _("Error while scanning file %(path)s: %(error)s"),
                                {"path": path, "error": error}
                            )
                        )

            except OSError as error:
                self.writer.send(
                    ScannerLogMessage(
                        _("Error while scanning folder %(path)s: %(error)s"),
                        {"path": folder_path, "error": error}
                    )
                )

            if not file_list and folder_level != permission_level:
                # Folder has no files for this permission level
                continue

            self.streams[virtual_folder_path] = self.get_folder_stream(file_list)
            self.current_folder_count += 1

    def get_audio_tag(self, file_path: str):

        return TinyTag.get(
            encode_path(file_path), tags=False, duration=True, image=False,
            check_magic_bytes=False
        )

    def get_file_info(self, virtual_file_path: str, file_path: str, file_stat: stat_result) -> FileInfo:
        """Get file metadata."""

        tag = None
        quality = None
        duration = None
        size = file_stat.st_size
        self.is_metadata_unread = False

        # We skip metadata scanning of files without meaningful content
        if size > 128:
            try:
                tag = self.get_audio_tag(file_path)

            except UnsupportedFormatError:
                pass

            except Exception as error:
                self.is_metadata_unread = isinstance(error, OSError)
                self.writer.send(
                    ScannerLogMessage(
                        _("Error while scanning metadata for file %(path)s: %(error)s"),
                        {"path": file_path, "error": error}
                    )
                )

        if tag is not None:
            bitrate = tag.bitrate
            samplerate = tag.samplerate
            bitdepth = tag.bitdepth if tag.is_lossless else None
            duration = tag.duration

            if bitrate is not None:
                bitrate = int(bitrate + 0.5)  # Round the value with minimal performance loss

                if not UINT32_LIMIT > bitrate > 0:
                    bitrate = None

            if samplerate is not None:
                samplerate = int(samplerate)

                if not UINT32_LIMIT > samplerate > 0:
                    samplerate = None

            if bitdepth is not None:
                bitdepth = int(bitdepth)

                if not UINT32_LIMIT > bitdepth > 0:
                    bitdepth = None

            if duration is not None:
                duration = int(duration)

                if not UINT32_LIMIT > duration >= 0:
                    duration = None

            quality = (bitrate, int(tag.is_vbr), samplerate, bitdepth)

        return [virtual_file_path, size, quality, duration]

    @staticmethod
    def get_folder_stream(file_list: list[FileInfo]) -> bytes:
        """Pack all files and metadata in folder."""

        stream = bytearray()
        stream += pack_uint32(len(file_list))

        for fileinfo in file_list:
            stream += pack_file_info(fileinfo)

        return bytes(stream)


class Shares:
    __slots__ = ("share_dbs", "initialized", "compressed_shares", "share_db_paths",
                 "file_path_index", "num_file_path_indexes", "_scanner_process", "_scanner_reader",
                 "_rescan_daily_timer_id", "_requested_share_times", "last_scan_error", "_granted_files_cache",
                 "_granted_list_cache", "unavailable_shares")

    # How long the answer for someone with access to locked files is kept, so that asking again and again
    # doesn't go through all the locked files every time
    GRANTED_CACHE_TIME = 10

    BACKSLASH_SENTINEL = "@@BACKSLASH@@"

    def __init__(self):

        self.share_dbs = {}
        self.initialized = False
        self.unavailable_shares = []  # [(virtual name, folder path)] that can't be read now, such as an unplugged disk
        self.last_scan_error = ""  # why the last rescan failed, shown in Shared folders
        self.compressed_shares = {
            PermissionLevel.PUBLIC: SharedFileListResponse(permission_level=PermissionLevel.PUBLIC),
            PermissionLevel.BUDDY: SharedFileListResponse(permission_level=PermissionLevel.BUDDY),
            PermissionLevel.TRUSTED: SharedFileListResponse(permission_level=PermissionLevel.TRUSTED),
            PermissionLevel.BANNED: SharedFileListResponse(permission_level=PermissionLevel.BANNED)
        }
        self.share_db_paths = {
            "words": os.path.join(config.data_folder_path, "words.dbn"),
            "lowercase_paths": os.path.join(config.data_folder_path, "lowercasepaths.dbn"),
            "public_files": os.path.join(config.data_folder_path, "publicfiles.dbn"),
            "public_mtimes": os.path.join(config.data_folder_path, "publicmtimes.dbn"),
            "public_streams": os.path.join(config.data_folder_path, "publicstreams.dbn"),
            "buddy_files": os.path.join(config.data_folder_path, "buddyfiles.dbn"),
            "buddy_mtimes": os.path.join(config.data_folder_path, "buddymtimes.dbn"),
            "buddy_streams": os.path.join(config.data_folder_path, "buddystreams.dbn"),
            "trusted_files": os.path.join(config.data_folder_path, "trustedfiles.dbn"),
            "trusted_mtimes": os.path.join(config.data_folder_path, "trustedmtimes.dbn"),
            "trusted_streams": os.path.join(config.data_folder_path, "trustedstreams.dbn")
        }
        self.file_path_index = ()
        self.num_file_path_indexes = 0  # which one it is: id() can be the same for the next one

        self._scanner_process = None
        self._scanner_reader = None
        self._rescan_daily_timer_id = None
        self._requested_share_times = {}
        self._granted_files_cache = {}
        self._granted_list_cache = {}

        for event_name, callback in (
            ("folder-contents-request", self._folder_contents_request),
            ("quit", self._quit),
            ("server-disconnect", self._server_disconnect),
            ("server-login", self._server_login),
            ("shared-file-list-request", self._shared_file_list_request),
            ("shares-ready", self._shares_ready),
            ("start", self._start)
        ):
            events.connect(event_name, callback)

    def _start(self) -> None:

        if core.cli_rescanning:
            # CLI rescan is performed elsewhere
            return

        rescan_startup = (config.sections["transfers"]["rescanonstartup"]
                          and not config.need_config())

        self.convert_shares()
        self._move_locked_paths_to_database()
        self._move_buddy_shares_to_database()
        self._share_downloads_by_default()
        self.rescan_shares(init=True, rescan=rescan_startup)

    DOWNLOADS_SHARE_NAME = "Downloads"

    def _share_downloads_by_default(self) -> None:
        """What you download is shared, unless you say no.
        Done once: if you take the folder out of your shares, it stays out."""

        transfers_config = config.sections["transfers"]

        if transfers_config["sd_share_downloads_done"]:
            return

        transfers_config["sd_share_downloads_done"] = True
        self.set_share_downloads(transfers_config["sd_share_downloads"])

    def is_download_folder_shared(self) -> bool:

        download_folder_path = os.path.normpath(os.path.expandvars(config.sections["transfers"]["downloaddir"]))
        return any(os.path.normpath(os.path.expandvars(folder_path)) == download_folder_path
                   for shares in self.get_shared_folders() for _virtual_name, folder_path, *_unused in shares)

    def set_download_folder(self, folder_path: str) -> None:
        """With "Share what you download", the new folder is shared too. The one before stays shared if there is
        something in it: it's your music, or what is still on its way there."""

        transfers_config = config.sections["transfers"]
        is_sharing_downloads = transfers_config["sd_share_downloads"]

        if is_sharing_downloads and self.is_empty_folder(os.path.expandvars(transfers_config["downloaddir"])):
            self.set_share_downloads(False)

        transfers_config["downloaddir"] = folder_path

        if is_sharing_downloads:
            self.set_share_downloads(True)

    @staticmethod
    def is_empty_folder(folder_path: str) -> bool:
        """Without any file in it, or deleted. One that can't be read, as when its disk isn't plugged in, may have
        some."""

        if not os.path.exists(encode_path(folder_path)):
            return os.path.isdir(encode_path(os.path.dirname(os.path.normpath(folder_path))))

        errors = []
        has_files = any(file_names for _path, _folder_names, file_names in os.walk(
            encode_path(folder_path), onerror=errors.append))

        return not has_files and not errors

    def set_share_downloads(self, enabled: bool) -> None:
        """The switch "Share what you download". A folder that you chose to share yourself stays shared without it, even
        if your downloads go there."""

        transfers_config = config.sections["transfers"]
        transfers_config["sd_share_downloads"] = enabled
        download_folder_path = transfers_config["downloaddir"]

        if enabled:
            if not self.is_download_folder_shared():
                try:
                    os.makedirs(encode_path(os.path.expandvars(download_folder_path)), exist_ok=True)

                except OSError as error:
                    log.add_debug("Cannot create the download folder %s: %s", (download_folder_path, error))

                self.add_share(os.path.expandvars(download_folder_path), virtual_name=self.DOWNLOADS_SHARE_NAME)
            return

        normalized_path = os.path.normpath(os.path.expandvars(download_folder_path))

        for share in list(transfers_config["shared"]):
            if (os.path.normpath(os.path.expandvars(share[1])) == normalized_path
                    and re.fullmatch(rf"{self.DOWNLOADS_SHARE_NAME}\d*", share[0])):
                transfers_config["shared"].remove(share)

    def _quit(self) -> None:

        self.stop_scanner()
        self.close_shares(self.share_dbs)
        self.initialized = False

    def _server_login(self, msg: Login) -> None:
        if msg.success:
            self.send_num_shared_folders_files()

    def _server_disconnect(self, _msg: ServerDisconnect) -> None:
        self._requested_share_times.clear()

    # Shares-related Actions #

    @classmethod
    def create_db_file(cls, db_path: str) -> Database:
        cls.remove_db_file(db_path)
        return Database(encode_path(db_path))

    @staticmethod
    def remove_db_file(db_path: str) -> None:

        db_path_encoded = encode_path(db_path)

        if os.path.isfile(db_path_encoded):
            os.remove(db_path_encoded)

        elif os.path.isdir(db_path_encoded):
            import shutil
            shutil.rmtree(db_path_encoded)

    def get_lowercase_path_index(self, virtual_path: str):

        lowercase_paths = core.shares.share_dbs.get("lowercase_paths", {})
        index = None

        for path in (virtual_path, *self._get_joined_virtual_paths(virtual_path, is_lowercase=True)):
            virtual_folder_path, _separator, basename = path.rpartition("\\")

            if virtual_folder_path in lowercase_paths:
                index = lowercase_paths[virtual_folder_path].get(basename)

            if index is not None:
                break

        return index

    def virtual2real(self, virtual_path: str, revert_backslash: bool = False, is_lowercase_path: bool = False) -> str:

        real_path = self._virtual2real(virtual_path, revert_backslash, is_lowercase_path)

        if LOCKED_FOLDER_SUFFIX not in virtual_path or os.path.exists(real_path):
            return real_path

        # Path inside a virtual "[locked]" sibling folder (see LOCKED_FOLDER_SUFFIX)
        folder_path, separator, basename = virtual_path.rpartition("\\")

        if not folder_path.endswith(LOCKED_FOLDER_SUFFIX):
            return real_path

        unlocked_virtual_path = folder_path[:-len(LOCKED_FOLDER_SUFFIX)] + separator + basename
        return self._virtual2real(unlocked_virtual_path, revert_backslash, is_lowercase_path)

    def _virtual2real(self, virtual_path: str, revert_backslash: bool = False, is_lowercase_path: bool = False) -> str:

        if is_lowercase_path:
            real_path_index = self.get_lowercase_path_index(virtual_path)

            if real_path_index is not None:
                # Mangled path from a Soulseek NS client (all lowercase)
                return self.file_path_index[real_path_index]

        real_paths = [
            real_path for path in (virtual_path, *self._get_joined_virtual_paths(virtual_path))
            if (real_path := self._get_path_in_share(path, revert_backslash)) is not None
        ]

        if len(real_paths) > 1:
            # Folders with the same name, one inside another
            return next((path for path in real_paths if os.path.exists(encode_path(path))), real_paths[0])

        return real_paths[0] if real_paths else "__INVALID_SHARE__" + virtual_path

    def _get_path_in_share(self, virtual_path: str, revert_backslash: bool) -> str | None:

        for shares in self.get_shared_folders():
            for virtual_name, folder_path, *_unused in shares:
                if virtual_path == virtual_name:
                    return folder_path

                if virtual_path.startswith(virtual_name + "\\"):
                    real_path = folder_path.rstrip(os.sep) + virtual_path[len(virtual_name):].replace("\\", os.sep)

                    if revert_backslash and self.BACKSLASH_SENTINEL in virtual_path:
                        # Real path contains non-separator backslashes. Revert backslash substitutions.
                        real_path = real_path.replace(self.BACKSLASH_SENTINEL, "\\")

                    return real_path

        return None

    def convert_shares(self) -> None:

        def _convert_share(shared_folder):
            if isinstance(shared_folder, tuple):
                virtual, shared_folder, *_unused = shared_folder
                virtual = str(virtual)
                shared_folder = str(shared_folder)
            else:
                # Convert fs-based shared to virtual shared (pre-1.4.0)
                virtual = str(shared_folder).replace("/", "_").replace("\\", "_").strip("_")
                log.add("Renaming shared folder '%s' to '%s'. A rescan of your share is required.",
                        (shared_folder, virtual))

            # Remove slashes from share name to avoid path conflicts
            virtual = virtual.replace("/", "_").replace("\\", "_")

            if shared_folder:
                shared_folder = os.path.normpath(shared_folder)

            return virtual, shared_folder

        config.sections["transfers"]["shared"] = [_convert_share(x)
                                                  for x in config.sections["transfers"]["shared"]]
        config.sections["transfers"]["buddyshared"] = [_convert_share(x)
                                                       for x in config.sections["transfers"]["buddyshared"]]

        # Remove old share databases (pre-3.3.0)
        for destination in (
            "wordindex", "fileindex", "files", "mtimes", "streams",
            "buddywordindex", "buddyfileindex", "buddyfiles", "buddymtimes", "buddystreams"
        ):
            file_path = os.path.join(config.data_folder_path, f"{destination}.db")

            try:
                self.remove_db_file(file_path)

            except OSError as error:
                log.add_debug("Failed to remove old share database %s: %s", (file_path, error))

    @classmethod
    def load_shares(cls, share_dbs, share_db_paths, destinations=None) -> None:

        exception = None

        for destination, db_path in share_db_paths.items():
            if destinations and destination not in destinations:
                continue

            try:
                share_dbs[destination] = Database(encode_path(db_path), overwrite=False)

            except Exception as error:
                exception = error
                cls.remove_db_file(db_path)

        if exception:
            cls.close_shares(share_dbs)
            raise exception

    # Access: who can download what #

    @staticmethod
    def _get_database():
        """Digsikah's database, or None if it's not available."""

        if core.souldigger is not None and core.souldigger.db is not None and core.souldigger.db.is_open:
            return core.souldigger.db

        return None

    def get_scan_levels(self) -> dict[str, str]:
        """{path: permission level} of the lock rules, for the scanner. When the
        program only rescans (--rescan), the database is opened just for this:
        without the rules, locked files would end up public."""

        database = self._get_database()

        if database is not None:
            return database.get_scan_levels()

        from pynicotine.sddb import DATABASE_FILE_NAME, SCAN_LEVELS, SouldiggerDatabase
        file_path = os.path.join(config.data_folder_path, DATABASE_FILE_NAME)

        if not os.path.isfile(encode_path(file_path)):
            if not config.sections["souldigger"]["database_made"]:
                return {}

            # The rules were lost, and Digsikah hasn't opened since: better every folder locked than none
            return {
                normalize_path(folder_path, sys.platform == "win32"): SCAN_LEVELS["locked"]
                for shares in self.get_shared_folders() for _virtual_name, folder_path, *_unused in shares}

        database = SouldiggerDatabase(file_path)

        try:
            database.open()
            return database.get_scan_levels()

        finally:
            database.close()

    def _move_locked_paths_to_database(self) -> None:
        """The first prototype saved locks in the config file. Move them to the database."""

        locked_paths = config.sections["transfers"].get("locked_paths")
        database = self._get_database()

        if not locked_paths or database is None:
            return

        from pynicotine.sdimport import convert_friend_folders, parse_user_rows

        # "Only Buddies" / "Only Trusted" locks give access to the "Friends" / "Trusted" group, as when the data is
        # imported from Nicotine+
        group_keys = {PermissionLevel.BUDDY: "buddies", PermissionLevel.TRUSTED: "trusted"}
        buddies = parse_user_rows(config.sections["server"]["userlist"])

        with database.transaction():
            friend_entries = []

            for real_path, level in locked_paths.items():
                mode = PATH_MODES.get(level)

                if mode is None or database.get_path_mode(real_path) is not None:
                    continue

                if level in group_keys:
                    friend_entries.append((group_keys[level], real_path, mode))
                else:
                    database.set_path_mode(real_path, mode)

            convert_friend_folders(database, friend_entries, buddies)

        config.sections["transfers"]["locked_paths"] = {}
        config.write_configuration()

    def _move_buddy_shares_to_database(self) -> None:
        """Shared folders "for buddies" / "for trusted buddies" of Nicotine+ become normal shared folders with a lock
        rule and access for the "Friends" / "Trusted" group."""

        transfers = config.sections["transfers"]
        database = self._get_database()

        if database is None or not (transfers["buddyshared"] or transfers["trustedshared"]):
            return

        from pynicotine.sddb import PathMode
        from pynicotine.sdimport import convert_friend_folders, parse_user_rows

        mode = PathMode.LOCKED if transfers["reveal_buddy_shares"] else PathMode.INVISIBLE
        buddies = parse_user_rows(config.sections["server"]["userlist"])
        entries = []

        for key, list_name in (("buddies", "buddyshared"), ("trusted", "trustedshared")):
            for share in transfers[list_name]:
                entries.append((key, share[1], mode))

                if share not in transfers["shared"]:
                    transfers["shared"].append(share)

            transfers[list_name] = []

        with database.transaction():
            convert_friend_folders(database, entries, buddies)

        config.write_configuration()

    def get_granted_paths(self, username: str) -> list[str]:
        """Normalized paths this person has access to. Empty for nearly everyone."""

        database = self._get_database()

        if database is None or not username:
            return []

        return database.get_granted_paths(
            username, include_groups=config.sections["souldigger"]["requests_accept_groups"])

    def path_is_granted(self, real_path: str, granted_paths: list[str]) -> bool:

        if not granted_paths:
            return False

        database = self._get_database()

        if database is None:
            return False

        normalized_path = database.normalize_path(real_path)
        return any(database.is_inside(normalized_path, granted_path) for granted_path in granted_paths)

    def file_is_shared(self, username: str, virtual_path: str, real_path: str):

        log.add_transfer("Checking if file is shared: %s with real path %s",
                         (virtual_path, real_path))

        public_shared_files = self.share_dbs.get("public_files")
        file_is_shared = False
        size = None

        if not real_path.startswith("__INVALID_SHARE__"):
            if public_shared_files is not None and real_path in public_shared_files:
                file_is_shared = True
                _file_name, size, *_unused = public_shared_files[real_path]

            else:
                # Locked or invisible: only with access
                for destination in ("buddy_files", "trusted_files"):
                    shared_files = self.share_dbs.get(destination)

                    if shared_files is None or real_path not in shared_files:
                        continue

                    if (self.path_is_granted(real_path, self.get_granted_paths(username))
                            or self._is_upload_in_queue(username, virtual_path)):
                        file_is_shared = True
                        _file_name, size, *_unused = shared_files[real_path]
                    break

        if not file_is_shared:
            log.add_transfer("File is not present in the database of shared files, not sharing: "
                             "%s with real path %s", (virtual_path, real_path))
            return False, size

        return True, size

    @staticmethod
    def _is_upload_in_queue(username: str, virtual_path: str) -> bool:
        """Access that ends (or a single-use access that is spent) while a download is queued or running doesn't stop
        it: what was started finishes.

        Only a download that is waiting or running counts. A finished or cancelled row stays in Uploads (autoclear
        is off by default), and counting it would keep the access open for ever: a single-use access could be used
        again and again, and removing access would do nothing."""
        return core.uploads is not None and core.uploads.is_upload_queued(username, virtual_path)

    def check_user_permission(self, username: str, ip_address: str | None = None):
        """Check if this user is banned or geoip-blocked. In Digsikah, following
        someone doesn't give access to anything: access is given per path
        (get_granted_paths)."""

        database = self._get_database()

        if (core.network_filter.is_user_banned(username) or core.network_filter.is_user_ip_banned(username, ip_address)
                or (database is not None and self._is_banned_in_database(database, username))):
            if config.sections["transfers"]["usecustomban"]:
                ban_message = config.sections["transfers"]["customban"]
                return PermissionLevel.BANNED, ban_message

            return PermissionLevel.BANNED, ""

        if ip_address is None or not config.sections["transfers"]["geoblock"]:
            return PermissionLevel.PUBLIC, ""

        country_code = core.network_filter.get_country_code(ip_address)

        # Please note that all country codes are stored in the same string at the first index
        # of an array, separated by commas (no idea why this decision was made...)

        if country_code and config.sections["transfers"]["geoblockcc"][0].find(country_code) >= 0:
            if config.sections["transfers"]["usecustomgeoblock"]:
                ban_message = config.sections["transfers"]["customgeoblock"]
                return PermissionLevel.BANNED, ban_message

            return PermissionLevel.BANNED, ""

        return PermissionLevel.PUBLIC, ""

    @staticmethod
    def _is_banned_in_database(database, username: str) -> bool:
        ban = database.get_ban(username)
        return ban is not None and bool(ban["block_downloads"])

    def get_shared_folders(self):

        shared_public_folders = config.sections["transfers"]["shared"]
        shared_buddy_folders = config.sections["transfers"]["buddyshared"]
        shared_trusted_folders = config.sections["transfers"]["trustedshared"]

        return shared_public_folders, shared_buddy_folders, shared_trusted_folders

    def get_normalized_virtual_name(self, virtual_name: str, shared_folders=None) -> str:

        if shared_folders is None:
            public_shares, buddy_shares, trusted_shares = self.get_shared_folders()
            shared_folders = (public_shares + buddy_shares + trusted_shares)

        # Provide a default name for root folders
        if not virtual_name:
            virtual_name = "Shared"

        # Remove slashes from share name to avoid path conflicts
        virtual_name = virtual_name.replace("/", "_").replace("\\", "_").strip(' "')

        # Remove path traversal components, since clients can mishandle them
        if virtual_name in {".", ".."}:
            virtual_name = virtual_name.replace(".", "_")

        new_virtual_name = str(virtual_name)

        # Check if virtual share name is already in use
        counter = 1
        while new_virtual_name in (x[0] for x in shared_folders):
            new_virtual_name = f"{virtual_name}{counter}"
            counter += 1

        return new_virtual_name

    def add_share(self, folder_path: str, permission_level=PermissionLevel.PUBLIC, virtual_name=None,
                  share_groups=None, validate_path=True):

        if validate_path and not os.access(encode_path(folder_path), os.R_OK):
            return None

        if share_groups is None:
            share_groups = self.get_shared_folders()

        # Remove previous share with same path if present
        core.shares.remove_share(folder_path, share_groups=share_groups)

        public_shares, buddy_shares, trusted_shares = share_groups
        virtual_name = core.shares.get_normalized_virtual_name(
            virtual_name or folder_path.rstrip(os.sep).rpartition(os.sep)[-1],
            shared_folders=(public_shares + buddy_shares + trusted_shares)
        )
        permission_level_shares = {
            PermissionLevel.PUBLIC: public_shares,
            PermissionLevel.BUDDY: buddy_shares,
            PermissionLevel.TRUSTED: trusted_shares
        }
        shares = permission_level_shares.get(permission_level)

        shares.append((virtual_name, os.path.normpath(folder_path)))
        return virtual_name

    def find_shared_folder(self, folder_path: str) -> str | None:
        """Return the shared folder this one is, or is inside of, and None if you don't share it yet."""

        casefold_paths = (sys.platform == "win32")
        normalized_path = normalize_path(folder_path, casefold_paths)
        containing_path = None

        for shares in self.get_shared_folders():
            for _virtual_name, shared_path, *_unused in shares:
                shared_path = os.path.normpath(os.path.expandvars(shared_path))
                normalized_shared_path = normalize_path(shared_path, casefold_paths)

                if normalized_path == normalized_shared_path:
                    return shared_path

                if (path_is_inside(normalized_path, normalized_shared_path, casefold_paths)
                        and not self._is_inside_hidden_folder(folder_path, shared_path)):
                    containing_path = shared_path

        return containing_path

    @staticmethod
    def _is_inside_hidden_folder(folder_path: str, shared_path: str) -> bool:
        """The scan leaves hidden folders out, so what's inside one isn't shared, unless you add it by itself."""

        if sys.platform != "win32":
            return False

        path = os.path.normpath(folder_path)
        shared_length = len(shared_path.rstrip(os.sep))

        while len(path.rstrip(os.sep)) > shared_length:
            try:
                if os.stat(encode_path(path)).st_file_attributes & FILE_ATTRIBUTE_HIDDEN:
                    return True

            except OSError:
                return False

            path = os.path.dirname(path)

        return False

    def split_shared_folders(self, folder_paths: list[str]) -> tuple[list[str], list[tuple[str, str]]]:
        """Of the folders you chose to share, the new ones and the ones you share already, each with the shared folder
        it's in. One chosen together with the folder that contains it is shared with it, so it's in neither."""

        casefold_paths = (sys.platform == "win32")
        new_paths = {}
        shared_folders = {}

        for folder_path in folder_paths:
            folder_path = os.path.normpath(folder_path)
            normalized_path = normalize_path(folder_path, casefold_paths)
            shared_path = self.find_shared_folder(folder_path)

            if shared_path is None:
                new_paths.setdefault(normalized_path, folder_path)
            else:
                shared_folders.setdefault(normalized_path, (folder_path, shared_path))

        return [
            folder_path for normalized_path, folder_path in new_paths.items()
            if not any(normalized_path != other_path and path_is_inside(normalized_path, other_path, casefold_paths)
                       for other_path in new_paths)
        ], list(shared_folders.values())

    def get_inner_shares(self, folder_path: str) -> list[tuple[str, str]]:
        """The folders you share by themselves that are inside this one: (virtual name, folder path)."""

        transfers = config.sections["transfers"]
        casefold_paths = (sys.platform == "win32")
        normalized_path = normalize_path(folder_path, casefold_paths)
        download_path = None

        if transfers["sd_share_downloads"]:
            # It has its own switch, which would say it isn't shared
            download_path = normalize_path(os.path.expandvars(transfers["downloaddir"]), casefold_paths)

        inner_shares = []

        for virtual_name, shared_path, *_unused in transfers["shared"]:
            shared_path = os.path.normpath(os.path.expandvars(shared_path))
            normalized_shared_path = normalize_path(shared_path, casefold_paths)

            if (normalized_shared_path not in {normalized_path, download_path}
                    and path_is_inside(normalized_shared_path, normalized_path, casefold_paths)
                    and not self._is_inside_hidden_folder(shared_path, folder_path)):
                inner_shares.append((virtual_name, shared_path))

        return inner_shares

    def add_containing_share(self, folder_path: str) -> str | None:
        """Share a folder, and stop showing apart the ones you already shared inside it. Their locks, access and notes
        go by the real path, so they stay. What others have in their queues goes by the old name, which still works."""

        if not os.access(encode_path(folder_path), os.R_OK):
            return None

        transfers = config.sections["transfers"]

        for virtual_name, shared_path in self.get_inner_shares(folder_path):
            transfers["shared"][:] = [share for share in transfers["shared"] if share[0] != virtual_name]
            transfers["sd_joined_shares"] = [
                share for share in transfers["sd_joined_shares"] if tuple(share[:2]) != (virtual_name, shared_path)
            ] + [(virtual_name, shared_path)]

        return self.add_share(folder_path)

    def _get_joined_virtual_paths(self, virtual_path: str, is_lowercase: bool = False) -> list[str]:
        """What a path may be called now, if it was in a shared folder that is now shown inside another one. More than
        one if there were several with this name, the last one first. The name can also be of a folder shared now."""

        name, separator, rest = virtual_path.partition("\\")
        shares = config.sections["transfers"]["shared"]
        paths = []

        for joined_name, joined_path, *_unused in reversed(config.sections["transfers"]["sd_joined_shares"]):
            if name != (joined_name.lower() if is_lowercase else joined_name):
                continue

            shared_path = self.find_shared_folder(joined_path)

            for virtual_name, folder_path, *_unused in shares:
                if shared_path is None or os.path.normpath(os.path.expandvars(folder_path)) != shared_path:
                    continue

                inner_path = joined_path[len(shared_path):].strip(os.sep).replace(os.sep, "\\")
                new_path = virtual_name + ("\\" + inner_path if inner_path else "")
                paths.append((new_path.lower() if is_lowercase else new_path) + separator + rest)
                break

        return paths

    def get_current_folder_path(self, virtual_path: str) -> str:
        """The virtual path of a folder that someone asks for, perhaps from a list they opened before."""

        paths = [virtual_path, *self._get_joined_virtual_paths(virtual_path)]

        for path in paths if len(paths) > 1 else ():
            for name in ("public_streams", "buddy_streams", "trusted_streams"):
                if path.removesuffix(LOCKED_FOLDER_SUFFIX) in self.share_dbs.get(name, {}):
                    return path

        return virtual_path

    def file_is_locked(self, username: str, real_path: str) -> bool:
        """Return True if a file is shared, but locked for this user: it has a lock and the user has no access to it.
        Invisible files don't count, since nobody without access can see them."""

        is_file_shared, _size = self.file_is_shared(username, real_path, real_path)

        if is_file_shared:
            return False

        shared_files = self.share_dbs.get("buddy_files")
        return shared_files is not None and real_path in shared_files

    def get_locked_path_level(self, real_path: str):
        """Return the permission level a file or folder is locked to, or None if
        it uses the permission level of its parent folder."""

        database = self._get_database()

        if database is None:
            return None

        mode = database.get_path_mode(real_path)

        if mode is None:
            return None

        from pynicotine.sddb import SCAN_LEVELS
        return PermissionLevel(SCAN_LEVELS[mode.value])

    def set_locked_paths(self, real_paths, permission_level=None, rescan=True) -> None:
        """Lock files or folders (buddy level = locked, trusted level = invisible),
        or make them public. A permission level of None removes the rule, and the
        path uses the rule of its parent folder again."""

        database = self._get_database()

        if database is None:
            log.add(_("Cannot change locks: the Digsikah database is not available"))
            return

        with database.transaction():
            for real_path in real_paths:
                if real_path.startswith("__INVALID_SHARE__"):
                    continue

                if permission_level is None:
                    database.remove_path_rule(real_path)
                else:
                    database.set_path_mode(real_path, PATH_MODES[str(permission_level)])

        if rescan:
            self.rescan_shares()

    def get_lock_usage(self, real_paths=()) -> tuple[int, int, int]:
        """(locked bytes, total shared bytes, public bytes inside real_paths): what is needed to check LOCK_LIMIT
        before locking real_paths."""

        database = self._get_database()
        candidates = []

        if database is not None:
            candidates = [database.normalize_path(path) for path in real_paths
                          if not path.startswith("__INVALID_SHARE__")]

        public_bytes = locked_bytes = to_lock_bytes = 0

        public_files = self.share_dbs.get("public_files", {})

        for real_path in public_files:
            size = public_files[real_path][1] or 0
            public_bytes += size

            if candidates:
                normalized_path = database.normalize_path(real_path)

                if any(database.is_inside(normalized_path, candidate) for candidate in candidates):
                    to_lock_bytes += size

        for destination in ("buddy_files", "trusted_files"):
            locked_files = self.share_dbs.get(destination, {})

            for real_path in locked_files:
                locked_bytes += locked_files[real_path][1] or 0

        return locked_bytes, public_bytes + locked_bytes, to_lock_bytes

    def lock_exceeds_limit(self, real_paths, permission_level) -> bool:
        """True if locking real_paths would put more than LOCK_LIMIT of your shares under a lock. Opening things, or
        moving between lock degrees, never does."""

        if permission_level is None or str(permission_level) == "public":
            return False

        locked_bytes, total_bytes, to_lock_bytes = self.get_lock_usage(real_paths)

        if not to_lock_bytes or not total_bytes:
            return False

        return locked_bytes + to_lock_bytes > LOCK_LIMIT * total_bytes

    def move_share(self, old_folder_path: str, new_folder_path: str) -> bool:
        """The folder is somewhere else (another disk, another letter): it stays shared with its name, and its locks and
        accesses go with it. Taking it out and adding it again would leave what was locked open to everyone."""

        new_folder_path = os.path.normpath(new_folder_path)
        is_moved = False

        for shares in self.get_shared_folders():
            # Already shared where it is now: it must not be there twice
            is_shared = any(folder_path == new_folder_path for _virtual_name, folder_path, *_unused in shares)

            for index, (virtual_name, folder_path, *_unused) in reversed(list(enumerate(shares))):
                if folder_path != old_folder_path:
                    continue

                if is_shared:
                    del shares[index]
                else:
                    shares[index] = (virtual_name, new_folder_path)

                is_moved = True

        database = self._get_database()

        if is_moved and database is not None:
            database.move_path(old_folder_path, new_folder_path)

        if is_moved:
            config.write_configuration()

        return is_moved

    def remove_share(self, virtual_name_or_folder_path: str, share_groups=None) -> bool:

        if share_groups is None:
            share_groups = self.get_shared_folders()

        normalized_folder_path = os.path.normpath(virtual_name_or_folder_path)

        for shares in share_groups:
            for virtual_name, folder_path in shares:
                if (virtual_name_or_folder_path in (virtual_name, folder_path)
                        or folder_path == normalized_folder_path):
                    shares.remove((virtual_name, folder_path))
                    return True

        return False

    @staticmethod
    def close_shares(share_dbs: dict[str, Database]) -> None:

        for destination in share_dbs.copy():
            database = share_dbs.pop(destination, None)

            if database is not None:
                database.close()

    def get_num_shared_files(self) -> int:
        """The number of files others see in your shares: public and locked ones (locked things are always visible).
        Invisible ones don't count."""

        return len(self.share_dbs.get("public_files", {})) + len(self.share_dbs.get("buddy_files", {}))

    def send_num_shared_folders_files(self) -> None:
        """Send number of publicly shared files to the server."""

        if self.rescanning:
            return

        local_username = core.users.login_username
        num_shared_folders = len(self.share_dbs.get("public_streams", {}))
        num_shared_files = len(self.share_dbs.get("public_files", {}))

        if config.sections["transfers"]["reveal_buddy_shares"]:
            num_shared_folders += len(self.share_dbs.get("buddy_streams", {}))
            num_shared_files += len(self.share_dbs.get("buddy_files", {}))

        if config.sections["transfers"]["reveal_trusted_shares"]:
            num_shared_folders += len(self.share_dbs.get("trusted_streams", {}))
            num_shared_files += len(self.share_dbs.get("trusted_files", {}))

        core.send_message_to_server(SharedFoldersFiles(
            num_folders=num_shared_folders,
            num_files=num_shared_files
        ))

        if not local_username:
            # The shares module is initialized before the users module (to send updated share
            # stats to the server before watching our own username), and receives the login
            # event first, so local_username is still None when connecting. For this reason,
            # this check only happens after sending the SharedFoldersFiles server message.
            return

        # We've connected and rescanned our shares again. Fake a user stats message, since
        # server doesn't send updates for our own username after the first WatchUser message
        # response
        events.emit(
            "user-stats",
            GetUserStats(
                username=local_username,
                stats=UserStats(
                    username=local_username,
                    upload_speed=core.uploads.upload_speed,
                    num_files=num_shared_files,
                    num_folders=num_shared_folders
                )
            )
        )

    # Scanning #

    def rebuild_shares(self, use_thread: bool = True):
        return self.rescan_shares(rebuild=True, use_thread=use_thread)

    def rescan_shares(
        self, init: bool = False, rescan: bool = True, rebuild: bool = False,
        use_thread: bool = True, force: bool = False
    ):

        """With force, what can't be read now (an unplugged disk) leaves the shares."""

        self.stop_scanner()

        # Hand over database control to the scanner process
        share_groups = self.get_shared_folders()
        self._scanner_process, self._scanner_reader, writer = self._build_scanner_process(
            share_groups, init, rescan, rebuild, keep_unavailable=not force)

        self.close_shares(self.share_dbs)
        self.file_path_index = ()

        # Replace broken stdout/stderr before the multiprocessing module tries to flush them
        for file_handle in (sys.stdout, sys.stderr):
            if file_handle is None:
                continue

            try:
                file_handle.flush()
            except OSError:
                os.dup2(os.open(os.devnull, os.O_WRONLY), file_handle.fileno())

        events.emit("shares-scanning")
        self._scanner_process.start()

        # Ensure only the scanner process owns a handle, in order to promptly exit the
        # message reader thread after the scanner process is terminated
        writer.close()

        if use_thread:
            Thread(
                target=self._process_scanner, args=(
                    self._scanner_process, self._scanner_reader, events.emit_main_thread
                ),
                name="ProcessShareScanner"
            ).start()
            return None

        successful = self._process_scanner(self._scanner_process, self._scanner_reader)
        self._scanner_process = None
        self._scanner_reader = None

        return successful

    @property
    def rescanning(self) -> bool:
        return self._scanner_process is not None

    def stop_scanner(self) -> None:

        if self._scanner_process is not None:
            self._scanner_process.terminate()
            self._scanner_process.join()
            self._scanner_process = None

        if self._scanner_reader is not None:
            try:
                self._scanner_reader.close()
            except OSError:
                # Already closed
                pass

            self._scanner_reader = None

    def set_unavailable_folders(self, folder_paths) -> None:
        """The shared folders that can't be read now, found by a scan or by the folder watcher."""

        unavailable_shares = [
            (virtual_name, folder_path)
            for shares in self.get_shared_folders() for virtual_name, folder_path, *_unused in shares
            if folder_path in folder_paths
        ]

        if unavailable_shares != self.unavailable_shares:
            self.unavailable_shares = unavailable_shares
            events.emit("shares-unavailable", unavailable_shares)

    def start_rescan_daily_timer(self) -> None:

        if self._rescan_daily_timer_id is not None:
            events.cancel_scheduled(self._rescan_daily_timer_id)
            self._rescan_daily_timer_id = None

        if not config.sections["transfers"]["rescan_shares_daily"]:
            return

        current_time = datetime.now()
        target_time = current_time.replace(
            hour=config.sections["transfers"]["rescan_shares_hour"], minute=0, second=0, microsecond=0)

        if target_time <= current_time:
            target_time += timedelta(days=1)

        self._rescan_daily_timer_id = events.schedule_at(
            timestamp=target_time.timestamp(), callback=self.rescan_shares)

    def _build_scanner_process(
        self, share_groups=None, init: bool = False, rescan: bool = True, rebuild: bool = False,
        keep_unavailable: bool = True
    ) -> tuple[BaseProcess, Connection, Connection]:

        context = multiprocessing.get_context(method="spawn")
        reader, writer = context.Pipe(duplex=False)
        scanner = Scanner(
            writer,
            share_groups,
            self.share_db_paths,
            init,
            rescan,
            rebuild,
            reveal_buddy_shares=REVEAL_LOCKED_FILES,
            reveal_trusted_shares=REVEAL_INVISIBLE_FILES,
            num_previous_folders=sum(
                len(self.share_dbs.get(destination, {}))
                for destination in ("public_streams", "buddy_streams", "trusted_streams")
            ),
            share_filters=get_share_filters(),
            path_levels=self.get_scan_levels(),
            casefold_paths=(sys.platform == "win32"),
            keep_unavailable=keep_unavailable
        )
        scanner_process = context.Process(target=scanner.run, daemon=True)
        return scanner_process, reader, writer

    def _process_scanner(self, process: BaseProcess, reader: Connection, emit_event=None) -> bool:

        successful = False
        current_folder_count = None
        last_count_update = time.monotonic()
        last_message = ""

        while True:
            try:
                item = reader.recv()
            except Exception:
                # Connection was closed
                break

            if isinstance(item, int):
                if emit_event is not None:
                    current_folder_count = item

            elif isinstance(item, ScannerLogMessage):
                log.add(item.msg, item.msg_args)

                try:
                    last_message = item.msg % item.msg_args if item.msg_args else item.msg
                except (TypeError, ValueError, KeyError):
                    last_message = item.msg

            elif isinstance(item, ScannerUnavailableFolders):
                if emit_event is not None:
                    events.invoke_main_thread(self.set_unavailable_folders, item.folder_paths)
                else:
                    self.set_unavailable_folders(item.folder_paths)

            elif isinstance(item, tuple):
                self.file_path_index = item
                self.num_file_path_indexes += 1

            elif isinstance(item, SharedFileListResponse):
                self.compressed_shares[item.permission_level] = item

            elif item == ScannerState.INITIALIZED:
                self.initialized = True

            elif item == ScannerState.SUCCESS:
                successful = True

            current_time = time.monotonic()

            if current_folder_count and (current_time - last_count_update) > 0.2:
                emit_event("shares-scanning", current_folder_count)
                current_folder_count = None
                last_count_update = current_time

        process.join()

        try:
            reader.close()
        except OSError:
            # Already closed in the main thread
            pass

        # The last thing the scanner said is the reason, if it failed
        self.last_scan_error = "" if successful else last_message

        if emit_event is not None:
            emit_event("shares-ready", successful)

        return successful

    def _shares_ready(self, successful: bool) -> None:

        if self._scanner_process is not None and self._scanner_process.is_alive():
            # Scanner was restarted
            raise StopEventPropagation()

        self._scanner_process = None
        self._scanner_reader = None
        self._granted_files_cache.clear()
        self._granted_list_cache.clear()

        # Scanning done, load shares in the main process again
        if successful:
            try:
                self.load_shares(
                    self.share_dbs, self.share_db_paths, destinations={
                        "words", "lowercase_paths", "public_files", "public_streams", "buddy_files",
                        "buddy_streams", "trusted_files", "trusted_streams"
                    })

            except Exception as error:
                successful = False
                self.last_scan_error = str(error)

        self.start_rescan_daily_timer()

        if not successful:
            self.file_path_index = ()
            return

        self.send_num_shared_folders_files()

    # Network Messages #

    def _shared_file_list_request(self, msg: SharedFileListRequest) -> None:
        """Peer code 4."""

        username = msg.username
        request_time = time.monotonic()

        if username in self._requested_share_times and request_time < self._requested_share_times[username] + 0.4:
            # Ignoring request, because it's less than half a second since the
            # last one by this user
            raise StopEventPropagation()

        self._requested_share_times[username] = request_time

        log.add(_("User %(user)s is browsing your list of shared files"), {"user": username})

        permission_level, _reject_reason = self.check_user_permission(username, msg.addr.ip)
        granted_paths = self.get_granted_paths(username) if permission_level != PermissionLevel.BANNED else []

        if granted_paths:
            # Digsikah: this person has access to some locked or invisible files
            shares_list = self._get_shares_message_for(granted_paths)
            shares_list.verified_only = True
        else:
            shares_list = self.compressed_shares.get(permission_level)
            shares_list.username = shares_list.sock = None  # Reset previous connection

        core.send_message_to_peer(username, shares_list)

    def _get_cached(self, cache: dict, granted_paths, create):

        current_time = time.monotonic()

        for key in [key for key, (cached_time, _value) in cache.items()
                    if current_time - cached_time >= self.GRANTED_CACHE_TIME]:
            del cache[key]

        key = tuple(granted_paths)

        if key not in cache:
            cache[key] = (current_time, create(granted_paths))

        return cache[key][1]

    def _get_shares_message_for(self, granted_paths) -> SharedFileListResponse:

        message = self._get_cached(self._granted_list_cache, granted_paths, self.create_shares_message_for)

        # A new message each time: the one before may still be waiting to be sent to someone else
        return SharedFileListResponse(
            public_shares=message.public_shares, buddy_shares=message.buddy_shares,
            permission_level=message.permission_level, cached_response=message.cached_response)

    def _get_granted_files(self, granted_paths):
        """Locked and invisible files this person has access to, grouped by
        virtual folder, and the locked folders that have some of them."""
        return self._get_cached(self._granted_files_cache, granted_paths, self._find_granted_files)

    def _find_granted_files(self, granted_paths):

        granted_folders = defaultdict(list)
        touched_locked_folders = set()

        for destination in ("buddy_files", "trusted_files"):
            shared_files = self.share_dbs.get(destination, {})

            for real_path in shared_files:
                if not self.path_is_granted(real_path, granted_paths):
                    continue

                file_data = shared_files[real_path]
                virtual_folder_path, _separator, basename = file_data[0].rpartition("\\")
                basename_data = file_data[:]
                basename_data[0] = basename
                granted_folders[virtual_folder_path].append(basename_data)

                if destination == "buddy_files":
                    touched_locked_folders.add(virtual_folder_path)

        return granted_folders, touched_locked_folders

    def create_shares_message_for(self, granted_paths) -> SharedFileListResponse:
        """The list of shared files for someone with access to some locked or
        invisible files: those files are sent as normal files, and the rest of
        the locked files stay private."""

        granted_folders, touched_locked_folders = self._get_granted_files(granted_paths)
        buddy_streams = self.share_dbs.get("buddy_streams", {})
        remaining_locked_folders = defaultdict(list)

        if touched_locked_folders:
            locked_files = self.share_dbs.get("buddy_files", {})

            for real_path in locked_files:
                file_data = locked_files[real_path]
                virtual_folder_path, _separator, basename = file_data[0].rpartition("\\")

                if virtual_folder_path not in touched_locked_folders or self.path_is_granted(real_path, granted_paths):
                    continue

                basename_data = file_data[:]
                basename_data[0] = basename
                remaining_locked_folders[virtual_folder_path].append(basename_data)

        granted_streams = {
            folder_path: Scanner.get_folder_stream(sorted(file_list))
            for folder_path, file_list in granted_folders.items()
        }
        private_streams = {
            folder_path: buddy_streams[folder_path] for folder_path in buddy_streams
            if folder_path not in touched_locked_folders
        }
        private_streams.update({
            folder_path: Scanner.get_folder_stream(sorted(file_list))
            for folder_path, file_list in remaining_locked_folders.items()
        })

        public_streams = SharedFileListResponse.merge_share_groups(
            (self.share_dbs.get("public_streams", {}), granted_streams))

        return SharedFileListResponse(
            public_shares=public_streams, buddy_shares=private_streams, permission_level=PermissionLevel.PUBLIC)

    def _folder_contents_request(self, msg: FolderContentsRequest) -> None:
        """Peer code 36."""

        username = msg.username
        folder_path = self.get_current_folder_path(msg.folder_path)
        permission_level, _reject_reason = self.check_user_permission(username, msg.addr.ip)
        stream = None
        verified_only = False

        if permission_level != PermissionLevel.BANNED:
            public_streams = self.share_dbs.get("public_streams", {})

            if folder_path.endswith(LOCKED_FOLDER_SUFFIX) and folder_path not in public_streams:
                # Virtual "[locked]" sibling folder (see LOCKED_FOLDER_SUFFIX)
                folder_path = folder_path[:-len(LOCKED_FOLDER_SUFFIX)]

            stream = self.share_dbs.get("public_streams", {}).get(folder_path)
            granted_paths = self.get_granted_paths(username)

            if granted_paths:
                granted_folders, _touched = self._get_granted_files(granted_paths)
                granted_files = granted_folders.get(folder_path)

                if granted_files:
                    verified_only = True
                    granted_stream = Scanner.get_folder_stream(sorted(granted_files))
                    stream = SharedFileListResponse.merge_share_groups(
                        ({folder_path: stream} if stream is not None else {}, {folder_path: granted_stream})
                    )[folder_path]

            if stream is None and REVEAL_LOCKED_FILES:
                stream = self.share_dbs.get("buddy_streams", {}).get(folder_path)

            if stream is None and REVEAL_INVISIBLE_FILES:
                stream = self.share_dbs.get("trusted_streams", {}).get(folder_path)

        response = FolderContentsResponse(folder_path=msg.folder_path, token=msg.token, stream=stream)
        response.verified_only = verified_only
        core.send_message_to_peer(username, response)
