# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Windows animates the window when it goes to the taskbar and comes back, and it's left as it was."""

import sys
import time

from unittest import skipUnless
from unittest import TestCase
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import GLib  # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import Gtk   # noqa: E402  # pylint: disable=wrong-import-position

SC_MINIMIZE, SC_RESTORE, WM_SYSCOMMAND = 0xF020, 0xF120, 0x0112


@skipUnless(sys.platform == "win32", "Only Windows has it")
class MinimizeAnimationTest(TestCase):

    def setUp(self):

        if not Gtk.init_check():
            self.skipTest("No display")

        import ctypes                # pylint: disable=import-outside-toplevel
        from ctypes import wintypes  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import sdminimizeanimation  # pylint: disable=import-outside-toplevel

        self.module = sdminimizeanimation
        self.rect = wintypes.RECT()
        self.byref = ctypes.byref
        self.user32 = ctypes.WinDLL("user32")
        self.user32.GetWindowRect.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        self.user32.GetWindowLongW.argtypes = (ctypes.c_void_p, ctypes.c_int)
        self.user32.IsIconic.argtypes = (ctypes.c_void_p,)
        self.user32.PostMessageW.argtypes = (
            ctypes.c_void_p, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        self.window = Gtk.Window(default_width=600, default_height=400, titlebar=Gtk.HeaderBar())
        self.animation = sdminimizeanimation.create_minimize_animation(self.window)
        self.addCleanup(self.window.destroy)
        self.window.present()
        self.wait()
        self.handle = self.window.get_surface().get_handle()

    @staticmethod
    def wait():

        end_time = time.monotonic() + 0.7

        while time.monotonic() < end_time:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)

    def get_look(self):

        self.user32.GetWindowRect(self.handle, self.byref(self.rect))
        return ((self.rect.left, self.rect.top, self.rect.right, self.rect.bottom),
                self.user32.GetWindowLongW(self.handle, self.module.GWL_STYLE), self.window.is_maximized())

    def go(self, command):
        """As the taskbar does. Returns how many times it had a title bar for Windows to animate it."""

        with patch.object(self.animation, "_give_title_bar", wraps=self.animation._give_title_bar) as give, \
                patch.object(self.module, "animations_enabled", return_value=True):
            self.user32.PostMessageW(self.handle, WM_SYSCOMMAND, command, 0)
            self.wait()

        return give.call_count

    def test_it_is_left_as_it_was(self):

        self.assertIsNotNone(self.animation)

        for is_maximized in (False, True):
            if is_maximized:
                self.window.maximize()
                self.wait()

            look = self.get_look()
            self.assertEqual(look[2], is_maximized)

            for _ in range(2):
                with self.subTest(is_maximized=is_maximized):
                    self.assertEqual(self.go(SC_MINIMIZE), 1)
                    self.assertTrue(self.user32.IsIconic(self.handle))
                    self.assertEqual(self.go(SC_RESTORE), 1)
                    self.assertEqual(self.get_look(), look)
                    self.assertEqual(self.animation._given, 0)

    def test_nothing_when_it_goes_to_the_tray(self):

        self.go(SC_MINIMIZE)
        self.animation.is_paused = True
        self.assertEqual(self.go(SC_RESTORE), 0)
