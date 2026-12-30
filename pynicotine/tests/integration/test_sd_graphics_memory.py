# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import subprocess
import sys

from unittest import skipUnless
from unittest import TestCase

from pynicotine.gtkgui import WINDOWS_DISABLED_GRAPHICS

PROGRAM = """
import ctypes, gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

print("display", Gtk.init_check())
window = Gtk.Window(child=Gtk.Label(label="Digsikah"))
frames = []
window.add_tick_callback(lambda *_args: frames.append(1) or True)
window.present()
loop = GLib.MainLoop()
GLib.timeout_add(1500, loop.quit)
loop.run()
print("renderer", type(window.get_renderer()).__name__)
print("painted", len(frames) > 1)
print("device", bool(ctypes.windll.kernel32.GetModuleHandleW("D3D12Core.dll")))
"""


@skipUnless(sys.platform == "win32", "It's for Windows")
class GraphicsMemoryTest(TestCase):

    def test_no_devices(self):
        """Windows are painted without opening the graphics card, whose driver can reserve gigabytes of memory."""

        environment = {**os.environ, "GDK_DISABLE": WINDOWS_DISABLED_GRAPHICS, "GSK_RENDERER": "cairo"}
        result = subprocess.run(
            [sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=60, check=False, env=environment)

        self.assertEqual(
            result.stdout.split(),
            ["display", "True", "renderer", "CairoRenderer", "painted", "True", "device", "False"], result.stderr)
