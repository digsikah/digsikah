# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture you choose for an artist: one for each, whatever way the name is written, and gone when you remove it."""

import hashlib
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

    def test_the_apostrophe_is_the_same_one(self):
        """And a picture saved when each apostrophe was another name isn't lost."""

        with (tempfile.TemporaryDirectory() as folder_path,
              patch("pynicotine.sdartistpicture.config", data_folder_path=folder_path)):

            pictures_path = os.path.join(folder_path, "artist-pictures")
            old_name = hashlib.sha256("gigi d’agostino".encode()).hexdigest()[:32]
            os.makedirs(pictures_path)

            for extension in ("jpg", "txt"):
                with open(os.path.join(pictures_path, f"{old_name}.{extension}"), "w", encoding="utf-8") as file_handle:
                    file_handle.write("Someone")

            for artist in ("Gigi D'Agostino", "Gigi D’Agostino"):
                self.assertTrue(ArtistPicture(artist).get_source_path())
                self.assertEqual(ArtistPicture(artist).get_credit(), "Someone")
