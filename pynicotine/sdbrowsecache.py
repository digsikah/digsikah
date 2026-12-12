# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The last list of shared files of each person you browse, kept for 30 days, so Browse still shows it when
they're offline or can't be reached (D-114). It lives in the data folder, so «Delete my data» takes it too."""

import os
import time

from pynicotine.config import config
from pynicotine.logfacility import log
from pynicotine.utils import encode_path
from pynicotine.utils import safe_path_join

KEEP_DAYS = 30


def get_folder():
    return os.path.join(config.data_folder_path, "browse-cache")


def get_path(username):
    return safe_path_join(get_folder(), username)


def get_saved_time(username):
    """When their list was saved, or None if there's none from the last 30 days."""

    try:
        saved_time = os.path.getmtime(encode_path(get_path(username)))

    except OSError:
        return None

    if time.time() - saved_time > KEEP_DAYS * 86400:
        return None

    return saved_time


def prune():
    """Forgets the lists older than 30 days."""

    folder_path_encoded = encode_path(get_folder())
    oldest_time = time.time() - KEEP_DAYS * 86400

    try:
        with os.scandir(folder_path_encoded) as entries:
            for entry in entries:
                if entry.is_file() and entry.stat().st_mtime < oldest_time:
                    os.remove(entry.path)

    except OSError as error:
        if not isinstance(error, FileNotFoundError):
            log.add_debug("Cannot clean up saved lists of shared files: %s", (error,))
