# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import unittest

from pynicotine.slskmessages import FileAttributes

try:
    from pynicotine.gtkgui.widgets.columnview import describe_quality
    from pynicotine.gtkgui.widgets.columnview import format_quality

except (ImportError, ValueError):
    describe_quality = None  # GTK isn't installed


@unittest.skipIf(describe_quality is None, "GTK is missing")
class QualityTooltipTest(unittest.TestCase):
    """The tooltip of a quality says it as the column does, and the average kbps of a lossless file."""

    def test_describe_quality(self):

        flac = FileAttributes(length=200, sample_rate=44100, bit_depth=16)
        mp3 = FileAttributes(bitrate=320, length=200)

        # From its size: 44100 x 16 x 2 is what a CD takes, not this file
        self.assertEqual(describe_quality("a.flac", flac, 21_000_000), format_quality("a.flac", flac) + " · 840 kbps")
        self.assertEqual(describe_quality("a.mp3", mp3, 8_000_000), "MP3 320 kbps")

        flac.length = None
        self.assertEqual(describe_quality("a.flac", flac, 21_000_000), format_quality("a.flac", flac))
