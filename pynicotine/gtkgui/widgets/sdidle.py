# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""GLib.idle_add() for what somebody is waiting for.

What is left for when there's nothing to draw may never run: while something moves all the time (the grey bars of
"Searching…", a ring), a large or slow screen always has another frame to draw first. It happened on Windows with the
results of Search. This one waits for the same moment, but not for ever."""

from gi.repository import GLib

CHECK_INTERVAL = 40  # ms
MAX_CHECKS = 3       # After a long task there's time for a frame between two of them, so sizes are up to date


def idle_add(callback, *args):
    """Runs callback(*args) when there's nothing to draw, or soon if there always is. The id is for GLib.source_remove,
    as with GLib.idle_add()."""

    num_checks = 0
    source_id = GLib.idle_add(callback, *args)

    def check():

        nonlocal num_checks
        source = GLib.MainContext.default().find_source_by_id(source_id)

        if source is None or source.is_destroyed():
            # It has run, or it isn't wanted any more
            return GLib.SOURCE_REMOVE

        num_checks += 1

        if num_checks < MAX_CHECKS:
            return GLib.SOURCE_CONTINUE

        # The source stays while it runs, so that the callback can remove it
        if callback(*args):
            return GLib.SOURCE_CONTINUE

        source = GLib.MainContext.default().find_source_by_id(source_id)

        if source is not None and not source.is_destroyed():
            GLib.source_remove(source_id)

        return GLib.SOURCE_REMOVE

    GLib.timeout_add(CHECK_INTERVAL, check)
    return source_id
