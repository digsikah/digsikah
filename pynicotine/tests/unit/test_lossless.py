# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-813: «Lossless» means every lossless format, not only FLAC."""

from unittest import TestCase

from pynicotine.sdowned import get_quality_rank
from pynicotine.sdowned import is_lossless


class LosslessTest(TestCase):

    def test_formats(self):
        for basename in ("a.flac", "a.FLAC", "a.wav", "a.aiff", "a.aif", "a.ape", "a.wv"):
            self.assertTrue(is_lossless(basename), basename)

        for basename in ("a.mp3", "a.ogg", "a.opus", "a.aac", "a.jpg", "flac"):
            self.assertFalse(is_lossless(basename), basename)

    def test_m4a_only_when_alac(self):
        self.assertTrue(is_lossless("a.m4a", bitrate=900))
        self.assertFalse(is_lossless("a.m4a", bitrate=256))
        self.assertFalse(is_lossless("a.m4a"))

    def test_alac_ranks_as_lossless(self):
        self.assertGreater(get_quality_rank("a.m4a", bitrate=900), get_quality_rank("a.mp3", bitrate=320))
