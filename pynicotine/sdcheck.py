# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check the files when they finish downloading.

Two checks, in a thread of their own so that the window never waits:

- Cut files (all formats we know how to read): the file is shorter than its own
  header says. MP3: the Xing/Info header says how many bytes the file has. FLAC:
  it can't be read to the end.
- Fake FLAC (MP3 or other lossy files saved as FLAC), with FLAC Detective
  (MIT), if it's installed. AUTHENTIC = checked; SUSPICIOUS or
  FAKE_CERTAIN = suspect; WARNING = unclear; anything else = not checked.

FLACs you already have can be checked too, from the menus of Downloads and Shared folders (check_files).

Results: "ok", "suspect", "broken", "unclear" or "not_checked". They're kept for each file, with its size and date: a
file that changed has to be checked again. Those of a download also go to the transfer history (check_result) and to
the "souldigger-file-checked" event."""

import os
import queue
import struct
import sys
import threading

from collections import Counter

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sddb import try_to_save
from pynicotine.utils import encode_path

CHECK_OK = "ok"
CHECK_SUSPECT = "suspect"
CHECK_BROKEN = "broken"
CHECK_UNCLEAR = "unclear"
CHECK_NOT_CHECKED = "not_checked"

# An MP3 counts as cut when less than this part of the bytes its header promises is there
MP3_MIN_SIZE_RATIO = 0.98


def _mp3_declared_size(file_handle):
    """Bytes the Xing/Info/VBRI header of an MP3 says the file has, or None."""

    head = file_handle.read(16384)
    start = 0

    if head[:3] == b"ID3" and len(head) >= 10:
        # Skip the ID3v2 tag (its size is "synchsafe": 7 bits per byte)
        tag_size = (head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9]
        start = 10 + tag_size
        file_handle.seek(start)
        head = file_handle.read(16384)

    for marker in (b"Xing", b"Info"):
        position = head.find(marker)

        if position < 0 or position > 64:
            continue

        flags = struct.unpack(">I", head[position + 4:position + 8])[0]
        offset = position + 8

        if flags & 0x1:
            offset += 4  # number of frames

        if flags & 0x2:
            return start + struct.unpack(">I", head[offset:offset + 4])[0]

        return None

    position = head.find(b"VBRI")

    if 0 <= position <= 64:
        return start + struct.unpack(">I", head[position + 10:position + 14])[0]

    return None


def is_mp3_cut(file_path):

    try:
        with open(encode_path(file_path), "rb") as file_handle:
            declared_size = _mp3_declared_size(file_handle)

        if not declared_size:
            return None

        return os.path.getsize(encode_path(file_path)) < declared_size * MP3_MIN_SIZE_RATIO

    except (OSError, struct.error):
        return None


def _add_frozen_library_path():
    """In the Windows program, the sound library of FLAC Detective (libsndfile-1.dll) is in the "lib" folder,
    and soundfile looks for it by name in PATH."""

    if not getattr(sys, "frozen", False):
        return

    lib_path = os.path.join(os.path.dirname(sys.executable), "lib")
    paths = os.environ.get("PATH", "").split(os.pathsep)

    if lib_path not in paths:
        os.environ["PATH"] = os.pathsep.join([lib_path] + paths)


def load_numpy():
    """The numpy of FLAC Detective, or None if it isn't installed, with a single thread for its calculations. Its
    library, OpenBLAS, asks Windows for 128 MB for each thread of the processor and never gives them back: 2.2 GB with
    16 of them, and a check doesn't end any sooner. It's only read when the library is loaded, and the programs opened
    from here mustn't get it."""

    _add_frozen_library_path()
    num_threads = os.environ.get("OMP_NUM_THREADS")
    os.environ["OMP_NUM_THREADS"] = "1"

    try:
        import numpy  # pylint: disable=import-outside-toplevel
        return numpy

    except ImportError:
        return None

    finally:
        if num_threads is None:
            del os.environ["OMP_NUM_THREADS"]
        else:
            os.environ["OMP_NUM_THREADS"] = num_threads


def check_flac(file_path):
    """FLAC Detective's verdict, or None if it isn't installed."""

    try:
        import logging  # pylint: disable=import-outside-toplevel
        load_numpy()
        from flac_detective import FLACAnalyzer  # pylint: disable=import-error,import-outside-toplevel

    except ImportError as error:
        # Not installed, or a module is missing: without this line, an add-on that can't be loaded looks as if it worked
        log.add_debug("FLAC Detective can't be loaded: %s", error)
        return None

    # It talks a lot; Digsikah's log only needs the result
    logging.getLogger("flac_detective").setLevel(logging.CRITICAL)

    try:
        result = FLACAnalyzer().analyze_file(file_path)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("FLAC Detective couldn't check %s: %s", (file_path, error))
        return CHECK_NOT_CHECKED

    if result.get("is_corrupted") or result.get("partial_analysis") or result.get("is_partial_analysis"):
        return CHECK_BROKEN

    verdict = result.get("verdict")

    if verdict == "AUTHENTIC":
        # Any point against it (the treble is cut, for example) is enough not to say that it's fine: FLACs made from
        # a 128 kbps MP3 pass as authentic with 16 to 18 points, and those of a CD have none
        return CHECK_UNCLEAR if result.get("score") else CHECK_OK

    if verdict in {"SUSPICIOUS", "FAKE_CERTAIN"}:
        return CHECK_SUSPECT

    if verdict == "WARNING":
        return CHECK_UNCLEAR

    return CHECK_NOT_CHECKED


