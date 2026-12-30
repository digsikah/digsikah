# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ctypes

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdmediakeys
from pynicotine.sdmediakeys import MediaKeys


class MediaKeysTest(TestCase):

    def test_when_windows_is_told_the_position(self):
        """It counts by itself: every 5 seconds, and at once if it would be wrong."""

        keys = MediaKeys.__new__(MediaKeys)
        keys.ctypes, keys._combase, keys._timeline = ctypes, Mock(), None
        keys._timeline_controls = ctypes.c_void_p(1)
        keys._create_string = keys.check = keys.guid = keys.release = Mock(return_value=ctypes.c_int())
        keys.call = Mock()
        start = 100

        def is_told(seconds, position, duration=240, is_playing=True):

            keys.call.reset_mock()

            with patch.object(sdmediakeys.time, "monotonic", return_value=start + seconds):
                keys.show_position(position, duration, is_playing)

            return keys.call.called

        self.assertTrue(is_told(0, 0))
        self.assertFalse(is_told(0.25, 0.25))
        self.assertFalse(is_told(4.75, 4.75))
        self.assertTrue(is_told(5, 5))

        # The bar was moved
        self.assertTrue(is_told(6, 90))

        # Paused: once
        self.assertTrue(is_told(7, 91, is_playing=False))
        self.assertFalse(is_told(60, 91, is_playing=False))
        self.assertTrue(is_told(61, 91))

        # Another song, whose length isn't known
        keys.forget_position()
        self.assertTrue(is_told(62, 0, duration=0))
        self.assertFalse(is_told(63, 1, duration=0))
