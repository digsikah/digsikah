# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What you listen to in the player, written down on this computer only."""

import sqlite3
import time

from pynicotine.config import config
from pynicotine.sddb import DatabaseError
from pynicotine.sddb import log_storage_error

# As in Last.fm, a song counts once you've listened to half of it, or to 4 minutes of a long one
MAX_NEEDED = 4 * 60
# The player is asked twice a second: anything longer is a jump, not something you listened to
MAX_STEP = 2


class Listening:
    """How long the song in the player has been listened to, without what is skipped or repeated by moving the bar."""

    def __init__(self, get_database):

        self._get_database = get_database
        self._song = None          # (path, artist, title, album)
        self._started_at = 0
        self._last_position = None
        self._seconds = 0.0
        self._play_id = None

    @staticmethod
    def is_on():
        return bool(config.sections["souldigger"].get("save_plays", True))

    def start(self, path, artist, title, album):
        """Another song, or the same one from the start."""

        self.stop()
        self._song = (path, artist, title, album)
        self._started_at = int(time.time())

    def update(self, position, duration):
        """While it plays, about twice a second."""

        if self._song is None or position is None:
            return

        if self._last_position is not None and 0 < position - self._last_position <= MAX_STEP:
            self._seconds += position - self._last_position

        self._last_position = position

        if self._play_id is None and self._seconds >= min(duration / 2 if duration else MAX_NEEDED, MAX_NEEDED):
            self._save()

    def stop(self):
        """It ended, or there's another one. How long it was listened to is known now."""

        if self._play_id is not None and self.is_on():
            self._write(lambda database: database.set_play_seconds(self._play_id, round(self._seconds)))

        self._song = self._last_position = self._play_id = None
        self._seconds = 0.0

    def _save(self):

        if self.is_on():
            self._play_id = self._write(
                lambda database: database.add_play(*self._song, self._started_at, round(self._seconds)))

        if self._play_id is None:
            # Once is enough: turned off, or it couldn't be saved
            self._song = None

    def _write(self, action):
        """Music goes on whatever happens to the database."""

        database = self._get_database()

        if database is None:
            return None

        try:
            return action(database)

        except (DatabaseError, sqlite3.Error) as error:
            log_storage_error(error)
            return None
