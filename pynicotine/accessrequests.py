# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Access requests for locked files.

Any Soulseek client (SoulseekQt, Nicotine+, slskd...) can see locked files when browsing, and tries to download
them like any other file. We deny the download, and treat the attempt itself as an access request, so it also
works for people who don't use Digsikah. The person is told once a day by private message, and again when access
is given.

Requests are kept in Digsikah's database (pynicotine/sddb.py)."""

import json
import os
import time

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sddb import DAY
from pynicotine.sddb import PathMode
from pynicotine.sdsongs import is_song
from pynicotine.sdtitles import DISC_FOLDER_PATTERN
from pynicotine.sdtitles import get_folder_title
from pynicotine.sdtitles import get_full_song_title
from pynicotine.shares import LOCKED_FOLDER_SUFFIX
from pynicotine.slskmessages import TransferRejectReason
from pynicotine.transfers import TransferStatus
from pynicotine.utils import encode_path

# In English, since people of any client receive them
REQUEST_RECEIVED_MESSAGE = ("Hey! The files you tried to download are locked. I've received your access "
                            "request and I'll tell you here if I unlock them for you. Cheers!")
ACCESS_GRANTED_MESSAGE = "Hey! I've unlocked «%item%» for you. Try downloading it again. Cheers!"
ACCESS_GRANTED_SEVERAL_ITEMS = "what you asked for"

HOUR = 3600
MAX_TITLE_SONGS = 12

# Don't send the "request received" message to the same person more than once a day
MESSAGE_INTERVAL = DAY

# "Ignore repeated requests from the same user for 24 h"
REPEAT_INTERVAL = DAY


class GrantDuration:
    """How long access lasts. The last one used is remembered."""

    ONCE = "once"
    WEEK = "week"
    MONTH = "month"
    FOREVER = "forever"

    SECONDS = {
        ONCE: None,
        WEEK: 7 * DAY,
        MONTH: 30 * DAY,
        FOREVER: None
    }