def is_flac(file_path):
    return file_path.lower().endswith(".flac")


def can_check_flacs():
    """FLAC Detective is installed."""

    import importlib.util  # pylint: disable=import-outside-toplevel

    try:
        return importlib.util.find_spec("flac_detective") is not None

    except (ImportError, ValueError):
        return False


def get_file_stamp(file_path):
    """(size, date) of a file, or None if it isn't there."""

    try:
        file_stat = os.stat(encode_path(file_path))

    except OSError:
        return None

    return file_stat.st_size, int(file_stat.st_mtime)


def check_file(file_path):

    extension = file_path.rpartition(".")[2].lower()

    if extension == "mp3":
        is_cut = is_mp3_cut(file_path)

        if is_cut is None:
            return CHECK_NOT_CHECKED

        return CHECK_BROKEN if is_cut else CHECK_OK

    if extension == "flac":
        return check_flac(file_path) or CHECK_NOT_CHECKED

    return CHECK_NOT_CHECKED


class CheckBatch:
    """The files that were chosen together in a menu."""

    __slots__ = ("results", "num_files")

    def __init__(self, num_files):
        self.results = []
        self.num_files = num_files


class FileChecker:
    __slots__ = ("results", "_queue", "_thread", "_file_results", "_waiting", "_current_path",
                 "_queued_paths")

    def __init__(self):

        self.results = {}           # {username + virtual path: result}, of the downloads
        self._file_results = None   # {path: (result, size, date)}, of any file; None until they're read
        self._waiting = {}          # {path: (batch, username + virtual path or None)}, chosen in a menu
        self._current_path = None
        self._queued_paths = Counter()   # the downloads whose turn hasn't come or that are being checked
        self._queue = queue.Queue()
        self._thread = None

        for event_name, callback in (
            ("quit", self._quit),
            ("souldigger-download-finished", self._download_finished)
        ):
            events.connect(event_name, callback)

    def _quit(self):

        self._waiting.clear()
        self._queue.put(None)

    # Results #

    @staticmethod
    def _get_database():

        souldigger = getattr(core, "souldigger", None)

        if souldigger is None or souldigger.db is None or not souldigger.db.is_open:
            return None

        return souldigger.db

    def _get_key(self, file_path):

        database = self._get_database()
        return database.normalize_path(file_path) if database is not None else file_path

    def _load_results(self):
        """What was checked before this session."""

        if self._file_results is not None:
            return

        database = self._get_database()

        if database is None:
            return

        self._file_results = {
            path: (result, size, modified_at) for path, result, size, modified_at in database.get_file_checks()}
        unclear_files = {(os.path.basename(path), size) for path, (result, size, _modified_at)
                         in self._file_results.items() if result == CHECK_UNCLEAR}

        for username, virtual_path, local_path, size, result in database.get_check_results():
            key = database.normalize_path(local_path) if local_path else None

            if result == CHECK_NOT_CHECKED:
                # The history has no word for "unclear", and doesn't know that a file was moved: then, its name and
                # size tell it
                if self._file_results.get(key, (None,))[0] == CHECK_UNCLEAR or (
                        key is not None and (os.path.basename(key), size) in unclear_files):
                    result = CHECK_UNCLEAR

            elif key is not None:
                # Checked before the results were kept for each file: the date wasn't written down
                self._file_results.setdefault(key, (result, size, None))

            self.results.setdefault(username + virtual_path, result)

    def forget_places(self):
        """Files were moved: where each one is now is read again."""
        self._file_results = None

    def get_result(self, username, virtual_path):
        """None while it hasn't been checked (or checking is off)."""

        self._load_results()
        return self.results.get(username + virtual_path)

    def get_file_result(self, file_path):
        """The result of a file of this computer. None if it hasn't been checked, or if it changed since then."""

        self._load_results()
        result, size, modified_at = (self._file_results or {}).get(self._get_key(file_path), (None, None, None))

        if result is None:
            return None

        stamp = get_file_stamp(file_path)

        if stamp is None or stamp[0] != size or modified_at not in {None, stamp[1]}:
            return None

        return result

    def get_queued_paths(self):
        """The files that are being checked or will be."""
        return [*self._queued_paths, *self._waiting]

    def file_rewritten(self, file_path, old_stamp, new_stamp):
        """Only the tags of a file changed: what was said of its sound still counts."""

        self._load_results()
        key = self._get_key(file_path)
        result, size, modified_at = (self._file_results or {}).get(key, (None, None, None))

        if result is None or old_stamp is None or new_stamp is None or size != old_stamp[0] \
                or modified_at not in {None, old_stamp[1]}:
            return

        self._file_results[key] = (result, *new_stamp)
        try_to_save(self._get_database().set_file_check, file_path, result, *new_stamp)

    # Checking what is chosen in a menu #

    def check_files(self, files):
        """files: [(path, username, virtual path)], without the last two (None) if it isn't a download of the list."""

        files = [file for file in files if is_flac(file[0]) and self._get_key(file[0]) not in self._waiting]

        if not files:
            return

        batch = CheckBatch(len(files))

        for file_path, username, virtual_path in files:
            self._waiting[self._get_key(file_path)] = (batch, username + virtual_path if username else None)
            self._queue.put((username, virtual_path, file_path, batch))

        self._start_thread()
        events.emit("souldigger-check-changed")

    def stop_checking(self, paths=(), downloads=()):
        """Takes files out of what is still to check. downloads: username + virtual path."""

        keys = {self._get_key(path) for path in paths}
        stopped = [key for key, (_batch, download) in self._waiting.items() if key in keys or download in downloads]
        batches = {id(self._waiting[key][0]): self._waiting[key][0] for key in stopped}

        for key in stopped:
            batch, _download = self._waiting.pop(key)
            batch.num_files -= 1

        for batch in batches.values():
            self._finish_batch(batch)

        if stopped:
            events.emit("souldigger-check-changed")

    def is_waiting(self, file_path):
        return bool(self._waiting) and self._get_key(file_path) in self._waiting

    def get_waiting_downloads(self):
        return {download for _batch, download in self._waiting.values() if download is not None}

    def get_current_download(self):
        """The download being checked now (username + virtual path), or None."""
        return self._waiting.get(self._current_path, (None, None))[1]

    # The thread #

    def _download_finished(self, username, virtual_path, local_path, *_args):

        # Downloaded again: what was said of the file you had before no longer counts
        self._load_results()
        self.results.pop(username + virtual_path, None)

        if not config.sections["transfers"]["sd_check_files"] or not local_path:
            return

        self._queued_paths[local_path] += 1
        self._queue.put((username, virtual_path, local_path, None))
        self._start_thread()

    def _start_thread(self):

        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="FileChecker", daemon=True)
            self._thread.start()

    def _run(self):

        while True:
            item = self._queue.get()

            if item is None:
                return

            username, virtual_path, local_path, batch = item

            if batch is not None:
                if self._waiting.get(self._get_key(local_path), (None,))[0] is not batch:
                    # Stopped
                    continue

                events.invoke_main_thread(self._file_started, local_path)

            stamp = get_file_stamp(local_path)
            result = check_file(local_path)
            events.invoke_main_thread(self._file_checked, username, virtual_path, local_path, result, stamp, batch)

    def _file_started(self, local_path):

        self._current_path = self._get_key(local_path)
        events.emit("souldigger-check-changed")

    def _file_checked(self, username, virtual_path, local_path, result, stamp=None, batch=None):

        self._load_results()
        database = self._get_database()
        key = self._get_key(local_path)
        is_chosen = batch is not None

        if not is_chosen:
            self._queued_paths[local_path] -= 1
            self._queued_paths += Counter()  # without those at 0

        if is_chosen and self._waiting.get(key, (None,))[0] is not batch:
            # Stopped while it was being checked
            return

        if stamp is not None and result != CHECK_NOT_CHECKED:
            if self._file_results is not None:
                self._file_results[key] = (result, *stamp)

            if database is not None:
                try_to_save(database.set_file_check, local_path, result, *stamp)

        # The history has no word for "unclear"
        history_result = CHECK_NOT_CHECKED if result == CHECK_UNCLEAR else result

        if database is not None:
            try_to_save(database.set_check_result, local_path, history_result)

        if username:
            self.results[username + virtual_path] = result

        elif database is not None:
            # Chosen in Shared folders, but it came from a download
            for download_username, download_virtual_path in database.get_downloads_of_file(local_path):
                self.results[download_username + download_virtual_path] = result

        if is_chosen:
            del self._waiting[key]
            batch.results.append(result)
            events.emit("souldigger-check-changed")
            self._finish_batch(batch)
            return

        if result == CHECK_SUSPECT:
            log.add_download(_("This FLAC may come from a lossy file: %s"), local_path)

        elif result == CHECK_BROKEN:
            log.add_download(_("This file arrived broken or cut off: %s"), local_path)

        events.emit("souldigger-file-checked", username, virtual_path, result)

    @staticmethod
    def _finish_batch(batch):

        if batch.num_files == len(batch.results) and batch.results:
            events.emit("souldigger-check-finished", batch.results)
