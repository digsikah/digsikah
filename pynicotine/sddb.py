# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah's own database.

One SQLite file, souldigger.db, in the data folder. It keeps the data that grows and that relates to each other:
people, groups, locks per path, access grants, access requests, bans, transfer history, wishes, tags and the
activity center. The config file only keeps options.

Rules:
- One connection, writes inside transactions.
- Paths are compared in Python, never with LIKE ("_" and "%" are wildcards in SQL, and folder names
  have them).
- On Windows, paths don't distinguish upper and lower case, so they are stored normalized.
- The weekly backup uses SQLite's backup command, never a plain copy of a file that may be
  half written."""

import json
import os
import sqlite3
import sys
import threading
import time

from collections import deque
from collections.abc import Callable
from contextlib import closing
from contextlib import contextmanager
from enum import Enum

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sdbackup import get_backup_time
from pynicotine.sdbackup import take_result
from pynicotine.sdbackup import write_extras
from pynicotine.sddates import format_date
from pynicotine.sdquality import get_shared_quality
from pynicotine.slskmessages import RemoveThingILike
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import encode_path

DATABASE_FILE_NAME = "souldigger.db"
DAMAGED_FILE_SUFFIX = ".damaged"             # The database that couldn't be read any more, next to the new one
BEFORE_UPDATE_FILE_NAME = "before-update-souldigger.db"  # As it was before a new version changed it
BACKUP_FILE_PREFIX = "souldigger-"
BACKUP_FILE_SUFFIX = ".db"
BACKUP_INTERVAL = 7 * 24 * 60 * 60           # Once a week
MAINTENANCE_INTERVAL = 60 * 60               # Check expiries and the backup every hour
ACTIVITY_DAYS = 30                           # The activity center keeps 30 days
REQUEST_EXPIRY_DAYS = 30                     # Unanswered requests expire after 30 days
DENIED_WAIT_DAYS = 7                         # After a "no", wait 7 days before asking again
PUBLIC_NOTE_MAX_LENGTH = 80
DAY = 24 * 60 * 60


class PathMode(str, Enum):
    PUBLIC = "public"
    LOCKED = "locked"
    INVISIBLE = "invisible"


class Access(str, Enum):
    """Answer to "can this person download this path?"."""

    ALLOWED = "allowed"                  # Public, or the person has a grant
    LOCKED = "locked"                    # Locked, and no grant: it becomes an access request
    INVISIBLE = "invisible"              # Invisible, and no grant: they don't even see it
    WAIT = "wait"                        # Denied less than DENIED_WAIT_DAYS ago
    BANNED = "banned"                    # Banned with "Can't download anything from me"


# Each entry upgrades the database by one version. Never change an entry that
# has been released: add a new one at the end.
SCHEMA_MIGRATIONS = (
    # Version 1: the schema of fitxa-dades.md
    """
    CREATE TABLE meta (
        key   TEXT PRIMARY KEY,
        value TEXT
    );

    CREATE TABLE people (
        username           TEXT PRIMARY KEY,
        following          INTEGER NOT NULL DEFAULT 0,
        followed_at        INTEGER,
        follows_me         INTEGER,
        notify_status      INTEGER NOT NULL DEFAULT 0,
        stars              INTEGER CHECK (stars BETWEEN 0 AND 5),
        private_note       TEXT,
        souldigger         INTEGER NOT NULL DEFAULT 0,
        souldigger_seen_at INTEGER
    );

    CREATE TABLE groups (
        id         INTEGER PRIMARY KEY,
        name       TEXT NOT NULL UNIQUE,
        created_at INTEGER NOT NULL
    );

    CREATE TABLE group_members (
        group_id   INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
        username   TEXT NOT NULL,
        added_at   INTEGER NOT NULL,
        notified   INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (group_id, username)
    );
    CREATE INDEX group_members_user ON group_members(username);

    CREATE TABLE path_rules (
        path        TEXT PRIMARY KEY,
        mode        TEXT NOT NULL CHECK (mode IN ('public', 'locked', 'invisible')),
        public_note TEXT CHECK (length(public_note) <= 80),
        updated_at  INTEGER NOT NULL
    );

    CREATE TABLE access_requests (
        id           INTEGER PRIMARY KEY,
        username     TEXT NOT NULL,
        created_at   INTEGER NOT NULL,
        message      TEXT,
        state        TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'answered', 'expired')),
        answered_at  INTEGER,
        reply        TEXT
    );
    CREATE INDEX access_requests_user ON access_requests(username);

    CREATE TABLE access_request_items (
        request_id   INTEGER NOT NULL REFERENCES access_requests(id) ON DELETE CASCADE,
        path         TEXT NOT NULL,
        result       TEXT NOT NULL DEFAULT 'pending' CHECK (result IN ('pending', 'granted', 'denied')),
        PRIMARY KEY (request_id, path)
    );

    CREATE TABLE grants (
        id          INTEGER PRIMARY KEY,
        path        TEXT NOT NULL,
        group_id    INTEGER REFERENCES groups(id) ON DELETE CASCADE,
        username    TEXT,
        granted_at  INTEGER NOT NULL,
        expires_at  INTEGER,
        single_use  INTEGER NOT NULL DEFAULT 0,
        used_at     INTEGER,
        request_id  INTEGER REFERENCES access_requests(id) ON DELETE SET NULL,
        CHECK ((group_id IS NULL) <> (username IS NULL))
    );
    CREATE INDEX grants_user ON grants(username);
    CREATE INDEX grants_path ON grants(path);

    CREATE TABLE sent_requests (
        id          INTEGER PRIMARY KEY,
        username    TEXT NOT NULL,
        path        TEXT NOT NULL,
        created_at  INTEGER NOT NULL,
        state       TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'granted', 'denied', 'expired')),
        retry_after INTEGER
    );

    CREATE TABLE bans (
        username        TEXT PRIMARY KEY,
        banned_at       INTEGER NOT NULL,
        expires_at      INTEGER,
        note            TEXT,
        hide_messages   INTEGER NOT NULL DEFAULT 0,
        block_downloads INTEGER NOT NULL DEFAULT 1,
        ip_address      TEXT
    );

    CREATE TABLE transfer_history (
        id           INTEGER PRIMARY KEY,
        direction    TEXT NOT NULL CHECK (direction IN ('up', 'down')),
        username     TEXT NOT NULL,
        virtual_path TEXT NOT NULL,
        local_path   TEXT,
        size         INTEGER,
        quality      TEXT,
        started_at   INTEGER,
        finished_at  INTEGER,
        result       TEXT NOT NULL CHECK (result IN ('done', 'failed', 'cancelled', 'denied', 'banned')),
        locked       INTEGER NOT NULL DEFAULT 0,
        check_result TEXT CHECK (check_result IN ('ok', 'suspect', 'broken', 'not_checked'))
    );
    CREATE INDEX history_user ON transfer_history(username, direction);
    CREATE INDEX history_time ON transfer_history(finished_at);

    CREATE TABLE wishes (
        id             INTEGER PRIMARY KEY,
        query          TEXT NOT NULL UNIQUE,
        state          TEXT NOT NULL DEFAULT 'pending'
                       CHECK (state IN ('pending', 'found', 'downloaded', 'discarded')),
        auto_download  INTEGER NOT NULL DEFAULT 0,
        created_at     INTEGER NOT NULL,
        last_search_at INTEGER,
        found_at       INTEGER,
        done_at        INTEGER
    );

    CREATE TABLE tags (
        local_path TEXT NOT NULL,
        tag        TEXT NOT NULL,
        added_at   INTEGER NOT NULL,
        PRIMARY KEY (local_path, tag)
    );

    CREATE TABLE browse_snapshots (
        username  TEXT PRIMARY KEY,
        taken_at  INTEGER NOT NULL,
        file_name TEXT NOT NULL
    );

    CREATE TABLE activity (
        id     INTEGER PRIMARY KEY,
        time   INTEGER NOT NULL,
        kind   TEXT NOT NULL,
        data   TEXT NOT NULL,
        seen   INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX activity_time ON activity(time);
    """,

    # Version 2: the name of what was asked for, with its real case (on Windows, paths are stored without case), for the
    # screens and the messages
    """
    ALTER TABLE access_request_items ADD COLUMN name TEXT;
    """,

    # Version 3: public notes get their own table, so that a thing can have a note without having its own lock rule (it
    # keeps inheriting the lock of the folder above it). path_rules.public_note is no longer used.
    """
    CREATE TABLE public_notes (
        path       TEXT PRIMARY KEY,
        note       TEXT NOT NULL CHECK (length(note) BETWEEN 1 AND 80),
        updated_at INTEGER NOT NULL
    );
    INSERT INTO public_notes (path, note, updated_at)
        SELECT path, public_note, updated_at FROM path_rules WHERE public_note IS NOT NULL AND public_note != '';
    UPDATE path_rules SET public_note = NULL;
    """,

    # Version 4: wishes get a minimum quality, and remember where the automatic download came from, to know when it's
    # whole
    """
    ALTER TABLE wishes ADD COLUMN min_quality TEXT NOT NULL DEFAULT 'any';
    ALTER TABLE wishes ADD COLUMN source_user TEXT;
    ALTER TABLE wishes ADD COLUMN source_folder TEXT;
    """,

    # Version 5: why an upload didn't happen, for the history: 'no_share' (shares less than the minimum), 'locked'
    # (asked for something locked), 'banned', or 'them' (cancelled on their side)
    """
    ALTER TABLE transfer_history ADD COLUMN reason TEXT;
    """,

    # Version 6: the folders of the people you follow, to know which ones are new. The first list of a person is the
    # starting point (is_new = 0); folders that show up in the following daily lists are new. followed_scans says when
    # we last looked at each person's list.
    """
    CREATE TABLE followed_folders (
        username    TEXT NOT NULL,
        folder_path TEXT NOT NULL,
        num_files   INTEGER NOT NULL DEFAULT 0,
        first_seen  INTEGER NOT NULL,
        is_new      INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (username, folder_path)
    );
    CREATE INDEX followed_folders_new ON followed_folders(is_new, first_seen);
    CREATE TABLE followed_scans (
        username   TEXT PRIMARY KEY,
        scanned_at INTEGER NOT NULL
    );
    """,

    # Version 7: when we last saw each person you follow connected. Soulseek doesn't say it: it's only what this program
    # saw, so it's empty if the program was closed.
    """
    ALTER TABLE people ADD COLUMN last_seen_at INTEGER;
    """,

    # Version 8: a wish is a record (an album or a song) that you want, not a search text. The query is still the key
    # and what is searched. kind: 'text' (old wishes, any folder with its words), 'album' (a folder whose name has the
    # title), 'track' (a file whose name has the title) or 'any' (either). unlocked_only: it only counts as found when
    # someone has it without a lock.
    """
    ALTER TABLE wishes ADD COLUMN artist TEXT NOT NULL DEFAULT '';
    ALTER TABLE wishes ADD COLUMN title TEXT NOT NULL DEFAULT '';
    ALTER TABLE wishes ADD COLUMN kind TEXT NOT NULL DEFAULT 'text';
    ALTER TABLE wishes ADD COLUMN unlocked_only INTEGER NOT NULL DEFAULT 0;
    """,

    # Version 9: the country of each person we exchanged files with. Nicotine+ only keeps it in memory while they're
    # connected and watched, so the Statistics would lose almost every country after a restart. Only the two letters of
    # the country are kept, never the address.
    """
    CREATE TABLE user_countries (
        username     TEXT PRIMARY KEY,
        country_code TEXT NOT NULL,
        seen_at      INTEGER NOT NULL
    );
    """,

    # Version 10: what the tags of the files of the history say, for the Statistics. Without it, a song that was moved
    # or deleted would lose its artist, album and genre, and every start would read all the files again. modified_at is
    # the date of the file when it was read: another date means that its tags may have changed.
    """
    CREATE TABLE file_tags (
        local_path   TEXT PRIMARY KEY,
        genre        TEXT,
        artist       TEXT,
        album        TEXT,
        album_artist TEXT,
        year         INTEGER,
        modified_at  INTEGER NOT NULL
    );
    """,

    # Version 11: whether each FLAC looks like a real one, also of the files that weren't downloaded here. With another
    # size or date it's another file, and what was said of it no longer counts.
    """
    CREATE TABLE file_checks (
        path        TEXT PRIMARY KEY,
        result      TEXT NOT NULL CHECK (result IN ('ok', 'suspect', 'broken', 'unclear')),
        size        INTEGER NOT NULL,
        modified_at INTEGER NOT NULL
    );
    """,

    # Version 12: the size a song had before its cover was put inside. A download is recognized by its size, and without
    # this it would be downloaded again. size is the one it has since: with another one it's another file.
    """
    CREATE TABLE original_sizes (
        path          TEXT PRIMARY KEY,
        size          INTEGER NOT NULL,
        original_size INTEGER NOT NULL
    );
    """,

    # Version 13: what the tags of a song said before they were cleaned, to put it back: [[tag, before, after]]
    """
    CREATE TABLE cleaned_tags (
        path    TEXT PRIMARY KEY,
        changes TEXT NOT NULL
    );
    """,

    # Version 14: whether there was some song in the last list of someone you follow (NULL: not known yet). Without any,
    # what they share is called folders, not albums, also before their list comes
    """
    ALTER TABLE followed_scans ADD COLUMN has_music INTEGER;
    """,

    # Version 15: where each artist is from, for the fun facts. It's in the same answer as their photos, so it's only of
    # those whose photo you searched for. The city is the one where a band began, with its name in each language:
    # {"ca": "Londres"}, or none until it's known.
    """
    CREATE TABLE artist_places (
        artist       TEXT PRIMARY KEY,
        country_code TEXT NOT NULL,
        city_id      TEXT,
        city_names   TEXT
    );
    """,

    # Version 16: when each song of your collection got there, which the date of its file doesn't say: a folder that you
    # share today can have been on the disk for years. size and created_at tell a song that was moved from a new one
    """
    CREATE TABLE collection_songs (
        path       TEXT PRIMARY KEY,
        size       INTEGER NOT NULL,
        created_at REAL NOT NULL,
        added_at   REAL NOT NULL
    );
    """,

    # Version 17: the title that each song says, and not only the name of its file. No file has the date -1: they are
    # all read again
    """
    ALTER TABLE file_tags ADD COLUMN title TEXT;
    UPDATE file_tags SET modified_at = -1;
    """,

    # Version 18: the artists whose new music you want to know about. titles: what tells who they are, as JSON.
    # known_ids: the releases that aren't news, as JSON, or NULL until MusicBrainz answers for the first time
    """
    CREATE TABLE watched_artists (
        artist     TEXT PRIMARY KEY,
        name       TEXT NOT NULL,
        titles     TEXT NOT NULL,
        artist_id  TEXT,
        known_ids  TEXT,
        checked_at INTEGER NOT NULL DEFAULT 0
    );
    """,

    # Version 19: your lists of songs. The artist and the title find a song again when its file is in another folder.
    # No id is used twice: a list that was deleted can come back
    """
    CREATE TABLE song_lists (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT NOT NULL,
        created_at INTEGER NOT NULL
    );
    CREATE TABLE song_list_items (
        id       INTEGER PRIMARY KEY,
        list_id  INTEGER NOT NULL REFERENCES song_lists (id) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        path     TEXT NOT NULL,
        artist   TEXT NOT NULL,
        title    TEXT NOT NULL
    );
    CREATE INDEX song_list_items_order ON song_list_items (list_id, position);
    """,

    # Version 20: what you've listened to, a row each time. seconds: how long. The names tell a song that is in another
    # folder now, or that you no longer have
    """
    CREATE TABLE plays (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,
        path      TEXT NOT NULL,
        artist    TEXT NOT NULL,
        title     TEXT NOT NULL,
        album     TEXT NOT NULL,
        played_at INTEGER NOT NULL,
        seconds   INTEGER NOT NULL
    );
    CREATE INDEX plays_played_at ON plays (played_at);
    """,

    # Version 21: the regions that an artist is from, from the smallest to the largest: "ES-B ES-CT" (NULL: not asked
    # yet). And what you say of an artist yourself, apart: what a site says never takes its place
    """
    ALTER TABLE artist_places ADD COLUMN regions TEXT;
    CREATE TABLE artist_territories (
        artist    TEXT PRIMARY KEY,
        territory TEXT NOT NULL
    );
    """,

    # Version 22: whether this person has to be told that you follow them. 1: waiting for both to be online; 2: told,
    # and never again. The other way round is follows_me: when they told you
    """
    ALTER TABLE people ADD COLUMN follow_notice INTEGER;
    """,
)

SCHEMA_VERSION = len(SCHEMA_MIGRATIONS)


class DatabaseError(Exception):
    pass


class NewerDatabaseError(DatabaseError):
    """Made by a later version of Digsikah: this one doesn't know how to read it."""


# The disk is full or fails, or the file can't be written for now: nothing is wrong with the program
_STORAGE_ERROR_CODES = {
    sqlite3.SQLITE_BUSY, sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_FULL, sqlite3.SQLITE_IOERR, sqlite3.SQLITE_LOCKED,
    sqlite3.SQLITE_READONLY}


def is_storage_error(error: BaseException) -> bool:
    # The lowest byte is the kind of error, the rest says more of it
    return (isinstance(error, sqlite3.OperationalError)
            and (getattr(error, "sqlite_errorcode", None) or 0) & 0xFF in _STORAGE_ERROR_CODES)


def try_to_save(function: Callable, *args) -> bool:
    """For what can be lost without stopping the rest: function(*args), or a line in the log if there's no room."""

    try:
        function(*args)
        return True

    except DatabaseError as error:
        log.add_debug("Not saved in the Digsikah database: %s", error)

    except sqlite3.OperationalError as error:
        if not is_storage_error(error):
            raise

        log_storage_error(error)

    return False


def log_storage_error(error: BaseException) -> None:
    log.add(_("Unable to save file %(path)s: %(error)s"), {"path": DATABASE_FILE_NAME, "error": error})


def is_from_newer_version() -> bool:
    """You went back to an older Digsikah. It can't read the database, so it can't know what is locked either: it must
    not open, let alone share."""

    file_path = os.path.join(config.data_folder_path, DATABASE_FILE_NAME)

    if not os.path.isfile(encode_path(file_path)):
        return False

    try:
        with closing(sqlite3.connect(file_path)) as connection:
            return connection.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION

    except sqlite3.Error:
        # Damaged or busy, which is told when it opens
        return False


def _now() -> int:
    return int(time.time())


def normalize_path(path: str, case_insensitive: bool) -> str:
    """Real paths are stored like this, so that the same folder always has the same key.
    The shares scanner runs in another process, and uses this too."""

    path = os.path.normpath(path)

    if case_insensitive:
        path = path.replace("/", "\\").casefold()

    return path


def path_is_inside(path: str, folder_path: str, case_insensitive: bool) -> bool:
    """True if path is folder_path or something inside it. Both must be normalized."""

    if path == folder_path:
        return True

    separator = "\\" if case_insensitive else os.sep
    prefix = folder_path if folder_path.endswith(separator) else folder_path + separator
    return path.startswith(prefix)


# How each mode is stored by the shares scanner (pynicotine.shares.PermissionLevel):
# public files go to the public database, locked files to the "buddy" database (sent
# to everyone as private folders), and invisible files to the "trusted" database
# (never sent, unless the person has access).
SCAN_LEVELS = {
    "public": "public",
    "locked": "buddy",
    "invisible": "trusted"
}


class SouldiggerDatabase:  # pylint: disable=too-many-public-methods
    """The data layer. Knows nothing about the network or the GUI."""

    ROWS_AT_ONCE = 2000

    __slots__ = ("file_path", "case_insensitive_paths", "_connection", "_lock", "_transaction_depth",
                 "num_history_edits")

    def __init__(self, file_path: str, case_insensitive_paths: bool | None = None):

        if case_insensitive_paths is None:
            case_insensitive_paths = (sys.platform == "win32")

        self.file_path = file_path
        self.case_insensitive_paths = case_insensitive_paths
        self._connection = None
        self._lock = threading.RLock()
        self._transaction_depth = 0
        self.num_history_edits = 0  # how many times what the history already said was changed

    # Opening and closing #

    @property
    def is_open(self) -> bool:
        return self._connection is not None

    def open(self) -> None:

        if self._connection is not None:
            return

        if self.file_path != ":memory:":
            folder_path = os.path.dirname(self.file_path)

            if folder_path:
                os.makedirs(encode_path(folder_path), exist_ok=True)

        # isolation_level=None: we start and end transactions ourselves
        connection = sqlite3.connect(self.file_path, isolation_level=None, check_same_thread=False)
        connection.row_factory = sqlite3.Row

        try:
            connection.execute("PRAGMA foreign_keys = ON")

            if self.file_path != ":memory:":
                connection.execute("PRAGMA journal_mode = WAL")

            self._connection = connection
            self._migrate()

        except Exception:
            self._connection = None
            connection.close()
            raise

    @staticmethod
    def is_damage(error) -> bool:
        """The file itself is broken (a power cut, a bad disk). Not that it's busy, or from a newer version."""

        error_code = getattr(error, "sqlite_errorcode", None)
        return error_code is not None and error_code & 0xff in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}

    def check(self) -> None:
        """Reads the whole file. Raises sqlite3.DatabaseError if some part of it is broken."""

        result = self._check_open().execute("PRAGMA quick_check(1)").fetchone()[0]

        if result != "ok":
            error = sqlite3.DatabaseError(result)
            error.sqlite_errorcode = sqlite3.SQLITE_CORRUPT
            raise error

    def close(self) -> None:

        with self._lock:
            if self._connection is None:
                return

            self._connection.close()
            self._connection = None

    def _check_open(self) -> sqlite3.Connection:

        if self._connection is None:
            raise DatabaseError("The Digsikah database is not open")

        return self._connection

    @property
    def schema_version(self) -> int:
        return self._check_open().execute("PRAGMA user_version").fetchone()[0]

    def _migrate(self) -> None:

        version = self.schema_version

        if version > SCHEMA_VERSION:
            raise NewerDatabaseError(
                f"The database is from a newer version of Digsikah (schema {version}, "
                f"this version knows up to {SCHEMA_VERSION})")

        for new_version in range(version + 1, SCHEMA_VERSION + 1):
            script = SCHEMA_MIGRATIONS[new_version - 1]

            with self.transaction() as connection:
                for statement in self._split_statements(script):
                    connection.execute(statement)

                connection.execute(f"PRAGMA user_version = {new_version:d}")

            log.add_debug("Digsikah database upgraded to schema version %s", new_version)

    @staticmethod
    def _split_statements(script: str) -> list[str]:
        """executescript() commits on its own, so run each statement inside our transaction."""

        statements = []
        current = ""

        for line in script.splitlines(keepends=True):
            current += line

            if sqlite3.complete_statement(current):
                statements.append(current.strip())
                current = ""

        if current.strip():
            statements.append(current.strip())

        return statements

    @contextmanager
    def transaction(self):
        """Everything inside is written at once, or not at all. Can be nested."""

        with self._lock:
            connection = self._check_open()
            is_outer = (self._transaction_depth == 0)

            if is_outer:
                connection.execute("BEGIN IMMEDIATE")

            self._transaction_depth += 1

            try:
                try:
                    yield connection

                finally:
                    self._transaction_depth -= 1

                if is_outer:
                    connection.execute("COMMIT")

            except BaseException:
                # With the disk full, SQLite may have undone it already, and asking again would hide the error
                if is_outer and connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise

    def _query(self, sql: str, params=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._check_open().execute(sql, params).fetchall()

    def _query_one(self, sql: str, params=()) -> sqlite3.Row | None:
        with self._lock:
            return self._check_open().execute(sql, params).fetchone()

    # Meta #

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self._query_one("SELECT value FROM meta WHERE key = ?", (key,))
        return row["value"] if row is not None else default

    def set_meta(self, key: str, value: str | None) -> None:
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value))

    # Paths #

    def normalize_path(self, path: str) -> str:
        return normalize_path(path, self.case_insensitive_paths)

    def is_inside(self, path: str, folder_path: str) -> bool:
        return path_is_inside(path, folder_path, self.case_insensitive_paths)

    # People #

    def get_person(self, username: str) -> sqlite3.Row | None:
        return self._query_one("SELECT * FROM people WHERE username = ?", (username,))

    def _ensure_person(self, connection: sqlite3.Connection, username: str) -> None:
        connection.execute("INSERT OR IGNORE INTO people (username) VALUES (?)", (username,))

    def follow(self, username: str, note: str | None = None, notify_status: bool = False) -> None:

        with self.transaction() as connection:
            self._ensure_person(connection, username)
            connection.execute(
                """UPDATE people SET following = 1, followed_at = COALESCE(followed_at, ?), notify_status = ?,
                   private_note = COALESCE(?, private_note) WHERE username = ?""",
                (_now(), int(notify_status), note, username))

    def unfollow(self, username: str) -> dict[str, list[dict]]:
        """Returns what is deleted with it, for follow_again()."""

        with self.transaction() as connection:
            deleted = {
                table: [dict(row) for row in connection.execute(
                    f"SELECT * FROM {table} WHERE username = ?", (username,))]
                for table in ("people", "followed_folders", "followed_scans")
            }
            connection.execute(
                "UPDATE people SET following = 0, followed_at = NULL WHERE username = ?", (username,))
            # Their folders were only kept to find the new ones
            connection.execute("DELETE FROM followed_folders WHERE username = ?", (username,))
            connection.execute("DELETE FROM followed_scans WHERE username = ?", (username,))

        return deleted

    def follow_again(self, username: str, deleted: dict[str, list[dict]]) -> None:
        """Undoes unfollow(): since when you follow them, and which of their folders are new."""

        with self.transaction() as connection:
            for person in deleted["people"]:
                connection.execute("UPDATE people SET following = ?, followed_at = ? WHERE username = ?",
                                   (person["following"], person["followed_at"], username))

            for table in ("followed_folders", "followed_scans"):
                self._insert_rows(connection, table, deleted[table])

    @staticmethod
    def _insert_rows(connection, table, rows):

        for row in rows:
            columns = ", ".join(row)
            marks = ", ".join("?" * len(row))
            connection.execute(f"INSERT OR REPLACE INTO {table} ({columns}) VALUES ({marks})", tuple(row.values()))

    def get_following(self) -> list[str]:
        return [row["username"] for row in self._query(
            "SELECT username FROM people WHERE following = 1 ORDER BY username COLLATE NOCASE")]

    def set_private_note(self, username: str, note: str | None) -> None:
        with self.transaction() as connection:
            self._ensure_person(connection, username)
            connection.execute("UPDATE people SET private_note = ? WHERE username = ?", (note or None, username))

    def set_stars(self, username: str, stars: int | None) -> None:

        if stars is not None and not 0 <= stars <= 5:
            raise ValueError("Stars go from 0 to 5")

        with self.transaction() as connection:
            self._ensure_person(connection, username)
            connection.execute("UPDATE people SET stars = ? WHERE username = ?", (stars, username))

    FOLLOW_NOTICE_WAITING = 1
    FOLLOW_NOTICE_TOLD = 2

    def set_follow_notice(self, username: str, state: int | None) -> None:
        with self.transaction() as connection:
            self._ensure_person(connection, username)
            connection.execute("UPDATE people SET follow_notice = ? WHERE username = ?", (state, username))

    def set_follows_me(self, username: str) -> None:
        """They told us. When, so that the bell says it only once."""

        with self.transaction() as connection:
            self._ensure_person(connection, username)
            connection.execute("UPDATE people SET follows_me = ? WHERE username = ?", (_now(), username))

    def set_last_seen(self, username: str, seen_at: int | None = None) -> None:
        """The last time this program saw the person connected."""

        with self.transaction() as connection:
            self._ensure_person(connection, username)
            connection.execute("UPDATE people SET last_seen_at = ? WHERE username = ?",
                               (seen_at if seen_at is not None else _now(), username))

    def mark_souldigger(self, username: str, uses_souldigger: bool = True) -> None:
        with self.transaction() as connection:
            self._ensure_person(connection, username)
            connection.execute(
                "UPDATE people SET souldigger = ?, souldigger_seen_at = ? WHERE username = ?",
                (int(uses_souldigger), _now() if uses_souldigger else None, username))

    # Groups #

    def create_group(self, name: str) -> int:

        name = name.strip()

        if not name:
            raise ValueError("A group needs a name")

        with self.transaction() as connection:
            cursor = connection.execute("INSERT INTO groups (name, created_at) VALUES (?, ?)", (name, _now()))
            return cursor.lastrowid

    def get_group_id(self, name: str) -> int | None:
        row = self._query_one("SELECT id FROM groups WHERE name = ?", (name,))
        return row["id"] if row is not None else None

    def get_or_create_group(self, name: str) -> int:

        with self.transaction():
            group_id = self.get_group_id(name)

            if group_id is None:
                group_id = self.create_group(name)

            return group_id

    def rename_group(self, group_id: int, new_name: str) -> None:
        with self.transaction() as connection:
            connection.execute("UPDATE groups SET name = ? WHERE id = ?", (new_name.strip(), group_id))

    def delete_group(self, group_id: int) -> None:
        """Its members and the access given to the group go away with it."""

        with self.transaction() as connection:
            connection.execute("DELETE FROM groups WHERE id = ?", (group_id,))

    def get_groups(self) -> list[sqlite3.Row]:
        return self._query(
            """SELECT g.id, g.name, g.created_at, COUNT(m.username) AS num_members
               FROM groups g LEFT JOIN group_members m ON m.group_id = g.id
               GROUP BY g.id ORDER BY g.name COLLATE NOCASE""")

    def add_group_member(self, group_id: int, username: str, notified: bool = False) -> bool:
        """Returns False if the person was already in the group."""

        with self.transaction() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO group_members (group_id, username, added_at, notified) VALUES (?, ?, ?, ?)",
                (group_id, username, _now(), int(notified)))
            return cursor.rowcount > 0

    def remove_group_member(self, group_id: int, username: str) -> list[dict]:
        """Returns what is deleted, for put_back_group_member()."""

        with self.transaction() as connection:
            deleted = [dict(row) for row in connection.execute(
                "SELECT * FROM group_members WHERE group_id = ? AND username = ?", (group_id, username))]
            connection.execute("DELETE FROM group_members WHERE group_id = ? AND username = ?", (group_id, username))

        return deleted

    def put_back_group_member(self, deleted: list[dict]) -> None:
        """Undoes remove_group_member(), if the group is still there."""

        with self.transaction() as connection:
            self._insert_rows(connection, "group_members", self._of_groups_there(connection, deleted))

    @staticmethod
    def _of_groups_there(connection, rows):

        group_ids = {row["id"] for row in connection.execute("SELECT id FROM groups")}
        return [row for row in rows if row["group_id"] is None or row["group_id"] in group_ids]

    def get_group_members(self, group_id: int) -> list[str]:
        return [row["username"] for row in self._query(
            "SELECT username FROM group_members WHERE group_id = ? ORDER BY username COLLATE NOCASE", (group_id,))]

    def get_all_group_members(self) -> set[str]:
        """Everyone who is in at least one of your groups."""
        return {row["username"] for row in self._query("SELECT DISTINCT username FROM group_members")}

    def get_user_groups(self, username: str) -> list[int]:
        return [row["group_id"] for row in self._query(
            "SELECT group_id FROM group_members WHERE username = ?", (username,))]

    # Locks per path #

    def set_path_mode(self, path: str, mode: PathMode | str, public_note: str | None = None) -> None:
        """Changing the lock never removes the public note. public_note: set a note
        at the same time (see set_public_note)."""

        mode = PathMode(mode)

        with self.transaction() as connection:
            connection.execute(
                """INSERT INTO path_rules (path, mode, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(path) DO UPDATE SET mode = excluded.mode, updated_at = excluded.updated_at""",
                (self.normalize_path(path), mode.value, _now()))

            if public_note is not None:
                self.set_public_note(path, public_note)

    # Public notes #

    def set_public_note(self, path: str, note: str | None) -> None:
        """Up to 80 characters. An empty note removes it."""

        note = (note or "").strip()

        if len(note) > PUBLIC_NOTE_MAX_LENGTH:
            raise ValueError(f"The public note can have up to {PUBLIC_NOTE_MAX_LENGTH} characters")

        with self.transaction() as connection:
            if not note:
                connection.execute("DELETE FROM public_notes WHERE path = ?", (self.normalize_path(path),))
                return

            connection.execute(
                """INSERT INTO public_notes (path, note, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(path) DO UPDATE SET note = excluded.note, updated_at = excluded.updated_at""",
                (self.normalize_path(path), note, _now()))

    def get_public_note(self, path: str) -> str | None:

        row = self._query_one("SELECT note FROM public_notes WHERE path = ?", (self.normalize_path(path),))
        return row["note"] if row is not None else None

    def get_public_notes(self) -> dict[str, str]:
        """{normalized path: note}"""
        return {row["path"]: row["note"] for row in self._query("SELECT path, note FROM public_notes")}

    def remove_path_rule(self, path: str) -> None:
        """The path inherits again from the closest folder above it."""

        with self.transaction() as connection:
            connection.execute("DELETE FROM path_rules WHERE path = ?", (self.normalize_path(path),))

    def get_path_rules(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM path_rules ORDER BY path")

    def get_path_mode(self, path: str) -> PathMode | None:
        """The rule of exactly this path, or None if it inherits."""

        row = self._query_one("SELECT mode FROM path_rules WHERE path = ?", (self.normalize_path(path),))
        return PathMode(row["mode"]) if row is not None else None

    def get_scan_levels(self) -> dict[str, str]:
        """{normalized path: shares permission level} for the shares scanner."""
        return {row["path"]: SCAN_LEVELS[row["mode"]] for row in self._query("SELECT path, mode FROM path_rules")}

    def get_effective_rule(self, path: str) -> tuple[str | None, PathMode, str | None]:
        """Returns (folder the rule comes from, mode, public note).

        A path without a rule inherits the rule of the closest folder above
        it. Without any rule, it's public."""

        path = self.normalize_path(path)
        best = None

        for row in self._query("SELECT path, mode FROM path_rules"):
            if self.is_inside(path, row["path"]) and (best is None or len(row["path"]) > len(best["path"])):
                best = row

        if best is None:
            return None, PathMode.PUBLIC, None

        return best["path"], PathMode(best["mode"]), self.get_public_note(best["path"])

    def get_paths_with_rules(self) -> set[str]:
        """Every path that has a rule, an access or a request: what has to follow a folder that is moved or renamed."""

        paths = set()

        for table in ("path_rules", "public_notes", "grants", "access_request_items"):
            paths.update(row["path"] for row in self._query(f"SELECT DISTINCT path FROM {table}"))

        return paths

    def move_path(self, old_path: str, new_path: str) -> int:
        """A folder or file was moved or renamed: its rules, accesses and requests go with it, and so do those of
        everything inside it. Returns how many rows changed."""

        shown_path = os.path.normpath(new_path)
        old_path = self.normalize_path(old_path)
        new_path = self.normalize_path(new_path)
        separator = "\\" if self.case_insensitive_paths else os.sep
        num_changed = 0

        with self.transaction() as connection:
            for table, key in (("path_rules", "path"), ("public_notes", "path"), ("file_checks", "path"),
                               ("original_sizes", "path"), ("cleaned_tags", "path"),
                               ("collection_songs", "path"),
                               ("song_list_items", "id"), ("grants", "id"), ("access_request_items", "rowid")):
                for row in connection.execute(f"SELECT {key} AS key, path FROM {table}").fetchall():
                    if not self.is_inside(row["path"], old_path):
                        continue

                    # A whole disk ends in a separator (E:\\), and a folder doesn't: joined, there must be exactly one
                    inner_path = row["path"][len(old_path):].lstrip(separator)
                    moved_path = new_path.rstrip(separator) + separator + inner_path if inner_path else new_path

                    if table not in {"song_list_items", "grants", "access_request_items"}:
                        # A rule or note already at the new place wins
                        connection.execute(f"DELETE FROM {table} WHERE path = ? AND EXISTS "
                                           f"(SELECT 1 FROM {table} WHERE path = ?)", (row["path"], moved_path))

                    connection.execute(f"UPDATE OR IGNORE {table} SET path = ? WHERE {key} = ?",
                                       (moved_path, row["key"]))
                    num_changed += 1

            for row in connection.execute("SELECT DISTINCT path FROM plays").fetchall():
                # These are kept as they are on the disk
                if self.is_inside(self.normalize_path(row["path"]), old_path):
                    inner_path = os.path.normpath(row["path"])[len(old_path):].lstrip("\\/")
                    connection.execute("UPDATE plays SET path = ? WHERE path = ?", (
                        os.path.join(shown_path, inner_path) if inner_path else shown_path, row["path"]))
                    num_changed += 1

        return num_changed

    # Access grants #

    def grant(self, path: str, username: str | None = None, group_id: int | None = None,
              expires_at: int | None = None, single_use: bool = False, request_id: int | None = None) -> int:

        if (username is None) == (group_id is None):
            raise ValueError("Give access either to a person or to a group")

        with self.transaction() as connection:
            cursor = connection.execute(
                """INSERT INTO grants (path, group_id, username, granted_at, expires_at, single_use, request_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (self.normalize_path(path), group_id, username, _now(), expires_at, int(single_use), request_id))
            return cursor.lastrowid

    def revoke_grant(self, grant_id: int) -> list[dict]:
        """Remove access: the row is deleted, and any other one that gave the same to the same person or group (see
        get_grants). Returns what is deleted, for put_back_grants()."""

        with self.transaction() as connection:
            deleted = [dict(row) for row in connection.execute(
                """SELECT grants.* FROM grants JOIN grants gr ON gr.id = ? AND gr.path = grants.path
                       AND gr.group_id IS grants.group_id AND gr.username IS grants.username""", (grant_id,))]
            connection.executemany("DELETE FROM grants WHERE id = ?", [(row["id"],) for row in deleted])

        return deleted

    def put_back_grants(self, deleted: list[dict]) -> None:
        """Undoes revoke_grant(), until the same day as before. With a new id: another one may have the old one now."""

        with self.transaction() as connection:
            self._insert_rows(connection, "grants", [
                {key: value for key, value in row.items() if key != "id"}
                for row in self._of_groups_there(connection, deleted)])

    def get_grants(self, path: str | None = None) -> list[sqlite3.Row]:
        """Who has access now. With a path, only the grants that cover it. If the same was given twice to the same
        person or group, only what lasts longest."""

        best_rows = {}

        for row in self._query(
                """SELECT gr.*, g.name AS group_name FROM grants gr LEFT JOIN groups g ON g.id = gr.group_id
                   WHERE (gr.expires_at IS NULL OR gr.expires_at > ?)
                     AND (gr.single_use = 0 OR gr.used_at IS NULL)
                   ORDER BY gr.granted_at, gr.id""", (_now(),)):
            key = (row["path"], row["group_id"], row["username"])
            length = (not row["single_use"], row["expires_at"] or float("inf"))

            if key not in best_rows or length > best_rows[key][0]:
                best_rows[key] = (length, row)

        rows = [row for _length, row in best_rows.values()]

        if path is None:
            return rows

        path = self.normalize_path(path)
        return [row for row in rows if self.is_inside(path, row["path"])]

    def get_granted_paths(self, username: str, now: int | None = None, include_groups: bool = True) -> list[str]:
        """Every path this person has access to right now, alone or through a group.

        include_groups=False: only what was given to the person. When people in your groups aren't accepted
        automatically, what's given to a group goes through a request too."""

        if now is None:
            now = _now()

        return [row["path"] for row in self._query(
            """SELECT DISTINCT gr.path FROM grants gr
               LEFT JOIN group_members m ON m.group_id = gr.group_id AND m.username = ? AND ?
               WHERE (gr.username = ? OR m.username IS NOT NULL)
                 AND (gr.expires_at IS NULL OR gr.expires_at > ?)
                 AND (gr.single_use = 0 OR gr.used_at IS NULL)""",
            (username, int(include_groups), username, now))]

    def _find_grant(self, username: str, path: str, now: int) -> sqlite3.Row | None:

        for row in self._query(
                """SELECT gr.* FROM grants gr
                   LEFT JOIN group_members m ON m.group_id = gr.group_id AND m.username = ?
                   WHERE (gr.username = ? OR m.username IS NOT NULL)
                     AND (gr.expires_at IS NULL OR gr.expires_at > ?)
                     AND (gr.single_use = 0 OR gr.used_at IS NULL)""",
                (username, username, now)):
            if self.is_inside(path, row["path"]):
                return row

        return None

    def must_wait_until(self, username: str, path: str, now: int | None = None) -> int | None:
        """If this person was denied this path (or a folder around it) less than DENIED_WAIT_DAYS ago, the time when
        they can ask again."""

        if now is None:
            now = _now()

        path = self.normalize_path(path)
        wait_until = None

        for row in self._query(
                """SELECT i.path, r.answered_at FROM access_request_items i
                   JOIN access_requests r ON r.id = i.request_id
                   WHERE r.username = ? AND i.result = 'denied' AND r.answered_at > ?""",
                (username, now - DENIED_WAIT_DAYS * DAY)):
            if self.is_inside(path, row["path"]) or self.is_inside(row["path"], path):
                until = row["answered_at"] + DENIED_WAIT_DAYS * DAY
                wait_until = max(wait_until or 0, until)

        return wait_until

    def check_access(self, username: str, path: str, now: int | None = None) -> Access:
        """Can this person download this real path?"""

        if now is None:
            now = _now()

        ban = self.get_ban(username, now=now)

        if ban is not None and ban["block_downloads"]:
            return Access.BANNED

        _folder_path, mode, _note = self.get_effective_rule(path)

        if mode == PathMode.PUBLIC:
            return Access.ALLOWED

        if self._find_grant(username, self.normalize_path(path), now) is not None:
            return Access.ALLOWED

        if self.must_wait_until(username, path, now=now) is not None:
            return Access.WAIT

        return Access.INVISIBLE if mode == PathMode.INVISIBLE else Access.LOCKED

    def use_grant(self, username: str, path: str) -> None:
        """Call when a download that needed a grant starts. A single-use grant is spent."""

        now = _now()
        grant = self._find_grant(username, self.normalize_path(path), now)

        if grant is None or not grant["single_use"]:
            return

        with self.transaction() as connection:
            connection.execute("UPDATE grants SET used_at = ? WHERE id = ?", (now, grant["id"]))

    # Access requests #

    def add_access_request(self, username: str, paths: list[str], message: str | None = None,
                           names: list[str] | None = None) -> int:
        """A request can ask for several things. If the person already has a pending request, the new paths are added
        to it. names: how to show each path (its real name), if it's not the last part of the path."""

        normalized_paths = [self.normalize_path(path) for path in paths]

        if names is None:
            names = [os.path.basename(os.path.normpath(path)) for path in paths]

        with self.transaction() as connection:
            row = connection.execute(
                "SELECT id FROM access_requests WHERE username = ? AND state = 'pending' ORDER BY id DESC LIMIT 1",
                (username,)).fetchone()

            if row is not None:
                request_id = row["id"]

                if message:
                    connection.execute("UPDATE access_requests SET message = ? WHERE id = ?", (message, request_id))
            else:
                request_id = connection.execute(
                    "INSERT INTO access_requests (username, created_at, message) VALUES (?, ?, ?)",
                    (username, _now(), message or None)).lastrowid

            for path, name in zip(normalized_paths, names):
                connection.execute(
                    "INSERT OR IGNORE INTO access_request_items (request_id, path, name) VALUES (?, ?, ?)",
                    (request_id, path, name))

            return request_id

    def get_access_request(self, request_id: int) -> sqlite3.Row | None:
        return self._query_one("SELECT * FROM access_requests WHERE id = ?", (request_id,))

    def was_requested_since(self, username: str, path: str, since: int) -> bool:
        """True if this person asked for this path after `since`, to ignore repeated requests."""

        return self._query_one(
            """SELECT 1 FROM access_request_items i JOIN access_requests r ON r.id = i.request_id
               WHERE r.username = ? AND i.path = ? AND r.created_at >= ?""",
            (username, self.normalize_path(path), since)) is not None

    def has_downloaded_from_me(self, username: str) -> bool:
        """True if this person has downloaded something from us without problems."""

        return self._query_one(
            "SELECT 1 FROM transfer_history WHERE username = ? AND direction = 'up' AND result = 'done' LIMIT 1",
            (username,)) is not None

    def get_access_requests(self, state: str | None = "pending") -> list[sqlite3.Row]:

        if state is None:
            return self._query("SELECT * FROM access_requests ORDER BY created_at DESC")

        return self._query("SELECT * FROM access_requests WHERE state = ? ORDER BY created_at DESC", (state,))

    def get_access_request_items(self, request_id: int) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM access_request_items WHERE request_id = ? ORDER BY path", (request_id,))

    def answer_access_request(self, request_id: int, granted_paths: list[str], reply: str | None = None,
                              expires_at: int | None = None, single_use: bool = False) -> None:
        """What's in granted_paths gets access; everything else in the request is saved as denied."""

        granted = {self.normalize_path(path) for path in granted_paths}

        with self.transaction() as connection:
            request = connection.execute(
                "SELECT username FROM access_requests WHERE id = ?", (request_id,)).fetchone()

            if request is None:
                raise DatabaseError(f"No access request {request_id}")

            for item in self.get_access_request_items(request_id):
                is_granted = item["path"] in granted
                connection.execute(
                    "UPDATE access_request_items SET result = ? WHERE request_id = ? AND path = ?",
                    ("granted" if is_granted else "denied", request_id, item["path"]))

                if is_granted:
                    self.grant(item["path"], username=request["username"], expires_at=expires_at,
                               single_use=single_use, request_id=request_id)

            connection.execute(
                "UPDATE access_requests SET state = 'answered', answered_at = ?, reply = ? WHERE id = ?",
                (_now(), reply or None, request_id))

    # Requests you sent #

    def add_sent_request(self, username: str, virtual_path: str) -> int:
        with self.transaction() as connection:
            return connection.execute(
                "INSERT INTO sent_requests (username, path, created_at) VALUES (?, ?, ?)",
                (username, virtual_path, _now())).lastrowid

    def set_sent_request_state(self, request_id: int, state: str, retry_after: int | None = None) -> None:
        with self.transaction() as connection:
            connection.execute(
                "UPDATE sent_requests SET state = ?, retry_after = ? WHERE id = ?", (state, retry_after, request_id))

    def get_sent_requests(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM sent_requests ORDER BY created_at DESC")

    # Bans #

    def ban(self, username: str, expires_at: int | None = None, note: str | None = None,
            hide_messages: bool = False, block_downloads: bool = True, ip_address: str | None = None) -> None:

        if not hide_messages and not block_downloads:
            raise ValueError("A ban needs at least one of its two switches on")

        with self.transaction() as connection:
            connection.execute(
                """INSERT INTO bans (username, banned_at, expires_at, note, hide_messages, block_downloads, ip_address)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(username) DO UPDATE SET banned_at = excluded.banned_at,
                   expires_at = excluded.expires_at, note = excluded.note, hide_messages = excluded.hide_messages,
                   block_downloads = excluded.block_downloads, ip_address = excluded.ip_address""",
                (username, _now(), expires_at, note or None, int(hide_messages), int(block_downloads), ip_address))

    def unban(self, username: str) -> None:
        with self.transaction() as connection:
            connection.execute("DELETE FROM bans WHERE username = ?", (username,))

    def get_ban(self, username: str, now: int | None = None) -> sqlite3.Row | None:
        """The ban of this person, if it's still in force."""

        if now is None:
            now = _now()

        return self._query_one(
            "SELECT * FROM bans WHERE username = ? AND (expires_at IS NULL OR expires_at > ?)", (username, now))

    def get_bans(self) -> list[sqlite3.Row]:
        return self._query(
            "SELECT * FROM bans WHERE expires_at IS NULL OR expires_at > ? ORDER BY username COLLATE NOCASE",
            (_now(),))

    def get_banned_ip_addresses(self) -> dict[str, str]:
        return {row["ip_address"]: row["username"] for row in self._query(
            "SELECT username, ip_address FROM bans WHERE ip_address IS NOT NULL "
            "AND (expires_at IS NULL OR expires_at > ?)", (_now(),))}

    # Transfer history #

    def add_transfer(self, direction: str, username: str, virtual_path: str, result: str,
                     local_path: str | None = None, size: int | None = None, quality: str | None = None,
                     started_at: int | None = None, finished_at: int | None = None, locked: bool = False,
                     check_result: str | None = None, reason: str | None = None) -> int:

        with self.transaction() as connection:
            return connection.execute(
                """INSERT INTO transfer_history (direction, username, virtual_path, local_path, size, quality,
                   started_at, finished_at, result, locked, check_result, reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (direction, username, virtual_path, local_path, size, quality, started_at,
                 finished_at if finished_at is not None else _now(), result, int(locked), check_result,
                 reason)).lastrowid

    # Countries #

    def set_user_country(self, username: str, country_code: str) -> None:

        with self.transaction() as connection:
            connection.execute(
                """INSERT INTO user_countries (username, country_code, seen_at) VALUES (?, ?, ?)
                   ON CONFLICT(username) DO UPDATE SET country_code = excluded.country_code,
                   seen_at = excluded.seen_at""", (username, country_code, _now()))

    def get_user_countries(self) -> dict[str, str]:
        return {row["username"]: row["country_code"] for row in self._query(
            "SELECT username, country_code FROM user_countries")}

    def get_history_users_without_country(self, limit: int = 100) -> list[str]:
        """People who downloaded from you or you downloaded from, whose country we don't know yet, newest first."""

        return [row["username"] for row in self._query(
            "SELECT username, MAX(finished_at) AS last_at FROM transfer_history "
            "WHERE result = 'done' AND username NOT IN (SELECT username FROM user_countries) "
            "GROUP BY username ORDER BY last_at DESC LIMIT ?", (limit,))]

    def get_download_sources(self) -> list[tuple[str, int, int, int]]:
        """Who you downloaded from, newest first: (username, folders, files, when the last one finished)."""

        sources = {}

        for row in self._query(
                "SELECT username, virtual_path, finished_at FROM transfer_history "
                "WHERE direction = 'down' AND result = 'done' ORDER BY finished_at DESC"):
            username = row["username"]
            folders, num_files, last_at = sources.get(username, (set(), 0, row["finished_at"] or 0))
            folders.add(row["virtual_path"].rpartition("\\")[0])
            sources[username] = (folders, num_files + 1, last_at)

        return sorted(((username, len(folders), num_files, last_at)
                       for username, (folders, num_files, last_at) in sources.items()),
                      key=lambda source: -source[3])

    def get_downloaded_folders(self, username: str) -> list[dict]:
        """The folders you downloaded from someone, newest first: folder, files, size, (path, quality) of each, when."""

        folders = {}

        for row in self._query(
                "SELECT virtual_path, size, quality, finished_at FROM transfer_history "
                "WHERE direction = 'down' AND result = 'done' AND username = ? ORDER BY finished_at DESC",
                (username,)):
            folder_path = row["virtual_path"].rpartition("\\")[0]
            folder = folders.get(folder_path)

            if folder is None:
                folder = folders[folder_path] = {"folder": folder_path, "num_files": 0, "size": 0, "qualities": [],
                                                 "finished_at": row["finished_at"] or 0}

            folder["qualities"].append((row["virtual_path"], row["quality"]))
            folder["num_files"] += 1
            folder["size"] += row["size"] or 0

        return list(folders.values())

    def fill_missing_qualities(self, get_quality: Callable[[str], str | None]) -> int:
        """Quality for the finished transfers that don't have it, from their file. Returns how many got one."""

        found = []

        for row in self._query(
                "SELECT DISTINCT local_path FROM transfer_history "
                "WHERE result = 'done' AND quality IS NULL AND local_path IS NOT NULL"):
            quality = get_quality(row["local_path"])

            if quality:
                found.append((quality, row["local_path"]))

        if found:
            with self.transaction() as connection:
                self.num_history_edits += 1
                connection.executemany(
                    "UPDATE transfer_history SET quality = ? "
                    "WHERE local_path = ? AND result = 'done' AND quality IS NULL", found)

        return len(found)

    def get_history(self, direction: str, since: int | None = None) -> list[sqlite3.Row]:
        """Everything of one direction since a time, newest first, for History and Statistics."""

        if since is None:
            return self._query("SELECT * FROM transfer_history WHERE direction = ? ORDER BY finished_at DESC, id DESC",
                               (direction,))

        return self._query(
            "SELECT * FROM transfer_history WHERE direction = ? AND finished_at >= ? "
            "ORDER BY finished_at DESC, id DESC", (direction, since))

    def get_download_dates(self) -> dict[str, int]:
        """When each file was downloaded here, last: {path: time}. It stays when its tags are changed, while the
        dates of the file may not."""

        return {row["local_path"]: row["finished_at"] for row in self._query(
            "SELECT local_path, MAX(finished_at) AS finished_at FROM transfer_history WHERE direction = 'down' "
            "AND result = 'done' AND local_path IS NOT NULL AND finished_at IS NOT NULL GROUP BY local_path")}

    def get_history_after(self, last_id: int) -> list[sqlite3.Row]:
        """What was added to the history after a row, of both directions, newest first."""

        # The plus keeps SQLite from going over the whole index of times to find a few rows
        return self._query("SELECT * FROM transfer_history WHERE id > ? ORDER BY +finished_at DESC, id DESC",
                           (last_id,))

    def get_first_transfer_time(self) -> int | None:
        """When the history begins, whatever it has."""

        row = self._query_one("SELECT MIN(finished_at) AS first_at FROM transfer_history")
        return row["first_at"] if row is not None else None

    def get_file_tags(self) -> dict[str, tuple]:
        """What the tags of every file say, and the date the file had: {path: (FileTags, modified_at)}."""

        from pynicotine.sdstats import FileTags  # pylint: disable=import-outside-toplevel

        return {row["local_path"]: (
            FileTags(row["genre"], row["artist"], row["album"], row["album_artist"], row["year"], row["title"]),
            row["modified_at"])
            for row in self._query("SELECT * FROM file_tags")}

    def get_tags_of_files(self, local_paths) -> dict[str, tuple]:
        """The same as get_file_tags, only of these files. One whose tags were never read isn't there."""

        from pynicotine.sdstats import FileTags  # pylint: disable=import-outside-toplevel

        found = {}

        for local_path in local_paths:
            row = self._query_one("SELECT * FROM file_tags WHERE local_path = ?", (local_path,))

            if row is not None:
                found[local_path] = (FileTags(row["genre"], row["artist"], row["album"], row["album_artist"],
                                              row["year"], row["title"]), row["modified_at"])

        return found

    def get_tags_modified_at(self, local_path: str) -> int | None:

        row = self._query_one("SELECT modified_at FROM file_tags WHERE local_path = ?", (local_path,))
        return row["modified_at"] if row is not None else None

    def set_file_tags(self, found: dict[str, tuple]) -> None:

        with self.transaction() as connection:
            connection.executemany(
                "INSERT OR REPLACE INTO file_tags (local_path, genre, artist, album, album_artist, year, "
                "title, modified_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(local_path, *tags, modified_at) for local_path, (tags, modified_at) in found.items()])

    # When the songs of your collection came #

    def get_collection_songs(self) -> dict[str, tuple]:
        """{normalized path: (size, date of the file, when it came)}. Also of the ones that are no longer there."""

        return {row["path"]: (row["size"], row["created_at"], row["added_at"])
                for row in self._query("SELECT * FROM collection_songs")}

    def set_collection_songs(self, songs: dict[str, tuple]) -> None:

        with self.transaction() as connection:
            connection.executemany(
                "INSERT OR REPLACE INTO collection_songs (path, size, created_at, added_at) VALUES (?, ?, ?, ?)",
                [(path, *song) for path, song in songs.items()])

    # Where artists are from #

    def set_artist_place(self, artist: str, country_code: str, city_id: str | None = None,
                         regions: tuple[str, ...] | None = None) -> None:
        """artist: from fold_text(). The names of a city that is known already come with it. regions: None when they
        aren't known yet, and those of before stay if the country is the same."""

        with self.transaction() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO artist_places (artist, country_code, city_id, city_names, regions) "
                "VALUES (?, ?, ?, (SELECT city_names FROM artist_places WHERE city_id = ? AND country_code = ? "
                "AND city_names IS NOT NULL LIMIT 1), "
                "COALESCE(?, (SELECT regions FROM artist_places WHERE artist = ? AND country_code = ?)))",
                (artist, country_code, city_id, city_id, country_code,
                 None if regions is None else " ".join(regions), artist, country_code))

    def set_city_names(self, city_id: str, country_code: str, names: dict[str, str]) -> None:

        with self.transaction() as connection:
            connection.execute("UPDATE artist_places SET city_names = ? WHERE city_id = ? AND country_code = ?",
                               (json.dumps(names, ensure_ascii=False), city_id, country_code))

    def get_artist_places(self) -> dict[str, tuple[str, dict[str, str], tuple[str, ...] | None]]:
        """{artist: (country, names of the city, regions or None)}"""

        return {row["artist"]: (row["country_code"], json.loads(row["city_names"] or "{}"),
                                None if row["regions"] is None else tuple(row["regions"].split()))
                for row in self._query("SELECT artist, country_code, city_names, regions FROM artist_places")}

    def set_artist_territory(self, artist: str, territory: str | None) -> None:
        """What you say of an artist. None: what is known of them again."""

        with self.transaction() as connection:
            if territory is None:
                connection.execute("DELETE FROM artist_territories WHERE artist = ?", (artist,))
            else:
                connection.execute("INSERT OR REPLACE INTO artist_territories (artist, territory) VALUES (?, ?)",
                                   (artist, territory))

    def get_artist_territories(self) -> dict[str, str]:
        return {row["artist"]: row["territory"] for row in self._query("SELECT * FROM artist_territories")}

    def has_city_names(self, city_id: str, country_code: str) -> bool:
        """Also when it was asked for and nothing was found."""

        return self._query_one("SELECT 1 FROM artist_places WHERE city_id = ? AND country_code = ? "
                               "AND city_names IS NOT NULL", (city_id, country_code)) is not None

    # The artists whose new music you want to know about #

    def get_watched_artists(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM watched_artists ORDER BY artist")

    def add_watched_artist(self, artist: str, name: str, titles: str) -> None:
        """artist: from fold_text()."""

        with self.transaction() as connection:
            connection.execute("INSERT OR IGNORE INTO watched_artists (artist, name, titles) VALUES (?, ?, ?)",
                               (artist, name, titles))

    def remove_watched_artist(self, artist: str) -> None:

        with self.transaction() as connection:
            connection.execute("DELETE FROM watched_artists WHERE artist = ?", (artist,))

    def set_watched_answer(self, artist: str, artist_id: str, known_ids: str, checked_at: int) -> None:

        with self.transaction() as connection:
            connection.execute("UPDATE watched_artists SET artist_id = ?, known_ids = ?, checked_at = ? "
                               "WHERE artist = ?", (artist_id, known_ids, checked_at, artist))

    # Lists of songs #

    def get_song_lists(self) -> list[tuple]:
        """[(id, name, [(path, artist, title), ...])]. The paths are normalized."""

        songs: dict = {}

        for row in self._query("SELECT * FROM song_list_items ORDER BY list_id, position"):
            songs.setdefault(row["list_id"], []).append((row["path"], row["artist"], row["title"]))

        return [(row["id"], row["name"], songs.get(row["id"], []))
                for row in self._query("SELECT id, name FROM song_lists ORDER BY id")]

    def save_song_list(self, list_id: int | None, name: str, songs: list[tuple]) -> int:
        """As it is now, with all its songs in their order: [(path, artist, title)]. Without an id, a new one. With the
        id of one that was deleted, it's back. Returns its id."""

        with self.transaction() as connection:
            if list_id is None:
                list_id = connection.execute("INSERT INTO song_lists (name, created_at) VALUES (?, ?)",
                                             (name, int(time.time()))).lastrowid
            else:
                connection.execute(
                    "INSERT INTO song_lists (id, name, created_at) VALUES (?, ?, ?) "
                    "ON CONFLICT (id) DO UPDATE SET name = excluded.name", (list_id, name, int(time.time())))

            connection.execute("DELETE FROM song_list_items WHERE list_id = ?", (list_id,))
            connection.executemany(
                "INSERT INTO song_list_items (list_id, position, path, artist, title) VALUES (?, ?, ?, ?, ?)",
                [(list_id, position, self.normalize_path(path), artist, title)
                 for position, (path, artist, title) in enumerate(songs)])

        return list_id

    def remove_song_list(self, list_id: int) -> None:

        with self.transaction() as connection:
            connection.execute("DELETE FROM song_list_items WHERE list_id = ?", (list_id,))
            connection.execute("DELETE FROM song_lists WHERE id = ?", (list_id,))

    # What you've listened to #

    def add_play(self, path: str, artist: str, title: str, album: str, played_at: int, seconds: int) -> int:

        with self.transaction() as connection:
            return connection.execute(
                "INSERT INTO plays (path, artist, title, album, played_at, seconds) VALUES (?, ?, ?, ?, ?, ?)",
                (path, artist, title, album, played_at, seconds)).lastrowid

    def set_play_seconds(self, play_id: int, seconds: int) -> None:

        with self.transaction() as connection:
            connection.execute("UPDATE plays SET seconds = ? WHERE id = ?", (seconds, play_id))

    def get_plays(self) -> list[sqlite3.Row]:
        """The last one first. The paths are as they are on the disk, not normalized: they are shown."""
        return self._query("SELECT * FROM plays ORDER BY played_at DESC, id DESC")

    def get_plays_state(self) -> tuple:
        """Another one when there is something new in get_plays(). Its first number: how many there are."""
        return tuple(self._query_one("SELECT COUNT(*), MAX(id), TOTAL(seconds) FROM plays"))

    def clear_plays(self) -> list[tuple]:
        """Returns what there was, for restore_plays()."""

        with self.transaction() as connection:
            rows = [tuple(row) for row in connection.execute("SELECT * FROM plays").fetchall()]
            connection.execute("DELETE FROM plays")

        return rows

    def restore_plays(self, rows: list[tuple]) -> None:

        with self.transaction() as connection:
            connection.executemany(
                "INSERT OR IGNORE INTO plays (id, path, artist, title, album, played_at, seconds) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", rows)

    def get_download_path(self, username: str, virtual_path: str) -> str | None:
        """Where a download was saved the last time it finished, with the name and the folder it was given."""

        row = next(iter(self._query(
            "SELECT local_path FROM transfer_history WHERE direction = 'down' AND username = ? AND virtual_path = ? "
            "AND result = 'done' AND local_path IS NOT NULL ORDER BY id DESC LIMIT 1", (username, virtual_path))), None)
        return row["local_path"] if row is not None else None

    def get_folder_downloads(self, username: str, folder_path: str) -> list[sqlite3.Row]:
        """The files you have downloaded from someone's folder."""

        prefix = folder_path + "\\"
        return self._query(
            "SELECT DISTINCT virtual_path, size FROM transfer_history WHERE direction = 'down' AND username = ? "
            "AND substr(virtual_path, 1, ?) = ? AND result = 'done'", (username, len(prefix), prefix))

    def get_recent_download_paths(self, num_days: int = 31) -> list[sqlite3.Row]:
        return self._query(
            "SELECT username, virtual_path, local_path, quality FROM transfer_history WHERE finished_at > ? "
            "AND direction = 'down' AND result = 'done' "
            "AND local_path IS NOT NULL", (_now() - num_days * 24 * 60 * 60,))

    def set_missing_qualities(self, qualities: list[tuple[str, str, str]]) -> None:
        """(username, virtual path, quality) of downloads read later from their files."""

        with self.transaction() as connection:
            self.num_history_edits += 1
            connection.executemany(
                "UPDATE transfer_history SET quality = ? WHERE direction = 'down' AND username = ? "
                "AND virtual_path = ? AND result = 'done' AND quality IS NULL",
                [(quality, username, virtual_path) for username, virtual_path, quality in qualities])

    def set_check_result(self, local_path: str, check_result: str) -> None:
        """Result of checking a downloaded file, on its latest history entry."""

        with self.transaction() as connection:
            self.num_history_edits += 1
            connection.execute(
                """UPDATE transfer_history SET check_result = ? WHERE id = (
                   SELECT MAX(id) FROM transfer_history WHERE direction = 'down' AND local_path = ?)""",
                (check_result, local_path))

    def get_check_results(self) -> list[tuple[str, str, str | None, int | None, str]]:
        """(username, virtual path, local path, size, result) of the latest time each file finished downloading, if it
        was checked."""

        return [tuple(row) for row in self._query(
            """SELECT username, virtual_path, local_path, size, check_result FROM transfer_history WHERE id IN (
               SELECT MAX(id) FROM transfer_history WHERE direction = 'down' AND result = 'done'
               GROUP BY username, virtual_path) AND check_result IS NOT NULL""")]

    def get_downloads_of_file(self, local_path: str) -> list[tuple[str, str]]:
        """(username, virtual path) of the latest download that was saved there."""

        return [tuple(row) for row in self._query(
            "SELECT username, virtual_path FROM transfer_history WHERE direction = 'down' AND result = 'done' "
            "AND local_path = ? ORDER BY id DESC LIMIT 1", (local_path,))]

    def get_file_checks(self) -> list[tuple[str, str, int, int]]:
        """(path, result, size, date) of every file that was checked."""
        return [tuple(row) for row in self._query("SELECT path, result, size, modified_at FROM file_checks")]

    def set_file_check(self, path: str, result: str, size: int, modified_at: int) -> None:

        with self.transaction() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO file_checks (path, result, size, modified_at) VALUES (?, ?, ?, ?)",
                (self.normalize_path(path), result, size, modified_at))

    def get_original_size(self, path: str, size: int) -> int:
        """The size a file had when it was downloaded, if only its cover was added since. size: the one it has now."""

        row = self._query_one("SELECT original_size FROM original_sizes WHERE path = ? AND size = ?",
                              (self.normalize_path(path), size))
        return row["original_size"] if row is not None else size

    def set_original_size(self, path: str, old_size: int, size: int) -> None:

        original_size = self.get_original_size(path, old_size)

        with self.transaction() as connection:
            connection.execute("INSERT OR REPLACE INTO original_sizes (path, size, original_size) VALUES (?, ?, ?)",
                               (self.normalize_path(path), size, original_size))

    def get_cleaned_tags(self, path: str) -> str | None:
        """What sdtags took from a song, as JSON."""

        row = self._query_one("SELECT changes FROM cleaned_tags WHERE path = ?", (self.normalize_path(path),))
        return row["changes"] if row is not None else None

    def get_cleaned_paths(self) -> set[str]:
        return {row["path"] for row in self._query("SELECT path FROM cleaned_tags")}

    def set_cleaned_tags(self, path: str, changes: str | None) -> None:
        """changes: None once they're back."""

        with self.transaction() as connection:
            if changes is None:
                connection.execute("DELETE FROM cleaned_tags WHERE path = ?", (self.normalize_path(path),))
            else:
                connection.execute("INSERT OR REPLACE INTO cleaned_tags (path, changes) VALUES (?, ?)",
                                   (self.normalize_path(path), changes))

    def count_people_who_downloaded(self, path: str) -> int:
        """How many users downloaded a file of yours, or something inside a folder."""
        return len(self.get_people_who_downloaded(path))

    def get_people_who_downloaded(self, path: str) -> list[tuple[str, int, dict[str, int]]]:
        """Who downloaded a file of yours, or something inside a folder, the latest first: [(username, when the last
        one, {path of a file: when})]."""

        key = self.normalize_path(path)
        people = {}

        for row in self._query(
                "SELECT username, local_path, MAX(finished_at) AS last_at FROM transfer_history "
                "WHERE direction = 'up' AND result = 'done' AND local_path IS NOT NULL GROUP BY username, local_path"):
            file_key = self.normalize_path(row["local_path"])

            if self.is_inside(file_key, key):
                files = people.setdefault(row["username"], {})
                file_path, file_last_at = files.get(file_key, (row["local_path"], 0))
                files[file_key] = (file_path, max(file_last_at, row["last_at"] or 0))

        return sorted(((username, max(last_at for _path, last_at in files.values()), dict(files.values()))
                       for username, files in people.items()),
                      key=lambda person: (-person[1], person[0].lower()))

    def get_transfers(self, direction: str | None = None, username: str | None = None,
                      limit: int = 500) -> list[sqlite3.Row]:

        conditions = []
        params = []

        if direction is not None:
            conditions.append("direction = ?")
            params.append(direction)

        if username is not None:
            conditions.append("username = ?")
            params.append(username)

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        params.append(limit)
        return self._query(f"SELECT * FROM transfer_history {where} ORDER BY finished_at DESC, id DESC LIMIT ?",
                           params)

    def get_refused_uploads(self, username: str, since: int, until: int, reason: str = "no_share") -> list[str]:
        """The files someone asked for and didn't get, in the order they asked, for the bell's notice."""

        return [row["virtual_path"] for row in self._query(
            "SELECT virtual_path FROM transfer_history WHERE direction = 'up' AND username = ? AND result = 'denied' "
            "AND reason = ? AND finished_at >= ? AND finished_at < ? ORDER BY id",
            (username, reason, since, until))]

    def count_all_finished(self, direction: str) -> int:
        """Every file we uploaded ('up') or downloaded ('down'), for your own profile."""

        row = self._query_one(
            "SELECT COUNT(*) AS num FROM transfer_history WHERE direction = ? AND result = 'done'", (direction,))
        return row["num"]

    def count_finished_transfers(self, username: str, direction: str) -> int:
        """How many files this person downloaded from us ('up') or we from them ('down')."""

        row = self._query_one(
            "SELECT COUNT(*) AS num FROM transfer_history WHERE username = ? AND direction = ? AND result = 'done'",
            (username, direction))
        return row["num"]

    def summarize_people(self) -> dict[str, tuple[int, int]]:
        """For the list in Users, in one go: username: (files we downloaded from them, files they downloaded from
        us)."""

        files_down = {}
        files_up = {}

        for row in self._query(
                "SELECT username, direction FROM transfer_history WHERE result = 'done'"):
            username = row["username"]

            if row["direction"] == "up":
                files_up[username] = files_up.get(username, 0) + 1

            else:
                files_down[username] = files_down.get(username, 0) + 1

        return {username: (files_down.get(username, 0), files_up.get(username, 0))
                for username in set(files_down) | set(files_up)}

    # New folders of the people you follow #

    def get_followed_scan_time(self, username: str) -> int | None:

        row = self._query_one("SELECT scanned_at FROM followed_scans WHERE username = ?", (username,))
        return row["scanned_at"] if row is not None else None

    def has_followed_music(self, username: str) -> bool | None:
        """Whether there was some song in their last list. None if it isn't known."""

        row = self._query_one("SELECT has_music FROM followed_scans WHERE username = ?", (username,))
        return bool(row["has_music"]) if row is not None and row["has_music"] is not None else None

    def record_followed_folders(self, username: str, folders: dict[str, int], now: int | None = None,
                                has_music: bool | None = None) -> list[str]:
        """Saves the folders (path: number of files) of someone you follow and returns the new ones.
        The first time, nothing is new: it's the starting point. Folders that are gone are forgotten."""

        now = now or _now()
        is_first = self.get_followed_scan_time(username) is None
        known = {row["folder_path"]: row["num_files"] for row in self._query(
            "SELECT folder_path, num_files FROM followed_folders WHERE username = ?", (username,))}
        new_paths = [] if is_first else [path for path in folders if path not in known]

        gone = [(username, path) for path in known if path not in folders]
        changed = [(username, path, num_files, now, int(not is_first and path not in known))
                   for path, num_files in folders.items() if known.get(path) != num_files]

        # Little by little: with 150000 folders, whoever else needs the database would wait for seconds
        for sql, rows in (
            ("DELETE FROM followed_folders WHERE username = ? AND folder_path = ?", gone),
            ("""INSERT INTO followed_folders (username, folder_path, num_files, first_seen, is_new)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (username, folder_path) DO UPDATE SET num_files = excluded.num_files""", changed)
        ):
            for start in range(0, len(rows), self.ROWS_AT_ONCE):
                with self.transaction() as connection:
                    connection.executemany(sql, rows[start:start + self.ROWS_AT_ONCE])

        # The last thing: if the program was closed before, the first list is still the starting point
        with self.transaction() as connection:
            connection.execute(
                """INSERT INTO followed_scans (username, scanned_at, has_music) VALUES (?, ?, ?)
                   ON CONFLICT (username) DO UPDATE SET scanned_at = excluded.scanned_at,
                       has_music = excluded.has_music""",
                (username, now, None if has_music is None else int(has_music)))

        return new_paths

    def get_followed_news(self, since: int, limit: int = 8) -> list[sqlite3.Row]:
        """The newest folders of people you still follow, newest first."""

        return self._query(
            """SELECT f.username, f.folder_path, f.num_files, f.first_seen FROM followed_folders f
               JOIN people p ON p.username = f.username
               WHERE f.is_new = 1 AND f.first_seen >= ? AND p.following = 1
               ORDER BY f.first_seen DESC, f.folder_path LIMIT ?""", (since, limit))

    def count_followed_news(self, since: int) -> dict[str, int]:
        """username: number of new folders since then."""

        return {row["username"]: row["num"] for row in self._query(
            """SELECT username, COUNT(*) AS num FROM followed_folders
               WHERE is_new = 1 AND first_seen >= ? GROUP BY username""", (since,))}

    # Wishes #

    def add_wish(self, query: str, auto_download: bool = False, created_at: int | None = None) -> bool:
        """Returns False if the wish already existed."""

        query = query.strip()

        if not query:
            return False

        with self.transaction() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO wishes (query, auto_download, created_at) VALUES (?, ?, ?)",
                (query, int(auto_download), created_at if created_at is not None else _now()))
            return cursor.rowcount > 0

    def remove_wish(self, query: str) -> None:
        with self.transaction() as connection:
            connection.execute("DELETE FROM wishes WHERE query = ?", (query,))

    def put_back_wish(self, row: dict) -> None:
        """A wish just removed, as it was."""

        with self.transaction() as connection:
            self._insert_rows(connection, "wishes", [row])

    def set_wish_state(self, query: str, state: str) -> None:

        now = _now()

        with self.transaction() as connection:
            connection.execute(
                """UPDATE wishes SET state = ?,
                   found_at = CASE WHEN ? = 'found' THEN ? ELSE found_at END,
                   done_at = CASE WHEN ? IN ('downloaded', 'discarded') THEN ? ELSE done_at END
                   WHERE query = ?""",
                (state, state, now, state, now, query))

    def set_wish_record(self, query: str, artist: str, title: str, kind: str, unlocked_only: bool) -> None:
        """What the wish is: its artist, its album or song, and whether it must come without a lock."""

        with self.transaction() as connection:
            connection.execute(
                "UPDATE wishes SET artist = ?, title = ?, kind = ?, unlocked_only = ? WHERE query = ?",
                (artist, title, kind, int(unlocked_only), query))

    def set_wish_unlocked_only(self, query: str, unlocked_only: bool) -> None:
        with self.transaction() as connection:
            connection.execute("UPDATE wishes SET unlocked_only = ? WHERE query = ?", (int(unlocked_only), query))

    def set_wish_auto_download(self, query: str, auto_download: bool) -> None:
        with self.transaction() as connection:
            connection.execute("UPDATE wishes SET auto_download = ? WHERE query = ?", (int(auto_download), query))

    def set_wish_min_quality(self, query: str, min_quality: str) -> None:
        with self.transaction() as connection:
            connection.execute("UPDATE wishes SET min_quality = ? WHERE query = ?", (min_quality, query))

    def set_wish_source(self, query: str, username: str | None, folder_path: str | None) -> None:
        """Where the automatic download of a wish comes from."""

        with self.transaction() as connection:
            connection.execute("UPDATE wishes SET source_user = ?, source_folder = ? WHERE query = ?",
                               (username, folder_path, query))

    def set_wish_searched(self, query: str, searched_at: int | None = None) -> None:
        with self.transaction() as connection:
            connection.execute("UPDATE wishes SET last_search_at = ? WHERE query = ?",
                               (searched_at if searched_at is not None else _now(), query))

    def get_wish(self, query: str) -> sqlite3.Row | None:
        return self._query_one("SELECT * FROM wishes WHERE query = ?", (query,))

    def get_wishes(self, state: str | None = None) -> list[sqlite3.Row]:

        if state is None:
            return self._query("SELECT * FROM wishes ORDER BY created_at DESC")

        return self._query("SELECT * FROM wishes WHERE state = ? ORDER BY created_at DESC", (state,))

    # Tags, such as "To listen to" #

    def add_tag(self, local_path: str, tag: str) -> None:
        with self.transaction() as connection:
            connection.execute("INSERT OR IGNORE INTO tags (local_path, tag, added_at) VALUES (?, ?, ?)",
                               (local_path, tag, _now()))

    def get_tagged(self, tag: str) -> list[str]:
        return [row["local_path"] for row in self._query(
            "SELECT local_path FROM tags WHERE tag = ? ORDER BY added_at DESC", (tag,))]

    # Activity center #

    # The "seen" column. Noticed: the bell was opened with it in the list, but it wasn't read
    ACTIVITY_NEW = 0
    ACTIVITY_READ = 1
    ACTIVITY_NOTICED = 2

    def add_activity(self, kind: str, data: str) -> int:
        with self.transaction() as connection:
            return connection.execute(
                "INSERT INTO activity (time, kind, data) VALUES (?, ?, ?)", (_now(), kind, data)).lastrowid

    def mark_activity_seen(self) -> None:
        with self.transaction() as connection:
            connection.execute("UPDATE activity SET seen = ? WHERE seen != ?",
                               (self.ACTIVITY_READ, self.ACTIVITY_READ))

    def mark_activity_noticed(self) -> None:
        """The new ones were in the list you opened. They're still unread."""

        with self.transaction() as connection:
            connection.execute("UPDATE activity SET seen = ? WHERE seen = ?",
                               (self.ACTIVITY_NOTICED, self.ACTIVITY_NEW))

    def mark_activity_items_seen(self, activity_ids) -> None:
        """Only these (the one you opened, or a group of them)."""

        activity_ids = [int(activity_id) for activity_id in activity_ids]

        if not activity_ids:
            return

        with self.transaction() as connection:
            connection.executemany("UPDATE activity SET seen = ? WHERE id = ?",
                                   [(self.ACTIVITY_READ, activity_id) for activity_id in activity_ids])

    def update_activity(self, activity_id: int, data: str) -> None:
        """New again, with what's new (more messages from the same person)."""

        with self.transaction() as connection:
            connection.execute("UPDATE activity SET data = ?, time = ?, seen = ? WHERE id = ?",
                               (data, _now(), self.ACTIVITY_NEW, activity_id))

    def count_new_activity(self, except_kinds=()) -> int:
        """Those that came after the bell was last opened."""

        kinds = tuple(except_kinds)
        marks = ", ".join("?" * len(kinds))
        return self._query_one(f"SELECT COUNT(*) AS num FROM activity WHERE seen = ? AND kind NOT IN ({marks})",
                               (self.ACTIVITY_NEW, *kinds))["num"]

    def get_activity(self) -> list[sqlite3.Row]:
        return self._query("SELECT * FROM activity ORDER BY time DESC, id DESC")

    # Cleaning #

    def clean_up(self, now: int | None = None) -> dict[str, int]:
        """Remove what has expired. Returns how many rows of each kind went away."""

        if now is None:
            now = _now()

        removed = {}

        with self.transaction() as connection:
            removed["grants"] = connection.execute(
                "DELETE FROM grants WHERE expires_at IS NOT NULL AND expires_at <= ?", (now,)).rowcount
            removed["bans"] = connection.execute(
                "DELETE FROM bans WHERE expires_at IS NOT NULL AND expires_at <= ?", (now,)).rowcount
            removed["activity"] = connection.execute(
                "DELETE FROM activity WHERE time <= ?", (now - ACTIVITY_DAYS * DAY,)).rowcount
            removed["expired_requests"] = connection.execute(
                "UPDATE access_requests SET state = 'expired' WHERE state = 'pending' AND created_at <= ?",
                (now - REQUEST_EXPIRY_DAYS * DAY,)).rowcount
            removed["expired_sent_requests"] = connection.execute(
                "UPDATE sent_requests SET state = 'expired' WHERE state = 'pending' AND created_at <= ?",
                (now - REQUEST_EXPIRY_DAYS * DAY,)).rowcount

        return removed

    # Backups #

    @staticmethod
    def list_backups(folder_path: str) -> list[str]:
        """Backup files in the folder, oldest first."""

        folder_path_encoded = encode_path(folder_path)

        if not os.path.isdir(folder_path_encoded):
            return []

        file_names = sorted(
            file_name for file_name in os.listdir(folder_path)
            if file_name.startswith(BACKUP_FILE_PREFIX) and file_name.endswith(BACKUP_FILE_SUFFIX)
        )
        return [os.path.join(folder_path, file_name) for file_name in file_names]

    def has_data(self) -> bool:
        """Something of yours that would be missed. A database just made has nothing."""

        return any(
            self._query_one(f"SELECT 1 FROM {table} LIMIT 1") is not None
            for table in ("people", "groups", "path_rules", "public_notes", "bans", "wishes", "transfer_history"))

    def backup(self, folder_path: str, keep: int = 4, now: float | None = None,
               add_extras: Callable[[sqlite3.Connection], None] | None = None) -> str:
        """Copy the database to the folder, and remove the oldest copies so that only `keep` stay. add_extras writes the
        rest in the copy (see sdbackup). Returns the path of the new copy."""

        if now is None:
            now = time.time()

        os.makedirs(encode_path(folder_path), exist_ok=True)

        # The name sorts by date, so the oldest copy is always the first one
        file_name = BACKUP_FILE_PREFIX + time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now)) + BACKUP_FILE_SUFFIX
        file_path = os.path.join(folder_path, file_name)
        temp_file_path = file_path + ".part"

        self.copy_to(temp_file_path, add_extras)
        os.replace(encode_path(temp_file_path), encode_path(file_path))

        backups = self.list_backups(folder_path)

        for old_file_path in backups[:max(len(backups) - max(keep, 1), 0)]:
            try:
                os.remove(encode_path(old_file_path))

            except OSError as error:
                log.add_debug("Cannot remove old backup %s: %s", (old_file_path, error))

        return file_path

    def copy_to(self, file_path: str, add_extras: Callable[[sqlite3.Connection], None] | None = None) -> None:
        """A copy that is a single file: without WAL, it can also be opened where nothing can be written."""

        from pynicotine import sdbackup  # pylint: disable=import-outside-toplevel

        sdbackup.remove_database_file(file_path)

        try:
            with closing(sqlite3.connect(file_path)) as target:
                with self._lock:
                    self._check_open().backup(target)

                target.execute("PRAGMA journal_mode = DELETE")

                if add_extras is not None:
                    add_extras(target)

        except Exception:
            # The disk is full, or was unplugged: half a copy is of no use
            sdbackup.remove_database_file(file_path)
            raise

    def restore(self, backup_file_path: str) -> None:
        """Replace everything in the database with what's in the backup.
        The current data is lost, so ask before calling this."""

        from pynicotine import sdbackup  # pylint: disable=import-outside-toplevel

        checked_path = self.file_path + sdbackup.CHECKING_FILE_SUFFIX
        sdbackup.copy_checked(backup_file_path, checked_path)

        try:
            with closing(sqlite3.connect(checked_path)) as source, self._lock:
                source.backup(self._check_open())

            with self.transaction() as connection:
                sdbackup.drop_extras(connection)

        finally:
            sdbackup.remove_database_file(checked_path)


class AccessSnapshot:
    """The locks and who has access, as they are now, to ask about hundreds of paths at once: each question to the
    database goes through all of them. Only for what's shown: what decides a download always asks the database."""

    __slots__ = ("_database", "_modes", "_notes", "_grants")

    def __init__(self, database: SouldiggerDatabase):

        self._database = database
        self._modes = {row["path"]: PathMode(row["mode"]) for row in database.get_path_rules()}
        self._notes = database.get_public_notes()
        self._grants = {}  # {path: [grant, …]}

        for row in database.get_grants():
            self._grants.setdefault(row["path"], []).append(row)

    def _get_path_and_folders(self, path: str) -> list[str]:
        """The path and every folder around it, the closest first."""

        separator = "\\" if self._database.case_insensitive_paths else os.sep
        path = self._database.normalize_path(path)
        paths = [path]
        position = path.rfind(separator, 0, len(path) - 1)

        while position >= 0:
            paths.append(path[:position + 1])  # a drive or the root end with the separator
            paths.append(path[:position])
            position = path.rfind(separator, 0, position)

        return paths

    def get_effective_rule(self, path: str) -> tuple[str | None, PathMode, str | None]:

        for rule_path in self._get_path_and_folders(path):
            if rule_path in self._modes:
                return rule_path, self._modes[rule_path], self._notes.get(rule_path)

        return None, PathMode.PUBLIC, None

    def get_grants(self, path: str) -> list[sqlite3.Row]:

        return sorted((grant for grant_path in self._get_path_and_folders(path)
                       for grant in self._grants.get(grant_path, ())),
                      key=lambda grant: (grant["granted_at"], grant["id"]))


class Digsikah:
    """Core component: opens the database at start, closes it at quit, and
    does the hourly maintenance and the weekly backup."""

    __slots__ = ("db", "watcher", "_maintenance_timer_id", "_notified_locked_downloads", "_refused_uploads",
                 "_seen_online", "_countries", "_country_asked", "_country_timer_id", "_tag_paths", "_tag_thread")

    MAX_REFUSED_UPLOADS_PER_DAY = 5000
    MAX_REFUSED_PATH_LENGTH = 1024

    def __init__(self):

        self.db = None
        self._maintenance_timer_id = None

        self._notified_locked_downloads = set()
        self._refused_uploads = set()
        self.watcher = None
        self._seen_online = set()  # people you follow that are connected now
        self._countries = None  # username: country code, kept in the database (loaded at start)
        self._country_asked = {}  # username: when we last asked Soulseek for their address
        self._country_timer_id = None
        self._tag_paths = deque()  # finished files whose tags are waiting to be read, in a thread
        self._tag_thread = None

        if "shares" in core.enabled_components:
            # Watcher of the shared folders
            from pynicotine.sdwatcher import FolderWatcher
            self.watcher = FolderWatcher()

        for event_name, callback in (
            ("quit", self._quit),
            ("server-disconnect", self._server_disconnect),
            ("server-login", self._server_login),
            ("shares-ready", self._shares_ready),
            ("souldigger-download-finished", self._download_finished),
            ("souldigger-upload-finished", self._upload_finished),
            ("souldigger-upload-refused", self._upload_refused),
            ("start", self._start),
            ("user-status", self._user_status),
            ("user-country", self._user_country),
            ("souldigger-country-seen", self._user_country),
            # Following is one list: the database's and Nicotine+'s buddy list (connection alerts, message
            # requests, rooms…) always say the same, whoever changes them (/add, importing…)
            ("add-buddy", self._buddy_added),
            ("remove-buddy", self._buddy_removed)
        ):
            events.connect(event_name, callback)

    # Being found by other Digsikah users #

    # Older versions could add them to your interests; they go away at login
    OLD_PUBLIC_INTERESTS = ("digsikah", "souldigger")

    def _server_login(self, msg) -> None:

        if msg.success:
            self.sync_following()
            # The countries the history doesn't know yet, once the login has settled
            events.cancel_scheduled(self._country_timer_id)
            self._country_timer_id = events.schedule(delay=30, callback=self.ask_missing_countries)

        if msg.success and config.sections["souldigger"]["public_interest"]:
            # Only those who had the old option on got them; unless the person also likes it on their own
            for interest in self.OLD_PUBLIC_INTERESTS:
                if interest not in config.sections["interests"]["likes"]:
                    core.send_message_to_server(RemoveThingILike(interest))

            config.sections["souldigger"]["public_interest"] = False
            config.write_configuration()

    # One list of people you follow #

    def sync_following(self) -> None:
        """The people you follow in the database (importing writes only there) also go to Nicotine+'s buddy
        list, which gives the connection alerts and decides who isn't a stranger; and the other way round."""

        if self.db is None or not self.db.is_open or core.buddies is None:
            return

        for username in self.db.get_following():
            if username not in core.buddies.users:
                core.buddies.add_buddy(username)

            person = self.db.get_person(username)
            notify = bool(person is not None and person["notify_status"])

            if username in core.buddies.users and core.buddies.users[username].notify_status != notify:
                core.buddies.set_buddy_notify(username, notify)

        for username, buddy in list(core.buddies.users.items()):
            self._buddy_added(username, buddy)

    def _buddy_added(self, username, user_data=None) -> None:

        if self.db is None or not self.db.is_open or not username:
            return

        person = self.db.get_person(username)

        if person is None or not person["following"]:
            self.db.follow(username, notify_status=bool(getattr(user_data, "notify_status", False)))

    def _buddy_removed(self, username) -> None:

        if self.db is None or not self.db.is_open or not username:
            return

        person = self.db.get_person(username)

        if person is not None and person["following"]:
            self.db.unfollow(username)

    # "Last seen" of the people you follow #

    def _is_followed(self, username: str) -> bool:

        if core.buddies is not None and username in core.buddies.users:
            return True

        person = self.db.get_person(username) if self.db is not None and self.db.is_open else None
        return person is not None and bool(person["following"])

    def _user_status(self, msg) -> None:
        """While they're connected, nothing is written; the time is kept when they leave, or when we do."""

        username = msg.username

        if self.db is None or not self.db.is_open or not username:
            return

        if msg.status != UserStatus.OFFLINE:
            if username not in self._seen_online and self._is_followed(username):
                self._seen_online.add(username)
                try_to_save(self.db.set_last_seen, username)
            return

        if username in self._seen_online:
            self._seen_online.discard(username)
            try_to_save(self.db.set_last_seen, username)

    def _remember_seen_online(self) -> None:

        if self.db is not None and self.db.is_open:
            for username in self._seen_online:
                try_to_save(self.db.set_last_seen, username)

        self._seen_online.clear()

    def _server_disconnect(self, *_args) -> None:
        self._remember_seen_online()
        events.cancel_scheduled(self._country_timer_id)
        self._country_timer_id = None

    # Countries #

    COUNTRY_BATCH = 100        # addresses asked at a time
    COUNTRY_RETRY_AFTER = 6 * 3600  # someone offline is asked again after this

    def _user_country(self, username: str, country_code: str) -> None:
        """Nicotine+ only keeps the country while the person is connected and watched. We keep the last one we've
        seen, so the Statistics still know it tomorrow. Only the country, never the address."""

        if not country_code or not username or (core.users is not None and username == core.users.login_username):
            return

        countries = self.get_countries()

        if countries.get(username) == country_code:
            return

        countries[username] = country_code

        if self.db is not None and self.db.is_open:
            try:
                self.db.set_user_country(username, country_code)

            except sqlite3.Error as error:
                log.add_debug("Cannot save the country of %s: %s", (username, error))

    def remember_country(self, username: str, ip_address: str | None) -> None:
        """A person connected to us (to download, or to send us a file): their address gives the country."""

        if not ip_address or core.network_filter is None:
            return

        try:
            country_code = core.network_filter.get_country_code(ip_address)

        except (OSError, ValueError):
            return

        self._user_country(username, country_code)

    def get_countries(self) -> dict[str, str]:

        if self._countries is None:
            if self.db is None or not self.db.is_open:
                return {}

            try:
                self._countries = self.db.get_user_countries()

            except sqlite3.Error as error:
                log.add_debug("Cannot read the countries: %s", error)
                return {}

        return self._countries

    def get_country(self, username: str) -> str | None:
        """The country now if Soulseek told us, otherwise the last one we saw."""

        if core.users is not None:
            country_code = core.users.countries.get(username)

            if country_code:
                return country_code

        return self.get_countries().get(username) or None

    def ask_missing_countries(self) -> None:
        """History saved by earlier versions has no countries: ask Soulseek for the address of those people, a batch
        at a time. Whoever is connected answers with their address; whoever isn't is asked again later."""

        self._country_timer_id = None

        if (self.db is None or not self.db.is_open or core.users is None
                or core.users.login_status == UserStatus.OFFLINE):
            return

        now = time.monotonic()

        try:
            usernames = self.db.get_history_users_without_country(limit=self.COUNTRY_BATCH * 5)

        except sqlite3.Error as error:
            log.add_debug("Cannot read the people without a country: %s", error)
            return

        asked = 0

        for username in usernames:
            if asked >= self.COUNTRY_BATCH:
                break

            if username in core.users.countries:
                self._user_country(username, core.users.countries[username])
                continue

            last_asked = self._country_asked.get(username)

            if last_asked is not None and now - last_asked < self.COUNTRY_RETRY_AFTER:
                continue

            self._country_asked[username] = now
            core.users.request_ip_address(username)
            asked += 1

    def get_last_seen(self, username: str) -> int | None:
        """None if we've never seen them connected, or if they're connected now."""

        if username in self._seen_online or self.db is None or not self.db.is_open:
            return None

        person = self.db.get_person(username)
        return person["last_seen_at"] if person is not None else None

    def user_seen_with_marker(self, username: str) -> None:
        """Remember who uses Digsikah. The marker can be faked: it never gives access to anything."""

        if self.db is not None and self.db.is_open:
            person = self.db.get_person(username)

            if person is None or not person["souldigger"]:
                self.db.mark_souldigger(username)

    def uses_souldigger(self, username: str) -> bool:

        if core.users is not None and username in core.users.souldigger_users:
            return True

        if self.db is None or not self.db.is_open:
            return False

        person = self.db.get_person(username)
        return person is not None and bool(person["souldigger"])

    @staticmethod
    def get_default_backup_folder() -> str:
        """Documents/Digsikah/Backups, or next to the data in the portable version."""

        if os.path.basename(os.path.dirname(config.data_folder_path)) == "portable":
            # Relative to the data folder, as the other folders, so moving the portable folder keeps it working
            return os.path.join("${NICOTINE_DATA_HOME}", "backups")

        home = os.path.expanduser("~")
        documents_path = os.path.join(home, "Documents")

        if sys.platform not in {"win32", "darwin"}:
            documents_path = os.environ.get("XDG_DOCUMENTS_DIR", documents_path)

        return os.path.join(documents_path, "Digsikah", _("Backups"))

    def get_backup_folder(self) -> str:
        """The folder name is translated, so it's saved the first time: changing
        the language later must not hide the copies already made."""

        folder_path = config.sections["souldigger"]["backup_folder"]
        is_portable = os.path.basename(os.path.dirname(config.data_folder_path)) == "portable"
        old_portable_end = os.path.join("portable", "data", "backups")

        if not folder_path or (is_portable and os.path.normpath(folder_path).endswith(old_portable_end)):
            # Also a portable copy saved with the absolute path of an older folder
            folder_path = config.sections["souldigger"]["backup_folder"] = self.get_default_backup_folder()

        folder_path = folder_path.replace("${NICOTINE_DATA_HOME}", config.data_folder_path)
        return os.path.normpath(os.path.expandvars(folder_path))

    @staticmethod
    def _open_checked(database: SouldiggerDatabase) -> None:
        """After a power cut the whole file is read: an error found later would close the program. A file that is gone
        is as bad as a broken one: a new one would open, without a word, every folder you had locked."""

        file_path_encoded = encode_path(database.file_path)
        was_left_open = os.path.exists(encode_path(f"{database.file_path}-wal"))

        is_lost = not os.path.isfile(file_path_encoded) and config.sections["souldigger"]["database_made"]

        if is_lost or (os.path.isfile(file_path_encoded) and not os.path.getsize(file_path_encoded)
                       and not was_left_open):
            # SQLite would take an empty file as a new database, and your locks would be gone without a word
            error = sqlite3.DatabaseError("the file is missing" if is_lost else "the file is empty")
            error.sqlite_errorcode = sqlite3.SQLITE_CORRUPT
            raise error

        Digsikah._copy_before_update(database)
        database.open()

        if was_left_open:
            try:
                database.check()

            except sqlite3.Error:
                database.close()
                raise

    @staticmethod
    def _copy_before_update(database: SouldiggerDatabase) -> None:
        """A new version changes the database, and the one before can't open it any more. A copy as it was lets you go
        back to that version."""

        if not os.path.isfile(encode_path(database.file_path)):
            return

        from pynicotine import sdbackup  # pylint: disable=import-outside-toplevel

        copy_path = os.path.join(os.path.dirname(database.file_path), BEFORE_UPDATE_FILE_NAME)
        temp_copy_path = copy_path + ".part"

        try:
            with closing(sqlite3.connect(database.file_path)) as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]

                if not 0 < version < SCHEMA_VERSION:
                    return

                with closing(sqlite3.connect(temp_copy_path)) as target:
                    connection.backup(target)
                    target.execute("PRAGMA journal_mode = DELETE")

            os.replace(encode_path(temp_copy_path), encode_path(copy_path))

        except (sqlite3.Error, OSError) as error:
            # Damaged or no room: opening it says the rest
            log.add_debug("Cannot copy the database before updating it: %s", error)
            sdbackup.remove_database_file(temp_copy_path)

    def _recover_database(self, database: SouldiggerDatabase) -> None:
        """The database is broken, and with it Digsikah couldn't open again. The broken file is put aside, and the
        newest backup that can be read takes its place."""

        for suffix in ("", "-wal", "-shm"):
            file_path = encode_path(database.file_path + suffix)

            if os.path.exists(file_path):
                os.replace(file_path, encode_path(database.file_path + DAMAGED_FILE_SUFFIX + suffix))

        database.open()
        backup_time = None

        for backup_file_path in reversed(database.list_backups(self.get_backup_folder())):
            try:
                database.restore(backup_file_path)
                database.check()
                backup_time = get_backup_time(backup_file_path)
                break

            except (sqlite3.Error, DatabaseError, OSError) as error:
                log.add_debug("Cannot use the backup %s: %s", (backup_file_path, error))

        if backup_time is None:
            # We don't know which folders had a lock: better all of them than none
            for _virtual_name, folder_path, *_unused in config.sections["transfers"]["shared"]:
                database.set_path_mode(folder_path, PathMode.LOCKED)

        # Once the window is there
        events.schedule(delay=3, callback=events.emit, callback_args=("souldigger-data-recovered", backup_time))

    def _start(self) -> None:

        file_path = os.path.join(config.data_folder_path, DATABASE_FILE_NAME)
        self.db = SouldiggerDatabase(file_path)

        try:
            try:
                self._open_checked(self.db)

            except sqlite3.DatabaseError as error:
                if not self.db.is_damage(error):
                    raise

                log.add(_("Cannot open the Digsikah database %(path)s: %(error)s"),
                        {"path": file_path, "error": error})
                self._recover_database(self.db)

        except (sqlite3.Error, DatabaseError, OSError) as error:
            log.add(_("Cannot open the Digsikah database %(path)s: %(error)s"),
                    {"path": file_path, "error": error})
            self.db = None
            return

        config.sections["souldigger"]["database_made"] = True
        self._tell_restored()
        self._run_maintenance()
        self._maintenance_timer_id = events.schedule(
            delay=MAINTENANCE_INTERVAL, callback=self._run_maintenance, repeat=True)

    @staticmethod
    def _tell_restored() -> None:
        """The backup you chose came back at this start. Once the window is there, it says so."""

        result = take_result()

        if result is None:
            return

        backup_time, error = result

        if error is None:
            message = _("Your data from %s is back") % format_date(backup_time)
        else:
            message = _("The backup couldn't be restored, and nothing has changed: %s") % error

        events.schedule(delay=3, callback=events.emit, callback_args=("souldigger-note", message, error is not None))

    def _quit(self) -> None:

        self._remember_seen_online()
        events.cancel_scheduled(self._maintenance_timer_id)
        self._maintenance_timer_id = None

        if self.db is not None:
            self.db.close()
            self.db = None

    def _download_finished(self, username: str, virtual_path: str, local_path: str, size: int | None,
                           quality: str | None = None) -> None:
        """Every finished download goes to the history, which stays when Transfers is cleaned."""

        if self.db is not None:
            try_to_save(lambda: self.db.add_transfer(
                "down", username, virtual_path, "done", local_path=local_path, size=size, quality=quality))
            self._save_tags(local_path)

    def _save_tags(self, local_path: str) -> None:
        """The tags of a finished file, for the Statistics: later it may not be there any more. In a thread, as the disk
        may be slow."""

        self._tag_paths.append(local_path)

        if self._tag_thread is not None and self._tag_thread.is_alive():
            return

        self._tag_thread = threading.Thread(target=self._read_waiting_tags, args=(self.db,), name="DigsikahSaveTags",
                                            daemon=True)
        self._tag_thread.start()

    def _read_waiting_tags(self, database: SouldiggerDatabase) -> None:

        from pynicotine.sdstats import update_file_tags  # pylint: disable=import-outside-toplevel

        while self._tag_paths:
            local_path = self._tag_paths.popleft()

            try:
                update_file_tags(database, {local_path: database.get_tags_modified_at(local_path)})

            except (sqlite3.Error, DatabaseError):
                # Closed while quitting: they are read when Statistics opens
                return

    def _shares_ready(self, successful: bool) -> None:

        if successful and self.db is not None and core.shares is not None and core.shares.file_path_index:
            # Now, and not the next time that you open your collection. In a thread: it looks at the new files
            threading.Thread(target=self._save_arrivals, args=(self.db, core.shares.file_path_index),
                             name="DigsikahArrivals", daemon=True).start()

        # The shared folders are still closed: they open in their own answer to this event, which comes later
        events.invoke_main_thread(self._fill_missing_qualities)

    @staticmethod
    def _save_arrivals(database: SouldiggerDatabase, file_paths: tuple) -> None:

        from pynicotine.sdarrivals import update_arrivals  # pylint: disable=import-outside-toplevel

        try:
            try_to_save(update_arrivals, database, file_paths)
        except sqlite3.ProgrammingError:
            # Closed while quitting
            pass

    def _fill_missing_qualities(self) -> None:
        """The quality of what the history has without it, if the file is still in your shared folders."""

        if self.db is not None and self.db.is_open and core.shares is not None:
            try_to_save(self.db.fill_missing_qualities,
                        lambda path: get_shared_quality(core.shares.share_dbs, path))

    def _upload_finished(self, username: str, virtual_path: str, real_path: str, size: int | None) -> None:

        if self.db is None:
            return

        is_locked = core.shares is not None and any(
            real_path in core.shares.share_dbs.get(destination, {})
            for destination in ("buddy_files", "trusted_files")
        )

        quality = get_shared_quality(core.shares.share_dbs, real_path) if core.shares else None
        try_to_save(lambda: self.db.add_transfer(
            "up", username, virtual_path, "done", local_path=real_path, size=size, locked=is_locked, quality=quality))
        self._save_tags(real_path)

        if not is_locked:
            return

        # Single-use access is spent when a download finishes. The rest of what was queued still finishes.
        try_to_save(self.db.use_grant, username, real_path)

        # A discreet note in the activity center, once a day per person and folder
        folder_path = os.path.dirname(real_path)
        key = (username, folder_path, time.strftime("%Y-%m-%d"))

        if key not in self._notified_locked_downloads:
            from pynicotine.sdtitles import get_folder_title  # pylint: disable=import-outside-toplevel

            self._notified_locked_downloads.add(key)
            data = {"user": username, "path": virtual_path, "folder": get_folder_title(
                virtual_path.rpartition("\\")[0], [real_path], folder_name=os.path.basename(folder_path))}
            try_to_save(self._add_activity, "locked_download", data)

    def _add_activity(self, kind: str, data: dict) -> None:
        item_id = self.db.add_activity(kind, json.dumps(data))
        events.emit("souldigger-activity-added", item_id, kind, data)

    def _upload_refused(self, username: str, virtual_path: str, real_path: str | None, size: int | None,
                        result: str, reason: str) -> None:
        """Uploads that didn't happen, for the history. A client can ask for the same file again and again: once a
        day per person and file is enough."""

        if self.db is None:
            return

        # Someone banned can ask for names that don't exist, as long as they want
        virtual_path = virtual_path[:self.MAX_REFUSED_PATH_LENGTH]
        key = (username, virtual_path, result, time.strftime("%Y-%m-%d"))

        if key in self._refused_uploads:
            return

        if len(self._refused_uploads) >= self.MAX_REFUSED_UPLOADS_PER_DAY:
            # Yesterday's aren't needed any more
            self._refused_uploads = {other_key for other_key in self._refused_uploads if other_key[3] == key[3]}

            if len(self._refused_uploads) >= self.MAX_REFUSED_UPLOADS_PER_DAY:
                return

        self._refused_uploads.add(key)
        try_to_save(lambda: self.db.add_transfer(
            "up", username, virtual_path, result, local_path=real_path, size=size, locked=(reason == "locked"),
            reason=reason))

    def _run_maintenance(self) -> None:

        if self.db is None:
            return

        try:
            removed = self.db.clean_up()

        except sqlite3.Error as error:
            log.add_debug("Digsikah database cleaning failed: %s", error)
            removed = {}

        if removed.get("bans") and core.network_filter is not None:
            # Bans that expired also leave the copy in the config file
            core.network_filter.sync_bans_with_database()

        # A new computer with the same folder in the cloud: copies with nothing in them would push out the good ones
        if config.sections["souldigger"]["backup_weekly"] and self.is_backup_due() and self.db.has_data():
            if self.backup_now() is None:
                self._weekly_backup_failed()

        self.ask_missing_countries()

    def _weekly_backup_failed(self) -> None:
        """A disk that isn't plugged in today is nothing to say. Two weeks without a copy is, once a week."""

        now = _now()

        try:
            backups = SouldiggerDatabase.list_backups(self.get_backup_folder())
            last_backup_time = get_backup_time(backups[-1]) if backups else 0

        except OSError:
            last_backup_time = 0

        try:
            first_failure = int(self.db.get_meta("backup_failing_since") or 0)

            if not first_failure or first_failure < last_backup_time:
                # Without the folder we can't know how old the last one is
                self.db.set_meta("backup_failing_since", str(now))
                return

            if now - first_failure < BACKUP_INTERVAL or (
                    now - int(self.db.get_meta("backup_failure_told") or 0) < BACKUP_INTERVAL):
                return

            self.db.set_meta("backup_failure_told", str(now))

        except sqlite3.Error:
            return

        events.schedule(delay=3, callback=events.emit,
                        callback_args=("souldigger-backup-failed", self.get_backup_folder()))

    def is_backup_due(self, now: float | None = None) -> bool:

        if now is None:
            now = time.time()

        backups = SouldiggerDatabase.list_backups(self.get_backup_folder())

        if not backups:
            return True

        try:
            last_backup_time = get_backup_time(backups[-1])

        except OSError:
            return True

        # In the future: it was made with the clock wrong, and there would be no more until that day
        return not -DAY <= now - last_backup_time < BACKUP_INTERVAL

    def backup_now(self, remove_old: bool = True) -> str | None:
        """Makes a backup right away. Returns the path of the copy, or None if it failed."""

        if self.db is None:
            return None

        folder_path = self.get_backup_folder()

        try:
            file_path = self.db.backup(
                folder_path, keep=config.sections["souldigger"]["backup_keep"] if remove_old else sys.maxsize,
                add_extras=lambda connection: write_extras(connection, config))

            if self.db.get_meta("backup_failing_since"):
                self.db.set_meta("backup_failing_since", None)

        except (sqlite3.Error, OSError) as error:
            log.add(_("Cannot make a backup in %(path)s: %(error)s"), {"path": folder_path, "error": error})
            return None

        log.add_debug("Digsikah backup saved to %s", file_path)
        return file_path
