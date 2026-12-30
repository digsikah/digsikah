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
        pixels = make_smaller(picture, 50, 90, is_dark=True)

        self.assertEqual((pixels.get_width(), pixels.get_height()), (50, 50))
        middle = pixels.read_pixel_bytes().get_data()[25 * pixels.get_rowstride() + 25 * 4]
        self.assertGreater(middle, 10)
        self.assertLess(middle, 130)

    def test_letters_are_not_left_pale(self):

        from pynicotine.gtkgui.sdwindowpicture import make_smaller  # pylint: disable=import-outside-toplevel

        # One column of letters of every four, over what is behind
        for is_dark, letters, behind, gain in ((True, 0xf0, 0x20, 1.3), (False, 0x20, 0xf7, 1.1)):
            with self.subTest(is_dark=is_dark):
                row = b"".join(bytes([letters if x < 40 and x % 4 == 0 else behind] * 3 + [255]) for x in range(80))
                picture = make_smaller(GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(row * 80), GdkPixbuf.Colorspace.RGB, True, 8, 80, 80, 320), 20, 20, is_dark)
                data, start = picture.read_pixel_bytes().get_data(), 10 * picture.get_rowstride()
                plain = behind + (letters - behind) / 4
                self.assertGreater(abs(data[start + 5 * 4] - behind), abs(plain - behind) * gain)
                self.assertAlmostEqual(data[start + 15 * 4], behind, delta=2)  # Where there are none, the same colour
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
