# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The last list of shared files of each person you browse, kept for 30 days, so Browse still shows it when
they're offline or can't be reached (D-114). It lives in the data folder, so «Delete my data» takes it too."""

import hashlib
import os
import time

from pynicotine.config import config
from pynicotine.logfacility import log
from pynicotine.utils import encode_path
from pynicotine.utils import safe_path_join

KEEP_DAYS = 30


def get_folder():
    return os.path.join(config.data_folder_path, "browse-cache")


def _get_file_name(username):
    """Security review (D-619): not the username itself. On Windows «Laia» and «laia» are the same file name,
    and «laia.» or «laia?» become «laia» too, so another user could replace the saved list of someone you
    browse. The hash is different for each username."""
    return hashlib.sha256(username.encode("utf-8", "replace")).hexdigest()


def get_path(username):
    return safe_path_join(get_folder(), _get_file_name(username))


def get_saved_time(username):
    """When their list was saved, or None if there's none from the last 30 days."""

    try:
        saved_time = os.path.getmtime(encode_path(get_path(username)))

    except OSError:
        return None

    if time.time() - saved_time > KEEP_DAYS * 86400:
        return None

    return saved_time


def _get_count_path(username):
    # Beside the lists, in a folder of their own, so a username can't clash with them
    return safe_path_join(os.path.join(get_folder(), "counts"), _get_file_name(username))


def save_num_files(username, num_files):
    """D-549: how many files their saved list had, for «They share» while they're offline."""

    file_path_encoded = encode_path(_get_count_path(username))

    try:
        os.makedirs(os.path.dirname(file_path_encoded), exist_ok=True)

        with open(file_path_encoded, "w", encoding="utf-8") as file_handle:
            file_handle.write(str(int(num_files)))

    except OSError as error:
        log.add_debug("Cannot keep the number of shared files of %s: %s", (username, error))


def get_saved_num_files(username):
    """The number of files of their saved list, or None if there's no list from the last 30 days."""

    if get_saved_time(username) is None:
        return None

    try:
        with open(encode_path(_get_count_path(username)), encoding="utf-8") as file_handle:
            return int(file_handle.read().strip()) or None

    except (OSError, ValueError):
        return None


def prune():
    """Forgets the lists older than 30 days."""

    folder_path_encoded = encode_path(get_folder())
    oldest_time = time.time() - KEEP_DAYS * 86400

    try:
        for path_encoded in (folder_path_encoded, os.path.join(folder_path_encoded, b"counts")):
            if not os.path.isdir(path_encoded):
                continue

            with os.scandir(path_encoded) as entries:
                for entry in entries:
                    # os.stat, not entry.stat(): on Windows the latter is the folder's copy of the date,
                    # which NTFS may not have updated yet
                    if entry.is_file() and os.stat(entry.path).st_mtime < oldest_time:
                        os.remove(entry.path)

    except OSError as error:
        if not isinstance(error, FileNotFoundError):
            log.add_debug("Cannot clean up saved lists of shared files: %s", (error,))
