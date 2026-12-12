# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The spectrogram of a song (D-432, I-080), as Spek shows it: time from left to right, frequency from bottom to
top, and how loud each frequency is in color. A real FLAC usually reaches 20-22 kHz; an MP3 saved as FLAC stops
flat at 16-19 kHz.

It needs numpy and soundfile, which come with the FLAC Detective add-on (D-366, D-367). Without them,
«View spectrogram» doesn't show up."""

import os

from pynicotine.utils import encode_path

EXTENSIONS = {"flac", "mp3", "wav", "aif", "aiff", "ogg", "oga", "opus"}

# Quietest level that still gets a color, under the loudest point of the song
FLOOR_DB = -120

# Black, navy, purple, red, orange, yellow, white: the usual scale of Spek and Audacity
COLOR_STOPS = (
    (0.0, (0, 0, 0)),
    (0.15, (11, 11, 59)),
    (0.35, (90, 26, 138)),
    (0.55, (192, 40, 90)),
    (0.75, (240, 122, 26)),
    (0.9, (245, 208, 32)),
    (1.0, (255, 255, 255))
)

_modules = {}


def _import():

    if "numpy" not in _modules:
        from pynicotine.sdcheck import _add_frozen_library_path  # pylint: disable=import-outside-toplevel
        _add_frozen_library_path()

        try:
            import numpy  # pylint: disable=import-outside-toplevel
            import soundfile  # pylint: disable=import-outside-toplevel

        except (ImportError, OSError):
            numpy = soundfile = None

        _modules["numpy"] = numpy
        _modules["soundfile"] = soundfile

    return _modules["numpy"], _modules["soundfile"]


def is_available():
    numpy, _soundfile = _import()
    return numpy is not None


def can_show(file_path):
    """True if «View spectrogram» makes sense for this file."""

    if not file_path:
        return False

    extension = os.path.splitext(file_path)[1][1:].lower()
    return extension in EXTENSIONS and is_available() and os.path.isfile(encode_path(file_path))


def _color_table(numpy):

    positions = [position for position, _color in COLOR_STOPS]
    levels = numpy.linspace(0, 1, 256)
    table = numpy.empty((256, 3), dtype=numpy.uint8)

    for channel in range(3):
        values = [color[channel] for _position, color in COLOR_STOPS]
        table[:, channel] = numpy.interp(levels, positions, values).astype(numpy.uint8)

    return table


class Spectrogram:
    __slots__ = ("pixels", "width", "height", "sample_rate", "duration", "bit_depth", "format_name")

    def __init__(self):
        self.pixels = b""
        self.width = self.height = 0
        self.sample_rate = 0
        self.duration = 0.0
        self.bit_depth = None
        self.format_name = ""

    def get_row_of_frequency(self, frequency):
        """Pixel row of a frequency in Hz, counted from the top."""

        nyquist = self.sample_rate / 2
        return round((1 - min(frequency, nyquist) / nyquist) * (self.height - 1))


def compute(file_path, width=800, height=512):
    """Reads the song and draws its spectrogram as RGB pixels. Raises OSError (or soundfile's error, a
    RuntimeError) if the file can't be read."""

    numpy, soundfile = _import()

    if numpy is None:
        raise OSError("numpy and soundfile are missing")

    result = Spectrogram()

    with soundfile.SoundFile(encode_path(file_path)) as sound_file:
        sample_rate = sound_file.samplerate
        num_frames = sound_file.frames
        window_size = 8192 if sample_rate > 48000 else 4096
        window = numpy.hanning(window_size).astype(numpy.float32)
        num_bins = window_size // 2
        columns = numpy.zeros((width, num_bins), dtype=numpy.float32)
        positions = numpy.linspace(0, max(num_frames - window_size, 0), width).astype(numpy.int64)

        for index, position in enumerate(positions):
            if sound_file.seekable():
                sound_file.seek(int(position))

            block = sound_file.read(window_size, dtype="float32", always_2d=True)

            if not block.size:
                continue

            samples = block.mean(axis=1)

            if len(samples) < window_size:
                samples = numpy.pad(samples, (0, window_size - len(samples)))

            columns[index] = numpy.abs(numpy.fft.rfft(samples * window))[:num_bins]

        subtype = sound_file.subtype or ""
        result.format_name = sound_file.format or ""

    loudest = float(columns.max()) or 1.0
    levels = 20 * numpy.log10(numpy.maximum(columns / loudest, 1e-12))

    # Frequency bins to rows: the loudest bin of each group, so thin lines aren't lost
    group = max(num_bins // height, 1)
    rows = levels[:, :group * height].reshape(width, height, group).max(axis=2)

    scaled = numpy.clip((rows - FLOOR_DB) / -FLOOR_DB, 0, 1)
    indexes = (scaled * 255).astype(numpy.uint8).T[::-1]  # high frequencies at the top
    image = _color_table(numpy)[indexes]

    result.pixels = numpy.ascontiguousarray(image).tobytes()
    result.width = width
    result.height = height
    result.sample_rate = sample_rate
    result.duration = num_frames / sample_rate if sample_rate else 0.0

    if subtype.startswith("PCM_") and subtype[4:].isdigit():
        result.bit_depth = int(subtype[4:])

    return result
