# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import json
import os
import time

from concurrent.futures import Future, ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from threading import Thread

from pynicotine import sdbrowsecache
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.shares import PermissionLevel
from pynicotine.sdsongs import count_folder_songs
from pynicotine.sdgc import let_others_go
from pynicotine.sdgc import pause_garbage_collection
from pynicotine.slskmessages import (
    ONLY_COUNT,
    AddAllowedResponse,
    ConnectionType,
    FileAttribute,
    FileAttributes,
    Login,
    MessageParser,
    RemoveAllowedResponse,
    ServerDisconnect,
    SharedFile,
    SharedFileListCount,
    SharedFileListRequest,
    SharedFileListResponse,
    UploadQueueNotification,
    UserStatus
)
from pynicotine.utils import (
    encode_path,
    human_size,
    humanize,
    safe_path_join
)


class TaskType(StrEnum):
    PROCESS = "process"
    THREAD = "thread"
    READ = "read"  # a thread too, but it doesn't wait for a long list that's being saved


@dataclass(slots=True, eq=False)
class BrowsedUser:
    username: str
    num_folders: int | None = None
    num_files: int | None = None
    shared_size: int | None = None
    public_folders: dict[str, list[SharedFile]] = field(default_factory=dict)
    private_folders: dict[str, list[SharedFile]] = field(default_factory=dict)
    saving: bool = False
    saved_time: float | None = None  # when we saw their list, if it's the copy on disk

    def clear(self) -> None:

        self._let_go()
        self.num_folders = self.num_files = self.shared_size = None
        # Not emptied: a thread may still be saving them
        self.public_folders = {}
        self.private_folders = {}

    def _let_go(self) -> None:
        """Forgetting a million files at once stops the window for a second: a thread does it, folder by folder."""

        if (self.num_files or 0) < 100000:
            return

        folders = [*self.public_folders.values(), *self.private_folders.values()]

        def forget():
            while folders:
                folders.pop()

        Thread(target=forget, name="DigsikahForgetList", daemon=True).start()


