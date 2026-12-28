# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The window goes before the long threads (see sdgc): they are told each time it starts and finishes doing something,
from opening a folder to painting a frame."""

from gi.repository import GLib

from pynicotine.sdgc import set_window_busy

FIRST = -1000  # before any other source, or GLib wouldn't always ask this one


class _WindowTurns(GLib.Source):
    """It never has anything to run. GLib asks its sources before it waits for something to happen, and after."""

    def prepare(self):
        set_window_busy(False)
        return False, -1

    def check(self):
        set_window_busy(True)
        return False

    def dispatch(self, _callback, _args):
        return GLib.SOURCE_CONTINUE


class _State:
    source = None


def install():

    _State.source = _WindowTurns()
    _State.source.set_priority(FIRST)
    _State.source.attach(GLib.MainContext.default())


def uninstall():
    """Nobody would tell the threads any more."""

    if _State.source is not None:
        _State.source.destroy()
        _State.source = None

    set_window_busy(False)
