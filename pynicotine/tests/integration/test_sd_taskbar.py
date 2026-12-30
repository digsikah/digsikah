# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The player in the taskbar of Windows: its picture and the state of its buttons."""

import sys

from unittest import skipUnless
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gdk   # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import GLib  # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import Gtk   # noqa: E402  # pylint: disable=wrong-import-position

WIDTH, HEIGHT = 250, 176


class TaskbarTest(TestCase):

    def setUp(self):

        if not Gtk.init_check():
            self.skipTest("No display")

        self.window = Gtk.Window()
        self.window.realize()
        self.addCleanup(self.window.destroy)

    def draw(self, title, artist, texture):

        from pynicotine.gtkgui import sdtaskbar  # pylint: disable=import-outside-toplevel

        data, stride = sdtaskbar.draw_picture(self.window, WIDTH, HEIGHT, title, artist, texture)
        self.assertEqual(len(data), stride * HEIGHT)
        return lambda x_pos, y_pos: data[y_pos * stride + x_pos * 4]

    def test_the_name_can_be_read_over_a_white_cover(self):

        white = Gdk.MemoryTexture.new(
            2, 2, Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED, GLib.Bytes.new(b"\xff" * 16), 8)
        get_blue = self.draw("Title", "Artist", white)

        # At the edge, where there are no letters: the cover at the top, and dark from where the title starts
        self.assertGreater(get_blue(2, 2), 250)
        self.assertLess(get_blue(2, round(72 * WIDTH / 156)), 118)
        self.assertLess(get_blue(2, HEIGHT - 1), 60)

    def test_without_a_cover_or_a_name(self):

        for title, artist in (("", ""), ("A very long title that doesn't fit in there", "Artist"), ("03", "")):
            with self.subTest(title=title):
                self.assertLess(self.draw(title, artist, None)(2, 2), 90)

    def test_buttons(self):

        from pynicotine.gtkgui import sdtaskbar  # pylint: disable=import-outside-toplevel

        player = sdtaskbar.TaskbarPlayer.__new__(sdtaskbar.TaskbarPlayer)
        hidden, disabled = sdtaskbar.THBF_HIDDEN, sdtaskbar.THBF_DISABLED

        for is_open, state, flags in (
            (True, (True, True, True, False), [0, 0, 0, 0]),
            (True, (False, False, None, False), [0, 0, disabled, disabled]),
            (True, (False, True, False, True), [0, disabled, 0, 0]),
            (False, (True, False, True, True), [hidden] * 4)
        ):
            with self.subTest(is_open=is_open, state=state):
                player.is_open, player.state = is_open, state
                self.assertEqual([button[3] for button in player.get_buttons()], flags)

    @skipUnless(sys.platform == "win32", "Only Windows has it")
    def test_windows_takes_it(self):

        # pylint: disable=import-outside-toplevel,no-name-in-module,unused-import

        # As the program does when it starts: without it, the window doesn't say its handle
        gi.require_version("GdkWin32", "4.0")
        from gi.repository import GdkWin32  # noqa: F401
        from pynicotine.config import config
        from pynicotine.gtkgui import sdtaskbar

        ui_config = patch.dict(config.sections["ui"], {"sd_accent": "turquesa"})
        ui_config.start()
        self.addCleanup(ui_config.stop)

        player = sdtaskbar.TaskbarPlayer(self.window, Mock())
        player.show("Title", "Artist", None, True, True, False, False)
        player.hide()
        player.destroy()
