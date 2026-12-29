# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re

from unittest import TestCase
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")

# pylint: disable=wrong-import-position
from gi.repository import Gdk                                   # noqa: E402

from pynicotine.gtkgui.application import GTK_GUI_FOLDER_PATH   # noqa: E402
from pynicotine.gtkgui.widgets import theme                     # noqa: E402

# What the hand over a link measures in Windows 11 (aero_link.cur), for each size of the pointer
WINDOWS_HANDS = ((32, 17, 23), (48, 25, 32), (64, 34, 46))


class GrabCursorTest(TestCase):

    def setUp(self):
        theme.get_grab_cursor.cache_clear()
        self.addCleanup(theme.get_grab_cursor.cache_clear)

    def _get_cursor(self, cursor_size, is_grabbing):

        theme.get_grab_cursor.cache_clear()

        with (patch.object(theme.sys, "platform", "win32"),
              patch.object(theme, "_get_windows_cursor_size", return_value=cursor_size)):
            return theme.get_grab_cursor(is_grabbing=is_grabbing)

    @staticmethod
    def _measure(texture):
        """Width and height of what is seen, without the faint edge."""

        width, height = texture.get_width(), texture.get_height()
        downloader = Gdk.TextureDownloader.new(texture)
        downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
        data, stride = downloader.download_bytes()
        pixels = data.get_data()
        seen = [(x, y) for y in range(height) for x in range(width) if pixels[y * stride + x * 4 + 3] > 200]
        columns, rows = [x for x, _y in seen], [y for _x, y in seen]

        return max(columns) - min(columns) + 1, max(rows) - min(rows) + 1

    def test_as_large_as_the_hand_of_windows(self):

        for size, width, height in WINDOWS_HANDS:
            with self.subTest(size=size):
                open_width, open_height = self._measure(self._get_cursor(size, False).get_texture())
                closed_width, closed_height = self._measure(self._get_cursor(size, True).get_texture())

                self.assertLessEqual(abs(open_width - width), 2)
                self.assertLessEqual(abs(open_height - height), 1)
                self.assertLessEqual(closed_width, open_width)
                self.assertLess(closed_height, open_height)

    def test_nearest_size_and_same_point(self):

        for cursor_size, expected in ((0, 32), (32, 32), (40, 32), (48, 48), (64, 64), (128, 64)):
            hands = [self._get_cursor(cursor_size, is_grabbing) for is_grabbing in (False, True)]

            for hand in hands:
                self.assertEqual(hand.get_texture().get_width(), expected)
                self.assertEqual(hand.get_fallback().get_name(), "move")

            self.assertEqual(*[(hand.get_hotspot_x(), hand.get_hotspot_y()) for hand in hands])

    def test_missing_picture(self):

        with patch.object(theme, "GTK_GUI_FOLDER_PATH", "/nowhere"):
            self.assertEqual(self._get_cursor(32, False).get_name(), "move")

    def test_nobody_asks_for_the_hands_by_name(self):
        """GTK doesn't know them on Windows."""

        for folder_path, _folders, files in os.walk(GTK_GUI_FOLDER_PATH):
            for name in files:
                if not name.endswith(".py"):
                    continue

                with open(os.path.join(folder_path, name), encoding="utf-8") as file_handle:
                    self.assertIsNone(re.search(r"cursor\w*\(\s*(name=)?[\"']grab", file_handle.read()), name)
