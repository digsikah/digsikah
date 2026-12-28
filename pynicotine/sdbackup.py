# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What a backup holds besides the database, and how everything comes back, on this computer or on another one.

A backup is one file: a copy of the database with two more tables, the settings and a few small files (the picture of
your profile, the filters of your wishes). A copy made before those tables existed still brings the database back.

Never in a backup: your password (the folder may be in the cloud, and the file isn't encrypted), and what only makes
sense on the computer it was made on, such as the size of the window. A backup is also a file that can come from
anywhere, so nothing in it can set a program to run or the server your password is sent to.

Everything comes back when Digsikah opens again: prepare() leaves a checked copy next to the database, and
apply_pending() puts it in its place before anything has been read. If it's interrupted, the next start finishes it."""

import os
import re
import shutil
import sqlite3
import time

from ast import literal_eval
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass

from pynicotine.logfacility import log
from pynicotine.utils import encode_path

SETTINGS_TABLE = "backup_settings"
FILES_TABLE = "backup_files"
INFO_TABLE = "backup_info"
RESTORE_FILE_SUFFIX = ".restore"             # Checked and accepted: it goes in at the next start
CHECKING_FILE_SUFFIX = ".checking"           # A copy being looked at
WISHLIST_FILE_NAME = "wishlist.json"
PICTURE_FILE_NAMES = {"profile-picture.jpg", "profile-picture.png"}
MAX_FILE_SIZE = 5 * 1024 * 1024

# Sections of the settings that aren't here stay out: columns (widths for one screen), and players, plugins and urls,
# which can hold commands
SAVED_SECTIONS = {
    "server", "transfers", "userbrowse", "userinfo", "souldigger", "words", "logging", "chatrooms", "privatechat",
    "searches", "ui", "interests", "notifications", "statistics", "ctcp"
}
NOT_SAVED = {
    "server": {"server", "passw", "interface"},
    "transfers": {"afterfinish", "afterfolder", "incompletedir"},
    "userinfo": {"pic", "pic_source", "pic_crop"},
    "souldigger": {
        "backup_folder", "database_made", "last_import", "notified_version", "player_window_position",
        "whats_new_seen", "window_size_set"},
    "logging": {"debuglogsdir", "privatelogsdir", "roomlogsdir", "transferslogsdir"},
    "ui": {
        "filemanager", "height", "icontheme", "last_tab_id", "maximized", "speechcommand", "width", "xposition",
        "yposition"}
}
FOLDER_OPTIONS = ("downloaddir", "uploaddir")

# What apply_pending() did at this start, for the notice once the window is there: (time of the backup, error)
_state = {}


@dataclass(slots=True)
class BackupSummary:
    time: int = 0
    has_settings: bool = False
    login: str = ""
    following: int = 0
    wishes: int = 0
    locks: int = 0
    shared_folders: int = 0


def is_saved(section: str, option: str) -> bool:
    return section in SAVED_SECTIONS and option not in NOT_SAVED.get(section, ())


def _expand_folder(folder_path: str, data_folder_path: str) -> str:
    return os.path.normpath(os.path.expandvars(folder_path.replace("${NICOTINE_DATA_HOME}", data_folder_path)))


# Making it #


def write_extras(connection: sqlite3.Connection, config) -> None:
    """Adds the settings and the small files to the copy of the database that was just made."""

    from pynicotine.sdprofilepicture import get_own_copy_path  # pylint: disable=import-outside-toplevel

    settings = [
        (section, option, str(value))
        for section, options in config.sections.items()
        for option, value in options.items()
        # A default stays out, so that a later version can have a better one
        if is_saved(section, option) and option in config.defaults.get(section, {})
        and value is not None and value != config.defaults[section][option]
    ]
    files = []

    for file_path in (get_own_copy_path(), os.path.join(config.data_folder_path, WISHLIST_FILE_NAME)):
        try:
            if file_path and os.path.getsize(encode_path(file_path)) <= MAX_FILE_SIZE:
                with open(encode_path(file_path), "rb") as file_handle:
                    files.append((os.path.basename(file_path), file_handle.read()))

        except OSError:
            # No wishes yet, or no picture
            pass

    info = {
        "home": os.path.expanduser("~"),
        "download_folder": _expand_folder(config.sections["transfers"]["downloaddir"], config.data_folder_path)
    }

    drop_extras(connection)
    connection.execute(f"CREATE TABLE {SETTINGS_TABLE} (section TEXT, option TEXT, value TEXT)")
    connection.execute(f"CREATE TABLE {FILES_TABLE} (name TEXT PRIMARY KEY, data BLOB)")
    connection.execute(f"CREATE TABLE {INFO_TABLE} (key TEXT PRIMARY KEY, value TEXT)")
    connection.executemany(f"INSERT INTO {SETTINGS_TABLE} VALUES (?, ?, ?)", settings)
    connection.executemany(f"INSERT INTO {FILES_TABLE} VALUES (?, ?)", files)
    connection.executemany(f"INSERT INTO {INFO_TABLE} VALUES (?, ?)", info.items())
    connection.commit()


def drop_extras(connection: sqlite3.Connection) -> None:
    for table in (SETTINGS_TABLE, FILES_TABLE, INFO_TABLE):
        connection.execute(f"DROP TABLE IF EXISTS {table}")


def get_backup_time(file_path: str) -> int:
    """From its name: a copy that went through the cloud or another disk can have the date of the day it was copied."""

    match = re.search(r"(\d{4}-\d\d-\d\d-\d{6})", os.path.basename(file_path))

    if match is not None:
        try:
            return int(time.mktime(time.strptime(match.group(1), "%Y-%m-%d-%H%M%S")))
        except (OverflowError, ValueError):
            pass

    return int(os.path.getmtime(encode_path(file_path)))


# Reading it #


def remove_file(file_path: str) -> None:
    try:
        os.remove(encode_path(file_path))
    except OSError as error:
        if not isinstance(error, FileNotFoundError):
            log.add_debug("Cannot remove %s: %s", (file_path, error))


def remove_database_file(file_path: str) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        remove_file(file_path + suffix)


def copy_checked(backup_file_path: str, target_file_path: str) -> None:
    """A copy of the backup, checked whole and brought up to date. The backup itself is never opened: SQLite would leave
    files next to it, and it couldn't open one in a folder that is read-only or has a "#" in its name. Raises
    DatabaseError if it can't be used."""

    from pynicotine.sddb import SCHEMA_VERSION  # pylint: disable=import-outside-toplevel
    from pynicotine.sddb import DatabaseError  # pylint: disable=import-outside-toplevel
    from pynicotine.sddb import NewerDatabaseError  # pylint: disable=import-outside-toplevel
    from pynicotine.sddb import SouldiggerDatabase  # pylint: disable=import-outside-toplevel

    remove_database_file(target_file_path)

    try:
        shutil.copyfile(encode_path(backup_file_path), encode_path(target_file_path))

        try:
            with closing(sqlite3.connect(target_file_path)) as connection:
                tables = _get_tables(connection)
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                is_whole = connection.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"

        except sqlite3.DatabaseError as error:
            raise DatabaseError(f"This file is not a Digsikah backup: {error}") from error

        if "people" not in tables or "path_rules" not in tables or version < 1:
            raise DatabaseError("This file is not a Digsikah backup")

        if version > SCHEMA_VERSION:
            raise NewerDatabaseError("This backup is from a newer version of Digsikah")

        if not is_whole:
            raise DatabaseError("This backup is damaged")

        database = SouldiggerDatabase(target_file_path)

        try:
            database.open()
        except sqlite3.DatabaseError as error:
            raise DatabaseError(f"This backup is damaged: {error}") from error
        finally:
            database.close()

    except Exception:
        remove_database_file(target_file_path)
        raise


def _get_tables(connection: sqlite3.Connection) -> set[str]:
    return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def _read_settings(connection: sqlite3.Connection, defaults: dict) -> dict[tuple[str, str], str] | None:
    """{(section, option): value as in the config file}, or None in a backup from before they were saved."""

    if SETTINGS_TABLE not in _get_tables(connection):
        return None

    return {
        (section, option): value
        for section, option, value in connection.execute(f"SELECT section, option, value FROM {SETTINGS_TABLE}")
        if isinstance(value, str) and is_saved(section, option) and option in defaults.get(section, {})
    }


def _read_shared_folders(value: str | None) -> list[tuple[str, str]]:

    try:
        rows = literal_eval(value or "[]")
    except (SyntaxError, ValueError):
        return []

    return [tuple(row[:2]) for row in rows if isinstance(row, (list, tuple)) and len(row) >= 2
            and all(isinstance(item, str) and item for item in row[:2])] if isinstance(rows, list) else []


def prepare(backup_file_path: str, config) -> BackupSummary:
    """Checks a backup and says what it has. Nothing changes until accept()."""

    checking_path = _get_database_path(config) + CHECKING_FILE_SUFFIX
    copy_checked(backup_file_path, checking_path)

    with closing(sqlite3.connect(checking_path)) as connection:
        settings = _read_settings(connection, config.defaults)

        def count(sql):
            return connection.execute(f"SELECT COUNT(*) FROM {sql}").fetchone()[0]

        return BackupSummary(
            time=get_backup_time(backup_file_path),
            has_settings=settings is not None,
            login=(settings or {}).get(("server", "login"), ""),
            following=count("people WHERE following = 1"),
            wishes=count("wishes"),
            locks=count("path_rules WHERE mode != 'public'"),
            shared_folders=len(_read_shared_folders((settings or {}).get(("transfers", "shared"))))
        )


def accept(summary: BackupSummary, config) -> None:
    """The backup of prepare() comes back at the next start."""

    checking_path = _get_database_path(config) + CHECKING_FILE_SUFFIX

    with closing(sqlite3.connect(checking_path)) as connection:
        connection.execute("INSERT INTO meta (key, value) VALUES ('restored_from', ?) "
                           "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(summary.time),))
        connection.commit()
        # The name is what counts from here on, so all of it has to be in this one file
        connection.execute("PRAGMA journal_mode = DELETE")

    os.replace(encode_path(checking_path), encode_path(_get_database_path(config) + RESTORE_FILE_SUFFIX))


def cancel(config) -> None:
    remove_database_file(_get_database_path(config) + CHECKING_FILE_SUFFIX)


def _get_database_path(config) -> str:
    from pynicotine.sddb import DATABASE_FILE_NAME  # pylint: disable=import-outside-toplevel
    return os.path.join(config.data_folder_path, DATABASE_FILE_NAME)


# Bringing it back #


def take_result() -> tuple[int, str | None] | None:
    """What happened with the backup at this start. Only once."""

    return _state.pop("result", None)


def apply_pending(config, parser, write_config: Callable[[], None]) -> None:
    """Puts an accepted backup in place, if there is one. Called when the config file has been read and nothing has used
    it yet; parser holds it. The accepted file goes away last, so an interruption only means doing it all again."""

    database_path = _get_database_path(config)
    restore_path = database_path + RESTORE_FILE_SUFFIX
    new_path = database_path + CHECKING_FILE_SUFFIX

    if not os.path.isfile(encode_path(restore_path)):
        return

    backup_time = 0
    files, options = {}, None

    try:
        with closing(sqlite3.connect(restore_path)) as connection:
            row = connection.execute("SELECT value FROM meta WHERE key = 'restored_from'").fetchone()
            backup_time = int(row[0]) if row is not None else 0
            settings = _read_settings(connection, config.defaults)
            info = {}

            if settings is not None:
                files = dict(connection.execute(f"SELECT name, data FROM {FILES_TABLE}"))
                info = dict(connection.execute(f"SELECT key, value FROM {INFO_TABLE}"))

        copy_checked(restore_path, new_path)

        with closing(sqlite3.connect(new_path)) as connection:
            drop_extras(connection)
            connection.commit()

        if settings is not None:
            options, moved = _get_new_options(config, parser, settings, info)
            _move_rules(new_path, moved)

        for suffix in ("-wal", "-shm"):
            if os.path.exists(encode_path(database_path + suffix)):
                os.remove(encode_path(database_path + suffix))

        os.replace(encode_path(new_path), encode_path(database_path))

    except Exception as error:  # pylint: disable=broad-except
        # Whatever is wrong with it, Digsikah opens with what it had
        log.add(_("Cannot restore the backup: %s"), error)
        _state["result"] = (backup_time, str(error))
        remove_database_file(new_path)
        os.replace(encode_path(restore_path), encode_path(restore_path + ".failed"))
        return

    if options is not None:
        for section in parser.sections():
            for option in parser.options(section):
                if is_saved(section, option) and option not in FOLDER_OPTIONS:
                    parser.remove_option(section, option)

        for section, option, value in options:
            _set_option(parser, section, option, value)

    _restore_files(config, parser, files, has_settings=options is not None)
    write_config()
    remove_database_file(restore_path)
    _state["result"] = (backup_time, None)


def _set_option(parser, section: str, option: str, value: str) -> None:

    if not parser.has_section(section):
        parser.add_section(section)

    parser.set(section, option, value)


def _get_new_options(config, parser, settings, info) -> tuple[list[tuple[str, str, str]], list[tuple[str, str]]]:
    """What to write in the settings, and the shared folders that are somewhere else on this computer: (old path, new
    path). What the backup doesn't say is as it comes."""

    options = {}

    for (section, option), value in settings.items():
        # Where the downloads go here: the folder of the other computer may not exist
        if option not in FOLDER_OPTIONS or os.path.isdir(encode_path(_expand_folder(value, config.data_folder_path))):
            options[(section, option)] = value

    if settings.get(("server", "login"), "") != parser.get("server", "login", raw=True, fallback=""):
        # The password in this computer is of another user
        options[("server", "passw")] = ""

    download_folder = options.get(("transfers", "downloaddir")) or parser.get(
        "transfers", "downloaddir", raw=True, fallback=config.defaults["transfers"]["downloaddir"])
    download_folder = _expand_folder(download_folder, config.data_folder_path)
    moved = []

    for option in ("shared", "buddyshared", "trustedshared"):
        if ("transfers", option) not in settings:
            continue

        shares = []

        for virtual_name, folder_path in _read_shared_folders(settings[("transfers", option)]):
            new_path = _find_folder(folder_path, info, download_folder)

            if new_path != folder_path:
                moved.append((folder_path, new_path))

            shares.append((virtual_name, new_path))

        options[("transfers", option)] = str(shares)

    return [(section, option, value) for (section, option), value in options.items()], moved


def _find_folder(folder_path: str, info: dict[str, str], download_folder: str) -> str:
    """The same folder on this computer. With another Windows username, C:\\Users\\Laia\\Music is now
    C:\\Users\\laia_m\\Music. One that isn't found stays as it was: it can be on a disk that isn't plugged in."""

    if os.path.isdir(encode_path(folder_path)):
        return folder_path

    def is_same(path, other_path):
        return os.path.normcase(os.path.normpath(path)) == os.path.normcase(os.path.normpath(other_path))

    old_download_folder = info.get("download_folder") or ""

    if old_download_folder and is_same(folder_path, old_download_folder):
        try:
            os.makedirs(encode_path(download_folder), exist_ok=True)
        except OSError:
            return folder_path

        return download_folder

    old_home = info.get("home") or ""

    if old_home and os.path.normcase(folder_path).startswith(os.path.normcase(old_home.rstrip("\\/") + os.sep)):
        new_path = os.path.join(os.path.expanduser("~"), folder_path[len(old_home.rstrip("\\/")) + 1:])

        if os.path.isdir(encode_path(new_path)):
            return new_path

    return folder_path


def _move_rules(database_path: str, moved: list[tuple[str, str]]) -> None:
    """The locks and the accesses go with their folder, or what was locked would be open to everyone."""

    from pynicotine.sddb import SouldiggerDatabase  # pylint: disable=import-outside-toplevel

    if not moved:
        return

    database = SouldiggerDatabase(database_path)

    try:
        database.open()

        for old_path, new_path in moved:
            database.move_path(old_path, new_path)
    finally:
        database.close()


def _restore_files(config, parser, files: dict[str, bytes], has_settings: bool) -> None:

    from pynicotine.sdprofilepicture import remove_old_copies  # pylint: disable=import-outside-toplevel

    # The wishes of now would be added to those of the backup
    wishlist_path = os.path.join(config.data_folder_path, WISHLIST_FILE_NAME)
    remove_file(wishlist_path)
    remove_file(wishlist_path + ".old")

    if WISHLIST_FILE_NAME in files:
        _write_file(wishlist_path, files[WISHLIST_FILE_NAME])

    if not has_settings:
        return

    picture_name = next((name for name in files if name in PICTURE_FILE_NAMES), None)
    remove_old_copies()

    for option in ("pic", "pic_source", "pic_crop"):
        parser.remove_option("userinfo", option)

    picture_path = os.path.join(config.data_folder_path, picture_name or "")

    if picture_name is not None and _write_file(picture_path, files[picture_name]):
        _set_option(parser, "userinfo", "pic", picture_path)
        _set_option(parser, "userinfo", "pic_source", picture_path)


def _write_file(file_path: str, data: bytes) -> bool:

    try:
        with open(encode_path(file_path), "wb") as file_handle:
            file_handle.write(data)

        return True

    except (OSError, TypeError) as error:
        log.add(_("Unable to save file %(path)s: %(error)s"), {"path": file_path, "error": error})
        return False
