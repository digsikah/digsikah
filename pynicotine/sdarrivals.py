# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""When each song of "Your collection" got there.

The date of a file says when it got to its disk. In a folder that was already on it and that you share today, that can
be years ago, so the first time Digsikah sees a song is kept.

What was there before, or comes back, isn't new:
- The first time of all, there is nothing to compare with: the songs keep the date of their file.
- A song that is no longer where it was, and one like it somewhere else, is the same one, that was moved or renamed.
- A disk that is connected again finds its songs as they were: they are never forgotten.
- With nothing where it was, as on another computer, it's like the first time."""

import os
import threading
import time

from pynicotine.sdcollection import AUDIO_EXTENSIONS
from pynicotine.sdcollection import get_size_and_date

# The scan of the shared folders and the page of the collection can both ask at once
_lock = threading.Lock()


def _get_extension(path):
    return os.path.splitext(path)[1].lower()


def _get_marks(path, size, created_at):
    """What a song keeps when it's moved or renamed. Its size changes with its tags, and the date of the file when it
    goes to another disk, but hardly ever both."""

    extension = _get_extension(path)
    return [(name, extension, value) for name, value in (("size", size), ("date", created_at)) if value]


def update_arrivals(database, file_paths, get_file_info=get_size_and_date, now=None):
    """{path: when it came}, of the songs among these files, which are all those of the collection. The new ones are
    kept. get_file_info: path -> (size, date of the file), and OSError if it can't be read."""

    with _lock:
        now = time.time() if now is None else now
        known = database.get_collection_songs()
        songs = {database.normalize_path(path): path for path in file_paths
                 if _get_extension(path)[1:] in AUDIO_EXTENSIONS}
        new_keys = [key for key in songs if key not in known]
        found = {}

        if new_keys:
            is_first_time = len(new_keys) == len(songs)
            gone = {}

            for key, (size, created_at, added_at) in known.items():
                if key not in songs:
                    for mark in _get_marks(key, size, created_at):
                        gone[mark] = min(added_at, gone.get(mark, added_at))

            for key in new_keys:
                try:
                    size, created_at = get_file_info(songs[key])
                except OSError:
                    # Another time
                    continue

                added_at = next((gone[mark] for mark in _get_marks(key, size, created_at) if mark in gone), None)

                if added_at is None:
                    added_at = created_at if is_first_time else now

                found[key] = (size, created_at, added_at)

            database.set_collection_songs(found)

        return {path: (found.get(key) or known[key])[2] for key, path in songs.items() if key in found or key in known}


def update_marks(database, infos):
    """The size and the date of the songs, once their tags may have been changed. infos: {path: (size, date)}."""

    with _lock:
        known = database.get_collection_songs()
        changed = {}

        for path, (size, created_at) in infos.items():
            key = database.normalize_path(path)

            if key in known and known[key][:2] != (size, created_at):
                changed[key] = (size, created_at, known[key][2])

        if changed:
            database.set_collection_songs(changed)
