# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import subprocess
import sys

from unittest import TestCase
from unittest import skipUnless

PROBE = r"""
import ctypes, os, sys, time
os.environ["GDK_DISABLE"] = sys.argv[1]
os.environ["GSK_RENDERER"] = "cairo"

class Counters(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
        (name, ctypes.c_size_t) for name in ("peak_set", "set", "a", "b", "c", "d", "pagefile", "peak_pagefile")]

def say(text):
    counters = Counters(size=ctypes.sizeof(Counters))
    get = ctypes.windll.psapi.GetProcessMemoryInfo
    get.argtypes = ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32
    get(ctypes.c_void_p(-1), ctypes.byref(counters), counters.size)
    has = ctypes.windll.kernel32.GetModuleHandleW
    modules = [name for name in ("d3d10warp.dll", "D3D12Core.dll", "d3d11.dll", "d3d12.dll") if has(name)]
    print("PROBE", sys.argv[1], text, counters.pagefile >> 20, "MB", counters.set >> 20, "MB", modules, flush=True)

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib
say("imported")
print("PROBE init", Gtk.init_check())
say("display open")
window = Gtk.Window(child=Gtk.Label(label="hello"), default_width=1000, default_height=700)
window.present()
frames = []
window.add_tick_callback(lambda *_args: frames.append(1) or True)
loop = GLib.MainLoop()
GLib.timeout_add(3000, loop.quit)
loop.run()
say(f"window {type(window.get_renderer()).__name__} {window.get_width()} {len(frames)} frames")
"""


@skipUnless(sys.platform == "win32", "It's for Windows")
class PlayerMemoryTest(TestCase):

    def test_probe(self):
        for disabled in ("gl,vulkan", "gl,vulkan,d3d12", "gl,vulkan,d3d11,d3d12"):
            result = subprocess.run([sys.executable, "-c", PROBE, disabled], capture_output=True, text=True,
                                    timeout=60, check=False, env=dict(os.environ))
            print(result.stdout, result.stderr[-1500:], file=sys.stderr, flush=True)
