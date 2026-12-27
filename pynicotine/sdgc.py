# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Python stops every thread while it looks for objects nobody uses. While a list with a million files is read or
compared, that happens again and again over objects that are all in use, and the window doesn't answer meanwhile."""

import gc
import threading

from contextlib import contextmanager


class _State:
    lock = threading.Lock()
    num_pauses = 0
    was_enabled = False


@contextmanager
def pause_garbage_collection():
    """Several threads can have it paused at once: it goes on when the last one finishes."""

    with _State.lock:
        if not _State.num_pauses:
            _State.was_enabled = gc.isenabled()
            gc.disable()

        _State.num_pauses += 1

    try:
        yield

    finally:
        with _State.lock:
            _State.num_pauses -= 1

            if not _State.num_pauses and _State.was_enabled:
                # What was read meanwhile is in use: straight to the oldest objects, which are looked at much less
                # often. Otherwise all of it was looked at right now, and that's another second without an answer
                gc.freeze()
                gc.unfreeze()
                gc.enable()
