# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah (D-406, D-713): the copy of your profile picture is square, inside the picture, and never bigger
than 512 × 512 pixels."""

from unittest import TestCase

from pynicotine.sdprofilepicture import crop_rectangle
from pynicotine.sdprofilepicture import output_size


class ProfilePictureTest(TestCase):

    def test_frame_fills_as_much_as_possible(self):

        # A tall photo: the frame takes the whole width, in the middle
        self.assertEqual(crop_rectangle(3000, 4000, 1.0, 1500, 2000), (0, 500, 3000, 3000))

        # A wide photo: the whole height
        self.assertEqual(crop_rectangle(4000, 1000, 1.0, 2000, 500), (1500, 0, 1000, 1000))

    def test_frame_stays_inside_the_picture(self):

        self.assertEqual(crop_rectangle(3000, 4000, 1.0, -500, 99999), (0, 1000, 3000, 3000))
        self.assertEqual(crop_rectangle(3000, 3000, 2.0, 0, 0), (0, 0, 1500, 1500))

    def test_zoom_is_limited(self):

        self.assertEqual(crop_rectangle(1200, 800, 100, 600, 400), (500, 300, 200, 200))
        self.assertEqual(crop_rectangle(1200, 800, 0.1, 600, 400), (200, 0, 800, 800))

    def test_output_is_never_bigger_than_512_by_512(self):

        self.assertEqual(output_size(3000, 3000), (512, 512))
        self.assertEqual(output_size(300, 300), (300, 300))  # never enlarged


class PictureToConvertTest(TestCase):
    """D-621: a picture that isn't Digsikah's own copy (brought from Nicotine+) is made one on its own."""

    def setUp(self):

        import tempfile  # pylint: disable=import-outside-toplevel
        from pynicotine.config import config  # pylint: disable=import-outside-toplevel

        self.config = config
        self.temp_path = tempfile.mkdtemp()
        self.old_data_folder_path = config.data_folder_path
        self.old_userinfo = config.sections.get("userinfo")
        config.data_folder_path = self.temp_path
        config.sections["userinfo"] = {"pic": "", "pic_source": "", "pic_crop": []}

    def tearDown(self):

        import shutil  # pylint: disable=import-outside-toplevel

        self.config.data_folder_path = self.old_data_folder_path

        if self.old_userinfo is None:
            self.config.sections.pop("userinfo", None)
        else:
            self.config.sections["userinfo"] = self.old_userinfo

        shutil.rmtree(self.temp_path)

    def _write(self, path):

        with open(path, "wb") as file_handle:
            file_handle.write(b"picture")

        return path

    def test_a_picture_from_nicotine_is_converted(self):

        import os  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofilepicture import get_picture_to_convert  # pylint: disable=import-outside-toplevel

        photo = self._write(os.path.join(self.temp_path, "camera-photo.jpg"))
        self.config.sections["userinfo"]["pic"] = photo
        self.assertEqual(get_picture_to_convert(), photo)

    def test_our_own_copy_and_no_picture_are_left_alone(self):

        from pynicotine.sdprofilepicture import get_picture_to_convert  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofilepicture import get_saved_path  # pylint: disable=import-outside-toplevel

        self.assertIsNone(get_picture_to_convert())

        self.config.sections["userinfo"]["pic"] = "/nowhere/photo.jpg"
        self.assertIsNone(get_picture_to_convert())

        self.config.sections["userinfo"]["pic"] = self._write(get_saved_path("jpg"))
        self.assertIsNone(get_picture_to_convert())

    def test_our_copy_always_passes_what_other_souldiggers_accept(self):
        """The limit of D-619 (8,192 px, 16 MP) is far above the copy of D-406 (600 × 400)."""

        from pynicotine import sdsafety  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofilepicture import MAX_HEIGHT, MAX_WIDTH  # pylint: disable=import-outside-toplevel

        self.assertLessEqual(MAX_WIDTH * MAX_HEIGHT, sdsafety.MAX_PICTURE_PIXELS)
        self.assertLessEqual(max(MAX_WIDTH, MAX_HEIGHT), sdsafety.MAX_PICTURE_SIDE)
