# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Temporary: where Windows goes in each format, by what is left to the end."""

import os
import sys
import time
from unittest import TestCase
from unittest import skipUnless

from pynicotine import sdequalizer


@skipUnless(sys.platform == "win32", "It's for Windows")
class MeasureTest(TestCase):

    def test_measure(self):

        # pylint: disable=protected-access
        windows = sdequalizer.Windows()
        windows.ole32.CoInitializeEx(None, 0)
        windows.check(windows.mfplat.MFStartup(0x20070, 1))
        folder = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer", "measure")
        lines = []

        for name in sorted(os.listdir(folder)):
            if name.endswith(".license"):
                continue

            song = sdequalizer.SongFile(windows, os.path.join(folder, name))
            song.open()

            def read_all(song=song):
                first, size = None, 0
                while not song.is_read:
                    seconds, data = song._read_data()
                    if data:
                        first = seconds if first is None else first
                        size += len(data)
                return first, size / song._format.block / song._format.rate

            start = time.monotonic()
            _first, whole = read_all()
            spent = time.monotonic() - start
            lines.append(f"MEASURE {name} whole={whole:.3f} duration={song.duration} silence={song._silence} "
                         f"decoded in {spent:.3f}")

            for asked in (8.5, 16.5, 27.5, 38.5, 43.0, 3.3):
                value = windows.PropVariant(vt=20, value=int(asked * 1e7))
                windows.call(song._reader, 8, windows.ctypes.byref(windows.NO_GUID), windows.ctypes.byref(value))
                song._is_read = False
                first, left = read_all()
                lines.append(f"MEASURE    asked={asked} says={first} is={whole - left:.3f}")

            song.close()

        print("\n" + "\n".join(lines), flush=True)
