# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Memory that nobody uses any more goes back to the system.

What you close is freed, but the system's allocator keeps some of it for the next time. It's asked to let it go, when
nothing moves, and only if something was done since the last time. Linux keeps a lot (a quarter of the memory of the
program, after going through a large collection and some searches); Windows, a few megabytes."""

import ctypes
import sys
import time

MIN_INTERVAL = 60       # seconds
MANY_BLOCKS = 5000      # of Python, more or fewer than the last time: something was opened or closed


class _HeapOptimizeResources(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("flags", ctypes.c_uint32)]


HEAP_OPTIMIZE_RESOURCES = 3  # of HeapSetInformation, since Windows 8.1


class _State:
    give_back = None
    next_time = 0
    num_blocks = 0


def _find_function():
    """What asks for it in this system, or something that does nothing."""

    try:
        if sys.platform == "win32":
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.HeapSetInformation.argtypes = (
                ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t)
            options = _HeapOptimizeResources(version=1, flags=0)
            return lambda: kernel32.HeapSetInformation(
                None, HEAP_OPTIMIZE_RESOURCES, ctypes.byref(options), ctypes.sizeof(options))

        trim = ctypes.CDLL(None).malloc_trim
        return lambda: trim(0)

    except (AttributeError, OSError):
        return lambda: 0


def give_back():
    """At once. Returns whether the system did it."""

    if _State.give_back is None:
        _State.give_back = _find_function()

    return bool(_State.give_back())


def give_back_if_needed():
    """From time to time, in the thread of the window. It costs nothing if the program was left alone."""

    current_time = time.monotonic()

    if current_time < _State.next_time:
        return False

    num_blocks = sys.getallocatedblocks()

    if abs(num_blocks - _State.num_blocks) < MANY_BLOCKS:
        return False

    _State.next_time = current_time + MIN_INTERVAL
    _State.num_blocks = num_blocks
    return give_back()
