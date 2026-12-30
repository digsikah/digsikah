# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2016 Mutnick <muhing@yahoo.com>
# SPDX-FileCopyrightText: 2013 eLvErDe <gandalf@le-vert.net>
# SPDX-FileCopyrightText: 2008-2012 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2009 hedonist <ak@sensi.org>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-FileCopyrightText: 2001-2003 Alexander Kanavin
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import errno
import json
import os
import sys
import re
import shutil
import time

try:
    # Try faster module import first, if available
    from _md5 import md5  # pylint: disable=import-private-name
except ImportError:
    from hashlib import md5

from collections import defaultdict
from dataclasses import dataclass
from socket import socket
from threading import Thread

from pynicotine import sdrename
from pynicotine import sdsafety
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.events import StopEventPropagation
from pynicotine.i18n import elide_before_name
from pynicotine.logfacility import log
from pynicotine.notifications import make_target
from pynicotine.sddb import DatabaseError
from pynicotine.sdquality import pack_quality
from pynicotine.sdsongs import count_songs
from pynicotine.sdsongs import has_quality
from pynicotine.sdsongs import is_song
from pynicotine.sdsongs import read_quality
from pynicotine.sdtitles import get_folder_title
from pynicotine.sdtitles import get_full_song_title
from pynicotine.slskmessages import (
    AddAllowedResponse,
    ConnectionType,
    CloseConnection,
    DownloadFile,
    FileAttributes,
    FileOffset,
    FolderContentsRequest,
    FolderContentsResponse,
    GetPeerAddress,
    GetUserStatus,
    Login,
    PlaceInQueueRequest,
    PlaceInQueueResponse,
    QueueUpload,
    RemoveAllowedResponse,
    SetDownloadLimit,
    ServerDisconnect,
    TransferDirection,
    TransferRejectReason,
    TransferRequest,
    TransferResponse,
    UploadDenied,
    UploadFailed,
    UserStatus,
    increment_token,
    initial_token
)
from pynicotine.transfers import (
    StatType,
    Transfer,
    Transfers,
    TransferStatus
)
from pynicotine.utils import (
    REPLACEMENTCHAR,
    clean_file,
    encode_path,
    execute_command,
    humanize,
    safe_path_join,
    truncate_string_byte
)


@dataclass(slots=True, eq=False)
class RequestedFolder:
    username: str
    folder_path: str
    request_timer_id: int | None = None
    has_retried: bool = False
    legacy_attempt: bool = False


