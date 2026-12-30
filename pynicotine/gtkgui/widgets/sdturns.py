# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The window goes before the long threads (see sdgc): they are told each time it starts and finishes doing something,
from opening a folder to painting a frame."""

from gi.repository import GLib

from pynicotine.gtkgui.widgets.sdmotion import when_still
from pynicotine.sdgc import collect_only_here
from pynicotine.sdgc import collect_what_is_left
from pynicotine.sdgc import set_window_busy
from pynicotine.sdmemory import give_back_if_needed

FIRST = -1000  # before any other source, or GLib wouldn't always ask this one
COLLECT_INTERVAL = 10  # seconds: in small pieces, or it would be noticed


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
    collect_id = None


def _tidy_up():
    collect_what_is_left()
    give_back_if_needed()


def _on_collect():
    when_still(_tidy_up)
    return GLib.SOURCE_CONTINUE


def install():

    _State.source = _WindowTurns()
    _State.source.set_priority(FIRST)
    _State.source.attach(GLib.MainContext.default())
    collect_only_here()
    # Lower, it would wait for lists that fill themselves little by little, and nobody else collects
    _State.collect_id = GLib.timeout_add_seconds(COLLECT_INTERVAL, _on_collect, priority=GLib.PRIORITY_DEFAULT_IDLE)


def uninstall():
    """Nobody would tell the threads any more."""

    if _State.source is not None:
        _State.source.destroy()
        _State.source = None

    if _State.collect_id is not None:
        GLib.source_remove(_State.collect_id)
        _State.collect_id = None

    set_window_busy(False)
