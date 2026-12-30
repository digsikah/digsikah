# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah in the Start menu, for the portable version (the installer adds its own entry). Windows takes from there
the name and the icon of the program that is playing, beside the volume: without an entry, it says "Unknown app".

It's added once. If the user deletes it, it doesn't come back; if the folder moves, it follows."""

import os
import sys

from pynicotine import __application_name__
from pynicotine.config import config
from pynicotine.logfacility import log

FOLDER_PROGRAMS = "a77f5d77-2e2b-44c3-a6a2-aba601054a51"         # of this user
FOLDER_COMMON_PROGRAMS = "0139d44e-6afe-49f2-8690-3dafcae6ffb8"  # of everyone
IID_PERSIST_FILE = "0000010b-0000-0000-c000-000000000046"

# Places in the table of functions of each interface (shobjidl_core.h, objidl.h)
LINK_GET_PATH, FILE_LOAD, FILE_SAVE = 3, 5, 6
MAX_PATH_LETTERS = 1024


def is_available():
    """Only the portable version."""

    return (sys.platform == "win32" and bool(getattr(sys, "frozen", False))
            and os.path.isdir(os.path.join(os.path.dirname(sys.executable), "portable")))


def get_link_path(folder_id=FOLDER_PROGRAMS):

    import ctypes  # pylint: disable=import-outside-toplevel
    from uuid import UUID  # pylint: disable=import-outside-toplevel

    path = ctypes.c_void_p()
    get_folder = ctypes.WinDLL("shell32").SHGetKnownFolderPath
    get_folder.argtypes = (ctypes.c_char_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    get_folder.restype = ctypes.c_long
    free = ctypes.WinDLL("ole32").CoTaskMemFree
    free.argtypes, free.restype = (ctypes.c_void_p,), None

    try:
        if get_folder(UUID(folder_id).bytes_le, 0, None, ctypes.byref(path)) < 0:
            raise OSError("no Start menu folder")

        return os.path.join(ctypes.wstring_at(path.value), f"{__application_name__}.lnk")

    finally:
        free(path)


def read_target(link_path):
    """The program that an entry opens."""

    from pynicotine import sdjumplist  # pylint: disable=import-outside-toplevel

    com = sdjumplist.Com()
    ctypes = com.ctypes

    try:
        link = com.create(sdjumplist.CLSID_SHELL_LINK, sdjumplist.IID_SHELL_LINK)
        file = com.get_object(link, sdjumplist.QUERY_INTERFACE, IID_PERSIST_FILE)
        com.call(file, FILE_LOAD, link_path, 0, argtypes=(ctypes.c_wchar_p, ctypes.c_ulong))
        target = ctypes.create_unicode_buffer(MAX_PATH_LETTERS)
        com.call(link, LINK_GET_PATH, target, MAX_PATH_LETTERS, None, 0,
                 argtypes=(ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong))
        return target.value

    finally:
        com.release()


def write_link(link_path, program):

    from pynicotine import sdjumplist  # pylint: disable=import-outside-toplevel

    com = sdjumplist.Com()
    ctypes = com.ctypes

    try:
        link = sdjumplist.create_link(com, __application_name__, program, "", program)
        file = com.get_object(link, sdjumplist.QUERY_INTERFACE, IID_PERSIST_FILE)
        com.call(file, FILE_SAVE, link_path, 1, argtypes=(ctypes.c_wchar_p, ctypes.c_int))

    finally:
        com.release()


def _is_same_file(path, other_path):
    return os.path.normcase(os.path.normpath(path)) == os.path.normcase(os.path.normpath(other_path))


def update():
    """Adds the entry the first time, and later keeps it pointing here."""

    if not is_available():
        return

    options = config.sections["souldigger"]

    try:
        link_path = get_link_path()
        is_ours = options["start_menu_added"]

        if not os.path.exists(link_path):
            if is_ours or os.path.exists(get_link_path(FOLDER_COMMON_PROGRAMS)):
                # The user deleted it, or there is one for everyone from the installer
                return

        elif not is_ours or _is_same_file(read_target(link_path), sys.executable):
            # The one of an installed Digsikah stays as it is
            return

        write_link(link_path, sys.executable)
        options["start_menu_added"] = True

    except OSError as error:
        log.add_debug("Cannot add Digsikah to the Start menu: %s", error)
