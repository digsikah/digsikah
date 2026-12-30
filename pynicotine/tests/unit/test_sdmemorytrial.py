# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import subprocess
import sys

from unittest import TestCase

from pynicotine.tests.unit.test_sdmemory import PROGRAM

TRIAL = PROGRAM.split("numbers =", maxsplit=1)[0] + """
import gc, os
way, pattern = sys.argv[1:3]
numbers = random.Random(1)

if sys.platform == "win32":
    kernel32.GetProcessHeap.restype = ctypes.c_void_p
    kernel32.HeapCompact.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel32.HeapCompact.restype = ctypes.c_size_t


def give_back():
    if way == "optimize":
        sdmemory.give_back()
    elif way == "compact":
        kernel32.HeapCompact(kernel32.GetProcessHeap(), 0)
    else:
        kernel32.HeapCompact(kernel32.GetProcessHeap(), 0)
        sdmemory.give_back()


if pattern == "gtk":
    os.environ["GSK_RENDERER"] = "cairo"
    os.environ["GDK_DISABLE"] = "d3d11,d3d12"
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk
    Gtk.init_check()
    start = get_size()

    def turn(milliseconds):
        loop = GLib.MainLoop()
        GLib.timeout_add(milliseconds, loop.quit)
        loop.run()

    for _round in range(2):
        window = Gtk.Window(default_width=900, default_height=900)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        window.set_child(box)

        for index in range(4000):
            row = Gtk.Box()
            row.append(Gtk.Label(label=f"Row {index}"))
            row.append(Gtk.Button(label="Play"))
            box.append(row)

        window.present()
        turn(2500)
        full = get_size()
        window.destroy()
        del window, box, row
        gc.collect()
        turn(300)
else:
    start = get_size()
    small = pattern.startswith("small")
    keep = int(pattern.rsplit("-", 1)[1])
    sizes = (24, 48, 96, 200, 400, 900) if small else (48, 200, 900, 4000, 9000, 14000)
    blocks = []

    for _index in range(400000 if small else 60000):
        size = numbers.choice(sizes)
        block = library.malloc(size)
        library.memset(block, 1, size)
        blocks.append(block)

    full = get_size()

    for index, block in enumerate(blocks):
        if not keep or index % keep:
            library.free(block)

before = get_size()
start_time = time.perf_counter()
give_back()
duration = round((time.perf_counter() - start_time) * 1000)
print("start", start, "full", full, "before", before, "after", get_size(), "ms", duration)
"""


class TrialTest(TestCase):

    def test_trial(self):

        for pattern in ("small-0", "small-200", "small-20", "mixed-0", "mixed-20", "gtk"):
            for way in ("optimize", "compact", "both") if sys.platform == "win32" else ("optimize",):
                result = subprocess.run([sys.executable, "-c", TRIAL, way, pattern], capture_output=True, text=True,
                                        timeout=60, check=False)
                print("TRIAL", pattern, way, result.stdout.strip() or result.stderr[-600:], file=sys.stderr)
