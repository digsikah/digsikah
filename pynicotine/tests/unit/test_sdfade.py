# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from array import array
from unittest import TestCase

from pynicotine.sdfade import get_silence
from pynicotine.sdfade import goes_on
from pynicotine.sdfade import plan_fade
from pynicotine.sdfade import PowerMeter
from pynicotine.sdfade import SHORT_ENTRY


def make(*parts):
    """parts: (seconds, dB at the start, dB at the end). Twenty pieces a second."""

    powers = []

    for seconds, first, last in parts:
        num_pieces = round(seconds * 20)
        powers += [10 ** ((first + (last - first) * index / num_pieces) / 10) for index in range(num_pieces)]

    return powers


class FadeTest(TestCase):

    def assert_fade(self, powers, start, leaving, entering):

        for value, expected in zip(plan_fade(powers, 5), (start, leaving, entering)):
            self.assertAlmostEqual(value, expected, delta=0.3)

    def test_a_song_that_ends_at_once(self):
        self.assert_fade(make((20, -15, -15)), 15, 5, 5)

    def test_the_silence_at_the_end_does_not_count(self):

        self.assert_fade(make((12, -15, -15), (8, -90, -90)), 7, 5, 5)
        self.assert_fade(make((12, -15, -15), (8, -62, -62)), 7, 5, 5)  # the noise of a record

    def test_a_song_that_goes_away_by_itself(self):
        """The next one comes in when it's already low, and not over what is no longer heard."""

        self.assert_fade(make((10, -15, -15), (10, -15, -75)), 11.4, 4.4, SHORT_ENTRY)

        # Little by little
        self.assert_fade(make((5, -15, -15), (20, -15, -65)), 8.5, 8, SHORT_ENTRY)

        # The last chord
        self.assert_fade(make((17, -15, -15), (3, -15, -60)), 16.3, 3, SHORT_ENTRY)

    def test_a_quiet_end_is_not_cut(self):

        self.assert_fade(make((5, -10, -10), (15, -30, -30)), 15, 5, 5)
        self.assert_fade(make((5, -10, -10), (12, -30, -30), (3, -30, -70)), 13.5, 5, 5)

    def test_the_beats_are_not_an_end(self):
        self.assert_fade(make(*((0.05, -10, -10), (0.3, -35, -35)) * 50), 12.5, 5, 5)

    def test_little_or_nothing_is_left(self):

        self.assertIsNone(plan_fade(make((5, -90, -90)), 5))
        self.assertIsNone(plan_fade([], 5))
        self.assert_fade(make((2, -15, -15)), 0, 2, 2)

    def test_music_that_does_not_stop(self):

        self.assertTrue(goes_on(make((20, -15, -15))))
        self.assertTrue(goes_on(make((20, -15, -15), (0.05, -90, -90))))
        self.assertFalse(goes_on(make((20, -15, -15), (0.5, -90, -90))))
        self.assertFalse(goes_on(make((10, -15, -15), (10, -15, -75))))
        self.assertFalse(goes_on([]))

    def test_silence_at_the_start(self):

        silent, loud = array("f", [0.0001] * 2 * 44100), array("f", [0.2, -0.2] * 4410)
        num_silent = get_silence((silent + loud).tobytes(), 44100, 2)
        self.assertLess(num_silent, 44100)
        self.assertGreater(num_silent, 44100 * 0.95)
        self.assertEqual(get_silence(silent.tobytes(), 44100, 2), 44100)
        self.assertEqual(get_silence(loud.tobytes(), 44100, 2), 0)
        self.assertEqual(get_silence(b"", 44100, 2), 0)

    def test_the_time_of_a_piece(self):

        for rate, channels in ((44100, 2), (48000, 1), (8000, 2)):
            meter = PowerMeter(rate, channels)
            meter.add(array("f", [0.5] * rate * channels).tobytes())
            self.assertAlmostEqual(len(meter.powers) * meter.piece_samples / rate, 1, delta=0.06)
            self.assertAlmostEqual(meter.powers[0], 0.25)
