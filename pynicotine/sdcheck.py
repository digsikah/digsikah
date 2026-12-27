# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Check the files when they finish downloading.

Two checks, in a thread of their own so that the window never waits:

- Cut files (all formats we know how to read): the file is shorter than its own
  header says. MP3: the Xing/Info header says how many bytes the file has. FLAC:
  it can't be read to the end.
- Fake FLAC (MP3 or other lossy files saved as FLAC), with FLAC Detective
  (MIT), if it's installed. AUTHENTIC = checked; SUSPICIOUS or
  FAKE_CERTAIN = suspect; anything else = not checked.

Results: "ok", "suspect", "broken" or "not_checked". They go to the transfer history (check_result) and to the
"souldigger-file-checked" event."""

import os
import queue
import struct
import sys
import threading

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.utils import encode_path

CHECK_OK = "ok"
CHECK_SUSPECT = "suspect"
CHECK_BROKEN = "broken"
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


def check_flac(file_path):
    """FLAC Detective's verdict, or None if it isn't installed."""

    _add_frozen_library_path()

    try:
        import logging  # pylint: disable=import-outside-toplevel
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
        return CHECK_OK

    if verdict in {"SUSPICIOUS", "FAKE_CERTAIN"}:
        return CHECK_SUSPECT

    return CHECK_NOT_CHECKED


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


class FileChecker:
    __slots__ = ("results", "_queue", "_thread", "_has_loaded_results")

    def __init__(self):

        self.results = {}
        self._queue = queue.Queue()
        self._thread = None
        self._has_loaded_results = False

        for event_name, callback in (
            ("quit", self._quit),
            ("souldigger-download-finished", self._download_finished)
        ):
            events.connect(event_name, callback)

    def _quit(self):
        self._queue.put(None)

    def get_result(self, username, virtual_path):
        """None while it hasn't been checked (or checking is off)."""

        self._load_results()
        return self.results.get(username + virtual_path)

    def _load_results(self):
        """What was checked before this session is in the transfer history."""

        if self._has_loaded_results:
            return

        souldigger = getattr(core, "souldigger", None)

        if souldigger is None or souldigger.db is None or not souldigger.db.is_open:
            return

        self._has_loaded_results = True

        for username, virtual_path, result in souldigger.db.get_check_results():
            self.results.setdefault(username + virtual_path, result)

    def _download_finished(self, username, virtual_path, local_path, *_args):

        # Downloaded again: what was said of the file you had before no longer counts
        self._load_results()
        self.results.pop(username + virtual_path, None)

        if not config.sections["transfers"]["sd_check_files"] or not local_path:
            return

        self._queue.put((username, virtual_path, local_path))

        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="FileChecker", daemon=True)
            self._thread.start()

    def _run(self):

        while True:
            item = self._queue.get()

            if item is None:
                return

            username, virtual_path, local_path = item
            result = check_file(local_path)
            events.invoke_main_thread(self._file_checked, username, virtual_path, local_path, result)

    def _file_checked(self, username, virtual_path, local_path, result):

        self.results[username + virtual_path] = result
        souldigger = getattr(core, "souldigger", None)

        if souldigger is not None and souldigger.db is not None and souldigger.db.is_open:
            souldigger.db.set_check_result(local_path, result)

        if result == CHECK_SUSPECT:
            log.add_download(_("This FLAC may come from a lossy file: %s"), local_path)

        elif result == CHECK_BROKEN:
            log.add_download(_("This file arrived broken or cut off: %s"), local_path)

        events.emit("souldigger-file-checked", username, virtual_path, result)
