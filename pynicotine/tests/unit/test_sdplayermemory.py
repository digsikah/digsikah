# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys
import time

from unittest import TestCase
from unittest import skipUnless

FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")


def get_big_blocks():
    """Sizes of the pieces of memory of 16 MB or more that this process has asked Windows for."""

    import ctypes  # pylint: disable=import-outside-toplevel

    class Region(ctypes.Structure):
        _fields_ = [("base", ctypes.c_uint64), ("allocation", ctypes.c_uint64), ("protection", ctypes.c_uint32),
                    ("partition", ctypes.c_uint32), ("size", ctypes.c_uint64), ("state", ctypes.c_uint32),
                    ("protect", ctypes.c_uint32), ("kind", ctypes.c_uint32), ("padding", ctypes.c_uint32)]

    query = ctypes.windll.kernel32.VirtualQuery
    query.argtypes = ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t
    query.restype = ctypes.c_size_t
    region, address, sizes = Region(), 0, []

    while query(address, ctypes.byref(region), ctypes.sizeof(region)):
        if region.state == 0x1000 and region.kind == 0x20000 and region.size >= 1 << 24:
            sizes.append(region.size)

        address = region.base + region.size

    return sizes


@skipUnless(sys.platform == "win32", "It's for Windows")
class PlayerMemoryTest(TestCase):

    def test_probe(self):

        from pynicotine import sdaudio, sdequalizer, sdwaveform  # pylint: disable=import-outside-toplevel

        def say(text):
            print("PROBE", text, get_big_blocks(), file=sys.stderr, flush=True)

        def attempt(text, function):
            try:
                function()
            except Exception as error:  # pylint: disable=broad-except
                text += f" ({error!r})"
            say(text)

        say("start")
        windows = sdequalizer.Windows()
        ctypes = windows.ctypes
        say("dlls")
        windows.ole32.CoInitializeEx(None, 0)
        attempt("MFStartup", lambda: windows.check(windows.mfplat.MFStartup(0x20070, 1)))
        engines = []

        def create():
            engine = ctypes.c_void_p()
            windows.check(windows.xaudio2.XAudio2Create(ctypes.byref(engine), 0, 1))
            engines.append(engine)

        def master():
            voice = ctypes.c_void_p()
            windows.call(engines[-1], 7, ctypes.byref(voice), ctypes.c_uint32(2), ctypes.c_uint32(48000),
                         ctypes.c_uint32(0), ctypes.c_wchar_p(None), None, ctypes.c_int(11))

        for _index in range(3):
            attempt("engine", create)
            attempt("master", master)

        def release():
            print("PROBE references", windows.call(engines.pop(), 2, result=ctypes.c_ulong), file=sys.stderr)

        for _index in range(3):
            attempt("engine released", release)

        time.sleep(2)
        say("later")

        def create_effect():
            effect = ctypes.c_void_p()
            windows.check(windows.xaudio2.CreateFX(ctypes.byref(windows.EQUALIZER), ctypes.byref(effect), None, 0))
            windows.release(effect)

        attempt("effect", create_effect)
        decoder = sdwaveform.WindowsDecoder()

        for name in ("tone.flac", "tone.mp3", "tone.m4a"):
            for _index in range(2):
                attempt("read " + name,
                        lambda name=name: decoder.read_levels(os.path.join(FOLDER_PATH, name), lambda: True))

        for name in ("tone.flac", "tone.mp3", "tone.flac"):
            song = sdequalizer.EqualizedPlayer()
            song.open(os.path.join(FOLDER_PATH, name))
            time.sleep(1)
            say(f"equalized {name} {song.get_state()}")
            song.close()
            time.sleep(1)
            say("closed")

        # pylint: disable=protected-access
        player = sdaudio._MediaFoundationPlayer()

        for name in ("tone.flac", "tone.mp3", "tone.flac"):
            player.open(os.path.join(FOLDER_PATH, name))
            time.sleep(1)
            say(f"usual {name} {player.get_state()}")

        player.close()
        time.sleep(1)
        say("closed")
