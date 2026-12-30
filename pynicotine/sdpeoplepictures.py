# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The last picture each person sent in their profile, so it still shows when they're offline and after a restart.

Soulseek has no place for pictures: each program sends its own, and only while it's connected. The ones of the people
you follow stay for as long as you follow them, and the others for 30 days, like the lists of shared files
(sdbrowsecache). They live in the data folder, so Delete my data takes them too."""

import hashlib
import os
import time

from pynicotine.config import config
from pynicotine.logfacility import log
from pynicotine.sdsafety import is_safe_picture
from pynicotine.utils import encode_path
from pynicotine.utils import safe_path_join

KEEP_DAYS = 30


def get_folder():
    return os.path.join(config.data_folder_path, "people-pictures")


def _get_file_name(username):
    """A hash, as in sdbrowsecache: on Windows "Laia" and "laia" would be the same file."""
    return hashlib.sha256(username.encode("utf-8", "replace")).hexdigest()


def get_path(username):
    return safe_path_join(get_folder(), _get_file_name(username))


def _is_too_old(modified_time):
    return time.time() - modified_time > KEEP_DAYS * 86400


def load(username, is_followed=False):
    """Their saved picture, or None."""

    file_path_encoded = encode_path(get_path(username))

    try:
        if not is_followed and _is_too_old(os.path.getmtime(file_path_encoded)):
            return None

        with open(file_path_encoded, "rb") as file_handle:
            data = file_handle.read()

    except OSError:
        return None

    # A file cut by a power failure isn't a picture
    return data if is_safe_picture(data) else None


def save(username, data):
    """The same picture again only gets today's date. None: they took theirs away."""

    file_path = get_path(username)
    file_path_encoded = encode_path(file_path)

    try:
        if not data:
            if os.path.exists(file_path_encoded):
                os.remove(file_path_encoded)
            return

        if load(username, is_followed=True) == data:
            os.utime(file_path_encoded)
            return

        os.makedirs(encode_path(get_folder()), exist_ok=True)
        temporary_path_encoded = encode_path(f"{file_path}.part")

        with open(temporary_path_encoded, "wb") as file_handle:
            file_handle.write(data)

        os.replace(temporary_path_encoded, file_path_encoded)

    except OSError as error:
        log.add_debug("Cannot keep the picture of %s: %s", (username, error))


def prune(followed_usernames):
    """Forgets the ones older than 30 days, except those of the people you follow."""

    kept_names = {_get_file_name(username) for username in followed_usernames}

    try:
        for name in os.listdir(get_folder()):
            file_path_encoded = encode_path(os.path.join(get_folder(), name))

            if name not in kept_names and _is_too_old(os.path.getmtime(file_path_encoded)):
                os.remove(file_path_encoded)

    except FileNotFoundError:
        pass

    except OSError as error:
        log.add_debug("Cannot clean up the pictures of people: %s", (error,))
