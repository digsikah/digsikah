# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger (D-406): the copy of your profile picture is 3:2, inside the picture, and never bigger
than 600 × 400 pixels."""

from unittest import TestCase

from pynicotine.sdprofilepicture import crop_rectangle
from pynicotine.sdprofilepicture import output_size


class ProfilePictureTest(TestCase):

    def test_frame_fills_as_much_as_possible(self):

        # A tall photo: the frame takes the whole width, in the middle
        self.assertEqual(crop_rectangle(3000, 4000, 1.0, 1500, 2000), (0, 1000, 3000, 2000))

        # A wide photo: the whole height
        self.assertEqual(crop_rectangle(4000, 1000, 1.0, 2000, 500), (1250, 0, 1500, 1000))

    def test_frame_stays_inside_the_picture(self):

        self.assertEqual(crop_rectangle(3000, 4000, 1.0, -500, 99999), (0, 2000, 3000, 2000))
        self.assertEqual(crop_rectangle(3000, 3000, 2.0, 0, 0), (0, 0, 1500, 1000))

    def test_zoom_is_limited(self):

        self.assertEqual(crop_rectangle(1200, 800, 100, 600, 400), (450, 300, 300, 200))
        self.assertEqual(crop_rectangle(1200, 800, 0.1, 600, 400), (0, 0, 1200, 800))

    def test_output_is_never_bigger_than_600_by_400(self):

        self.assertEqual(output_size(3000, 2000), (600, 400))
        self.assertEqual(output_size(450, 300), (450, 300))  # never enlarged
