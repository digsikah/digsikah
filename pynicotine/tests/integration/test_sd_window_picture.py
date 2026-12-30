# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The window in small of the taskbar: whole, with its shape, and without skipping pixels."""

import sys
import time

from unittest import skipUnless
from unittest import TestCase

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import GdkPixbuf  # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import GLib       # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import Gtk        # noqa: E402  # pylint: disable=wrong-import-position


class WindowPictureTest(TestCase):

    def setUp(self):

        if not Gtk.init_check():
            self.skipTest("No display")

    def show_window(self):

        window = Gtk.Window(default_width=600, default_height=400, child=Gtk.Label(label="Digsikah"))
        self.addCleanup(window.destroy)
        window.present()
        self.wait()
        return window

    def wait(self):

        end_time = time.monotonic() + 0.5

        while time.monotonic() < end_time:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.005)

    def test_no_pixel_is_skipped(self):

        from pynicotine.gtkgui.sdwindowpicture import make_smaller  # pylint: disable=import-outside-toplevel

        # One white line of every eight: skipping, a pixel would be white or black
        size = 400
        data = b"".join((b"\xff\xff\xff\xff" if row % 8 == 0 else b"\x00\x00\x00\xff") * size for row in range(size))
        picture = GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, True, 8, size, size, size * 4)
        pixels = make_smaller(picture, 50, 90)

        self.assertEqual((pixels.get_width(), pixels.get_height()), (50, 50))
        middle = pixels.read_pixel_bytes().get_data()[25 * pixels.get_rowstride() + 25 * 4]
        self.assertGreater(middle, 10)
        self.assertLess(middle, 60)

    def test_pale_letters_get_their_contrast_back(self):

        from pynicotine.gtkgui.sdwindowpicture import sharpen  # pylint: disable=import-outside-toplevel

        # A pale column over a dark background
        data = b"".join(b"\x78\x78\x78\xff" if x == 4 else b"\x20\x20\x20\xff" for _y in range(6) for x in range(9))
        picture = sharpen(GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, True, 8, 9, 6, 36))
        data = picture.read_pixel_bytes().get_data()
        self.assertGreater(data[36 * 3 + 4 * 4], 0x90)
        self.assertEqual(data[36 * 3 + 4 * 7], 0x20)  # Where it's flat, the same as before
        self.assertEqual(set(data[3::4]), {255})

    def test_the_window_is_whole_and_opaque(self):

        from pynicotine.gtkgui.sdwindowpicture import draw_window  # pylint: disable=import-outside-toplevel

        window = self.show_window()
        picture = draw_window(window)
        self.assertEqual((picture.get_width(), picture.get_height()), (window.get_width(), window.get_height()))
        data = picture.read_pixel_bytes().get_data()
        self.assertEqual(set(data[3::4]), {255})
        self.assertGreater(len(set(data[0::4])), 3)  # The text is there

    @skipUnless(sys.platform == "win32", "Only Windows has it")
    def test_windows_takes_it(self):

        from pynicotine.gtkgui.sdwindowpicture import create_window_picture  # pylint: disable=import-outside-toplevel

        picture = create_window_picture(self.show_window())
        self.assertIsNotNone(picture)

        # They raise an error if Windows refuses them, as it does with a small one that is larger than it asked for
        picture.send_small(120, 80)

    @skipUnless(sys.platform == "win32", "Only Windows has it")
    def test_minimized_it_is_not_empty(self):

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine.gtkgui.sdwindowpicture import create_window_picture
        from pynicotine.gtkgui.sdwindowpicture import draw_window

        window = self.show_window()
        picture = create_window_picture(window)
        window.minimize()
        self.wait()
        self.assertIsNotNone(picture._content)
        data = draw_window(window, content=picture._content).read_pixel_bytes().get_data()
        self.assertGreater(len(set(data[0::4])), 3)

        window.unminimize()
        self.wait()
        self.assertIsNone(picture._content)
