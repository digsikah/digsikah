# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The new folders of the people you follow.

Soulseek never says when someone adds folders. Once a day, while they're connected, we ask for the list of each
person you follow, one at a time and spaced out, and compare it with the last one we saved: the folders that
weren't there are their news, shown at the top of Users. A list you open yourself in Browse counts too. The first
list of a person is only the starting point."""

import threading
import time

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import DatabaseError
from pynicotine.sdsources import AUDIO_EXTENSIONS
from pynicotine.shares import LOCKED_FOLDER_SUFFIX
from pynicotine.slskmessages import UserStatus


class FollowNews:
    __slots__ = ("_timer_id", "_first_timer_id", "_pending_username", "_pending_since")

    CHECK_EVERY = 5 * 60            # one person at most every 5 minutes
    SCAN_EVERY = 24 * 60 * 60       # each person once a day
    ANSWER_TIMEOUT = 3 * 60         # a list that doesn't come is given up
    NEWS_DAYS = 30                  # the news shown are from the last 30 days
    MANY_FOLDERS = 5000             # a longer list is compared in a thread

    def __init__(self):

        self._timer_id = self._first_timer_id = None
        self._pending_username = None
        self._pending_since = 0

        for event_name, callback in (
            ("quit", self._quit),
            ("server-disconnect", self._server_disconnect),
            ("server-login", self._server_login),
            ("shared-file-list-failed", self._shared_file_list_failed),
            ("shared-file-list-response", self._shared_file_list_response)
        ):
            events.connect(event_name, callback)

    @property
    def db(self):

        souldigger = core.souldigger

        if souldigger is None or souldigger.db is None or not souldigger.db.is_open:
            return None

        return souldigger.db

    @staticmethod
    def is_enabled():
        return bool(config.sections["souldigger"].get("follow_news", True))

    def get_news(self, limit=8):
        """The newest folders of the people you follow (rows: username, folder_path, num_files, first_seen)."""

        db = self.db

        if db is None:
            return []

        return db.get_followed_news(int(time.time()) - self.NEWS_DAYS * 24 * 60 * 60, limit=limit)

    # Timing #

    def _server_login(self, msg):

        if not msg.success or self._timer_id is not None:
            return

        # The first one a minute after connecting, when the rest has settled
        self._timer_id = events.schedule(delay=self.CHECK_EVERY, callback=self._check, repeat=True)
        self._first_timer_id = events.schedule(delay=60, callback=self._check)

    def _server_disconnect(self, *_args):

        if self._timer_id is not None:
            events.cancel_scheduled(self._timer_id)
            events.cancel_scheduled(self._first_timer_id)
            self._timer_id = self._first_timer_id = None

        self._pending_username = None

    def _quit(self):
        self._server_disconnect()

    def _pick_person(self, db):

        now = time.time()
        following = set(db.get_following()) | set(core.buddies.users if core.buddies else ())
        candidates = []

        for username in following:
            if core.users.statuses.get(username, UserStatus.OFFLINE) == UserStatus.OFFLINE:
                continue

            scanned_at = db.get_followed_scan_time(username)

            if scanned_at is None or now - scanned_at >= self.SCAN_EVERY:
                candidates.append((scanned_at or 0, username))

        return min(candidates)[1] if candidates else None

    def _check(self):

        db = self.db

        if db is None or not self.is_enabled() or core.users.login_status == UserStatus.OFFLINE:
            return

        if self._pending_username is not None:
            if time.time() - self._pending_since < self.ANSWER_TIMEOUT:
                return

            self._pending_username = None

        username = self._pick_person(db)

        if username is None:
            return

        self._pending_username = username
        self._pending_since = time.time()
        core.userbrowse.request_user_shares(username)

    # Lists #

    def _shared_file_list_failed(self, username, *_args, **_kwargs):

        if username == self._pending_username:
            self._pending_username = None

    def _shared_file_list_response(self, msg):

        username = msg.username
        db = self.db

        if username == self._pending_username:
            self._pending_username = None

        if db is None or not self.is_enabled():
            return

        person = db.get_person(username)

        if (person is None or not person["following"]) and username not in (core.buddies.users if core.buddies else ()):
            return

        if len(msg.public_folders) + len(msg.private_folders) < self.MANY_FOLDERS:
            self._record_folders(db, username, msg, events.emit)
            return

        threading.Thread(
            target=self._record_folders, args=(db, username, msg, events.emit_main_thread),
            name="DigsikahFollowNews", daemon=True).start()

    @staticmethod
    def _record_folders(db, username, msg, emit):

        folders = {}
        has_music = False

        for folder_list in (msg.public_folders, msg.private_folders):
            for folder_path, files in folder_list:
                if folder_path.endswith(LOCKED_FOLDER_SUFFIX):
                    folder_path = folder_path[:-len(LOCKED_FOLDER_SUFFIX)]

                if files:
                    folders[folder_path] = folders.get(folder_path, 0) + len(files)
                    has_music = has_music or any(
                        file_data.path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS for file_data in files)

        try:
            new_paths = db.record_followed_folders(
                username, folders, has_music=has_music if folders else None)

        except DatabaseError:
            if db.is_open:
                raise

            # The program was closed meanwhile
            return

        if new_paths:
            emit("souldigger-follow-news", username, new_paths)
