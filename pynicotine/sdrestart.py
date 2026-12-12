# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Close Souldigger and open it again, e.g. after changing the language (D-389). The new copy starts
once the old one has saved everything (transfers, settings) and is gone."""

import subprocess
import sys

_state = {"requested": False}


def request():
    _state["requested"] = True


def is_requested():
    return _state["requested"]


def get_command():
    """The same program with the same arguments: the .exe when frozen, Python and the script otherwise."""

    if getattr(sys, "frozen", False):
        return [sys.executable, *sys.argv[1:]]

    return [sys.executable, *sys.argv]


def relaunch():

    if not is_requested():
        return False

    _state["requested"] = False
    creation_flags = 0

    if sys.platform == "win32":
        creation_flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP

    try:
        # pylint: disable=consider-using-with
        subprocess.Popen(get_command(), close_fds=True, creationflags=creation_flags)

    except OSError as error:
        print(f"Cannot restart Souldigger: {error}")
        return False

    return True