class UserBrowse:
    ANSWER_TIMEOUT = 60  # seconds: after that, a list that hasn't come can be asked for again

    __slots__ = ("users", "user_shares_folder", "find_known_list", "_requested", "_only_count", "_task_pools")

    def __init__(self):

        self.users = {}
        self.find_known_list = lambda _username: None  # their list if a page already has it, for keep_list()
        self._requested = {}  # username: when we asked for their list, while it hasn't come
        self._only_count = set()  # those that nobody will show: only how many files they have
        self.user_shares_folder = os.path.join(config.data_folder_path, "usershares")
        self._task_pools: dict[TaskType, ProcessPoolExecutor | ThreadPoolExecutor] = {}

        for event_name, callback in (
            ("peer-connection-closed", self._peer_connection_error),
            ("peer-connection-error", self._peer_connection_error),
            ("quit", self._quit),
            ("server-disconnect", self._server_disconnect),
            ("server-login", self._server_login),
            ("shared-file-list-count", self._shared_file_list_count),
            ("shared-file-list-response", self._shared_file_list_response),
            ("shared-file-list-save-failed", self._shared_file_list_save_failed),
            ("shared-file-list-saved", self._shared_file_list_saved)
        ):
            events.connect(event_name, callback)

    def _quit(self) -> None:

        for pool in self._task_pools.values():
            pool.shutdown(cancel_futures=True)

        self._task_pools.clear()
        self.remove_all_users()

    def _server_login(self, msg: Login) -> None:

        if not msg.success:
            return

        for username in self.users:
            core.users.watch_user(username, context="userbrowse")  # Get notified of user status

    def _server_disconnect(self, _msg: ServerDisconnect) -> None:
        self._requested.clear()
        self._only_count.clear()

    def browse_user(self, username: str, path=None, new_request=False, switch_page=True) -> None:
        """Browse a user's shares."""

        if not username:
            return

        local_username = core.users.login_username or config.sections["server"]["login"]

        if username == local_username:
            self.browse_local_shares(path, new_request=new_request, switch_page=switch_page)
            return

        is_refresh = new_request

        if not is_refresh and username not in self.users:
            known_list = self.find_known_list(username)

            if known_list is not None:
                self.keep_list(username, *known_list)

        new_request = self._show_user(username, path=path, new_request=new_request, switch_page=switch_page)

        if new_request:
            self.request_user_shares(username, is_refresh=is_refresh)

    def browse_local_shares(
        self, path: str | None = None, permission_level: PermissionLevel | None = None,
        new_request: bool = False, switch_page: bool = True
    ) -> None:
        """Browse your own shares."""

        username = core.users.login_username or config.sections["server"]["login"]

        if not username:
            core.setup()
            return

        new_request = self._show_user(username, path=path, new_request=new_request, switch_page=switch_page)

        if not new_request:
            return

        if not permission_level:
            # Check our own permission level, and show relevant shares for it
            current_permission_level, _reason = core.shares.check_user_permission(username)
        else:
            current_permission_level = permission_level

        msg = core.shares.compressed_shares.get(current_permission_level)

        def finish_task(future: Future) -> None:
            msg = future.result()
            events.emit_main_thread("shared-file-list-response", msg)

        pool = self._create_task_pool(TaskType.THREAD)
        future = pool.submit(self._run_task_parse_local, username, msg)
        future.add_done_callback(finish_task)

    def remove_user(self, username: str) -> None:

        if username not in self.users:
            return

        self.users.pop(username).clear()
        self._stop_waiting(username)
        core.users.unwatch_user(username, context="userbrowse")
        events.emit("user-browse-remove-user", username)

    def remove_all_users(self) -> None:
        for username in self.users.copy():
            self.remove_user(username)

    def keep_list(self, username: str, public_folders, private_folders, saved_time: float | None = None) -> None:
        """Their list, that another page already has, so it isn't asked for again: [(folder path, files)]. saved_time:
        when we saw it, if it's the copy on disk."""

        if username in self.users:
            return

        self.users[username] = browsed_user = BrowsedUser(username)
        browsed_user.public_folders.update(public_folders)
        browsed_user.private_folders.update(private_folders)
        browsed_user.saved_time = saved_time
        files = [file for folders in (public_folders, private_folders) for _path, files in folders for file in files]
        browsed_user.num_folders = len(public_folders) + len(private_folders)
        browsed_user.num_files = len(files)
        browsed_user.shared_size = sum(file.size for file in files)

    def sd_show_saved(self, username: str) -> bool:
        """Their saved list, without asking them for it: the card beside a chat shows it as soon as it opens. False
        if there's no list of theirs from the last 30 days."""

        if sdbrowsecache.get_saved_time(username) is None:
            return False

        browsed_user = self.users.get(username)

        if browsed_user is not None and (browsed_user.public_folders or browsed_user.private_folders):
            return True

        self._show_user(username, switch_page=False)
        self._list_failed(username)
        return True

    def request_user_shares(self, username: str, is_refresh: bool = False) -> None:
        """Asks for their list, once: when two pages want it at the same time, both get the same answer. is_refresh: a
        new one is wanted, whatever is on its way."""

        if core.users.login_status == UserStatus.OFFLINE:
            self._list_failed(username, is_offline=True)
            return

        requested_time = self._requested.get(username)
        self._want_whole_list(username)

        if (not is_refresh and requested_time is not None
                and time.monotonic() - requested_time < self.ANSWER_TIMEOUT):
            return

        self._ask_for_list(username)

    def _ask_for_list(self, username: str) -> None:

        self._requested[username] = time.monotonic()
        core.send_message_to_network_thread(
            AddAllowedResponse(msg_class=SharedFileListResponse, response_id=username)
        )
        core.send_message_to_peer(username, SharedFileListRequest())

    def count_user_shares(self, username: str) -> None:
        """Asks for their list only to know how many files it has, without keeping them in memory: some people share
        millions. If a page wants the list too, it comes whole."""

        if (core.users.login_status != UserStatus.OFFLINE and username not in self.users
                and username not in self._requested):
            self._only_count.add(username)
            core.send_message_to_network_thread(
                AddAllowedResponse(msg_class=SharedFileListResponse, response_id=(ONLY_COUNT, username))
            )
            self._ask_for_list(username)
            return

        if username in self._only_count:
            if time.monotonic() - self._requested[username] >= self.ANSWER_TIMEOUT:
                self._ask_for_list(username)
            return

        self.request_user_shares(username)

    def _want_whole_list(self, username: str) -> None:

        if username in self._only_count:
            self._only_count.discard(username)
            core.send_message_to_network_thread(
                RemoveAllowedResponse(msg_class=SharedFileListResponse, response_id=(ONLY_COUNT, username))
            )

    def _stop_waiting(self, username: str) -> None:
        """The answer came, or it won't."""

        self._requested.pop(username, None)
        self._want_whole_list(username)
        core.send_message_to_network_thread(
            RemoveAllowedResponse(msg_class=SharedFileListResponse, response_id=username)
        )

    def create_user_shares_folder(self) -> str | None:

        folder_path_encoded = encode_path(self.user_shares_folder)

        try:
            if not os.path.isdir(folder_path_encoded):
                os.makedirs(folder_path_encoded)

        except Exception as error:
            log.add(_("Cannot create folder %(path)s: %(error)s"),
                    {"path": self.user_shares_folder, "error": error})
            return None

        return self.user_shares_folder

    def load_shares_list_from_disk(self, file_path: str) -> None:

        username = os.path.basename(file_path)
        self._show_user(username, new_request=True)

        def finish_task(future: Future) -> None:

            try:
                msg = future.result()

            except Exception as error:
                events.emit_main_thread("shared-file-list-failed", username, disk_error=error)
                return

            msg.sd_from_disk = True
            events.emit_main_thread("shared-file-list-response", msg)

        task_type = TaskType.PROCESS

        try:
            with open(encode_path(file_path), "rb") as file_handle:
                if file_handle.read(1) == b"[":
                    # What a process reads has to come back whole, and the window doesn't answer meanwhile: 5 seconds
                    # with 1.8 million files. Only for the old format, which can't be read little by little
                    task_type = TaskType.READ

        except OSError:
            # The task will tell
            pass

        pool = self._create_task_pool(task_type)
        future = pool.submit(self._run_task_parse_disk, username, file_path)
        future.add_done_callback(finish_task)

    def save_shares_list_to_disk(self, username: str) -> None:

        browsed_user = self.users.get(username)

        if browsed_user is None:
            return

        if browsed_user.saving:
            return

        file_path = safe_path_join(self.user_shares_folder, username)
        browsed_user.saving = True

        def finish_task(future: Future) -> None:

            error = future.exception()

            if error is not None:
                events.emit_main_thread("shared-file-list-save-failed", username, file_path, error)
                return

            events.emit_main_thread("shared-file-list-saved", username, file_path)

        pool = self._create_task_pool(TaskType.THREAD)
        future = pool.submit(
            self._run_task_save_disk, file_path, browsed_user.public_folders, browsed_user.private_folders
        )
        future.add_done_callback(finish_task)

    def iter_matching_folders(self, requested_folder_path: str, browsed_user: BrowsedUser, recurse: bool = False):

        for folders in (browsed_user.public_folders, browsed_user.private_folders):
            for folder_path, files in folders.items():
                if (requested_folder_path != folder_path
                        and not (recurse and folder_path.startswith(f"{requested_folder_path}\\"))):
                    continue

                yield folder_path, files

                if not recurse:
                    return

    def download_file(
        self, username: str, folder_path: str, file_data, download_folder_path: str | None = None,
        from_folder: bool = False
    ) -> bool | None:

        return core.downloads.enqueue_download(
            username, virtual_path="\\".join([folder_path, file_data.path]),
            folder_path=download_folder_path, size=file_data.size, file_attributes=file_data.attributes,
            from_folder=from_folder
        )

    def download_folder(
        self, username: str, requested_folder_path, download_folder_path: str | None = None,
        recurse: bool = False, check_num_files: bool = True
    ) -> list | None:
        """What enqueue_download answered for each file, or None if nothing was tried (yet)."""

        browsed_user = self.users.get(username)

        if browsed_user is None:
            return None

        num_files = 0

        for folder_path, files in self.iter_matching_folders(
            requested_folder_path, browsed_user=browsed_user, recurse=recurse
        ):
            num_files += len(files)

        large_folder_files = config.sections["transfers"]["sd_large_folder_files"]

        if check_num_files and large_folder_files and num_files >= large_folder_files:
            # Large folder, ask user for confirmation before downloading
            check_num_files = False
            events.emit(
                "download-large-folder", username, requested_folder_path, num_files,
                self.download_folder, (
                    username, requested_folder_path, download_folder_path, recurse, check_num_files
                )
            )
            return None

        results = []

        for folder_path, files in self.iter_matching_folders(
            requested_folder_path, browsed_user=browsed_user, recurse=recurse
        ):
            # Get final download destination
            destination_folder_path = core.downloads.get_folder_destination(
                username, folder_path, root_folder_path=requested_folder_path,
                download_folder_path=download_folder_path)

            num_songs = count_folder_songs(file_data.path for file_data in files)

            for file_data in files:
                results.append(core.downloads.enqueue_download(
                    username, virtual_path="\\".join([folder_path, file_data.path]),
                    folder_path=destination_folder_path, size=file_data.size,
                    file_attributes=file_data.attributes, num_folder_songs=num_songs, from_folder=True
                ))

        return results

    def upload_file(self, username: str, folder_path: str, basename) -> None:
        core.uploads.enqueue_upload(username, virtual_path="\\".join([folder_path, basename]))

    def upload_folder(
        self, username: str, requested_folder_path: str, local_browsed_user: BrowsedUser, recurse: bool = False
    ) -> None:

        if not requested_folder_path or not username:
            return

        for folder_path, files in self.iter_matching_folders(
            requested_folder_path, browsed_user=local_browsed_user, recurse=recurse
        ):
            for file_data in files:
                core.uploads.enqueue_upload(username, virtual_path="\\".join([folder_path, file_data.path]))

    def send_upload_attempt_notification(self, username: str) -> None:
        """Send notification to user when attempting to initiate upload from
        our end."""

        core.send_message_to_peer(username, UploadQueueNotification())

    def show_user_statistics(self, username: str) -> None:

        browsed_user = self.users.get(username)

        if browsed_user is None:
            return

        log.add(_("User %(user)s is sharing %(num_files)s files totaling %(shared_size)s across "
                  "%(num_folders)s folders"), {
            "user": username,
            "num_files": humanize(browsed_user.num_files or 0),
            "shared_size": human_size(browsed_user.shared_size or 0),
            "num_folders": humanize(browsed_user.num_folders or 0)
        }, title=_("User Statistics"))

    @staticmethod
    def get_soulseek_url(username: str, path: str) -> str:

        import urllib.parse
        path = path.replace("\\", "/")
        return "slsk://" + urllib.parse.quote(f"{username}/{path}")

    def open_soulseek_url(self, url: str) -> None:

        if not url.startswith("slsk://"):
            return

        import urllib.parse

        url = urllib.parse.unquote(url.replace("slsk://", "", 1))
        username, _separator, file_path = url.partition("/")
        file_path = file_path.replace("/", "\\")

        self.browse_user(username, path=file_path)

    def _create_task_pool(self, task_type: TaskType) -> ProcessPoolExecutor | ThreadPoolExecutor:

        pool = self._task_pools.get(task_type)

        if pool is None:
            if task_type == TaskType.PROCESS:
                pool = self._task_pools[task_type] = ProcessPoolExecutor(max_workers=1, max_tasks_per_child=1)
            else:
                pool = self._task_pools[task_type] = ThreadPoolExecutor(max_workers=1)

        return pool

    def _show_user(
        self, username: str, path: str | None = None, new_request: bool = False, switch_page: bool = True
    ) -> None:

        browsed_user = self.users.get(username)

        if browsed_user is None:
            self.users[username] = BrowsedUser(username)
            new_request = True

        elif new_request:
            browsed_user.clear()

        events.emit(
            "user-browse-show-user", username, path=path, new_request=new_request,
            switch_page=switch_page
        )
        core.users.watch_user(username, context="userbrowse")
        return new_request

    @staticmethod
    def _run_task_parse_local(username: str, msg: SharedFileListResponse) -> SharedFileListResponse:

        parser = MessageParser(memoryview(msg.pack()))
        unpacked_msg = msg.unpack(parser)
        unpacked_msg.username = username

        return unpacked_msg

    @staticmethod
    def _load_json(file_path_encoded: bytes) -> list:
        """A saved list. We write a folder in each line, and they're read one by one, so other threads can go on in
        between: Python doesn't let them while it reads a whole file of 100 MB."""

        shares_list = []

        with open(file_path_encoded, encoding="utf-8") as file_handle:
            decode = json.JSONDecoder().raw_decode

            try:
                for index, line in enumerate(file_handle):
                    folder, end = decode(line, 0 if index else 1)

                    if line[end:].rstrip() not in {",", "]"}:
                        raise ValueError("More than a folder in a line")

                    shares_list.append(folder)

            except ValueError:
                # Written by another program
                file_handle.seek(0)
                shares_list = json.load(file_handle)

        return shares_list

    @classmethod
    def _run_task_parse_disk(cls, username: str, file_path: str) -> SharedFileListResponse:
        with pause_garbage_collection():
            return cls._parse_disk(username, file_path)

    @classmethod
    def _parse_disk(cls, username: str, file_path: str) -> SharedFileListResponse:

        file_path_encoded = encode_path(file_path)
        msg = None

        try:
            # Try legacy format first
            import bz2

            with bz2.BZ2File(file_path_encoded) as file_handle:
                from pynicotine.shares import RestrictedUnpickler
                shares_list = RestrictedUnpickler(file_handle, encoding="utf-8").load()

        except Exception:
            # Try new format
            shares_list = cls._load_json(file_path_encoded)

        bitrate_key = str(FileAttribute.BITRATE)
        length_key = str(FileAttribute.LENGTH)
        vbr_key = str(FileAttribute.VBR)
        sample_rate_key = str(FileAttribute.SAMPLE_RATE)
        bit_depth_key = str(FileAttribute.BIT_DEPTH)

        for _folder_path, files, *_is_locked in shares_list:
            for i, file_data in enumerate(files):
                code = file_data[0]

                if not isinstance(code, int):
                    code = 1

                basename = file_data[1]

                if not isinstance(basename, str):
                    raise TypeError(_("Invalid file name in shares"))

                size = file_data[2]

                if not isinstance(size, int):
                    raise TypeError(_("Invalid file size in shares"))

                attributes = file_data[4]

                if isinstance(attributes, dict):
                    bitrate = attributes.get(bitrate_key)
                    length = attributes.get(length_key)
                    vbr = attributes.get(vbr_key)
                    sample_rate = attributes.get(sample_rate_key)
                    bit_depth = attributes.get(bit_depth_key)
                else:
                    # Legacy attribute list format used for shares lists saved in Nicotine+ 3.2.2 and earlier
                    bitrate = length = vbr = sample_rate = bit_depth = None

                    if len(attributes) == 3:
                        attribute1, attribute2, attribute3 = attributes

                        if attribute3 in {0, 1}:
                            bitrate = attribute1
                            length = attribute2
                            vbr = attribute3

                        elif attribute3 > 1:
                            length = attribute1
                            sample_rate = attribute2
                            bit_depth = attribute3

                    elif len(attributes) == 2:
                        attribute1, attribute2 = attributes

                        if attribute2 in {0, 1}:
                            bitrate = attribute1
                            vbr = attribute2

                        elif attribute1 >= 8000 and attribute2 <= 64:
                            sample_rate = attribute1
                            bit_depth = attribute2

                        else:
                            bitrate = attribute1
                            length = attribute2

                files[i] = SharedFile(
                    code=code,
                    path=basename,
                    size=size,
                    extension=None,
                    attributes=FileAttributes(bitrate, length, vbr, sample_rate, bit_depth)
                )

        # The lists we keep mark the locked folders. The ones you save to a file don't, as other clients read them too
        msg = SharedFileListResponse(
            public_folders=[(path, files) for path, files, *is_locked in shares_list if not any(is_locked)],
            private_folders=[(path, files) for path, files, *is_locked in shares_list if any(is_locked)])
        msg.username = username
        msg.count_files()

        return msg

    @staticmethod
    def _run_task_save_disk(
        file_path: str,
        public_folders: dict[str, list[SharedFile]], private_folders: dict[str, list[SharedFile]],
        mark_locked: bool = False
    ) -> None:

        folder_path_encoded = encode_path(os.path.dirname(file_path))

        if not os.path.isdir(folder_path_encoded):
            os.makedirs(folder_path_encoded)

        with pause_garbage_collection(), open(encode_path(file_path), "w", encoding="utf-8") as file_handle:
            # Dump every folder to the file individually to avoid large memory usage
            json_encoder = json.JSONEncoder(
                check_circular=False, ensure_ascii=False, default=lambda x: x.serialize()
            )
            is_first_item = True

            file_handle.write("[")

            for folders, extra in ((public_folders, ()), (private_folders, (True,) if mark_locked else ())):
                for item in folders.items():
                    let_others_go()

                    if is_first_item:
                        is_first_item = False
                    else:
                        file_handle.write(",\n")

                    file_handle.write(json_encoder.encode((*item, *extra)))

            file_handle.write("]")

    def _shared_file_list_saved(self, username, file_path):

        browsed_user = self.users.get(username)

        if browsed_user is not None:
            browsed_user.saving = False

        log.add(_("Saved list of shared files for user '%(user)s' to %(dir)s"), {
            "user": username,
            "dir": os.path.dirname(file_path)
        })

    def _shared_file_list_save_failed(self, username, file_path, error):

        browsed_user = self.users.get(username)

        if browsed_user is not None:
            browsed_user.saving = False

        log.add(_("Cannot save list of shared files to %(filename)s: %(error)s"), {
            "filename": file_path,
            "error": error
        })

    def _list_failed(self, username: str, is_offline: bool = False) -> None:
        """They can't be reached: show the last list we saw, if it's recent."""

        self._requested.pop(username, None)
        browsed_user = self.users.get(username)

        if (browsed_user is None or browsed_user.public_folders or browsed_user.private_folders
                or not self.load_saved_list(username, is_offline)):
            events.emit("shared-file-list-failed", username, is_offline)

    def load_saved_list(self, username: str, is_offline: bool = False) -> bool:
        """The last list we saw of someone, if it's recent. False if there's none."""

        saved_time = sdbrowsecache.get_saved_time(username)

        if saved_time is None:
            return False

        def finish_task(future: Future) -> None:

            try:
                msg = future.result()

            except Exception as error:  # pylint: disable=broad-except
                log.add_debug("Cannot load saved list of shared files for %s: %s", (username, error))
                events.emit_main_thread("shared-file-list-failed", username, is_offline)
                return

            msg.sd_from_disk = True
            msg.sd_saved_time = saved_time
            events.emit_main_thread("shared-file-list-response", msg)

        pool = self._create_task_pool(TaskType.READ)
        future = pool.submit(self._run_task_parse_disk, username, sdbrowsecache.get_path(username))
        future.add_done_callback(finish_task)
        return True

    def _save_to_cache(self, username: str, browsed_user: BrowsedUser) -> None:

        def finish_task(future: Future) -> None:
            error = future.exception()

            if error is not None:
                log.add_debug("Cannot keep list of shared files for %s: %s", (username, error))

        sdbrowsecache.prune()
        sdbrowsecache.save_num_files(username, browsed_user.num_files)
        pool = self._create_task_pool(TaskType.THREAD)
        future = pool.submit(
            self._run_task_save_disk, sdbrowsecache.get_path(username),
            browsed_user.public_folders, browsed_user.private_folders, mark_locked=True
        )
        future.add_done_callback(finish_task)

    def _peer_connection_error(self, username: str, conn_type: ConnectionType, msgs, is_offline: bool = False) -> None:

        if not msgs:
            return

        if conn_type != ConnectionType.PEER:
            return

        for msg in msgs:
            if isinstance(msg, (SharedFileListRequest, SharedFileListResponse)):
                self._stop_waiting(username)
                self._list_failed(username, is_offline)
                break

    def _shared_file_list_count(self, msg: SharedFileListCount) -> None:

        username = msg.username
        is_whole_list_wanted = username in self._requested and username not in self._only_count
        core.users.check_souldigger_marker(username, msg)

        if is_whole_list_wanted:
            # A page asked for it when this answer had just been counted
            self.request_user_shares(username, is_refresh=True)
        else:
            self._stop_waiting(username)

        self._tell_stats(msg)

    def _shared_file_list_response(self, msg: SharedFileListResponse) -> None:

        username = msg.username
        browsed_user = self.users.get(username)
        core.users.check_souldigger_marker(username, msg)

        if not msg.sd_from_disk:
            self._requested.pop(username, None)
            self._want_whole_list(username)  # which came: nothing to count any more

        if msg.sd_num_files is None:
            msg.count_files()

        num_files = msg.sd_num_files

        if browsed_user is not None:
            browsed_user.public_folders.update(msg.public_folders)
            browsed_user.private_folders.update(msg.private_folders)
            browsed_user.num_folders = msg.sd_num_folders
            browsed_user.num_files = num_files
            browsed_user.shared_size = msg.sd_shared_size
            browsed_user.saved_time = msg.sd_saved_time

            local_username = core.users.login_username or config.sections["server"]["login"]

            if not msg.sd_from_disk and username != local_username and num_files:
                self._save_to_cache(username, browsed_user)

        core.send_message_to_network_thread(RemoveAllowedResponse(SharedFileListResponse, username))
        self._tell_stats(msg)

    @staticmethod
    def _tell_stats(msg: SharedFileListResponse) -> None:

        username = msg.username
        num_files = msg.sd_num_files

        if core.leechrules is not None:
            core.leechrules.user_stats(username, num_files or 0, source="peer")

        core.pluginhandler.user_stats_notification(username, stats={
            "avgspeed": None,
            "files": num_files,
            "dirs": msg.sd_num_folders,
            "shared_size": msg.sd_shared_size,
            "source": "peer"
        })
