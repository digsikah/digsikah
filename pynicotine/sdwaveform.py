# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The shape of a song: how loud each part of it is, to see where it goes up and where it rests.

The file has to be decoded from end to end for that, so it's done in a thread, only for the song that sounds and the
one after it. Nothing is written to the disk: the last ones are kept in memory. Only on Windows, with what the
equalizer decodes with."""

import sys
import threading

from collections import OrderedDict

from pynicotine import sdequalizer
from pynicotine.logfacility import log

NUM_LEVELS = 240       # of each song: more than the bars that fit in the window
MAX_KNOWN_SONGS = 100
PIECE_TIME = 0.1       # seconds
SAMPLES_PER_SECOND = 3000  # that are looked at: enough to know how loud it is, and many times faster than all


def get_levels(powers, num_levels=NUM_LEVELS):
    """powers: how strong each piece of the song is (the mean of its squares), all as long. Returns the levels, from 0
    to 1, with the loudest one at 1. Empty if there's nothing to see: silence."""

    num_pieces = len(powers)
    num_levels = min(num_levels, num_pieces)
    levels = []

    for index in range(num_levels):
        part = powers[index * num_pieces // num_levels:(index + 1) * num_pieces // num_levels]
        levels.append((sum(part) / len(part)) ** 0.5)

    loudest = max(levels, default=0)

    if not loudest > 0:
        return ()

    return tuple(level / loudest for level in levels)


def fit_levels(levels, num_bars):
    """The same shape with this many bars."""

    num_levels = len(levels)
    bars = []

    for index in range(num_bars):
        start = index * num_levels // num_bars
        part = levels[start:max(start + 1, (index + 1) * num_levels // num_bars)]
        bars.append(sum(part) / len(part))

    return bars


class PowerMeter:
    """Gets the samples of a song in pieces of any length, and measures them in pieces of the same time."""

    def __init__(self, rate, channels):

        self.powers = []
        self._step = max(1, rate // SAMPLES_PER_SECOND) * channels  # one channel is enough
        self._num_wanted = max(1, round(rate * PIECE_TIME * channels / self._step))
        self._offset = 0
        self._sum = 0.0
        self._count = 0

    def add(self, data):
        """data: bytes, of samples of 32 bits."""

        samples = memoryview(data).cast("f")
        chosen = samples[self._offset::self._step].tolist()
        self._offset = (self._offset - len(samples)) % self._step

        while chosen:
            part = chosen[:self._num_wanted - self._count]
            chosen = chosen[len(part):]
            self._sum += sum(sample * sample for sample in part)
            self._count += len(part)

            if self._count == self._num_wanted:
                self.powers.append(self._sum / self._count)
                self._sum = 0.0
                self._count = 0


class _WindowsSong(sdequalizer.SongFile):

    def read_levels(self, is_wanted):
        """None if it's no longer wanted halfway."""

        windows = self.windows

        try:
            self._open_file()
            meter = PowerMeter(self._format.rate, self._format.channels)

            while not self._is_read:
                if not is_wanted():
                    return None

                meter.add(self._read_data()[1])

        finally:
            windows.release(self._reader)

        return get_levels(meter.powers)


class WindowsDecoder:

    def __init__(self):
        self._windows = sdequalizer.Windows()

    def read_levels(self, file_path, is_wanted):

        windows = self._windows
        windows.ole32.CoInitializeEx(None, 0)

        try:
            windows.check(windows.mfplat.MFStartup(0x20070, 1))

            try:
                return _WindowsSong(windows, file_path).read_levels(is_wanted)
            finally:
                windows.mfplat.MFShutdown()
        finally:
            windows.ole32.CoUninitialize()


def is_available():
    return sys.platform == "win32"


def create_decoder():
    """None where songs can't be decoded."""

    if not is_available():
        return None

    try:
        return WindowsDecoder()

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Player: the shape of the songs can't be read on this computer: %s", error)
        return None


class WaveformReader:

    def __init__(self, call_from_thread, decoder=None):
        """call_from_thread(callback, *args) runs the callback in the main thread."""

        self._call_from_thread = call_from_thread
        self._decoder = decoder or create_decoder()
        self._known = OrderedDict()  # file path: levels, empty if it can't be read
        self._wanted = ()
        self._callback = None
        self._thread = None

    def get(self, file_path):
        """The levels, empty if there's nothing to show, or None if they aren't known yet."""

        if self._decoder is None:
            return ()

        return self._known.get(file_path)

    def read(self, file_paths, callback):
        """The ones that matter now, in order; what was being read, if it isn't one of them, is left. callback(file
        path, levels) for each one that wasn't known."""

        self._callback = callback
        self._wanted = tuple(file_paths) if self._decoder is not None else ()

        for file_path in self._wanted:
            if file_path in self._known:
                self._known.move_to_end(file_path)

        self._start()

    def stop(self):
        self._wanted = ()

    def _get_next(self):
        return next((file_path for file_path in self._wanted if file_path not in self._known), None)

    def _start(self):

        if self._thread is None and (file_path := self._get_next()) is not None:
            self._thread = threading.Thread(
                target=self._read, args=(file_path,), name="DigsikahWaveform", daemon=True)
            self._thread.start()

    def _read(self, file_path):

        try:
            levels = self._decoder.read_levels(file_path, lambda: file_path in self._wanted)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Player: the shape of %s can't be read: %s", (file_path, error))
            levels = ()

        self._call_from_thread(self._on_read, file_path, levels)

    def _on_read(self, file_path, levels):

        self._thread = None

        if levels is not None:
            self._known[file_path] = levels

            if len(self._known) > MAX_KNOWN_SONGS:
                self._known.popitem(last=False)

            if file_path in self._wanted:
                self._callback(file_path, levels)

        self._start()