class AccessRequests:
    __slots__ = ("_last_message_times", "_locked_downloads", "_refused_folders", "_address_usernames")

    # Anyone can say they have any username: without these limits, a single computer could fill the list of
    # requests, and make us send a message to thousands of people
    MAX_USERNAMES_PER_ADDRESS = 5
    MAX_MESSAGES_PER_HOUR = 30

    # After this, a request you sent with no answer says "No answer · you can try again"
    SENT_NO_ANSWER_DAYS = 7

    def __init__(self):

        self._last_message_times: dict[str, float] = {}
        self._address_usernames: dict[str, dict[str, float]] = {}
        self._locked_downloads: set[tuple[str, str]] = set()
        self._refused_folders: set[tuple[str, str]] | None = None  # (user, folder) of the requests not granted yet
        events.connect("locked-file-requested", self._locked_file_requested)
        events.connect("download-not-shared", self._download_not_shared)
        events.connect("message-user", self._message_user)

    @staticmethod
    def _get_database():

        if core.souldigger is not None and core.souldigger.db is not None and core.souldigger.db.is_open:
            return core.souldigger.db

        return None

    def _is_address_limit_reached(self, username: str, ip_address: str | None) -> bool:
        """Too many different usernames asked for something from the same address in a day."""

        if not ip_address:
            return False

        current_time = time.monotonic()
        usernames = {
            name: request_time for name, request_time in self._address_usernames.get(ip_address, {}).items()
            if current_time - request_time < DAY
        }
        is_reached = username not in usernames and len(usernames) >= self.MAX_USERNAMES_PER_ADDRESS

        if not is_reached:
            usernames[username] = current_time

        self._address_usernames[ip_address] = usernames
        return is_reached

    def _locked_file_requested(
        self, username: str, virtual_path: str, real_path: str, ip_address: str | None = None
    ) -> None:

        database = self._get_database()

        if database is None:
            return

        options = config.sections["souldigger"]
        now = int(time.time())
        rule_path, mode, _note = database.get_effective_rule(real_path)

        if rule_path is None or mode != PathMode.LOCKED:
            return

        if database.must_wait_until(username, real_path, now=now) is not None:
            # Denied less than DENIED_WAIT_DAYS ago
            log.add_debug("Access request of %s for %s ignored: denied less than 7 days ago", (username, real_path))
            return

        if (options["requests_ignore_repeats"]
                and database.was_requested_since(username, rule_path, now - REPEAT_INTERVAL)):
            return

        if self._is_address_limit_reached(username, ip_address):
            log.add_debug("Access request of %s ignored: too many usernames from address %s", (username, ip_address))
            return

        # What's asked for is what the lock is on: the locked folder, or the file itself. Keep its real name for the
        # screens and messages.
        name = self._get_real_name(real_path, rule_path, database)
        request_id = database.add_access_request(username, [rule_path], names=[name])

        log.add(_("Access request: %(user)s wants %(item)s"), {"user": username, "item": name})

        if self._should_accept_automatically(username, database):
            self.answer(request_id, [rule_path], duration=options["last_grant_duration"])
            return

        data = {"request_id": request_id, "title": self._get_title(virtual_path, real_path, rule_path, name, database)}
        item_id = database.add_activity("request", json.dumps(data))
        events.emit("access-request-added", request_id)
        events.emit("souldigger-activity-added", item_id, "request", data)
        self._send_request_received_message(username)

    @staticmethod
    def _get_real_name(real_path: str, rule_path: str, database) -> str:
        """The name of the locked file or folder, with its real case. rule_path is
        normalized, and the same length as the start of real_path."""

        normalized_real_path = database.normalize_path(real_path)

        if len(normalized_real_path) == len(real_path) and normalized_real_path.startswith(rule_path):
            real_rule_path = real_path[:len(rule_path)]
        else:
            real_rule_path = rule_path

        return real_rule_path.replace("\\", "/").rstrip("/").rpartition("/")[2]

    @staticmethod
    def _get_title(virtual_path: str, real_path: str, rule_path: str, name: str, database) -> str:
        """"Pulp — Different Class", for the notifications. Only the name for a folder with more than one record."""

        if not is_song(real_path):
            return name

        if database.normalize_path(real_path) == rule_path:
            return get_full_song_title(virtual_path, real_path)

        folder_path = os.path.dirname(real_path)
        folder_name = os.path.basename(folder_path)
        parent_path = os.path.dirname(folder_path) if DISC_FOLDER_PATTERN.match(folder_name) else folder_path

        if rule_path not in (database.normalize_path(folder_path), database.normalize_path(parent_path)):
            return name

        # A single song would give its artist to a compilation
        try:
            song_names = sorted(file_name for file_name in map(os.fsdecode, os.listdir(
                encode_path(folder_path, prefix=False))) if is_song(file_name))
        except OSError:
            return name

        song_paths = [os.path.join(folder_path, file_name) for file_name in song_names[:MAX_TITLE_SONGS]]
        return get_folder_title(virtual_path.rpartition("\\")[0], song_paths, folder_name=name)

    @staticmethod
    def _should_accept_automatically(username: str, database) -> bool:
        """Automatic rules for the requests you receive."""

        options = config.sections["souldigger"]

        if options["requests_accept_downloaded"] and database.has_downloaded_from_me(username):
            return True

        # Accepting whoever shares more than a minimum needs their real share list, which
        # will come with the user statistics: not done yet.
        return False

    def _send_request_received_message(self, username: str) -> None:

        current_time = time.monotonic()
        last_message_time = self._last_message_times.get(username)

        if last_message_time is not None and current_time - last_message_time < MESSAGE_INTERVAL:
            return

        num_recent_messages = sum(
            1 for message_time in self._last_message_times.values() if current_time - message_time < HOUR)

        if num_recent_messages >= self.MAX_MESSAGES_PER_HOUR:
            return

        self._last_message_times[username] = current_time

        if core.privatechat is not None:
            message = config.sections["souldigger"].get("lock_message") or REQUEST_RECEIVED_MESSAGE
            core.privatechat.send_automatic_message(username, message)

    def answer(self, request_id: int, granted_paths: list[str], duration: str = GrantDuration.WEEK,
               reply: str | None = None) -> None:
        """Give access to what's in granted_paths; everything else in the request is denied. The reply, if any,
        arrives as a private message whether access is given or not."""

        database = self._get_database()

        if database is None:
            return

        request = database.get_access_request(request_id)

        if request is None:
            return

        seconds = GrantDuration.SECONDS.get(duration)
        expires_at = int(time.time()) + seconds if seconds else None

        database.answer_access_request(
            request_id, granted_paths, reply=reply, expires_at=expires_at,
            single_use=(duration == GrantDuration.ONCE))

        if granted_paths:
            config.sections["souldigger"]["last_grant_duration"] = duration

        username = request["username"]
        items = database.get_access_request_items(request_id)
        granted_names = [item["name"] or item["path"] for item in items if item["result"] == "granted"]

        if core.privatechat is not None:
            if reply:
                core.privatechat.send_automatic_message(username, reply)

            if granted_names:
                item = granted_names[0] if len(granted_names) == 1 else ACCESS_GRANTED_SEVERAL_ITEMS
                message = config.sections["souldigger"].get("unlock_message") or ACCESS_GRANTED_MESSAGE
                core.privatechat.send_automatic_message(username, message.replace("%item%", item))

        events.emit("access-request-removed", request_id)

    # Requests you send #

    def mark_locked_download(self, username: str, virtual_path: str) -> None:
        """The screens that know a file is locked (search results, Discover) say so before downloading it."""
        self._locked_downloads.add((username, virtual_path))

    @staticmethod
    def _is_browsed_locked(username: str, virtual_path: str) -> bool:

        browsed_user = core.userbrowse.users.get(username) if core.userbrowse is not None else None

        if browsed_user is None:
            return False

        folder_path = virtual_path.rpartition("\\")[0]
        return any(folder_path in (locked_folder, locked_folder.removesuffix(LOCKED_FOLDER_SUFFIX))
                   for locked_folder in browsed_user.private_folders)

    @staticmethod
    def get_parts(virtual_path: str) -> list[str]:
        """The folders and the file of a path you asked for, without the "[locked]" of Digsikah's lists."""
        return [part.removesuffix(LOCKED_FOLDER_SUFFIX) for part in virtual_path.split("\\")[1:] if part]

    def _download_not_shared(self, username: str, virtual_path: str) -> None:
        """Downloading something locked is what asks for it. The answer of who shares it is the same "File not
        shared" as for something they don't share, so it's a request only if we knew it was locked."""

        key = (username, virtual_path)

        if key not in self._locked_downloads and not self._is_browsed_locked(username, virtual_path):
            return

        self._locked_downloads.discard(key)
        database = self._get_database()

        if database is None:
            return

        folder_path = virtual_path.rpartition("\\")[0]

        for request in database.get_sent_requests():
            # One request per folder: the files of an album are asked for together
            if (request["username"] == username and request["state"] == "pending"
                    and request["path"].rpartition("\\")[0] == folder_path):
                return

        database.add_sent_request(username, virtual_path)
        self._refused_folders = None
        events.emit("sent-request-changed", username)

    def is_refused_by_lock(self, username: str, virtual_path: str, status: str | None) -> bool:
        """If a download didn't start because the file is locked. Their program only answers "File not shared.", the
        same as for a file that isn't there, so it's the lock only if we knew about it when asking."""

        if status != TransferRejectReason.FILE_NOT_SHARED:
            return False

        if self._refused_folders is None:
            database = self._get_database()

            if database is None:
                return False

            self._refused_folders = {
                (request["username"], request["path"].rpartition("\\")[0])
                for request in database.get_sent_requests() if request["state"] != "granted"}

        return (username, virtual_path.rpartition("\\")[0]) in self._refused_folders

    def _message_user(self, msg, queued_message: bool = False) -> None:  # pylint: disable=unused-argument
        """The automatic message about unlocked files says that a request you sent was accepted. Only what it names
        counts: the message can be changed, and a denial sends nothing."""

        if msg.message_id is None or core.users is None or msg.username == core.users.login_username:
            return

        database = self._get_database()

        if database is None:
            return

        text = msg.message.casefold()
        # What goes between the guillemets, as %item% in ACCESS_GRANTED_MESSAGE
        quoted = {chunk.split("»")[0].strip() for chunk in text.split("«")[1:]}

        for request in database.get_sent_requests():
            if request["username"] != msg.username or request["state"] != "pending":
                continue

            parts = [part.casefold() for part in self.get_parts(request["path"])]

            if quoted:
                unlocked = any(part in quoted for part in parts)
            else:
                unlocked = any(len(part) >= 4 and part in text for part in parts)

            if not unlocked:
                continue

            database.set_sent_request_state(request["id"], "granted")
            self._refused_folders = None
            folder_parts = self.get_parts(request["path"])[:-1]

            if core.activity is not None:
                # With what they share in front, which is never an artist
                folder_path = "\\".join([request["path"].partition("\\")[0], *folder_parts])
                core.activity.access_granted(msg.username, request["path"],
                                             get_folder_title(folder_path) if folder_parts else request["path"])

            events.emit("sent-request-changed", msg.username)

    def get_sent_requests(self, username: str) -> list:

        database = self._get_database()

        if database is None:
            return []

        return [request for request in database.get_sent_requests() if request["username"] == username]

    @staticmethod
    def retry_sent_request(username: str, virtual_path: str) -> int:
        """Downloads again what didn't arrive from that folder."""

        folder_path = virtual_path.rpartition("\\")[0]
        downloads = {
            transfer: None for transfer in core.downloads.transfers.values()
            if transfer.username == username and transfer.virtual_path.rpartition("\\")[0] == folder_path
            and transfer.status not in {TransferStatus.FINISHED, TransferStatus.FILTERED}}

        if downloads:
            core.downloads.retry_downloads(downloads)

        return len(downloads)

    def deny(self, request_id: int, reply: str | None = None) -> None:
        """Deny everything in the request. The person has to wait DENIED_WAIT_DAYS to ask for the same again."""
        self.answer(request_id, [], reply=reply)

    def get_pending(self):

        database = self._get_database()
        return database.get_access_requests("pending") if database is not None else []
