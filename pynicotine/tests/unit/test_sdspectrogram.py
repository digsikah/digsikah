# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The spectrogram (D-432) shows where the sound of a song stops: a FLAC made from an MP3 has nothing above
about 16 kHz. It only works with numpy and soundfile (the FLAC Detective add-on)."""

import os
import shutil
import tempfile

from unittest import TestCase
from unittest import skipUnless

from pynicotine import sdspectrogram


@skipUnless(sdspectrogram.is_available(), "numpy and soundfile come with the FLAC Detective add-on")
class SpectrogramTest(TestCase):

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.temp_path)

    def _write_song(self, cutoff):

        import numpy  # pylint: disable=import-outside-toplevel,import-error
        import soundfile  # pylint: disable=import-outside-toplevel,import-error

        sample_rate = 44100
        noise = numpy.random.default_rng(1).standard_normal(sample_rate * 5) * 0.2
        spectrum = numpy.fft.rfft(noise)
        spectrum[numpy.fft.rfftfreq(len(noise), 1 / sample_rate) > cutoff] = 0
        file_path = os.path.join(self.temp_path, f"song-{cutoff}.flac")
        soundfile.write(file_path, numpy.fft.irfft(spectrum, len(noise)), sample_rate, subtype="PCM_16")
        return file_path

    @staticmethod
    def _is_lit(result, frequency):
        """True if the row of that frequency is bright (orange to white) in the middle of the song. Above the cut
        there is only the faint hiss of 16-bit sound, in dark blue."""

        row = result.get_row_of_frequency(frequency)
        start = (row * result.width + result.width // 2) * 3
        return sum(result.pixels[start:start + 3]) > 300

    def test_cut_at_16_khz(self):

        result = sdspectrogram.compute(self._write_song(16000), width=200, height=256)

        self.assertEqual((result.width, result.height, result.sample_rate, result.bit_depth), (200, 256, 44100, 16))
        self.assertEqual(len(result.pixels), 200 * 256 * 3)
        self.assertAlmostEqual(result.duration, 5, places=1)
        self.assertTrue(self._is_lit(result, 10000))
        self.assertFalse(self._is_lit(result, 19000))

    def test_full_band(self):
        result = sdspectrogram.compute(self._write_song(22050), width=200, height=256)
        self.assertTrue(self._is_lit(result, 19000))

    def test_can_show(self):
        self.assertTrue(sdspectrogram.can_show(self._write_song(16000)))
        self.assertFalse(sdspectrogram.can_show(os.path.join(self.temp_path, "missing.flac")))
        self.assertFalse(sdspectrogram.can_show(os.path.join(self.temp_path, "cover.jpg")))