class Downloads(Transfers):
    __slots__ = ("_download_filter_regex", "_requested_folders", "_requested_folder_token",
                 "_folder_basename_byte_limits", "_pending_queue_messages", "_download_queue_timer_id",
                 "_retry_connection_downloads_timer_id", "_retry_io_downloads_timer_id",
                 "_queue_full_retry_times", "_holding_limited_user", "_queue_full_timer_id",
                 "_unverified_requests", "_folder_errors", "_save_soon_id", "downloads_being_cleared",
                 "_cleared_incomplete_sizes", "_num_unavailable_shares")

    # Nothing else of the album is on its way: a file your filters skip never arrives
    ALBUM_DONE_STATUSES = {TransferStatus.FINISHED, TransferStatus.FILTERED}

    MAX_UNVERIFIED_REQUESTS = 200

    # Seconds for the list of a folder, the first time and the second: together, more than what connecting to the user
    # can take (Soulseek.INDIRECT_REQUEST_TIMEOUT), or a slow one would be taken for one who doesn't answer
    FOLDER_REQUEST_DELAY = 10
    FOLDER_REQUEST_RETRY_DELAY = 20

    QUEUE_FULL_RETRY_DELAY = 15 * 60
    SAVE_SOON_DELAY = 15
    FOLDER_ERROR_WINDOW = 10 * 60  # The same problem with the disk is told once, however many files it stops

    def __init__(self):

        super().__init__(name="downloads")

        self._download_filter_regex = None
        self._requested_folders = defaultdict(dict)
        self._requested_folder_token = initial_token()
        self._folder_basename_byte_limits = {}
        self._pending_queue_messages = {}

        self._download_queue_timer_id = None
        self._retry_connection_downloads_timer_id = None
        self._retry_io_downloads_timer_id = None
        self._num_unavailable_shares = 0
        self._queue_full_retry_times = {}  # username: when we try again
        self._holding_limited_user = None
        self._queue_full_timer_id = None
        self._save_soon_id = None
        self._unverified_requests = {}  # username: requests to send us files, until we know where the user is
        self._folder_errors = {}  # whether the disk is full: when we told you
        self._cleared_incomplete_sizes = {}  # the size of the files left halfway when you took them off the list
        self.downloads_being_cleared = frozenset()  # off the list on the screen, while "Undo" can bring them back

        for event_name, callback in (
            ("download-file-error", self._download_file_error),
            ("file-connection-closed", self._file_connection_closed),
            ("file-download-init", self._file_download_init),
            ("file-download-progress", self._file_download_progress),
            ("folder-contents-response", self._folder_contents_response),
            ("peer-address", self._get_peer_address),
            ("peer-connection-closed", self._peer_connection_closed),
            ("peer-connection-error", self._peer_connection_error),
            ("place-in-queue-response", self._place_in_queue_response),
            ("set-connection-stats", self._set_connection_stats),
            ("shares-ready", self._shares_ready),
            ("shares-unavailable", self._shares_unavailable),
            ("transfer-request", self._transfer_request),
            ("upload-denied", self._upload_denied),
            ("upload-failed", self._upload_failed),
            ("user-status", self._user_status)
        ):
            events.connect(event_name, callback)

    def _start(self) -> None:
        super()._start()
        self.update_download_filters()
        self._find_missing_qualities()

    def _append_transfer(self, transfer: Transfer) -> None:
        super()._append_transfer(transfer)
        self._save_transfers_soon()

    def _save_transfers_soon(self) -> None:
        """What you add, what starts and what finishes is written a few seconds later, not at the next regular save, so
        that a power cut doesn't make you look for the same music again. Many changes in a row are one save."""

        if self._save_soon_id is None and self._allow_saving_transfers:
            self._save_soon_id = events.schedule(delay=self.SAVE_SOON_DELAY, callback=self._save_transfers)

    def _save_transfers(self) -> None:

        if self._save_soon_id is not None:
            events.cancel_scheduled(self._save_soon_id)
            self._save_soon_id = None

        super()._save_transfers()

    def _quit(self) -> None:

        self._delete_stale_incomplete_downloads()

        super()._quit()

        self._folder_basename_byte_limits.clear()

    def _server_login(self, msg: Login) -> None:

        if not msg.success:
            return

        super()._server_login(msg)

        # Request queue position of queued downloads every 5 minutes
        self._download_queue_timer_id = events.schedule(
            delay=300, callback=self._request_queue_positions, repeat=True)

        # Retry downloads failed due to connection issues every 3 minutes
        self._retry_connection_downloads_timer_id = events.schedule(
            delay=180, callback=self._retry_failed_connection_downloads, repeat=True)

        # Retry downloads failed due to file I/O errors every 15 minutes
        self._retry_io_downloads_timer_id = events.schedule(
            delay=900, callback=self._retry_failed_io_downloads, repeat=True)

        # Downloads rejected because the queue was full go back to the queue by themselves
        self._queue_full_timer_id = events.schedule(
            delay=60, callback=self._retry_queue_full_downloads, repeat=True)

    def _server_disconnect(self, msg: ServerDisconnect) -> None:

        super()._server_disconnect(msg)

        for timer_id in (
            self._download_queue_timer_id,
            self._retry_connection_downloads_timer_id,
            self._retry_io_downloads_timer_id,
            self._queue_full_timer_id
        ):
            events.cancel_scheduled(timer_id)

        self._queue_full_retry_times.clear()
        self._unverified_requests.clear()

        for user_requested_folders in self._requested_folders.values():
            for requested_folder in user_requested_folders.values():
                if requested_folder.request_timer_id is None:
                    continue

                events.cancel_scheduled(requested_folder.request_timer_id)
                requested_folder.request_timer_id = None

        self._requested_folders.clear()

    # Load Transfers #

    def _get_transfer_list_file_path(self) -> str:

        downloads_file_1_4_2 = os.path.join(config.data_folder_path, "config.transfers.pickle")
        downloads_file_1_4_1 = os.path.join(config.data_folder_path, "transfers.pickle")

        if os.path.exists(encode_path(self.transfers_file_path)):
            # New file format
            return self.transfers_file_path

        if os.path.exists(encode_path(downloads_file_1_4_2)):
            # Nicotine+ 1.4.2+
            return downloads_file_1_4_2

        if os.path.exists(encode_path(downloads_file_1_4_1)):
            # Nicotine <=1.4.1
            return downloads_file_1_4_1

        # Fall back to new file format
        return self.transfers_file_path

    def _load_transfers(self) -> None:

        load_func = self._load_transfers_file
        transfers_file_path = self._get_transfer_list_file_path()

        if transfers_file_path != self.transfers_file_path:
            load_func = self._load_legacy_transfers_file

        for transfer in self._get_stored_transfers(transfers_file_path, load_func):
            self._append_transfer(transfer)

            if transfer.status == TransferStatus.USER_LOGGED_OFF:
                # Mark transfer as failed in order to resume it when connected
                self._fail_transfer(transfer)

    # Quality #

    QUALITY_BATCH_SIZE = 50

    @staticmethod
    def _lacks_quality(transfer: Transfer) -> bool:
        return is_song(transfer.virtual_path) and not has_quality(transfer.file_attributes)

    def _find_missing_qualities(self) -> None:
        """Many clients don't send the quality with the contents of a folder. The songs already here say it
        themselves; reading them all takes a while, so it's done apart."""

        transfers = [transfer for transfer in self.transfers.values()
                     if transfer.status == TransferStatus.FINISHED and self._lacks_quality(transfer)]

        if transfers:
            Thread(target=self._read_missing_qualities, args=(transfers,), name="DigsikahQualities",
                   daemon=True).start()

    def _read_missing_qualities(self, transfers: list[Transfer]) -> None:

        staging_folder_path = os.path.join(self.get_incomplete_download_folder(), self.ALBUM_STAGING_FOLDER)
        found = []

        for transfer in transfers:
            try:
                file_path = self.get_current_download_file_path(transfer)

            except OSError:
                continue

            if file_path.startswith(staging_folder_path):
                # It can move at any moment, and Windows doesn't move a file that is open
                continue

            attributes = read_quality(encode_path(file_path))

            if attributes is not None:
                found.append((transfer, attributes))

            if len(found) >= self.QUALITY_BATCH_SIZE:
                events.invoke_main_thread(self._set_qualities, found)
                found = []

        if found:
            events.invoke_main_thread(self._set_qualities, found)

    def _set_qualities(self, found: list[tuple[Transfer, FileAttributes]]) -> None:

        database = getattr(core.souldigger, "db", None)

        for transfer, attributes in found:
            if self.transfers.get(transfer.username + transfer.virtual_path) is not transfer:
                # Taken off the list meanwhile
                continue

            transfer.file_attributes = attributes
            self._update_transfer(transfer)

        if database is not None and database.is_open:
            database.set_missing_qualities([
                (transfer.username, transfer.virtual_path, pack_quality(attributes))
                for transfer, attributes in found])

    # File Actions #

    def _open_incomplete_transfer(self, transfer: Transfer):

        username = transfer.username
        virtual_path = transfer.virtual_path
        incomplete_folder_path = self.get_incomplete_download_folder()
        offset = 0

        try:
            incomplete_folder_path_encoded = encode_path(incomplete_folder_path)

            if not os.path.isdir(incomplete_folder_path_encoded):
                os.makedirs(incomplete_folder_path_encoded)

                if not config.sections["transfers"]["incompletedir"]:
                    self._hide_folder(incomplete_folder_path_encoded)

            incomplete_file_path = self.get_incomplete_download_file_path(username, virtual_path)
            transfer.file_handle = open(encode_path(incomplete_file_path), "ab+")  # pylint: disable=consider-using-with

            try:
                import fcntl
                try:
                    fcntl.lockf(transfer.file_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as error:
                    log.add(_("Can't get an exclusive lock on file - I/O error: %s"), error)
            except ImportError:
                pass

            # Seek to the end of the file for resuming the download
            offset = transfer.file_handle.seek(0, os.SEEK_END)

            if transfer.size_changed or offset > transfer.size > 0:
                # Remote user sent a different file size than we originally requested,
                # wipe any existing data in the incomplete file to avoid corruption
                transfer.file_handle.truncate(0)
                offset = transfer.file_handle.seek(0, os.SEEK_END)
                transfer.size_changed = False

        except OSError as error:
            log.add(_("Cannot save file in %(folder_path)s: %(error)s"), {
                "folder_path": incomplete_folder_path,
                "error": error
            })
            incomplete_file_path = None
            self._abort_transfer(transfer, status=TransferStatus.DOWNLOAD_FOLDER_ERROR)
            self._report_folder_error(error, incomplete_folder_path)

        return incomplete_file_path, offset

    def _discard_incomplete_file(self, transfer: Transfer) -> None:
        """What we have is the beginning of another file, with another size: the rest of this one doesn't go after it.
        Deleted now and not when the file starts to arrive: that attempt can fail, and the next one wouldn't know."""

        transfer.size_changed = True
        transfer.current_byte_offset = None

        try:
            os.remove(encode_path(self.get_incomplete_download_file_path(transfer.username, transfer.virtual_path)))

        except FileNotFoundError:
            pass

        except OSError as error:
            log.add_transfer("Cannot delete incomplete download %s: %s", (transfer.virtual_path, error))
            return

        transfer.size_changed = False

    @staticmethod
    def _get_saved_size(transfer: Transfer) -> int | None:

        try:
            return os.fstat(transfer.file_handle.fileno()).st_size

        except OSError:
            return None

    @staticmethod
    def _get_unsaved_error(transfer: Transfer) -> OSError | None:
        """Why the file isn't whole on the disk, if it isn't. The last bytes can still be in memory when they have all
        arrived, and with the disk full they don't fit."""

        try:
            transfer.file_handle.flush()
            size = os.fstat(transfer.file_handle.fileno()).st_size

        except OSError as error:
            return error

        if size < transfer.size:
            return OSError(errno.EIO, os.strerror(errno.EIO))

        return None

    # Problems with the disk #

    @staticmethod
    def _is_disk_full(error) -> bool:
        # 112 and 39: how Windows says it
        return (getattr(error, "errno", None) in {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}
                or getattr(error, "winerror", None) in {112, 39})

    def _report_folder_error(self, error, folder_path: str) -> None:
        """One notice for each problem, not for each file. It's told again if it comes back once it was solved."""

        is_full = self._is_disk_full(error)

        if is_full in self._folder_errors:
            return

        self._folder_errors[is_full] = time.monotonic()
        events.emit("souldigger-folder-error", folder_path, is_full)

    def _forget_folder_errors(self) -> None:
        """A file has been saved. Not right after telling you: with the disk almost full, small files still fit."""

        for is_full, told_at in list(self._folder_errors.items()):
            if time.monotonic() - told_at > self.FOLDER_ERROR_WINDOW:
                del self._folder_errors[is_full]

    def _move_file(self, file_path: bytes, new_file_path: bytes) -> None:
        """Between two disks it's a copy: if it stops halfway, half a file doesn't stay there."""

        existed = os.path.lexists(new_file_path)

        try:
            shutil.move(file_path, new_file_path)

        except OSError:
            if not existed and os.path.lexists(file_path):
                try:
                    os.remove(new_file_path)
                except OSError:
                    pass

            raise

        self._forget_folder_errors()

    # Albums arrive whole #

    ALBUM_STAGING_FOLDER = "Digsikah albums"
    ALBUM_STAGING_INFO = "souldigger-album.json"

    def _is_album_download(self, transfer: Transfer) -> bool:
        """Files of a folder download. Single files go straight to their folder."""

        folder_path = transfer.folder_path
        return bool(folder_path) and folder_path != self.get_default_download_folder(transfer.username)

    def _get_album_staging_folder(self, folder_path: str) -> str:

        folder_hash = md5(folder_path.encode("utf-8", "replace")).hexdigest()
        return safe_path_join(self.get_incomplete_download_folder(), self.ALBUM_STAGING_FOLDER, folder_hash)

    def _album_has_unfinished_files(self, transfer: Transfer) -> bool:

        return any(
            other is not transfer and other.folder_path == transfer.folder_path
            and other.status not in self.ALBUM_DONE_STATUSES
            for other in self.transfers.values()
        )

    def _read_album_staging_info(self, staging_folder_path: str) -> dict:

        info = self._load_album_staging_info(self._get_album_staging_info_path(staging_folder_path))

        if info is not None:
            return info

        # Earlier versions kept it among the files of the album, which have the names someone else gave them: from
        # there, only what doesn't say where the files go
        info = self._load_album_staging_info(os.path.join(staging_folder_path, self.ALBUM_STAGING_INFO)) or {}
        destination, files = info.get("destination"), info.get("files")

        if (not isinstance(destination, str) or not isinstance(files, dict)
                or self._get_album_staging_folder(destination) != staging_folder_path
                or not all(isinstance(values, list) and len(values) == 3 for values in files.values())):
            return {}

        return {"destination": destination, "files": files}

    def _get_album_staging_info_path(self, staging_folder_path: str) -> str:
        """Beside the folder and not in it, where a file of the album could take its place."""
        return staging_folder_path + ".json"

    @staticmethod
    def _load_album_staging_info(info_file_path: str) -> dict | None:

        try:
            with open(encode_path(info_file_path), encoding="utf-8") as file_handle:
                info = json.load(file_handle)

        except (OSError, ValueError):
            return None

        return info if isinstance(info, dict) else None

    def _write_album_staging_info(self, staging_folder_path: str, info: dict) -> None:

        # On the side first: with the disk full, the one that was there isn't lost
        info_file_path = self._get_album_staging_info_path(staging_folder_path)
        new_info_file_path = encode_path(info_file_path + ".new")

        with open(new_info_file_path, "w", encoding="utf-8") as file_handle:
            json.dump(info, file_handle, ensure_ascii=False)

        os.replace(new_info_file_path, encode_path(info_file_path))

    def _stage_album_file(self, transfer: Transfer, incomplete_file_path) -> str | None:
        """Keep a finished file of an album aside until the album is whole."""

        staging_folder_path = self._get_album_staging_folder(transfer.folder_path)
        info = self._read_album_staging_info(staging_folder_path)
        source = [transfer.username, transfer.virtual_path, transfer.size]

        # The program can stop suddenly after keeping a file aside and before saving the list: it's downloaded again,
        # and goes in the place of the one that was there
        basename = next(
            (basename for basename, file_source in info.get("files", {}).items() if file_source == source), None
        ) or self.get_download_basename(transfer.virtual_path, staging_folder_path, avoid_conflict=True)
        staged_file_path = safe_path_join(staging_folder_path, basename)

        try:
            os.makedirs(encode_path(staging_folder_path), exist_ok=True)

            info["destination"] = transfer.folder_path
            info.setdefault("files", {})[basename] = source
            info.setdefault("qualities", {})[basename] = pack_quality(transfer.file_attributes)
            self._write_album_staging_info(staging_folder_path, info)
            self._move_file(incomplete_file_path, encode_path(staged_file_path))

        except OSError as error:
            log.add(_("Couldn't move '%(tempfile)s' to '%(file)s': %(error)s"), {
                "tempfile": incomplete_file_path.decode("utf-8", "replace"),
                "file": staged_file_path,
                "error": error
            })
            return None

        log.add_transfer("Album not complete yet, keeping %s aside", staged_file_path)
        return staged_file_path

    def _move_album_when_whole(self, folder_path: str, last_transfer: Transfer | None = None) -> bool:
        """Move the files kept aside to the album's folder, once nothing else of the
        album is on its way (or when the album is taken off the list: what's there).
        last_transfer: the one that has just finished. True if there was something aside: either the album has been
        told, or it couldn't be moved whole and it's tried again later."""

        if not folder_path:
            return False

        if any(
            transfer.folder_path == folder_path and transfer.status not in self.ALBUM_DONE_STATUSES
            for transfer in self.transfers.values()
        ):
            return False

        staging_folder_path = self._get_album_staging_folder(folder_path)

        if not os.path.isdir(encode_path(staging_folder_path)):
            return False

        info = self._read_album_staging_info(staging_folder_path)
        destination = info.get("destination") or folder_path
        files = info.get("files", {})
        new_names = self._get_album_new_names(staging_folder_path, files) if sdrename.is_enabled() else {}

        # What an earlier try that stopped halfway left in its place
        file_paths = info.get("moved") or {}

        if file_paths and info.get("final_destination"):
            destination = info["final_destination"]

        elif new_names.get(None):
            # The album folder, from the tags, under the download folder (or where you chose)
            username = next(iter(files.values()), (None,))[0]
            root_folder_path = self.get_default_download_folder(username)

            if not destination.startswith(root_folder_path.rstrip(os.sep) + os.sep):
                root_folder_path = os.path.dirname(destination)

            destination = safe_path_join(root_folder_path, *new_names[None])

        moved_files = []
        folder_error = None

        try:
            os.makedirs(encode_path(destination), exist_ok=True)

            with os.scandir(encode_path(staging_folder_path)) as entries:
                for entry in entries:
                    basename = entry.name.decode("utf-8", "replace") if isinstance(entry.name, bytes) else entry.name

                    if not entry.is_file() or (basename == self.ALBUM_STAGING_INFO and basename not in files):
                        continue

                    final_basename = self.get_download_basename(
                        new_names.get(basename) or basename, destination, avoid_conflict=True)
                    final_file_path = safe_path_join(destination, final_basename)
                    self._move_file(entry.path, encode_path(final_file_path))
                    moved_files.append((basename, final_file_path))
                    sdsafety.mark_as_downloaded(encode_path(final_file_path))

        except OSError as error:
            folder_error = error
            log.add(_("Couldn't move the album to '%(folder)s': %(error)s"), {
                "folder": destination,
                "error": error
            })

        for basename, final_file_path in moved_files:
            username, virtual_path, size = files.get(basename, (None, None, None))

            if username is None:
                continue

            if new_names:
                # So that Transfers still finds it
                sdrename.remember(username, virtual_path, final_file_path)

            self._file_downloaded_actions(username, final_file_path, notify=False)
            core.pluginhandler.download_finished_notification(username, virtual_path, final_file_path)
            events.emit("souldigger-download-finished", username, virtual_path, final_file_path, size,
                        info.get("qualities", {}).get(basename))

        username = next(iter(files.values()), (None,))[0]
        file_paths.update({files[basename][1]: path for basename, path in moved_files if basename in files})
        num_folder_songs = max([info.get("num_folder_songs", 0)] + [
            transfer.num_folder_songs for transfer in self.transfers.values() if transfer.folder_path == folder_path])

        if last_transfer is not None:
            file_paths.setdefault(last_transfer.virtual_path, None)
            num_folder_songs = max(num_folder_songs, last_transfer.num_folder_songs)

        if folder_error is not None:
            # The rest stays aside, and nobody says that the album is here
            info.update(moved=file_paths, final_destination=destination if moved_files or info.get("moved") else None,
                        num_folder_songs=num_folder_songs)

            try:
                self._write_album_staging_info(staging_folder_path, info)
            except OSError as error:
                log.add_debug("Cannot write down what's left of the album in %s: %s", (staging_folder_path, error))

            self._report_folder_error(folder_error, destination)
            return True

        try:
            for info_file_path in (self._get_album_staging_info_path(staging_folder_path),
                                   os.path.join(staging_folder_path, self.ALBUM_STAGING_INFO)):
                if os.path.lexists(encode_path(info_file_path)):
                    os.remove(encode_path(info_file_path))

            os.rmdir(encode_path(staging_folder_path))

        except OSError as error:
            # The album is in its place all the same
            log.add_debug("Cannot delete the folder %s: %s", (staging_folder_path, error))

        if not moved_files and not info.get("moved"):
            return False

        log.add_download(_("Download complete, moved to %s"), destination)

        if username:
            self._folder_downloaded_actions(username, destination, file_paths, num_folder_songs)

        return True

    def _retry_waiting_albums(self) -> None:
        """The whole albums that couldn't be moved to their folder, because of the disk."""

        if not self._allow_saving_transfers:
            # Without the list, we don't know what's missing from each one
            return

        staging_folder_path = os.path.join(self.get_incomplete_download_folder(), self.ALBUM_STAGING_FOLDER)

        try:
            with os.scandir(encode_path(staging_folder_path)) as entries:
                # Only the names: on Windows, their paths start with \\?\ and are never the same as ours
                names = [os.fsdecode(entry.name) for entry in entries if entry.is_dir()]

        except OSError:
            return

        for name in names:
            folder_path = safe_path_join(self.get_incomplete_download_folder(), self.ALBUM_STAGING_FOLDER, name)
            destination = self._read_album_staging_info(folder_path).get("destination")

            if destination and self._get_album_staging_folder(destination) == folder_path:
                self._move_album_when_whole(destination)

    @staticmethod
    def _get_album_new_names(staging_folder_path, files):
        """New names for the files kept aside, and under None the album folder."""

        new_names = {}
        folder_parts = None

        for basename, (username, virtual_path, _size) in sorted(files.items()):
            file_path = os.path.join(staging_folder_path, basename)
            values = sdrename.read_tags(file_path, username)
            new_name = sdrename.get_file_name(file_path, values, username)

            if new_name and new_name != basename:
                new_names[basename] = new_name

            if folder_parts is None and values.get("artist") and values.get("album"):
                folder_name = virtual_path.rpartition("\\")[0].rpartition("\\")[2]
                folder_parts = sdrename.get_folder_parts(folder_name, values, username)

        if folder_parts is None and files:
            # No file with artist and album: at most, the original folder name cleaned up
            username, virtual_path, _size = next(iter(files.values()))
            folder_name = virtual_path.rpartition("\\")[0].rpartition("\\")[2]
            folder_parts = sdrename.get_folder_parts(folder_name, {}, username)

        if folder_parts:
            new_names[None] = folder_parts

        return new_names

    def _rename_loose_file(self, username, virtual_path, file_path):

        values = sdrename.read_tags(file_path, username)
        new_name = sdrename.get_file_name(file_path, values, username)
        folder_path, basename = os.path.split(file_path)

        if not new_name or new_name == basename:
            return file_path

        new_basename = self.get_download_basename(new_name, folder_path, avoid_conflict=True)
        new_file_path = safe_path_join(folder_path, new_basename)
        try:
            shutil.move(encode_path(file_path), encode_path(new_file_path))

        except OSError as error:
            log.add(_("Couldn't rename '%(file)s': %(error)s"), {"file": file_path, "error": error})
            return file_path

        sdrename.remember(username, virtual_path, new_file_path)
        return new_file_path

    def _move_finished_transfer(self, transfer: Transfer, incomplete_file_path):

        download_folder_path = transfer.folder_path or self.get_loose_file_folder(transfer)
        download_folder_path_encoded = encode_path(download_folder_path)

        download_basename = self.get_download_basename(transfer.virtual_path, download_folder_path, avoid_conflict=True)
        download_file_path = safe_path_join(download_folder_path, download_basename)

        try:
            if not os.path.isdir(download_folder_path_encoded):
                os.makedirs(download_folder_path_encoded)

            self._move_file(incomplete_file_path, encode_path(download_file_path))

            # Marked as coming from the internet, as browsers do
            sdsafety.mark_as_downloaded(encode_path(download_file_path))

        except OSError as error:
            log.add(
                _("Couldn't move '%(tempfile)s' to '%(file)s': %(error)s"), {
                    "tempfile": incomplete_file_path.decode("utf-8", "replace"),
                    "file": download_file_path,
                    "error": error
                }
            )
            self._abort_transfer(transfer, status=TransferStatus.DOWNLOAD_FOLDER_ERROR)
            self._report_folder_error(error, download_folder_path)
            return None

        return download_file_path

    # Filters/Limits #

    def update_download_filters(self) -> None:

        if not config.sections["transfers"]["enablefilters"]:
            self._download_filter_regex = None
            return

        download_filters = []
        num_failed_filters = 0

        for item in sorted(config.sections["transfers"]["downloadfilters"]):
            dfilter, escaped = item

            if escaped:
                escaped_filter = re.escape(dfilter).replace("\\*", ".*")
                download_filters.append(escaped_filter)
                continue

            try:
                re.compile(f"({dfilter})")

            except re.error:
                num_failed_filters += 1
                continue

            download_filters.append(dfilter)

        self._download_filter_regex = re.compile("(\\\\(" + "|".join(download_filters) + ")$)", flags=re.IGNORECASE)

        if not num_failed_filters:
            return

        log.add(
            ngettext(
                "%(num)s download filter contains an invalid regular expression",
                "%(num)s download filters contain invalid regular expressions",
                num_failed_filters
            ), {"num": num_failed_filters}
        )

    def update_transfer_limits(self) -> None:

        events.emit("update-download-limits")

        use_speed_limit = config.sections["transfers"]["use_download_speed_limit"]

        if use_speed_limit == "primary":
            speed_limit = config.sections["transfers"]["downloadlimit"]

        elif use_speed_limit == "alternative":
            speed_limit = config.sections["transfers"]["downloadlimitalt"]

        else:
            speed_limit = 0

        core.send_message_to_network_thread(SetDownloadLimit(speed_limit))

    # Transfer Actions #

    def _update_transfer(self, transfer: Transfer, update_parent: bool = True) -> None:
        events.emit("update-download", transfer, update_parent)

    def _filter_transfer(self, transfer: Transfer) -> None:

        log.add_transfer("Filtering: %s", transfer.virtual_path)

        if not self._auto_clear_transfer(transfer):
            self._abort_transfer(transfer, status=TransferStatus.FILTERED)

    def _enqueue_transfer(self, transfer: Transfer, bypass_filter: bool = False) -> bool:

        username = transfer.username
        virtual_path = transfer.virtual_path
        size = transfer.size

        if (transfer.status != TransferStatus.FINISHED
                and transfer.current_byte_offset is not None and transfer.current_byte_offset >= transfer.size):
            incomplete_file_path, offset = self._open_incomplete_transfer(transfer)

            if not incomplete_file_path:
                # File I/O error in incomplete download folder
                return False

            if offset >= transfer.size:
                # File was already downloaded previously, but not successfully moved to the final download
                # destination. Attempt to move it again.
                self._finish_transfer(transfer)
                return False

            self._close_file(transfer)

        if (not bypass_filter and self._download_filter_regex is not None
                and self._download_filter_regex.search(virtual_path) is not None):
            self._filter_transfer(transfer)
            return False

        _file_path, file_exists = self.get_complete_download_file_path(
            username, virtual_path, size, transfer.folder_path or self.get_loose_file_folder(transfer))

        if file_exists:
            # File was already downloaded previously, mark as finished
            self._finish_transfer(transfer)
            return False

        if UserStatus.OFFLINE in (core.users.login_status, core.users.statuses.get(username)):
            # Either we are offline or the user we want to download from is
            self._abort_transfer(transfer, status=TransferStatus.USER_LOGGED_OFF)
            return False

        if core.leechrules is not None and core.leechrules.own_downloads_blocked():
            # You share less than your own minimum. It starts by itself when you reach it.
            self._abort_transfer(transfer, status=TransferStatus.NOT_ENOUGH_SHARED_FILES)
            return False

        log.add_transfer("Adding file %s from user %s to download queue", (virtual_path, username))

        super()._enqueue_transfer(transfer)

        msg = QueueUpload(file_path=virtual_path, legacy_client=transfer.legacy_attempt)

        if not core.shares.initialized:
            # Remain queued locally until our shares have initialized, to prevent invalid
            # messages about not sharing any files
            self._pending_queue_messages[transfer] = msg
        else:
            core.send_message_to_peer(username, msg)

        return True

    def get_queue_full_retry_time(self, username: str) -> float | None:
        """When downloads rejected by a full queue go back to the queue."""
        return self._queue_full_retry_times.get(username)

    def _retry_queue_full_downloads(self) -> None:

        current_time = time.time()

        for username, retry_time in self._queue_full_retry_times.copy().items():
            if retry_time > current_time:
                continue

            del self._queue_full_retry_times[username]

            if username in self.queued_users:
                # Still waiting in their queue: these go back when that's done
                continue

            if username not in self._user_queue_limits:
                self._user_queue_limits[username] = 5

            self._enqueue_limited_transfers(username)

    def _enqueue_limited_transfers(self, username: str) -> None:

        if username == self._holding_limited_user:
            # Their queue is full right now: don't ask again straight away
            return

        self._queue_full_retry_times.pop(username, None)
        num_limited_transfers = 0
        queue_size_limit = self._user_queue_limits.get(username)

        if queue_size_limit is None:
            return

        for download in self.failed_users.get(username, {}).copy().values():
            if download.status != TransferRejectReason.QUEUED:
                continue

            if num_limited_transfers >= queue_size_limit:
                # Only enqueue a small number of downloads at a time
                return

            self._unfail_transfer(download)

            if self._enqueue_transfer(download):
                self._update_transfer(download)

            num_limited_transfers += 1

        # No more limited downloads
        del self._user_queue_limits[username]

    def _dequeue_transfer(self, transfer: Transfer) -> bool:

        if not super()._dequeue_transfer(transfer):
            return False

        if transfer in self._pending_queue_messages:
            del self._pending_queue_messages[transfer]

        return True

    def _file_downloaded_actions(self, username: str, file_path: str, notify: bool = True) -> None:

        # A file of a folder doesn't get a notice of its own; the folder gets one when it's whole.
        # Otherwise an album of 12 songs would be 13 notices in a row
        if notify and config.sections["notifications"]["notification_popup_file"]:
            core.notifications.show_download_notification(
                elide_before_name(_("%(file)s downloaded from %(user)s"), username, "%(user)s") % {
                    "user": username,
                    "file": os.path.basename(file_path)
                },
                title=_("File Downloaded")
            )

        command = config.sections["transfers"]["afterfinish"]

        if command:
            try:
                execute_command(command, file_path, hidden=True)
                log.add(_("Executed: %s"), command)

            except Exception as error:
                log.add(_("Executing '%(command)s' failed: %(error)s"), {
                    "command": command,
                    "error": error
                })

    def _has_all_folder_songs(self, username: str, virtual_paths: set[str], num_folder_songs: int) -> bool:
        """If you asked for a whole folder and it's here: the files that have just arrived and those from before."""

        folder_paths = {virtual_path.rpartition("\\")[0] for virtual_path in virtual_paths}

        if num_folder_songs < 2 or len(folder_paths) != 1:
            return False

        finished_paths = virtual_paths | {
            transfer.virtual_path for transfer in self.transfers.values()
            if transfer.username == username and transfer.status == TransferStatus.FINISHED
            and transfer.virtual_path.rpartition("\\")[0] in folder_paths
        }
        return count_songs(finished_paths) >= num_folder_songs

    @staticmethod
    def _get_folder_notice(username: str, name: str, num_songs: int, is_album: bool) -> tuple[str, str]:
        """The title and the text of the notice: an album only if it's a whole one. name: that of the song or of the
        folder."""

        if is_album:
            return _("Album finished"), elide_before_name(
                _("%(folder)s downloaded from %(user)s"), username, "%(user)s") % {"folder": name, "user": username}

        if num_songs == 1:
            return _("Song downloaded"), elide_before_name(
                _("%(file)s downloaded from %(user)s"), username, "%(user)s") % {
                "file": name, "user": username}

        if num_songs:
            return _("Songs downloaded"), elide_before_name(
                _("%(num)s songs of %(folder)s, from %(user)s"), username, "%(user)s") % {
                "num": humanize(num_songs), "folder": name, "user": username}

        return _("Download finished"), elide_before_name(
            _("%(folder)s downloaded from %(user)s"), username, "%(user)s") % {"folder": name, "user": username}

    def _folder_downloaded_actions(
        self, username: str, folder_path: str, file_paths: dict[str, str | None], num_folder_songs: int = 0
    ) -> None:
        """Nothing else is on its way to this folder. file_paths: what has arrived, {virtual path: where it is}."""

        if not folder_path:
            return

        if folder_path == self.get_default_download_folder(username):
            return

        for downloads in (
            self.queued_users.get(username, {}),
            self.active_users.get(username, {}),
            self.failed_users.get(username, {})
        ):
            for download in downloads.values():
                if download.folder_path == folder_path:
                    return

        folder = os.path.basename(folder_path.rstrip("\\/")) or folder_path
        songs = sorted(virtual_path for virtual_path in file_paths if is_song(virtual_path))
        is_album = self._has_all_folder_songs(username, set(file_paths), num_folder_songs)

        if len(songs) == 1 and not is_album:
            title = get_full_song_title(songs[0], file_paths[songs[0]])
        else:
            title = get_folder_title(
                next(iter(file_paths)).rpartition("\\")[0], [file_paths[song] for song in songs if file_paths[song]],
                folder_name=folder)

        # A wish says it itself, with its name
        is_wish = core.wishes is not None and core.wishes.is_wish_download(username, file_paths)

        events.emit("folder-download-finished", folder_path, len(songs), is_album, title, is_wish)

        if not is_wish and config.sections["notifications"]["notification_popup_folder"]:
            # The folder's name, not its whole path (it would be cut off), and a click selects the album in Downloads,
            # as the bell's line does
            title, text = self._get_folder_notice(username, title, len(songs), is_album)
            core.notifications.show_notification(text, title=title, target=make_target("downloads", folder_path))

        command = config.sections["transfers"]["afterfolder"]

        if command:
            try:
                execute_command(command, folder_path, hidden=True)
                log.add(_("Executed on folder: %s"), command)

            except Exception as error:
                log.add(_("Executing '%(command)s' failed: %(error)s"), {
                    "command": command,
                    "error": error
                })

    def _finish_transfer(self, transfer):

        username = transfer.username
        virtual_path = transfer.virtual_path
        download_file_path = None
        already_exists = transfer.file_handle is None
        unsaved_error = self._get_unsaved_error(transfer) if not already_exists else None

        if unsaved_error is not None:
            # Not finished: the part that is missing is asked for again later
            transfer.current_byte_offset = self._get_saved_size(transfer)
            self._abort_transfer(transfer, status=TransferStatus.LOCAL_FILE_ERROR)
            log.add(_("Download I/O error: %s"), unsaved_error)
            self._report_folder_error(unsaved_error, self.get_incomplete_download_folder())
            return

        incomplete_file_path = transfer.file_handle.name if not already_exists else None

        super()._finish_transfer(transfer)
        self._save_transfers_soon()

        if incomplete_file_path is not None and self._lacks_quality(transfer):
            # Before the file moves, so the history and the list get it with the rest. Only its header is read
            transfer.file_attributes = read_quality(incomplete_file_path) or transfer.file_attributes

        staged = False
        is_album = not already_exists and self._is_album_download(transfer)
        # With "Clean up the names", the whole album gets its new names when it's moved
        rename_album = is_album and sdrename.is_enabled()

        if is_album and (rename_album or self._album_has_unfinished_files(transfer)):
            # The album arrives whole
            download_file_path = self._stage_album_file(transfer, incomplete_file_path)
            staged = download_file_path is not None

        if not already_exists and not staged:
            download_file_path = self._move_finished_transfer(transfer, incomplete_file_path)

            if download_file_path is None:
                # Download was not moved successfully
                return

        if not self._auto_clear_transfer(transfer):
            self._update_transfer(transfer)

        if already_exists:
            log.add_transfer("File %s is already downloaded", virtual_path)
            return

        core.statistics.append_stat_value(StatType.COMPLETED_DOWNLOADS, 1)

        if staged:
            log.add_download(
                _("Download finished: user %(user)s, file %(file)s"), {
                    "user": username,
                    "file": virtual_path
                }
            )

            if rename_album and not self._album_has_unfinished_files(transfer):
                self._move_album_when_whole(transfer.folder_path, transfer)

            return

        if sdrename.is_enabled() and not self._is_album_download(transfer):
            # A loose file: only its name changes
            download_file_path = self._rename_loose_file(username, virtual_path, download_file_path)

        # Attempt to show notification and execute commands
        self._file_downloaded_actions(username, download_file_path, notify=not self._is_album_download(transfer))

        # The last file of the album: the rest comes along
        if not self._is_album_download(transfer) or not self._move_album_when_whole(transfer.folder_path, transfer):
            self._folder_downloaded_actions(
                username, transfer.folder_path, {virtual_path: download_file_path}, transfer.num_folder_songs)

        core.pluginhandler.download_finished_notification(username, virtual_path, download_file_path)
        events.emit("souldigger-download-finished", username, virtual_path, download_file_path, transfer.size,
                    pack_quality(transfer.file_attributes))

        log.add_download(
            _("Download finished: user %(user)s, file %(file)s"), {
                "user": username,
                "file": virtual_path
            }
        )

    def _abort_transfer(self, transfer: Transfer, status=None, denied_message=None, update_parent: bool = True) -> None:

        if transfer.file_handle is not None:
            log.add_download(
                _("Download aborted, user %(user)s file %(file)s"), {
                    "user": transfer.username,
                    "file": transfer.virtual_path
                }
            )

        super()._abort_transfer(transfer, status=status, denied_message=denied_message)

        if status:
            events.emit("abort-download", transfer, status, update_parent)

    def _clear_transfer(self, transfer: Transfer, denied_message=None, update_parent: bool = True) -> None:

        virtual_path = transfer.virtual_path
        username = transfer.username

        log.add_transfer("Clearing download %s from user %s", (virtual_path, username))

        if transfer.current_byte_offset and transfer.status != TransferStatus.FINISHED:
            # The part we have stays until you close the program, in case you want it again
            self._cleared_incomplete_sizes[username + virtual_path] = transfer.size

        super()._clear_transfer(transfer, denied_message=denied_message)
        self._save_transfers_soon()

        events.emit("clear-download", transfer, update_parent)

        if self._is_album_download(transfer) and transfer.status != TransferStatus.FINISHED:
            # Taking a missing file off the list: if the rest of the album is here, it moves. (One that is cleared by
            # itself as it finishes isn't missing: _finish_transfer goes on with the album)
            self._move_album_when_whole(transfer.folder_path)

    def _delete_stale_incomplete_downloads(self) -> None:

        if not self._allow_saving_transfers:
            return

        incomplete_download_folder_path = self.get_incomplete_download_folder()
        allowed_incomplete_file_paths = {
            encode_path(self.get_incomplete_download_file_path(transfer.username, transfer.virtual_path))
            for transfer in self.transfers.values()
            if transfer.current_byte_offset and transfer.status != TransferStatus.FINISHED
        }
        prefix = b"INCOMPLETE"
        prefix_len = len(prefix)
        md5_len = 32
        md5_regex = re.compile(b"[0-9a-f]{32}", re.IGNORECASE)

        try:
            with os.scandir(encode_path(incomplete_download_folder_path)) as entries:
                for entry in entries:
                    if entry.is_dir():
                        continue

                    if entry.path in allowed_incomplete_file_paths:
                        continue

                    basename = entry.name

                    # Skip files that are not incomplete downloads
                    if (not basename.startswith(prefix)
                            or len(basename) <= (prefix_len + md5_len)
                            or not md5_regex.match(basename[prefix_len:prefix_len + md5_len])):
                        continue

                    # Incomplete file no longer has a download associated with it. Delete it.
                    try:
                        os.remove(entry.path)
                        log.add_transfer("Deleted stale incomplete download %s", entry.path)

                    except OSError as error:
                        log.add_transfer("Cannot delete incomplete download %s: %s", (entry.path, error))

        except OSError as error:
            log.add_transfer("Cannot read incomplete download folder: %s", error)

    def _request_queue_positions(self) -> None:

        for download in self.queued_transfers:
            core.send_message_to_peer(download.username, PlaceInQueueRequest(
                file_path=download.virtual_path,
                legacy_client=download.legacy_attempt
            ))

    def _retry_failed_connection_downloads(self) -> None:

        statuses = {
            TransferStatus.CONNECTION_CLOSED, TransferStatus.CONNECTION_TIMEOUT, TransferRejectReason.PENDING_SHUTDOWN}

        for failed_downloads in self.failed_users.copy().values():
            for download in failed_downloads.copy().values():
                if download.status not in statuses:
                    continue

                self._unfail_transfer(download)

                if self._enqueue_transfer(download):
                    self._update_transfer(download)

    def _retry_failed_io_downloads(self) -> None:

        self._retry_waiting_albums()

        statuses = {
            TransferStatus.DOWNLOAD_FOLDER_ERROR, TransferStatus.LOCAL_FILE_ERROR, TransferRejectReason.FILE_READ_ERROR}

        for failed_downloads in self.failed_users.copy().values():
            for download in failed_downloads.copy().values():
                if download.status not in statuses:
                    continue

                self._unfail_transfer(download)

                if self._enqueue_transfer(download):
                    self._update_transfer(download)

    def _shares_unavailable(self, unavailable_shares) -> None:
        """A disk was unplugged, or it's back: then what it stopped goes on, without waiting for the next retry."""

        num_unavailable = len(unavailable_shares)

        if num_unavailable < self._num_unavailable_shares and self._retry_io_downloads_timer_id is not None:
            self._retry_failed_io_downloads()

        self._num_unavailable_shares = num_unavailable

    def can_send_any_files(self, username: str) -> bool:

        transfers = config.sections["transfers"]

        if not transfers["remotedownloads"]:
            return False

        if transfers["uploadallowed"] == 1:
            # Everyone
            # Always reject uploads, since there's no good reason to allow any user to send
            # arbitrary files. It has resulted in confusion in the past.
            return False

        if username == core.users.login_username:
            # Disallow arbitrary file uploads from our own username. There's no point in
            # allowing them. Since it's quite common for users to add themselves to their
            # buddy list, their own username would be the most obvious choice for someone to
            # spoof in order to get uploads through.
            return False

        if transfers["uploadallowed"] in {2, 3}:
            # The people in your groups. Following someone doesn't allow it (the "Buddies" and "Trusted buddies" options
            # of Nicotine+ mean this too)
            return core.uploads.is_in_my_groups(username)

        return False

    def get_folder_destination(self, username: str, folder_path: str, root_folder_path=None, download_folder_path=None):

        # Remove parent folders of the requested folder from path
        parent_folder_path = root_folder_path if root_folder_path else folder_path
        removed_parent_folders = parent_folder_path.rpartition("\\")[0]
        target_folders = [part for part in folder_path.replace(removed_parent_folders, "", 1).split("\\") if part]

        if target_folders and clean_file(target_folders[0]).lower() == self.INCOMPLETE_FOLDER_NAME:
            # The one where we keep what's on its way
            target_folders[0] = "_" + self.INCOMPLETE_FOLDER_NAME

        # Check if a custom download location was specified
        if not download_folder_path:
            download_folder_path = self.get_default_download_folder(username)

        # Merge download path with target folder name
        return safe_path_join(download_folder_path, *target_folders)

    def get_loose_file_folder(self, transfer):
        """A file downloaded on its own (a song picked in Search) goes inside a folder with the name of the folder it
        comes from, as in SoulseekQt; more songs of the same folder go to the same one. "Everything in the same
        folder" and "A folder for each user" keep Nicotine+'s way."""

        if config.sections["transfers"].get("sd_download_layout", "origin") == "origin":
            parent_folder_path = transfer.virtual_path.rpartition("\\")[0]

            if parent_folder_path.rpartition("\\")[2]:
                return self.get_folder_destination(transfer.username, parent_folder_path)

        return self.get_default_download_folder(transfer.username)

    def get_default_download_folder(self, username=None):

        download_folder_path = os.path.normpath(os.path.expandvars(config.sections["transfers"]["downloaddir"]))

        # Check if username subfolders should be created for downloads
        if username and (config.sections["transfers"]["usernamesubfolders"]
                         or config.sections["transfers"].get("sd_download_layout") == "user"):
            download_folder_path = safe_path_join(download_folder_path, username)

        return download_folder_path

    INCOMPLETE_FOLDER_NAME = ".incomplete"

    def get_incomplete_download_folder(self):

        folder_path = config.sections["transfers"]["incompletedir"]

        if not folder_path:
            # On the same disk as the downloads; a folder starting with a dot is never shared (share filter ".*\\") and
            # it's hidden in the Explorer
            download_folder_path = os.path.expandvars(config.sections["transfers"]["downloaddir"])
            folder_path = os.path.join(download_folder_path, self.INCOMPLETE_FOLDER_NAME)

        return os.path.normpath(os.path.expandvars(folder_path))

    @staticmethod
    def _hide_folder(folder_path_encoded):
        """The ".incomplete" folder doesn't show in the Explorer (as Windows does with its own hidden folders). Only
        on Windows; elsewhere the dot already hides it."""

        if sys.platform != "win32":
            return

        try:
            import ctypes  # pylint: disable=import-outside-toplevel

            file_attribute_hidden = 0x2
            path = folder_path_encoded.decode("utf-8") if isinstance(folder_path_encoded, bytes) \
                else folder_path_encoded
            ctypes.windll.kernel32.SetFileAttributesW(path, file_attribute_hidden)

        except (ImportError, OSError, AttributeError, UnicodeDecodeError):
            pass

    def get_basename_byte_limit(self, folder_path: str):

        max_bytes = self._folder_basename_byte_limits.get(folder_path)

        if max_bytes is None:
            try:
                max_bytes = os.pathconf(encode_path(folder_path), "PC_NAME_MAX")

            except (AttributeError, OSError, ValueError):
                pass

            if not max_bytes:
                max_bytes = 255

            self._folder_basename_byte_limits[folder_path] = max_bytes

        return max_bytes

    def get_download_basename(self, virtual_path: str, download_folder_path: str, avoid_conflict: bool = False) -> str:
        """Returns the download basename for a virtual file path."""

        max_bytes = self.get_basename_byte_limit(download_folder_path)

        basename = clean_file(virtual_path.rpartition("\\")[-1]) or REPLACEMENTCHAR
        basename_no_extension, extension = os.path.splitext(basename)
        basename_limit = max_bytes - len(extension.encode())
        basename_no_extension = truncate_string_byte(basename_no_extension, max(0, basename_limit))

        if basename_limit < 0:
            extension = truncate_string_byte(extension, max_bytes)

        corrected_basename = basename_no_extension + extension

        if not avoid_conflict:
            return corrected_basename

        counter = 1

        while os.path.exists(encode_path(safe_path_join(download_folder_path, corrected_basename))):
            corrected_basename = f"{basename_no_extension} ({counter}){extension}"
            counter += 1

        return corrected_basename

    @staticmethod
    def _is_downloaded_size(file_path: str, size: int) -> bool:
        """The size of the file, or the one it had before its cover was put inside."""

        current_size = os.stat(encode_path(file_path)).st_size

        if current_size == size:
            return True

        database = getattr(core.souldigger, "db", None)

        if database is None:
            return False

        try:
            return database.get_original_size(file_path, current_size) == size

        except DatabaseError:
            # Closed already
            return False

    def get_complete_download_file_path(self, username: str, virtual_path: str, size: int, download_folder_path=None):
        """Returns the download path of a complete download, if available."""

        if not download_folder_path:
            download_folder_path = self.get_default_download_folder(username)

        renamed_file_path = sdrename.find(username, virtual_path)

        if renamed_file_path and self._is_downloaded_size(renamed_file_path, size):
            # Downloaded before and renamed from its tags
            return renamed_file_path, True

        basename = self.get_download_basename(virtual_path, download_folder_path)
        basename_no_extension, extension = os.path.splitext(basename)
        download_file_path = safe_path_join(download_folder_path, basename)
        file_exists = False
        counter = 1

        while os.path.exists(encode_path(download_file_path)):
            if self._is_downloaded_size(download_file_path, size):
                # Found a previous download with a matching file size
                file_exists = True
                break

            basename = f"{basename_no_extension} ({counter}){extension}"
            download_file_path = safe_path_join(download_folder_path, basename)
            counter += 1

        return download_file_path, file_exists

    def get_incomplete_download_file_path(self, username: str, virtual_path: str) -> str:
        """Returns the path to store a download while it's still
        transferring."""

        md5sum = md5()
        md5sum.update((virtual_path + username).encode())
        prefix = f"INCOMPLETE{md5sum.hexdigest()}"

        # Ensure file name length doesn't exceed file system limit
        incomplete_folder_path = self.get_incomplete_download_folder()
        max_bytes = self.get_basename_byte_limit(incomplete_folder_path)

        basename = clean_file(virtual_path.rpartition("\\")[-1]) or REPLACEMENTCHAR
        basename_no_extension, extension = os.path.splitext(basename)
        basename_limit = max_bytes - len(prefix) - len(extension.encode())
        basename_no_extension = truncate_string_byte(basename_no_extension, max(0, basename_limit))

        if basename_limit < 0:
            extension = truncate_string_byte(extension, max_bytes - len(prefix))

        return safe_path_join(incomplete_folder_path, prefix + basename_no_extension + extension)

    def get_current_download_file_path(self, transfer: Transfer) -> str:
        """Returns the current file path of a download."""

        file_path, file_exists = self.get_complete_download_file_path(
            transfer.username, transfer.virtual_path, transfer.size,
            transfer.folder_path or self.get_loose_file_folder(transfer))

        if file_exists:
            return file_path

        if not transfer.folder_path:
            # Downloaded on its own by an earlier version, straight in the download folder
            old_file_path, old_file_exists = self.get_complete_download_file_path(
                transfer.username, transfer.virtual_path, transfer.size)

            if old_file_exists:
                return old_file_path

        if transfer.status == TransferStatus.FINISHED:
            if self._is_album_download(transfer):
                # Waiting aside for the rest of the album
                staging_folder_path = self._get_album_staging_folder(transfer.folder_path)
                staged_file_path, staged_file_exists = self.get_complete_download_file_path(
                    transfer.username, transfer.virtual_path, transfer.size, staging_folder_path)

                if staged_file_exists:
                    return staged_file_path

            # Its tags were changed (so its size too), or it isn't there anymore: the place where it was saved
            return self._get_history_file_path(transfer) or file_path

        return self.get_incomplete_download_file_path(transfer.username, transfer.virtual_path)

    @staticmethod
    def _get_history_file_path(transfer: Transfer) -> str | None:

        database = getattr(core.souldigger, "db", None)

        if database is None:
            return None

        try:
            return database.get_download_path(transfer.username, transfer.virtual_path)

        except DatabaseError:
            # Closed already
            return None

    def read_missing_quality(self, transfer: Transfer, file_path: str) -> None:
        """For a file that is back in its place since the program started."""

        if self._lacks_quality(transfer):
            attributes = read_quality(encode_path(file_path))

            if attributes is not None:
                self._set_qualities([(transfer, attributes)])

    def request_folder(self, username: str, folder_path: str) -> None:

        if core.users.login_status == UserStatus.OFFLINE:
            events.emit("folder-contents-failed", username, folder_path, is_offline=True)
            return

        requested_folder = self._requested_folders.get(username, {}).get(folder_path)

        if requested_folder is None:
            self._requested_folders[username][folder_path] = requested_folder = RequestedFolder(
                username=username,
                folder_path=folder_path
            )

        if requested_folder.request_timer_id is not None:
            events.cancel_scheduled(requested_folder.request_timer_id)
            requested_folder.request_timer_id = None

        requested_folder.request_timer_id = events.schedule(
            delay=self.FOLDER_REQUEST_RETRY_DELAY if requested_folder.has_retried else self.FOLDER_REQUEST_DELAY,
            callback=self._requested_folder_timeout, callback_args=(requested_folder,)
        )

        log.add_transfer("Requesting contents of folder %s from user %s", (folder_path, username))

        self._requested_folder_token = increment_token(self._requested_folder_token)

        core.send_message_to_network_thread(
            AddAllowedResponse(msg_class=FolderContentsResponse, response_id=username + folder_path)
        )
        core.send_message_to_peer(username, FolderContentsRequest(
            token=self._requested_folder_token,
            folder_path=folder_path,
            legacy_client=requested_folder.legacy_attempt
        ))

    def enqueue_download(self, username: str, virtual_path: str, folder_path=None, size: int = 0, file_attributes=None,
                         bypass_filter=False, paused=False, num_folder_songs=0, from_folder=False) -> bool | None:
        """True: added to the list. False: it was already there. None: it didn't stay in the list (left out by the
        filters, or already on this computer, when those are cleared by themselves). num_folder_songs: the songs of its
        folder, only when all of them are asked for. from_folder: it comes along with others, so if it's a program it's
        skipped, whatever the filters say."""

        transfer = self.transfers.get(username + virtual_path)

        if not folder_path:
            # A song picked on its own goes inside the folder it comes from, so the folder is not set to the download
            # folder here: that would skip the rule
            folder_path = self.get_loose_file_folder(
                Transfer(username=username, virtual_path=virtual_path, folder_path="", size=0))

        if transfer is not None and (
                transfer in self.downloads_being_cleared
                or (transfer.folder_path != folder_path and transfer.status == TransferStatus.FINISHED)):
            # Only one user + virtual path transfer possible at a time, remove the old one. Also one you have just taken
            # off the list, which only waits for "Undo"
            self._clear_transfer(transfer, update_parent=False)
            transfer = None

        if transfer is not None:
            # Duplicate download found, stop here
            transfer.num_folder_songs = num_folder_songs or transfer.num_folder_songs
            return False

        transfer = Transfer(
            username=username,
            virtual_path=virtual_path,
            folder_path=folder_path,
            size=size,
            file_attributes=file_attributes or FileAttributes(),
            status=TransferStatus.PAUSED,
            num_folder_songs=num_folder_songs
        )
        cleared_size = self._cleared_incomplete_sizes.pop(username + virtual_path, None)

        if cleared_size is not None and cleared_size != size:
            self._discard_incomplete_file(transfer)

        self._append_transfer(transfer)

        if from_folder and not bypass_filter and sdsafety.is_skipped_in_folders(virtual_path):
            self._filter_transfer(transfer)

        elif paused or self._enqueue_transfer(transfer, bypass_filter=bypass_filter):
            self._update_transfer(transfer)

        return True if username + virtual_path in self.transfers else None

    def retry_download(self, transfer: Transfer, bypass_filter: bool = False) -> None:

        username = transfer.username
        active_downloads = self.active_users.get(username, {}).values()

        if transfer in active_downloads or transfer.status == TransferStatus.FINISHED:
            # Don't retry active or finished downloads
            return

        if (not bypass_filter and transfer.status == TransferStatus.FILTERED
                and sdsafety.is_skipped_in_folders(transfer.virtual_path)):
            # A program that came with a folder stays out when the rest of the folder is retried
            return

        self._dequeue_transfer(transfer)
        self._unfail_transfer(transfer)

        if self._enqueue_transfer(transfer, bypass_filter=bypass_filter):
            self._update_transfer(transfer)

    def retry_downloads(self, downloads: dict[Transfer, None]) -> None:

        num_downloads = len(downloads)

        for download in downloads:
            # Provide a way to bypass download filters in case the user actually wants a file.
            # To avoid accidentally bypassing filters, ensure that only a single file is selected,
            # and it has the "Filtered" status.

            bypass_filter = (num_downloads == 1 and download.status == TransferStatus.FILTERED)
            self.retry_download(download, bypass_filter)

    def abort_downloads(self, downloads: dict[Transfer, None], status=TransferStatus.PAUSED) -> None:

        ignored_statuses = {status, TransferStatus.FINISHED}

        for download in downloads:
            if download.status not in ignored_statuses:
                self._abort_transfer(download, status=status, update_parent=False)

        events.emit("abort-downloads", downloads, status)

    def clear_downloads(self, downloads=None, statuses=None, clear_deleted: bool = False) -> None:

        if downloads is None:
            # Clear all downloads
            downloads = self.transfers.copy().values()
        else:
            downloads = downloads.copy()

        for download in downloads:
            if statuses and download.status not in statuses:
                continue

            if clear_deleted:
                if download.status != TransferStatus.FINISHED:
                    continue

                # Also with other tags (so another size), or renamed by Clean up the names
                if os.path.isfile(encode_path(self.get_current_download_file_path(download))):
                    continue

            self._clear_transfer(download, update_parent=False)

        events.emit("clear-downloads", downloads, statuses, clear_deleted)

    # Events #

    def _shares_ready(self, _successful) -> None:
        """Send any QueueUpload messages we delayed while our shares were
        initializing.
        """

        for transfer, msg in self._pending_queue_messages.items():
            core.send_message_to_peer(transfer.username, msg)

        self._pending_queue_messages.clear()

    def _user_status(self, msg: GetUserStatus) -> None:
        """Server code 7."""

        username = msg.username

        if (username not in self.active_users
                and username not in self.queued_users
                and username not in self.failed_users):
            # Ignore irrelevant user status updates
            return

        if msg.status == UserStatus.OFFLINE:
            for users in (self.queued_users, self.failed_users):
                for download in users.get(username, {}).copy().values():
                    if download.status != TransferStatus.DOWNLOAD_FOLDER_ERROR:
                        self._abort_transfer(download, status=TransferStatus.USER_LOGGED_OFF)

            for download in self.active_users.get(username, {}).copy().values():
                if download.status != TransferStatus.TRANSFERRING:
                    self._abort_transfer(download, status=TransferStatus.USER_LOGGED_OFF)

            self._online_users.discard(username)
            return

        # No need to check transfers on away status change
        if username in self._online_users:
            return

        # User logged in, resume "User logged off" transfers
        for download in self.failed_users.get(username, {}).copy().values():
            self._unfail_transfer(download)

            if self._enqueue_transfer(download):
                self._update_transfer(download)

        self._online_users.add(username)

    def _set_connection_stats(self, download_bandwidth: int = 0, **_unused) -> None:
        self._update_total_bandwidth(download_bandwidth)

    def _peer_connection_error(
        self, username: str, conn_type: ConnectionType, msgs, is_offline: bool = False, is_timeout: bool = True
    ) -> None:

        if not msgs:
            return

        if conn_type not in {ConnectionType.FILE, ConnectionType.PEER}:
            return

        for msg in msgs:
            if isinstance(msg, (QueueUpload, PlaceInQueueRequest)):
                self._cant_connect_queue_file(username, msg.file_path, is_offline, is_timeout)

            if isinstance(msg, FolderContentsRequest):
                requested_folder = self._requested_folders.get(username, {}).get(msg.folder_path)

                if requested_folder is not None:
                    self._requested_folder_timeout(requested_folder, is_offline)

    def _peer_connection_closed(self, username: str, conn_type: ConnectionType, msgs, is_offline=False) -> None:
        self._peer_connection_error(username, conn_type, msgs, is_offline, is_timeout=False)

    def _cant_connect_queue_file(self, username: str, virtual_path, is_offline: bool, is_timeout: bool) -> None:
        """We can't connect to the user, either way (QueueUpload, PlaceInQueueRequest)."""

        download = self.queued_users.get(username, {}).get(virtual_path)

        if download is None:
            return

        if is_offline:
            status = TransferStatus.USER_LOGGED_OFF

        elif is_timeout:
            status = TransferStatus.CONNECTION_TIMEOUT

        else:
            status = TransferStatus.CONNECTION_CLOSED

        log.add_transfer("Download attempt for file %s from user %s failed with status %s",
                         (virtual_path, username, status))
        self._abort_transfer(download, status=status)

    def _requested_folder_timeout(self, requested_folder: RequestedFolder, is_offline=False) -> None:

        username = requested_folder.username
        folder_path = requested_folder.folder_path

        core.send_message_to_network_thread(
            RemoveAllowedResponse(msg_class=FolderContentsResponse, response_id=username + folder_path)
        )

        if requested_folder.request_timer_id is None:
            return

        requested_folder.request_timer_id = None

        if requested_folder.has_retried:
            log.add_transfer("Folder content request for folder %s from user %s timed out, "
                             "giving up", (folder_path, username))
            del self._requested_folders[username][folder_path]
            events.emit("folder-contents-failed", username, folder_path, is_offline)
            return

        log.add_transfer("Folder content request for folder %s from user %s timed out, "
                         "retrying", (folder_path, username))

        requested_folder.has_retried = True
        self.request_folder(username, folder_path)

    def _folder_contents_response(self, msg: FolderContentsResponse) -> None:
        """Peer code 37."""

        username = msg.username
        folder_path = msg.folder_path

        core.send_message_to_network_thread(
            RemoveAllowedResponse(msg_class=FolderContentsResponse, response_id=username + folder_path)
        )

        if username not in self._requested_folders:
            raise StopEventPropagation()

        requested_folder = self._requested_folders[username].get(msg.folder_path)

        if requested_folder is None:
            raise StopEventPropagation()

        log.add_transfer("Received response for folder content request for folder %s "
                         "from user %s", (folder_path, username))

        if requested_folder.request_timer_id is not None:
            events.cancel_scheduled(requested_folder.request_timer_id)
            requested_folder.request_timer_id = None

        if not msg.folders and not requested_folder.legacy_attempt:
            log.add_transfer("Folder content response is empty. Trying legacy latin-1 request.")
            requested_folder.legacy_attempt = True
            self.request_folder(username, folder_path)
            return

        del self._requested_folders[username][folder_path]

    def _transfer_request(self, msg: TransferRequest) -> None:
        """Peer code 40."""

        if msg.direction != TransferDirection.UPLOAD:
            return

        username = msg.username

        if core.souldigger is not None and msg.addr is not None:
            # The country of whoever sends you a file, kept for the Statistics (not the address)
            core.souldigger.remember_country(username, msg.addr.ip)

        if self._must_verify_sender(msg):
            self._unverified_requests.setdefault(username, []).append(msg)
            core.users.request_ip_address(username)
            return

        self._respond_transfer_request(msg)

    def _must_verify_sender(self, msg: TransferRequest) -> bool:
        """Digsikah: someone in our groups wants to send us a file we didn't ask for, but so far we only have
        their word that it's them. Ask the server where that user is before accepting it."""

        username = msg.username

        return (not msg.is_verified
                and msg.file_path not in self.queued_users.get(username, {})
                and msg.file_path not in self.failed_users.get(username, {})
                and username + msg.file_path not in self.transfers
                and self.can_send_any_files(username)
                and sum(len(msgs) for msgs in self._unverified_requests.values()) < self.MAX_UNVERIFIED_REQUESTS)

    def _get_peer_address(self, msg: GetPeerAddress) -> None:
        """Server code 3."""

        for request in self._unverified_requests.pop(msg.username, []):
            request.is_verified = (request.addr is not None and request.addr.ip == msg.addr.ip)
            self._respond_transfer_request(request)

    def _respond_transfer_request(self, msg: TransferRequest) -> None:

        username = msg.username
        response = self._transfer_request_downloads(msg)

        log.add_transfer("Responding to download request with token %s for file %s "
                         "from user: %s, allowed: %s, reason: %s",
                         (response.token, msg.file_path, username, response.allowed, response.reason))

        core.send_message_to_peer(username, response)

    def _transfer_request_downloads(self, msg: TransferRequest) -> TransferResponse:

        username = msg.username
        virtual_path = msg.file_path
        file_size = msg.file_size
        token = msg.token

        log.add_transfer("Received download request with token %s for file %s from user %s",
                         (token, virtual_path, username))

        download = (self.queued_users.get(username, {}).get(virtual_path)
                    or self.failed_users.get(username, {}).get(virtual_path))

        if download is not None:
            # Remote peer is signaling a transfer is ready, attempting to download it

            # If the file is larger than 2GB, old SoulseekQt clients may
            # send a malformed file size (0 bytes) in the TransferRequest, so
            # in that case we have to rely on the cached file size we received when
            # we initially added the download.

            self._unfail_transfer(download)
            self._dequeue_transfer(download)

            if file_size > 0:
                if download.size != file_size:
                    # The remote user's file contents have changed since we queued the download
                    self._discard_incomplete_file(download)

                download.size = file_size

            self._activate_transfer(download, token)
            self._update_transfer(download)

            return TransferResponse(allowed=True, token=token)

        download = self.transfers.get(username + virtual_path)
        cancel_reason = TransferRejectReason.CANCELLED

        if download is not None:
            if download.status == TransferStatus.FINISHED:
                # SoulseekQt sends "Complete" as the reason for rejecting the download if it exists
                cancel_reason = TransferRejectReason.COMPLETE

        elif msg.is_verified and self.can_send_any_files(username):
            # Check if download exists in our default download folder
            _file_path, file_exists = self.get_complete_download_file_path(username, virtual_path, file_size)

            if file_exists:
                cancel_reason = TransferRejectReason.COMPLETE
            else:
                # If this file is not in your download queue, then it must be
                # a remotely initiated download and someone is manually uploading to you
                received_folder_path = os.path.normpath(os.path.expandvars(config.sections["transfers"]["uploaddir"]))
                virtual_folder_path = virtual_path.rpartition("\\")[0]
                parent_folder_name = virtual_folder_path.rpartition("\\")[-1]
                folder_path = safe_path_join(received_folder_path, username, parent_folder_name)

                transfer = Transfer(
                    username=username,
                    virtual_path=virtual_path,
                    folder_path=folder_path,
                    size=file_size
                )
                self._append_transfer(transfer)
                self._activate_transfer(transfer, token)
                self._update_transfer(transfer)

                return TransferResponse(allowed=True, token=token)

        log.add_transfer("Denied file request: user %s, message %s", (username, msg))
        return TransferResponse(allowed=False, reason=cancel_reason, token=token)

    def _transfer_timeout(self, transfer: Transfer) -> None:

        if transfer.request_timer_id is None:
            return

        log.add_transfer("Download %s with token %s for user %s timed out",
                         (transfer.virtual_path, transfer.token, transfer.username))

        super()._transfer_timeout(transfer)

    def _download_file_error(self, username: str, token: int, error) -> None:
        """Networking thread encountered a local file error for download."""

        download = self.active_users.get(username, {}).get(token)

        if download is None:
            return

        self._abort_transfer(download, status=TransferStatus.LOCAL_FILE_ERROR)
        log.add(_("Download I/O error: %s"), error)

        if isinstance(error, OSError):
            self._report_folder_error(error, self.get_incomplete_download_folder())

    def _file_download_init(self, username: str, token: int, sock) -> None:
        """A peer is requesting to start uploading a file to us."""

        download = self.active_users.get(username, {}).get(token)

        if download is None or download.sock is not None:
            log.add_transfer("Received file transfer init message with unknown token %s, closing connection", token)
            core.send_message_to_network_thread(CloseConnection(sock))
            return

        virtual_path = download.virtual_path

        log.add_transfer("Received file download init with token %s for file %s from user %s",
                         (token, virtual_path, username))

        # _open_incomplete_transfer() aborts the transfer if the download folder is unwritable.
        # Assign the socket before that so we actually close the connection.
        download.sock = sock
        incomplete_file_path, offset = self._open_incomplete_transfer(download)
        need_update = False

        if incomplete_file_path:
            download.last_byte_offset = offset
            download.start_time = time.monotonic() - download.time_elapsed
            self._save_transfers_soon()

            core.statistics.append_stat_value(StatType.STARTED_DOWNLOADS, 1)

            log.add_download(
                _("Download started: user %(user)s, file %(file)s"), {
                    "user": username,
                    "file": incomplete_file_path
                }
            )

            if download.size > offset:
                download.status = TransferStatus.TRANSFERRING
                core.send_message_to_network_thread(DownloadFile(
                    sock=sock, token=token, file_handle=download.file_handle,
                    num_bytes_left=(download.size - offset)
                ))
                core.send_message_to_peer(username, FileOffset(offset=offset, sock=sock))
                need_update = True
            else:
                core.send_message_to_network_thread(CloseConnection(sock))
                self._finish_transfer(download)

        if need_update:
            self._update_transfer(download)

        if incomplete_file_path:
            # Must be emitted after the final update to prevent inconsistent state
            core.pluginhandler.download_started_notification(username, virtual_path, incomplete_file_path)

    def _upload_denied(self, msg: UploadDenied) -> None:
        """Peer code 50."""

        username = msg.username
        virtual_path = msg.file_path
        reason = msg.reason
        queued_downloads = self.queued_users.get(username, {})
        download = queued_downloads.get(virtual_path)

        if download is None:
            self._explain_stopped_download(username, virtual_path, reason)
            return

        if reason in TransferStatus.__members__.values():
            # Don't allow internal statuses as reason
            reason = TransferRejectReason.CANCELLED

        if reason == TransferRejectReason.FILE_NOT_SHARED and not download.legacy_attempt:
            # The peer is possibly using an old client that doesn't support Unicode
            # (Soulseek NS). Attempt to request file name encoded as latin-1 once.

            log.add_transfer("User %s responded with reason '%s' for download request %s. "
                             "Attempting to request file as latin-1.", (username, reason, virtual_path))

            self._dequeue_transfer(download)
            download.legacy_attempt = True

            if self._enqueue_transfer(download):
                self._update_transfer(download)

            return

        if reason == TransferRejectReason.FILE_NOT_SHARED:
            # If it was locked, this was an access request
            events.emit("download-not-shared", username, virtual_path)

        if (reason in {TransferRejectReason.TOO_MANY_FILES, TransferRejectReason.TOO_MANY_MEGABYTES}
                or reason.startswith("User limit of")):
            # Make limited downloads appear as queued, and automatically resume them later
            reason = TransferRejectReason.QUEUED
            self._user_queue_limits[username] = max(5, len(queued_downloads) - 1)
            self._queue_full_retry_times[username] = time.time() + self.QUEUE_FULL_RETRY_DELAY
            self._holding_limited_user = username

        try:
            self._abort_transfer(download, status=reason)
        finally:
            self._holding_limited_user = None

        self._update_transfer(download)

        log.add_transfer("Download request denied by user %s for file %s. Reason: %s",
                         (username, virtual_path, msg.reason))

    def _explain_stopped_download(self, username: str, virtual_path: str, reason: str) -> None:
        """Their program stopped a file that had already started, and says why in its own words ("Share at least 10
        files"). The reason can arrive before or after the connection closes."""

        download = self.transfers.get(username + virtual_path)

        if download is None or not reason:
            return

        if reason in TransferStatus.__members__.values() or reason in TransferRejectReason.__members__.values():
            return

        if (download.token not in self.active_users.get(username, {})
                and download.status != TransferStatus.CANCELLED):
            return

        self._abort_transfer(download, status=reason)
        self._update_transfer(download)

    def _upload_failed(self, msg: UploadFailed) -> None:
        """Peer code 46."""

        username = msg.username
        virtual_path = msg.file_path
        download = self.transfers.get(username + virtual_path)

        if download is None:
            return

        if (download.token not in self.active_users.get(username, {})
                and virtual_path not in self.failed_users.get(username, {})
                and virtual_path not in self.queued_users.get(username, {})):
            return

        if download.status in {TransferStatus.DOWNLOAD_FOLDER_ERROR, TransferStatus.LOCAL_FILE_ERROR}:
            # Local error, no need to retry
            return

        if not download.retry_attempt:
            # Attempt to request file name encoded as latin-1 once

            # We mark download as failed when aborting it, to avoid a redundant request
            # to unwatch the user. Need to call _unfail_transfer() to undo this.
            self._abort_transfer(download, status=TransferStatus.CONNECTION_CLOSED)
            self._unfail_transfer(download)

            download.legacy_attempt = download.retry_attempt = True

            if self._enqueue_transfer(download):
                self._update_transfer(download)

            return

        # Already failed once previously, give up
        self._abort_transfer(download, status=TransferStatus.CONNECTION_CLOSED)
        download.retry_attempt = False

        log.add_transfer("Upload attempt by user %s for file %s failed. Reason: %s",
                         (username, virtual_path, download.status))

    def _file_download_progress(
        self, username: str, token: int, sock: socket, bytes_left: int, speed=None
    ) -> None:
        """A file download is in progress."""

        download = self.active_users.get(username, {}).get(token)

        if download is None:
            return

        if self._update_transfer_progress(
            download, sock=sock, stat_id=StatType.DOWNLOADED_SIZE,
            current_byte_offset=(download.size - bytes_left), speed=speed
        ):
            self._update_transfer(download)

    def _file_connection_closed(self, username: str, token: int, sock, timed_out: bool = False, **_unused) -> None:
        """A file download connection has closed for any reason."""

        download = self.active_users.get(username, {}).get(token)

        if download is None:
            return

        if download.sock != sock:
            return

        if download.current_byte_offset is not None and download.current_byte_offset >= download.size:
            self._finish_transfer(download)
            return

        if core.users.statuses.get(download.username) == UserStatus.OFFLINE:
            status = TransferStatus.USER_LOGGED_OFF

        elif timed_out:
            # Nobody cancelled it: the connection died without a word (their router, their Wi-Fi…), and they may not
            # know that the file didn't arrive. We try again by ourselves
            status = TransferStatus.CONNECTION_TIMEOUT

        else:
            status = TransferStatus.CANCELLED

        self._abort_transfer(download, status=status)

    def _place_in_queue_response(self, msg: PlaceInQueueResponse) -> None:
        """Peer code 44.

        The peer tells us our place in queue for a particular transfer
        """

        username = msg.username
        virtual_path = msg.file_path
        download = self.queued_users.get(username, {}).get(virtual_path)

        if download is None:
            return

        download.queue_position = msg.place
        self._update_transfer(download, update_parent=False)
