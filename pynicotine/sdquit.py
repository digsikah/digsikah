# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""digsikah --quit: ask the Digsikah that is already open to quit, exactly as "Quit Digsikah" in the menu of the tray
does (it asks first if somebody is downloading from you). Nothing opens if there's none. The taskbar uses it."""

import os
import sys
import threading

import pynicotine

ARGUMENT = "--quit"
LONGEST_WAIT = 15  # seconds


def _let_it_come_to_the_front():
    """The question has to be seen over the other windows, and Windows only lets the program you clicked allow it."""

    if sys.platform != "win32":
        return

    try:
        import ctypes  # pylint: disable=import-outside-toplevel
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY

    except Exception:
        pass


def quit_running():
    """Returns whether a Digsikah was open and got the order."""

    if getattr(sys, "frozen", False):
        os.environ["GI_TYPELIB_PATH"] = os.path.join(os.path.dirname(sys.executable), "lib", "typelibs")

    from gi.repository import Gio   # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel

    application_id = pynicotine.__application_id__
    _let_it_come_to_the_front()

    # Finding the open one can wait forever if Windows' session is odd: never stay behind, unseen
    give_up = threading.Timer(LONGEST_WAIT, os._exit, args=(1,))
    give_up.daemon = True
    give_up.start()

    try:
        connection = Gio.bus_get_sync(Gio.BusType.SESSION)
        connection.call_sync(
            application_id, "/" + application_id.replace(".", "/"), "org.gtk.Actions", "Activate",
            GLib.Variant("(sava{sv})", ("quit", [], {})), None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None
        )

    except GLib.Error:
        # None open
        return False

    finally:
        give_up.cancel()

    return True
