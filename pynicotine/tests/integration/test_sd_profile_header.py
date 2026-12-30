# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The profile needs a display")
class ProfileHeaderTest(TestCase):

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")

        from gi.repository import GdkPixbuf
        from pynicotine.gtkgui import sdprofileheader

        self.header = sdprofileheader
        self.header._bands.clear()
        self.pictures = []

        for colour in range(sdprofileheader.MAX_BANDS + 1):
            pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 80, 60)
            pixbuf.fill((colour * 10 << 24) + 0xff)
            self.pictures.append(bytes(pixbuf.save_to_bufferv("png", [], [])[1]))

    def test_band_of_someone_else_comes_from_their_bytes(self):

        band = self.header.get_band_texture(self.pictures[1])

        self.assertEqual((band.get_width(), band.get_height()), (self.header.BAND_COLUMNS, self.header.BAND_ROWS))
        self.assertIs(self.header.get_band_texture(self.pictures[1]), band)
        self.assertIsNot(self.header.get_band_texture(self.pictures[2]), band)

    def test_picture_that_is_not_one(self):
        self.assertIsNone(self.header.get_band_texture(b"not a picture"))
        self.assertIsNone(self.header.get_band_texture("/nowhere/picture.png"))

    def test_only_the_last_bands_are_kept(self):

        for picture in self.pictures:
            self.header.get_band_texture(picture)

        self.assertEqual(len(self.header._bands), self.header.MAX_BANDS)
