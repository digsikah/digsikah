# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The history of transfers, one entry per album: a record someone took is one thing that happened, not twenty."""

from pynicotine.sdtitles import join_album_title
from pynicotine.sdtitles import split_album_folder

# Files of the same folder further apart than this were asked for at another time
MAX_SECONDS_APART = 3600


def get_folder_path(virtual_path):
    return virtual_path.replace("/", "\\").rpartition("\\")[0]


def group_history(rows):
    """Lists of rows of the same user and folder, each file less than an hour from the next one. Other users' files can
    come in between, since several transfers run at once. The rows go from new to old, and so do the groups, by their
    newest file."""

    groups = []
    latest_groups = {}

    for row in rows:
        key = (row["username"], get_folder_path(row["virtual_path"]))
        group = latest_groups.get(key)

        if group is not None and (group[-1]["finished_at"] or 0) - (row["finished_at"] or 0) <= MAX_SECONDS_APART:
            group.append(row)
            continue

        group = latest_groups[key] = [row]
        groups.append(group)

    return groups


def get_group_title(virtual_path, is_own_file):
    """"Artist — Album", as in Transfers. is_own_file: the path starts with the name of a shared folder, which is never
    an artist."""

    folder_path = get_folder_path(virtual_path)

    if is_own_file:
        folder_path = folder_path.partition("\\")[2] or folder_path

    return join_album_title(*split_album_folder(folder_path))
