# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Long lists, read or compared in a thread, without stopping the window.

Python stops every thread while it looks for objects nobody uses. With a million files, that happens again and again
over objects that are all in use, and each time takes seconds: they are left out for as long as they are kept.

And only one thread runs at a time: the window, which gives up its turn each time it calls GTK, waited 5 ms (15 on
Windows) to get it back from the thread that was reading. Opening a folder calls GTK thousands of times. So these
threads take short turns, and stop at let_others_go() while the window is doing something, or another thread has
something that somebody is waiting for."""

import gc
import sys
import threading
import time

from contextlib import contextmanager


MANY_BLOCKS = 4000000       # of memory: about half a million files
MANY_NEW_BLOCKS = 20000     # one or two MB
MAX_WAIT = 10               # seconds: whatever happens, a thread goes on
MAX_WINDOW_TIME = 0.25
SHORT_TURN = 0.0005         # seconds. Under 1 ms Windows doesn't wait for its clock, which goes by 15 ms


class _State:
    lock = threading.Lock()
    num_pauses = 0
    was_enabled = False
    is_only_here = False    # see collect_only_here()
    turn = None             # the usual one, while there are pauses
    is_frozen = False
    num_blocks = 0          # after the last time that everything was looked at
    window_is_free = threading.Event()
    nobody_waits = threading.Event()
    urgent_threads = set()
    next_wait = 0


_State.window_is_free.set()
_State.nobody_waits.set()


def let_others_go():
    """For the loops of a long thread, once in each folder. It costs next to nothing when nobody is waiting."""

    if _State.window_is_free.is_set() and _State.nobody_waits.is_set():
        return

    thread_id = threading.get_ident()

    if thread_id == threading.main_thread().ident:
        # The same functions, with a short list
        return

    if thread_id not in _State.urgent_threads:
        _State.nobody_waits.wait(MAX_WAIT)

    start_time = time.monotonic()

    if start_time >= _State.next_wait and not _State.window_is_free.is_set():
        _State.window_is_free.wait(MAX_WINDOW_TIME)
        # A window that never rests, in a slow computer, shares the time in halves
        end_time = time.monotonic()
        _State.next_wait = end_time + (end_time - start_time)


def set_window_busy(is_busy):
    """Whether the window is doing something at this moment, or waiting for you (see sdturns)."""

    if is_busy:
        _State.window_is_free.clear()
    else:
        _State.window_is_free.set()


@contextmanager
def go_first():
    """In a thread, for what is about to be on the screen: the other long threads stop meanwhile."""

    thread_id = threading.get_ident()

    with _State.lock:
        _State.urgent_threads.add(thread_id)
        _State.nobody_waits.clear()

    try:
        yield

    finally:
        with _State.lock:
            _State.urgent_threads.discard(thread_id)

            if not _State.urgent_threads:
                _State.nobody_waits.set()


def _on_collected(phase, info):
    """Once the long lists are gone, everything is looked at again."""

    if phase == "stop" and info["generation"] and _State.is_frozen and sys.getallocatedblocks() < MANY_BLOCKS:
        _State.is_frozen = False
        gc.callbacks.remove(_on_collected)
        gc.unfreeze()


@contextmanager
def pause_garbage_collection():
    """Several threads can have it paused at once: it goes on when the last one finishes."""

    with _State.lock:
        if not _State.num_pauses:
            _State.was_enabled = gc.isenabled()
            _State.turn = sys.getswitchinterval()
            sys.setswitchinterval(min(_State.turn, SHORT_TURN))
            gc.disable()

        _State.num_pauses += 1

    try:
        yield

    finally:
        with _State.lock:
            _State.num_pauses -= 1

            if not _State.num_pauses:
                sys.setswitchinterval(_State.turn)

                if _State.was_enabled or _State.is_only_here:
                    _keep_apart()

                if _State.was_enabled:
                    gc.enable()


def _keep_apart():
    """What was read meanwhile is in use: with a long list, it isn't looked at until it's gone. Otherwise, straight to
    the oldest objects, which are looked at much less often."""

    gc.freeze()

    if sys.getallocatedblocks() < MANY_BLOCKS:
        if not _State.is_frozen:
            gc.unfreeze()

    elif not _State.is_frozen:
        _State.is_frozen = True
        gc.callbacks.append(_on_collected)


def collect_only_here():
    """From the thread of the window, which calls collect_what_is_left() from time to time.

    Python collects in the thread that happens to ask for memory. In a program with network and readers, that's seldom
    the window's: the pages you had closed were taken apart in another thread while GTK was drawing, which doesn't
    expect it, and once in many hours the program closed without a word."""

    with _State.lock:
        _State.is_only_here = True
        _State.was_enabled = False  # a list that is being read at this moment doesn't bring it back when it finishes
        gc.disable()


def collect_what_is_left():
    """When nothing moves, and nothing if the program was left alone. It takes less than a tenth of a second."""

    if _State.num_pauses or not (gc.isenabled() or _State.is_only_here):
        return

    num_blocks = sys.getallocatedblocks()
    _State.num_blocks = min(_State.num_blocks, num_blocks)

    is_long_list_gone = _State.is_frozen and num_blocks < MANY_BLOCKS

    if is_long_list_gone or num_blocks - _State.num_blocks > max(MANY_NEW_BLOCKS, _State.num_blocks // 20):
        gc.collect()
        _State.num_blocks = sys.getallocatedblocks()
