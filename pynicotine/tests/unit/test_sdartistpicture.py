# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture you choose for an artist: one for each, whatever way the name is written, and gone when you remove it."""

import os
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.sdartistpicture import ArtistPicture


class ArtistPictureTest(TestCase):

    def test_one_picture_for_each_artist(self):

        with (tempfile.TemporaryDirectory() as folder_path,
              patch("pynicotine.sdartistpicture.config", data_folder_path=folder_path)):

            picture = ArtistPicture("Björk")
            self.assertIsNone(picture.get_source_path())
            os.makedirs(os.path.dirname(picture.get_saved_path("jpg")))

            for extension in ("jpg", "png"):
                with open(picture.get_saved_path(extension), "wb"):
                    pass

                picture.set_picture(picture.get_saved_path(extension), "/photos/bjork.jpg", (1, 0.5, 0.5))
                self.assertEqual(picture.get_source_path(), picture.get_saved_path(extension))
                self.assertEqual(len(os.listdir(os.path.dirname(picture.get_saved_path("jpg")))), 1)

            self.assertEqual(ArtistPicture("BJORK").get_source_path(), picture.get_source_path())
            self.assertIsNone(ArtistPicture("AC/DC: Live?").get_source_path())

            picture.remove_picture()
            self.assertIsNone(picture.get_source_path())
