# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger (D-613): the Windows Music folder, to suggest it in the welcome wizard.

It is never shared by itself: the wizard shows a button «Add Music (N files)» that you press. It is
only suggested if it has music on this disk. Files that OneDrive keeps only in the cloud don't count
(reading them to share them would download them all), and a folder with only those isn't suggested.
"""

import os
import sys

from pynicotine.sdsources import AUDIO_EXTENSIONS

MAX_ENTRIES_LOOKED_AT = 200000

# Files that are a placeholder of a file in the cloud (OneDrive «Files On-Demand»)
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
CLOUD_ATTRIBUTES = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS


def get_music_folder():
    """The Music folder of Windows (it follows a move to another disk or to OneDrive), or ~/Music."""

    if sys.platform == "win32":
        try:
            import ctypes  # pylint: disable=import-outside-toplevel
            import uuid  # pylint: disable=import-outside-toplevel

            music_folder_id = uuid.UUID("{4BD8D571-6D19-48D3-BE97-422220080E43}")  # FOLDERID_Music
            folder_id = (ctypes.c_byte * 16).from_buffer_copy(music_folder_id.bytes_le)
            path_pointer = ctypes.c_wchar_p()
            shell32 = ctypes.windll.shell32
            ole32 = ctypes.windll.ole32

            if shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path_pointer)) == 0:
                folder_path = path_pointer.value
                ole32.CoTaskMemFree(path_pointer)
                return folder_path

        except (ImportError, OSError, AttributeError, ValueError):
            pass

    return os.path.join(os.path.expanduser("~"), "Music")


def is_cloud_only(entry):

    attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attributes & CLOUD_ATTRIBUTES)


def count_local_music(folder_path):
    """Audio files under folder_path that are really on this disk. Stops at MAX_ENTRIES_LOOKED_AT."""

    num_music = num_entries = 0
    pending = [folder_path]

    while pending and num_entries < MAX_ENTRIES_LOOKED_AT:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    num_entries += 1

                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(entry.path)
                            continue

                        extension = os.path.splitext(entry.name)[1][1:].lower()

                        if extension in AUDIO_EXTENSIONS and not is_cloud_only(entry):
                            num_music += 1

                    except OSError:
                        continue

        except OSError:
            continue

    return num_music


def _normalize(folder_path):
    return os.path.normcase(os.path.normpath(os.path.expandvars(folder_path)))


def is_already_shared(folder_path, shared_paths):
    """True if the folder, a folder that contains it or one inside it is already shared."""

    folder_path = _normalize(folder_path)

    for shared_path in shared_paths:
        shared_path = _normalize(shared_path)

        if folder_path == shared_path:
            return True

        try:
            common = os.path.commonpath([folder_path, shared_path])

        except ValueError:
            # Different disks
            continue

        if common in (folder_path, shared_path):
            return True

    return False


def find_suggestion(shared_paths):
    """(folder path, local music files) to suggest, or None."""

    folder_path = get_music_folder()

    if not folder_path or not os.path.isdir(folder_path) or is_already_shared(folder_path, shared_paths):
        return None

    num_music = count_local_music(folder_path)

    if num_music <= 0:
        return None

    return folder_path, num_music
