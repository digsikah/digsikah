# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys
import threading

from array import array
from unittest import TestCase
from unittest import skipUnless

from pynicotine import sdwaveform
from pynicotine.sdwaveform import PowerMeter
from pynicotine.sdwaveform import WaveformReader


class LevelsTest(TestCase):

    def test_the_loudest_part_is_the_tallest(self):

        levels = sdwaveform.get_levels([0.01, 0.01, 0.04, 0.04], 2)

        self.assertAlmostEqual(levels[0], 0.5)
        self.assertEqual(levels[1], 1)

    def test_nothing_to_see(self):
        self.assertEqual(sdwaveform.get_levels([]), ())
        self.assertEqual(sdwaveform.get_levels([0.0] * 500), ())
        self.assertEqual(sdwaveform.get_levels([float("nan")]), ())

    def test_a_song_shorter_than_the_levels(self):
        self.assertEqual(len(sdwaveform.get_levels([1.0, 1.0, 1.0])), 3)

    def test_any_number_of_bars(self):

        levels = tuple(index / 240 for index in range(1, 241))

        for num_bars in (0, 1, 71, 73, 240, 300):
            bars = sdwaveform.fit_levels(levels, num_bars)
            self.assertEqual(len(bars), num_bars)
            self.assertEqual(bars, sorted(bars))

    def test_the_pieces_are_as_long_however_the_file_is_read(self):
        """Half a second in silence and half a second at full level, in stereo."""

        rate = 44100
        data = array("f", [0.0] * rate + [0.5] * rate).tobytes()

        for num_bytes in (len(data), 8 * 4096, 8 * 777):
            meter = PowerMeter(rate, 2)

            for start in range(0, len(data), num_bytes):
                meter.add(data[start:start + num_bytes])

            with self.subTest(num_bytes=num_bytes):
                self.assertIn(len(meter.powers), {9, 10})
                self.assertEqual(meter.powers[:4], [0] * 4)
                self.assertAlmostEqual(meter.powers[-1], 0.25)
                self.assertAlmostEqual(meter.powers[-4], 0.25)


class FakeDecoder:

    def __init__(self):
        self.read_paths = []
        self.is_waiting = threading.Event()
        self.may_go_on = threading.Event()
        self.may_go_on.set()

    def read_levels(self, file_path, is_wanted):

        self.read_paths.append(file_path)
        self.is_waiting.set()
        self.may_go_on.wait(5)

        if not is_wanted():
            return None

        if file_path == "broken":
            raise OSError("no")

        return (1,)


class ReaderTest(TestCase):

    def setUp(self):
        self.calls = []
        self.shown = []
        self.decoder = FakeDecoder()
        self.reader = WaveformReader(lambda *call: self.calls.append(call), self.decoder)

    def finish(self):
        """What the main thread would do."""

        while (thread := self.reader._thread) is not None:  # pylint: disable=protected-access
            thread.join(5)
            callback, *args = self.calls.pop()
            callback(*args)

    def read(self, *file_paths):
        self.reader.read(file_paths, lambda *args: self.shown.append(args))

    def test_the_song_and_the_next_one_once_each(self):

        self.read("a", "b")
        self.finish()
        self.read("b", "a")
        self.finish()

        self.assertEqual(self.decoder.read_paths, ["a", "b"])
        self.assertEqual(self.shown, [("a", (1,)), ("b", (1,))])
        self.assertEqual(self.reader.get("b"), (1,))
        self.assertIsNone(self.reader.get("c"))

    def test_a_song_that_was_left_is_not_read_to_the_end(self):

        self.decoder.may_go_on.clear()
        self.read("a", "b")
        self.decoder.is_waiting.wait(5)
        self.read("c")
        self.decoder.may_go_on.set()
        self.finish()

        self.assertEqual(self.decoder.read_paths, ["a", "c"])
        self.assertIsNone(self.reader.get("a"))
        self.assertEqual(self.shown, [("c", (1,))])

    def test_nothing_goes_on_with_the_window_closed(self):

        self.decoder.may_go_on.clear()
        self.read("a", "b")
        self.reader.stop()
        self.decoder.may_go_on.set()
        self.finish()

        self.assertEqual(self.decoder.read_paths, ["a"])
        self.assertEqual(self.shown, [])

    def test_one_that_cannot_be_read_is_not_tried_again(self):

        self.read("broken")
        self.finish()
        self.read("broken")
        self.finish()

        self.assertEqual(self.decoder.read_paths, ["broken"])
        self.assertEqual(self.reader.get("broken"), ())


@skipUnless(sys.platform == "win32", "It's for Windows")
class WindowsDecoderTest(TestCase):
    """Each second of the files is louder than the one before."""

    def test_it_goes_up(self):

        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")
        decoder = sdwaveform.create_decoder()

        for name in ("table.flac", "seconds.flac"):
            with self.subTest(name=name):
                levels = decoder.read_levels(os.path.join(folder_path, name), lambda: True)
                bars = sdwaveform.fit_levels(levels, 20)

                self.assertEqual(bars, sorted(bars))
                self.assertLess(bars[0], 0.1)
                self.assertGreater(bars[-1], 0.9)

        self.assertIsNone(decoder.read_levels(os.path.join(folder_path, "table.flac"), lambda: False))

        with self.assertRaises(OSError):
            decoder.read_levels(os.path.join(folder_path, "none.flac"), lambda: True)

    def test_time(self):  # TEMPORARY

        import random, tempfile, time, wave  # noqa: E401
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.wav")
            with wave.open(path, "wb") as file:
                file.setparams((2, 2, 44100, 0, "NONE", ""))
                file.writeframes(random.randbytes(44100 * 4) * 300)
            decoder = sdwaveform.create_decoder()
            for each in (path, os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer", "table.flac")):
                start, cpu = time.monotonic(), time.process_time()
                levels = decoder.read_levels(each, lambda: True)
                print("TIME", os.path.basename(each), len(levels), time.monotonic() - start, time.process_time() - cpu)
