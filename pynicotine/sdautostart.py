# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: start with Windows, as other Windows programs do, with a value in the current user's "Run"
key (no administrator needed). Only in the Windows program; elsewhere the option isn't offered."""

import sys

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Digsikah"


def is_available():
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def get_command():
    return f'"{sys.executable}"'


def is_enabled():

    if not is_available():
        return False

    import winreg  # pylint: disable=import-outside-toplevel,import-error

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
            value, _value_type = winreg.QueryValueEx(key, VALUE_NAME)

    except OSError:
        return False

    return bool(value)


def set_enabled(enabled):
    """Returns whether Windows let us."""

    if not is_available():
        return False

    import winreg  # pylint: disable=import-outside-toplevel,import-error

    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, get_command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass

    except OSError as error:
        from pynicotine.logfacility import log  # pylint: disable=import-outside-toplevel
        from pynicotine.notifications import show_note  # pylint: disable=import-outside-toplevel
        log.add(_("Cannot change starting with Windows: %s"), error)
        show_note(_("Windows didn't allow it. Try in Windows Settings › Apps › Startup"), is_error=True)
        return False

    return True
