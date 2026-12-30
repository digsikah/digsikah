# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Folder watcher for the shared folders, and locks that follow a folder when it's moved or renamed.

There's no Rescan button: a watcher notices changes and rescans, and the daily rescan of Nicotine+ catches the
rest (for example, new tags in a file, which don't change its folder). What you download doesn't wait for it: it's
scanned some seconds after it arrives.

The watcher compares the modification time of every shared folder every few minutes. A folder's time changes when
something inside it is added, removed or renamed. This works the same on every system, also without the GUI, and
doesn't need one system watch per folder."""

import os
import threading
import time

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.shares import is_folder_available
from pynicotine.utils import encode_path


def take_snapshot(root_paths) -> dict[str, float]:
    """{folder path: modification time} of every folder inside the root folders."""

    snapshot = {}
    folder_paths = list(root_paths)

    while folder_paths:
        folder_path = folder_paths.pop()

        try:
            snapshot[folder_path] = os.stat(encode_path(folder_path)).st_mtime

            with os.scandir(encode_path(folder_path, prefix=False)) as entries:
                for entry in entries:
                    # Files being downloaded live in ".incomplete" inside the download folder; they are never shared,
                    # and every new one would mean a rescan
                    if entry.name == b".incomplete":
                        continue

                    if entry.is_dir(follow_symlinks=False):
                        folder_paths.append(os.path.join(folder_path, entry.name.decode("utf-8", "replace")))

        except OSError:
            continue

    return snapshot


def look_at_folders(root_paths, old_snapshot) -> tuple[dict[str, float], list[str]]:
    """(snapshot, shared folders that can't be read now). An unplugged disk is not a change: its folders stay in the
    snapshot as they were, so their locks don't move anywhere else and nothing is scanned."""

    snapshot = {}
    unavailable_paths = []

    for root_path in root_paths:
        root_snapshot = take_snapshot([root_path])

        # Looked at when it's done: the disk can go away halfway
        if not is_folder_available(root_path):
            path_start = os.path.join(root_path, "")
            root_snapshot = {folder_path: mtime for folder_path, mtime in (old_snapshot or {}).items()
                             if folder_path == root_path or folder_path.startswith(path_start)}
            unavailable_paths.append(root_path)

        snapshot.update(root_snapshot)

    return snapshot, unavailable_paths


def list_files(folder_path: str) -> dict[str, int]:
    """{file name: size} of the files directly inside a folder."""

    files = {}

    try:
        with os.scandir(encode_path(folder_path, prefix=False)) as entries:
            for entry in entries:
                if entry.is_file():
                    files[entry.name.decode("utf-8", "replace")] = entry.stat().st_size

    except OSError:
        pass

    return files


def find_moved_paths(database, old_snapshot, new_snapshot, shared_files) -> list[tuple[str, str]]:
    """(old path, new path) of folders and files with rules that disappeared and appeared somewhere else with the
    same name and the same files.

    shared_files: {real path: [virtual path, size, ...]} of the last scan, to know what a folder that no longer
    exists had inside."""

    gone_folders = set(old_snapshot) - set(new_snapshot)
    new_folders = set(new_snapshot) - set(old_snapshot)

    if old_snapshot == new_snapshot:
        return []

    paths_with_rules = database.get_paths_with_rules()
    moves = []

    # Folders: same name, or same files (renamed)
    for gone_folder in sorted(gone_folders):
        normalized_gone_folder = database.normalize_path(gone_folder)

        if not any(database.is_inside(path, normalized_gone_folder) for path in paths_with_rules):
            continue

        if any(database.is_inside(normalized_gone_folder, database.normalize_path(old)) for old, _new in moves):
            # Inside a folder that was already moved
            continue

        old_files = {
            os.path.basename(real_path): file_data[1] for real_path, file_data in shared_files.items()
            if os.path.dirname(real_path) == gone_folder
        }
        candidates = []

        for new_folder in new_folders:
            same_files = bool(old_files) and list_files(new_folder) == old_files
            same_name = os.path.basename(new_folder) == os.path.basename(gone_folder)

            if same_files or (same_name and not old_files):
                candidates.append(new_folder)

        if len(candidates) == 1:
            moves.append((gone_folder, candidates[0]))

    # Single files with a rule, moved to another folder that still exists
    for rule_path in paths_with_rules:
        if any(database.is_inside(rule_path, database.normalize_path(old)) for old, _new in moves):
            continue

        for real_path, file_data in shared_files.items():
            if database.normalize_path(real_path) != rule_path or os.path.exists(encode_path(real_path)):
                continue

            folder_path, basename = os.path.split(real_path)

            if folder_path in new_snapshot and not os.path.exists(encode_path(folder_path)):
                # In an unplugged disk. Another file like it is a copy, and the lock has to be here when it's back
                break

            candidates = [
                os.path.join(folder_path, basename) for folder_path in new_snapshot
                if old_snapshot.get(folder_path) != new_snapshot[folder_path]
                and list_files(folder_path).get(basename) == file_data[1]
            ]

            if len(candidates) == 1:
                moves.append((real_path, candidates[0]))
            break

    return moves


def forget_changed_folders(snapshot, start_time, end_time) -> None:
    """Folders that changed while they were scanned: the scan may have read them before, so the next look has to see
    them as changed. Not those with a time to come, that would always be scanned again."""

    for folder_path, mtime in snapshot.items():
        if mtime is not None and start_time - 1 <= mtime <= end_time:
            snapshot[folder_path] = None


class FolderWatcher:

    ARRIVAL_DELAY = 3       # seconds, so that songs that finish together are scanned together
    SCAN_TIME_FACTOR = 10   # with a large collection, song after song, at most a tenth of the time is spent scanning

    __slots__ = ("_snapshot", "_timer_id", "_is_checking", "_arrival_timer_id", "_has_arrivals", "_scan_start_time",
                 "_scan_duration", "_scan_end")

    def __init__(self):

        self._snapshot = None
        self._timer_id = None
        self._is_checking = False
        self._arrival_timer_id = None
        self._has_arrivals = False
        self._scan_start_time = None
        self._scan_duration = 0
        self._scan_end = 0

        for event_name, callback in (
            ("quit", self._quit),
            ("shares-ready", self._shares_ready),
            ("shares-scanning", self._shares_scanning),
            ("souldigger-download-finished", self._download_finished),
            ("souldigger-folders-changed", self.folders_changed)
        ):
            events.connect(event_name, callback)

    @staticmethod
    def _get_root_paths():
        return [folder_path for shares in core.shares.get_shared_folders() for _name, folder_path, *_unused in shares]

    def _shares_scanning(self, folder_count=None) -> None:

        if folder_count is None:
            # It starts. What has arrived until now is in it
            self._scan_start_time = time.time()
            self._has_arrivals = False

    def _shares_ready(self, _successful: bool) -> None:

        start_time = self._scan_start_time
        self._scan_start_time = None
        self._scan_end = time.monotonic()
        self._scan_duration = max(0, time.time() - start_time) if start_time is not None else 0

        if self._has_arrivals:
            self._schedule_arrivals()

        if self._timer_id is None:
            interval = config.sections["souldigger"]["watch_interval"]

            if interval > 0:
                self._timer_id = events.schedule(delay=interval, callback=self.check, repeat=True)

        # A fresh picture after every scan
        root_paths = self._get_root_paths()
        threading.Thread(target=self._set_snapshot, args=(root_paths, start_time, time.time()), name="DigsikahWatcher",
                         daemon=True).start()

    def _set_snapshot(self, root_paths, start_time, end_time) -> None:

        snapshot, _unavailable_paths = look_at_folders(root_paths, self._snapshot)

        if start_time is not None:
            forget_changed_folders(snapshot, start_time, end_time)

        self._snapshot = snapshot

    def _quit(self) -> None:

        for timer_id in (self._timer_id, self._arrival_timer_id):
            events.cancel_scheduled(timer_id)

        self._timer_id = self._arrival_timer_id = None
        self._has_arrivals = False

    # What you download #

    def _download_finished(self, _username, _virtual_path, file_path, *_args) -> None:

        if (not file_path or config.sections["souldigger"]["watch_interval"] <= 0
                or core.shares.find_shared_folder(os.path.dirname(file_path)) is None):
            return

        self._has_arrivals = True

        if not core.shares.rescanning:
            self._schedule_arrivals()

    def _schedule_arrivals(self) -> None:

        if self._arrival_timer_id is None:
            next_scan = self._scan_end + self._scan_duration * self.SCAN_TIME_FACTOR
            delay = max(self.ARRIVAL_DELAY, next_scan - time.monotonic())
            self._arrival_timer_id = events.schedule(delay=delay, callback=self._check_arrivals)

    def _check_arrivals(self) -> None:

        self._arrival_timer_id = None

        if not self._has_arrivals or core.shares.rescanning:
            # Scanned meanwhile, or when this scan ends
            return

        if self._is_checking or self._snapshot is None:
            self._schedule_arrivals()
            return

        self.check()

    def check(self) -> None:
        """Look for changes without blocking the program."""

        if self._is_checking or self._snapshot is None or core.shares.rescanning:
            return

        self._is_checking = True
        threading.Thread(target=self._check_thread, args=(self._get_root_paths(), self._snapshot),
                         name="DigsikahWatcher", daemon=True).start()

    def _check_thread(self, root_paths, old_snapshot) -> None:

        try:
            new_snapshot, unavailable_paths = look_at_folders(root_paths, old_snapshot)
        finally:
            self._is_checking = False

        events.invoke_main_thread(self._checked, old_snapshot, new_snapshot, unavailable_paths)

    def _checked(self, old_snapshot, new_snapshot, unavailable_paths) -> None:

        if core.shares.rescanning:
            # The scan sees it all, and says what it can't read
            return

        # A disk that is back is scanned even if its folders look the same: files can have been changed elsewhere
        has_returned = any(folder_path not in unavailable_paths
                           for _virtual_name, folder_path in core.shares.unavailable_shares)
        core.shares.set_unavailable_folders(unavailable_paths)

        if has_returned or self._has_arrivals or new_snapshot != old_snapshot:
            events.emit("souldigger-folders-changed", old_snapshot, new_snapshot)

    def folders_changed(self, old_snapshot, new_snapshot) -> None:
        """In the main thread: move rules of moved folders, then rescan."""

        database = core.souldigger.db if core.souldigger is not None else None

        if database is not None:
            shared_files = {}

            for destination in ("public_files", "buddy_files", "trusted_files"):
                files = core.shares.share_dbs.get(destination, {})
                shared_files.update((real_path, files[real_path]) for real_path in files)

            for old_path, new_path in find_moved_paths(database, old_snapshot, new_snapshot, shared_files):
                database.move_path(old_path, new_path)
                log.add(_("Moved locks and access from %(old)s to %(new)s"), {"old": old_path, "new": new_path})

                if core.filechecker is not None:
                    core.filechecker.forget_places()

        self._snapshot = new_snapshot
        core.shares.rescan_shares()
