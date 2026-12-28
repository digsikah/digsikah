# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The picture you choose for an artist: one for each, whatever way the name is written, and gone when you remove it."""

import hashlib
import os
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.sdartistpicture import UNSEEN
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import add_to_list
from pynicotine.sdartistpicture import read_list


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

    def test_the_picture_of_another_way_to_write_the_name(self):

        with (tempfile.TemporaryDirectory() as folder_path,
              patch("pynicotine.sdartistpicture.config", data_folder_path=folder_path)):

            old_picture = ArtistPicture("Damian “Jr. Gong” Marley")
            os.makedirs(os.path.dirname(old_picture.get_saved_path("jpg")))

            with open(old_picture.get_saved_path("jpg"), "wb"):
                pass

            add_to_list(UNSEEN, old_picture.file_name)
            self.assertIsNone(ArtistPicture("Damian Marley").get_source_path())

            with patch("pynicotine.sdartistpicture.get_other_names", return_value=["damian “jr. gong” marley"]):
                picture = ArtistPicture("Damian Marley")

                self.assertEqual(picture.get_source_path(), picture.get_saved_path("jpg"))
                self.assertEqual(read_list(UNSEEN), {picture.file_name})

                # Removed, it doesn't come back
                picture.remove_picture()
                self.assertIsNone(ArtistPicture("Damian Marley").get_source_path())
