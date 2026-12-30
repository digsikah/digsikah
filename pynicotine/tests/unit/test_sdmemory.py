# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import subprocess
import sys

from unittest import skipUnless
from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdmemory

# Many small blocks, most of them freed, and one here and there still in use. In MB: before, after, and the time
PROGRAM = """
import ctypes, random, sys, time
from pynicotine import sdmemory

if sys.platform == "win32":
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
            (name, ctypes.c_size_t) for name in ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak", "private")]

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.K32GetProcessMemoryInfo.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)

    def get_size():
        counters = Counters(cb=ctypes.sizeof(Counters))
        kernel32.K32GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        return counters.private >> 20

    library = ctypes.CDLL("ucrtbase")
else:
    def get_size():
        with open("/proc/self/smaps_rollup") as file_handle:
            return sum(int(line.split()[1]) for line in file_handle if line.startswith("Private")) >> 10

    library = ctypes.CDLL(None)

library.malloc.restype = ctypes.c_void_p
library.malloc.argtypes = (ctypes.c_size_t,)
library.free.argtypes = (ctypes.c_void_p,)
library.memset.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t)
numbers = random.Random(1)
blocks = []

for _index in range(60000):
    size = numbers.choice((48, 200, 900, 4000, 9000, 14000))
    block = library.malloc(size)
    library.memset(block, 1, size)
    blocks.append(block)

full = get_size()

for index, block in enumerate(blocks):
    if index % 200:
        library.free(block)

before = get_size()
start_time = time.perf_counter()
was_done = sdmemory.give_back()
duration = round((time.perf_counter() - start_time) * 1000)
print(full, before, get_size(), duration, int(was_done))
"""


class MemoryTest(TestCase):

    def setUp(self):
        sdmemory._State.next_time = sdmemory._State.num_blocks = 0

    tearDown = setUp

    @skipUnless(sys.platform in {"linux", "win32"}, "The other systems don't have it")
    def test_it_goes_back(self):

        result = subprocess.run(
            [sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60, check=False)
        print("full, before, after (MB), ms, done:", result.stdout.strip(), file=sys.stderr)
        full, before, after, _duration, was_done = map(int, result.stdout.split())

        self.assertTrue(was_done, result.stderr)
        self.assertGreater(full, 200)
        self.assertLessEqual(after, before)
        self.assertLess(after, full // 2)

    def test_only_after_doing_something(self):

        with (patch.object(sdmemory, "give_back", return_value=True) as give_back,
              patch.object(sdmemory.time, "monotonic") as monotonic,
              patch.object(sdmemory.sys, "getallocatedblocks") as get_blocks):
            monotonic.return_value = 1000
            get_blocks.return_value = 500000
            self.assertTrue(sdmemory.give_back_if_needed())

            # Left alone, never again
            monotonic.return_value = 9000
            get_blocks.return_value = 500100
            self.assertFalse(sdmemory.give_back_if_needed())

            # Something was closed
            get_blocks.return_value = 400000
            self.assertTrue(sdmemory.give_back_if_needed())

            # Not again so soon
            monotonic.return_value = 9030
            get_blocks.return_value = 600000
            self.assertFalse(sdmemory.give_back_if_needed())
            monotonic.return_value = 9061
            self.assertTrue(sdmemory.give_back_if_needed())
            self.assertEqual(give_back.call_count, 3)
