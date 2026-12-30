# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The equalizer of the player: how much louder or softer the low, the middle and the high sounds are. And one song
after another without a silence, or over the end of the one before, which the usual player can't do either.

On Windows, a song that goes through it is decoded by Media Foundation (IMFSourceReader) and sounds through XAudio2,
whose effect of four bands does the work. Both come with Windows. The usual player (sdaudio.py) can't be given an effect
without a component of our own installed, so this one only plays while the equalizer, or one of those, is on."""

import math
import sys
import threading

from collections import deque

from pynicotine.logfacility import log
from pynicotine.sdcom import ComCaller
from pynicotine.sdfade import get_silence
from pynicotine.sdfade import goes_on
from pynicotine.sdfade import plan_fade
from pynicotine.sdfade import PowerMeter
from pynicotine.utils import encode_path

# Where each band is, in Hz: bass, mids, vocals, treble
BANDS = (90, 500, 2500, 9000)
BANDWIDTH = 2.0         # octaves, the widest there is: it's to change the tone, not to correct a note
MAX_GAIN = 12           # dB
PRESETS = {
    "bass": (6, 1, 0, 0),
    "flat": (0, 0, 0, 0),
    "treble": (0, 0, 1, 6),
    "voice": (-3, 1, 4, 1)
}
CUSTOM = "custom"

NOTES = deque(maxlen=50)   # what went wrong while a song sounded, for the error log: whoever writes there takes them


def clean_gains(gains):
    """Four numbers, whatever the configuration says."""

    try:
        gains = tuple(max(-MAX_GAIN, min(MAX_GAIN, float(gain))) for gain in gains)
    except (TypeError, ValueError):
        gains = ()

    return gains if len(gains) == len(BANDS) else (0.0,) * len(BANDS)


def get_gains(preset, custom_gains):
    return PRESETS[preset] if preset in PRESETS else clean_gains(custom_gains)


def get_level(decibels):
    return 10 ** (decibels / 20)


def get_headroom(gains):
    """How much softer it all goes, so that the band that goes up the most fits: over the top, it would crackle."""
    return get_level(-max(0, *gains))


class Windows(ComCaller):
    """What there is in the DLLs, and how it's called. It raises OSError where it's missing."""

    # pylint: disable=invalid-name

    def __init__(self):

        super().__init__()
        ctypes, guid, Guid = self.ctypes, self.guid, self.Guid
        self.mfplat = ctypes.WinDLL("mfplat.dll")
        self.mfreadwrite = ctypes.WinDLL("mfreadwrite.dll")
        self.ole32 = ctypes.WinDLL("ole32.dll")
        self.xaudio2 = ctypes.WinDLL("xaudio2_9.dll")

        self.MAJOR_TYPE = guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f")
        self.SUBTYPE = guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
        self.NUM_CHANNELS = guid("37e48bf5-645e-4c5b-89de-ada9e29b696a")
        self.SAMPLE_RATE = guid("5faeeae7-0290-4c31-9e8a-c534f68d9dba")
        self.AUDIO = guid("73647561-0000-0010-8000-00aa00389b71")
        self.FLOAT = guid("00000003-0000-0010-8000-00aa00389b71")
        self.DURATION = guid("6c990d33-bb8e-477a-8598-0d5d96fcd88a")
        self.EQUALIZER = guid("f5e01117-d6c4-485a-a3f5-695196f3dbfa")
        self.NO_GUID = Guid()

        class PropVariant(ctypes.Structure):
            _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("value", ctypes.c_longlong),
                        ("padding", ctypes.c_void_p)]

        # The headers of XAudio2 leave no gaps between the fields
        class WaveFormat(ctypes.Structure):
            _layout_ = "ms"
            _pack_ = 1
            _fields_ = [("tag", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", ctypes.c_uint32),
                        ("bytes_per_second", ctypes.c_uint32), ("block", ctypes.c_ushort), ("bits", ctypes.c_ushort),
                        ("extra", ctypes.c_ushort)]

        class Buffer(ctypes.Structure):
            _layout_ = "ms"
            _pack_ = 1
            _fields_ = [("flags", ctypes.c_uint32), ("num_bytes", ctypes.c_uint32), ("data", ctypes.c_void_p),
                        ("play_begin", ctypes.c_uint32), ("play_length", ctypes.c_uint32),
                        ("loop_begin", ctypes.c_uint32), ("loop_length", ctypes.c_uint32),
                        ("loop_count", ctypes.c_uint32), ("context", ctypes.c_void_p)]

        class VoiceState(ctypes.Structure):
            _layout_ = "ms"
            _pack_ = 1
            _fields_ = [("context", ctypes.c_void_p), ("num_queued", ctypes.c_uint32),
                        ("num_played", ctypes.c_uint64)]

        class Effect(ctypes.Structure):
            _layout_ = "ms"
            _pack_ = 1
            _fields_ = [("effect", ctypes.c_void_p), ("is_on", ctypes.c_int), ("channels", ctypes.c_uint32)]

        class Effects(ctypes.Structure):
            _layout_ = "ms"
            _pack_ = 1
            _fields_ = [("count", ctypes.c_uint32), ("effects", ctypes.POINTER(Effect))]

        class Send(ctypes.Structure):
            _layout_ = "ms"
            _pack_ = 1
            _fields_ = [("flags", ctypes.c_uint32), ("voice", ctypes.c_void_p)]

        class Sends(ctypes.Structure):
            _layout_ = "ms"
            _pack_ = 1
            _fields_ = [("count", ctypes.c_uint32), ("sends", ctypes.POINTER(Send))]

        self.PropVariant, self.WaveFormat, self.Buffer, self.VoiceState = PropVariant, WaveFormat, Buffer, VoiceState
        self.Effect, self.Effects, self.Send, self.Sends = Effect, Effects, Send, Sends
        self.Gains = ctypes.c_float * (3 * len(BANDS))


def get_mp3_silence(file_path):
    """How many samples of silence the MP3 format puts before and after the song, as Windows decodes it. Most programs
    that make an MP3 write it down, in a first frame that has no sound; without that, it isn't known: (0, 0)."""

    with open(encode_path(file_path), "rb") as file:
        header = file.read(10)
        start = 0

        while header[:3] == b"ID3" and len(header) == 10:
            # Seven bits in each byte of the size, and maybe a copy of the header at the end
            size = sum((byte & 0x7f) << shift for byte, shift in zip(header[6:], (21, 14, 7, 0)))
            start += 10 + size + (10 if header[5] & 0x10 else 0)
            file.seek(start)
            header = file.read(10)

        file.seek(start)
        frame = file.read(200)

    if len(frame) < 200 or frame[0] != 0xff or frame[1] & 0xe6 != 0xe2:
        return 0, 0  # it doesn't start with a frame of MP3

    is_mpeg_1, is_mono = frame[1] & 0x18 == 0x18, frame[3] & 0xc0 == 0xc0
    place = 4 + ((17 if is_mono else 32) if is_mpeg_1 else (9 if is_mono else 17))

    if frame[place:place + 4] not in {b"Xing", b"Info"}:
        return 0, 0

    flags = frame[place + 7]
    place += 8 + sum(size for flag, size in ((1, 4), (2, 4), (4, 100), (8, 4)) if flags & flag)

    if frame[place:place + 4] not in {b"LAME", b"Lavf", b"Lavc"}:
        return 0, 0

    values = int.from_bytes(frame[place + 21:place + 24], "big")
    before, after = values >> 12, values & 0xfff

    # Windows decodes that first frame too, and leaves out the first 528 samples that any decoder is late by
    return (1152 if is_mpeg_1 else 576) + before + 1, max(0, after - 529)


def get_m4a_silence(file_path):
    """The same, in seconds, for an M4A: which part of the sound is the song is written among its tables."""

    tables = {}

    def read_boxes(file, end):

        while file.tell() + 8 <= end:
            start = file.tell()
            header = file.read(8)
            size, kind = int.from_bytes(header[:4], "big"), header[4:]

            if size == 1:
                size = int.from_bytes(file.read(8), "big")

            box_end = start + size if size else end

            if box_end <= start or box_end > end:
                return

            if kind in {b"moov", b"trak", b"edts", b"mdia", b"minf", b"stbl"}:
                read_boxes(file, box_end)

            elif kind in {b"mvhd", b"mdhd", b"elst", b"stts", b"hdlr"}:
                data = file.read(min(box_end - file.tell(), 1 << 16))
                tables.setdefault(kind, []).append(data)

            file.seek(box_end)

    def read_number(data, place, size):
        return int.from_bytes(data[place:place + size], "big")

    with open(encode_path(file_path), "rb") as file:
        size = file.seek(0, 2)
        file.seek(0)
        read_boxes(file, size)

    if any(len(tables.get(kind, ())) != 1 for kind in (b"mvhd", b"mdhd", b"elst", b"stts")):
        return 0, 0  # nothing is said, or there are more things inside than a song

    movie, media, edits, times = (tables[kind][0] for kind in (b"mvhd", b"mdhd", b"elst", b"stts"))
    movie_scale = read_number(movie, 20 if movie[0] else 12, 4)
    media_scale = read_number(media, 20 if media[0] else 12, 4)
    number_size = 8 if edits[0] else 4
    num_times, piece_size = read_number(times, 4, 4), read_number(times, 12, 4)

    if read_number(edits, 4, 4) != 1 or not movie_scale or not media_scale or not piece_size:
        return 0, 0

    length = read_number(edits, 8, number_size) / movie_scale
    before = read_number(edits, 8 + number_size, number_size)

    if before >> (8 * number_size - 1) or not length:
        return 0, 0

    # Windows decodes the last piece whole, although it says that it's shorter
    num_pieces = sum(read_number(times, 8 + 8 * index, 4) for index in range(num_times))
    before /= media_scale
    after = num_pieces * piece_size / media_scale - before - length
    return (before, max(0, after)) if before < 0.2 and after < 0.2 else (0, 0)


class FlacFrames:
    """Where the pieces (frames) of a FLAC are. Without a table of points, Windows goes to a point of it as if every
    second took the same room: it can be many seconds away, and it doesn't say so. Each piece has its number written,
    though, so it's known where Windows ends up, and what to ask it for to be just before the point."""

    PIECE_SIZE = 1 << 17   # no piece is longer, in stereo

    def __init__(self, file_path):

        self.points = []       # samples, of the table
        self.has_table = False
        self.rate = self.num_samples = self.block_size = 0
        self._path = encode_path(file_path)
        self._start = 0

        with open(self._path, "rb") as file:
            header = file.read(10)

            if header[:3] == b"ID3":
                file.seek(10 + sum((byte & 0x7f) << shift for byte, shift in zip(header[6:], (21, 14, 7, 0))))
            else:
                file.seek(0)

            if file.read(4) != b"fLaC":
                raise OSError("it isn't a FLAC")

            is_last = False

            while not is_last:
                header = file.read(4)

                if len(header) < 4:
                    raise OSError("the FLAC is cut")

                is_last, kind, size = bool(header[0] & 0x80), header[0] & 0x7f, int.from_bytes(header[1:], "big")

                if kind == 0:
                    data = file.read(size)
                    self.block_size = int.from_bytes(data[:2], "big")
                    values = int.from_bytes(data[10:18], "big")
                    self.rate, self.num_samples = values >> 44, values & 0xfffffffff

                elif kind == 3:
                    data = file.read(size)
                    self.has_table = True
                    points = (int.from_bytes(data[index:index + 8], "big") for index in range(0, size - 17, 18))
                    self.points = [point for point in points if point != 0xffffffffffffffff]

                else:
                    file.seek(size, 1)

            self._start = file.tell()
            self._size = file.seek(0, 2) - self._start

    @staticmethod
    def _has_right_sum(header, check):

        value = 0

        for byte in header:
            value ^= byte

            for _bit in range(8):
                value = (value << 1 ^ 0x107) if value & 0x80 else value << 1

        return value == check

    def _get_first_sample(self, data, index):
        """Of the piece that starts at this byte, or None if none does."""

        header = data[index:index + 16]

        if len(header) < 16 or header[0] != 0xff or header[1] & 0xfe != 0xf8 or header[3] & 1:
            return None

        # Its number takes as many bytes as it needs, as a letter in UTF-8
        num_ones = 8 - (header[4] ^ 0xff).bit_length()

        if num_ones == 1 or num_ones > 7:
            return None

        number = header[4] & (0x7f >> num_ones)

        for byte in header[5:4 + num_ones]:
            number = number << 6 | byte & 0x3f

        end = 4 + max(1, num_ones) + {6: 1, 7: 2}.get(header[2] >> 4, 0) + {12: 1, 13: 2, 14: 2}.get(header[2] & 15, 0)

        if end >= len(header) or not self._has_right_sum(header[:end], header[end]):
            return None

        return number if header[1] & 1 else number * self.block_size

    def _find(self, file, place):
        """The first piece that starts at this byte of the sound or after it: (its first sample, its byte)."""

        file.seek(self._start + place)
        data = file.read(self.PIECE_SIZE)
        index = data.find(b"\xff")

        while index != -1:
            sample = self._get_first_sample(data, index)

            if sample is not None and sample < self.num_samples:
                return sample, place + index

            index = data.find(b"\xff", index + 1)

        return None

    def find(self, seconds):
        """The last piece that starts at this point or before it: the seconds to ask Windows for, and where that is."""

        # Windows doesn't count what is left of the last second
        duration = self.num_samples // self.rate if self.rate else 0

        if not duration or not self.block_size:
            raise OSError("the FLAC doesn't say how long it is")

        wanted = round(seconds * self.rate)
        first, last = 0, self._size   # the piece starts between them
        found = 0, 0

        with open(self._path, "rb") as file:
            while last - first > 1:
                middle = (first + last) // 2
                piece = self._find(file, middle)

                if piece is None or piece[0] > wanted:
                    last = middle
                else:
                    found = piece
                    first = max(middle, piece[1])

        sample, place = found
        # A little before it, so that Windows doesn't miss it by a hair
        return max(0, place - 8) / self._size * duration, sample / self.rate


def is_uneven_mp3(file_path):
    """Whether each second of it takes a different room and it doesn't say so: nobody knows then where a point is."""

    with open(encode_path(file_path), "rb") as file:
        size = file.seek(0, 2)
        file.seek(0)
        start = file.read(1 << 16)

        if any(mark in start for mark in (b"Xing", b"Info", b"VBRI")):
            return False

        rates = set()

        for part in range(1, 20):
            file.seek(size * part // 20)
            data = file.read(1 << 13)

            for index in range(len(data) - 4):
                if data[index] != 0xff or data[index + 1] & 0xe6 != 0xe2 or not 0 < data[index + 2] >> 4 < 15:
                    continue

                # The next one is where this one says, or it only looked like one
                length = get_mp3_frame_size(data[index:index + 4])
                following = data[index + length:index + length + 2]

                if length and len(following) == 2 and following[0] == 0xff and following[1] == data[index + 1]:
                    rates.add(data[index + 2] >> 4)
                    break

    return len(rates) > 1


def get_mp3_frame_size(header):

    is_mpeg_1 = header[1] & 0x18 == 0x18
    rates = ((32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320) if is_mpeg_1
             else (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))
    sample_rate = {0: 44100, 1: 48000, 2: 32000}.get(header[2] >> 2 & 3)

    if sample_rate is None or not 0 < header[2] >> 4 < 15 or header[1] & 0x18 == 0x08:
        return 0

    sample_rate //= {0x18: 1, 0x10: 2, 0x00: 4}[header[1] & 0x18]
    return (144 if is_mpeg_1 else 72) * rates[(header[2] >> 4) - 1] * 1000 // sample_rate + (header[2] >> 1 & 1)


class SongFile:
    """A file that Windows decodes, piece by piece, into samples of 32 bits."""

    UNITS = 10_000_000   # of 100 ns, in a second
    FIRST_AUDIO, WHOLE_FILE, ALL_STREAMS = 0xFFFFFFFD, 0xFFFFFFFF, 0xFFFFFFFE

    def __init__(self, windows, file_path):

        self.windows = windows
        self.file_path = file_path
        self.duration = None
        self._reader = None
        self._format = None
        self._is_started = False   # something of the file has been read
        self._is_read = False      # all of it
        self._silence = 0, 0       # samples before and after the song, that aren't part of it
        self._num_skipped = 0      # bytes, of the ones before
        self._last_data = b""      # it may be of the ones after
        self._first_piece = None   # what was read to know what it's like
        self._wanted = None        # the point that it has been sent to, in seconds, until it's there
        self._place = None         # where it is after going to a point, if it's known better than Windows
        self._flac_frames = None
        self._must_restart = None  # only from the start it's known where it is

    @property
    def is_read(self):
        return self._is_read

    @property
    def sound_format(self):
        return self._format.channels, self._format.rate

    def open(self):

        self._open_file()

        name = self.file_path.lower()

        if name.endswith(".mp3"):
            self._silence = get_mp3_silence(self.file_path)

        elif name.endswith(".m4a"):
            before, after = get_m4a_silence(self.file_path)
            self._silence = round(before * self._format.rate), round(after * self._format.rate)

    def read_data(self):
        """The next piece of the song, without the silence of its format. After going to a point, from that very one."""

        if self._wanted is not None:
            seconds, data = self._read_from_point()
        else:
            seconds, data = self._read_data()

        before, after = (num_samples * self._format.block for num_samples in self._silence)

        if self._num_skipped < before:
            num_bytes = min(before - self._num_skipped, len(data))
            self._num_skipped += num_bytes
            data = data[num_bytes:]

        if after:
            data = self._last_data + data
            self._last_data = data[-after:]
            data = data[:-after]

        return seconds, data

    # Going to a point #

    def _look_at_format(self):
        """What has to be known of the file itself, because Windows doesn't say it."""

        self._must_restart = False
        name = self.file_path.lower()

        try:
            if name.endswith(".flac"):
                self._flac_frames = FlacFrames(self.file_path)

            elif name.endswith(".mp3"):
                self._must_restart = is_uneven_mp3(self.file_path)

        except OSError as error:
            log.add_debug("Player: %s can't be looked at: %s", (self.file_path, error))
            self._must_restart = name.endswith(".flac")

    def go_to(self, seconds):
        """What is read next starts at this point. Windows goes to one near it, before or after, depending on the
        format: here it's found out which one, and what is before the point is read and left out."""

        if self._must_restart is None:
            self._look_at_format()

        if not self._is_started:
            # Until something is read, Windows says yes and stays at the start
            self.windows.release(self._read_sample()[1])

        self._first_piece = None
        self._last_data = b""
        self._num_skipped = self._silence[0] * self._format.block
        self._wanted = max(0, seconds) + self._silence[0] / self._format.rate
        self._place, asked = None, self._wanted

        if self._must_restart:
            self._place = asked = 0

        elif self._flac_frames is not None and not self._flac_frames.has_table:
            try:
                asked, self._place = self._flac_frames.find(self._wanted)
            except OSError as error:
                log.add_debug("Player: no points in %s: %s", (self.file_path, error))
                self._place = asked = 0

        if self.duration:
            # Past what Windows thinks that is the end, it doesn't go anywhere
            asked = min(asked, max(0, self.duration - 0.1))

        self._send_to(asked)

    def _send_to(self, seconds):

        windows, ctypes = self.windows, self.windows.ctypes
        value = windows.PropVariant(vt=20, value=int(seconds * self.UNITS))
        windows.call(self._reader, 8, ctypes.byref(windows.NO_GUID), ctypes.byref(value))
        self._is_read = False

    def _is_true(self, seconds):
        """Whether Windows is where it says. In a FLAC, that's one of the points of its table."""

        frames = self._flac_frames
        return (frames is None or not seconds
                or any(abs(point / frames.rate - seconds) < 0.01 for point in frames.points))

    def _read_from_point(self):

        seconds, data = self._read_data()

        while not data and not self._is_read:
            seconds, data = self._read_data()

        if self._place is None and data and not self._is_true(seconds):
            self._place = 0
            self._send_to(0)
            _seconds, data = self._read_data()

        place = seconds if self._place is None else self._place
        num_bytes = max(0, round((self._wanted - place) * self._format.rate)) * self._format.block
        wanted, self._wanted = self._wanted, None

        while num_bytes >= len(data) and not self._is_read:
            num_bytes -= len(data)
            _seconds, data = self._read_data()

        return wanted, data[num_bytes:]

    def close(self):
        self.windows.release(self._reader)
        self._reader = None

    def take(self, other):
        """It becomes another file, that is already open."""

        # pylint: disable=protected-access
        self.file_path, self.duration, self._reader, self._format = (
            other.file_path, other.duration, other._reader, other._format)
        self._is_started, self._is_read = other._is_started, other._is_read
        self._silence, self._num_skipped, self._last_data = other._silence, other._num_skipped, other._last_data
        self._first_piece, self._wanted, self._place = other._first_piece, other._wanted, other._place
        self._flac_frames, self._must_restart = other._flac_frames, other._must_restart
        other._reader = None

    def _open_file(self):

        windows, ctypes = self.windows, self.windows.ctypes
        reader, media_type = ctypes.c_void_p(), ctypes.c_void_p()
        windows.check(windows.mfreadwrite.MFCreateSourceReaderFromURL(
            ctypes.c_wchar_p(self.file_path), None, ctypes.byref(reader)))
        self._reader = reader
        first_audio = ctypes.c_uint32(self.FIRST_AUDIO)

        # A cover inside the file can be a stream too
        windows.call(reader, 4, ctypes.c_uint32(self.ALL_STREAMS), ctypes.c_int(0))
        windows.call(reader, 4, first_audio, ctypes.c_int(1))
        windows.check(windows.mfplat.MFCreateMediaType(ctypes.byref(media_type)))

        try:
            windows.call(media_type, 24, ctypes.byref(windows.MAJOR_TYPE), ctypes.byref(windows.AUDIO))
            windows.call(media_type, 24, ctypes.byref(windows.SUBTYPE), ctypes.byref(windows.FLOAT))
            windows.call(reader, 7, first_audio, None, media_type)
        finally:
            windows.release(media_type)

        self._read_format()
        # Some M4A turn out to be otherwise once they are read: with the first format they'd sound too fast
        piece = self._read_data()
        self._first_piece = *piece, self._is_read
        self._is_read = False
        self._read_format()

        value = windows.PropVariant()

        try:
            windows.call(reader, 12, ctypes.c_uint32(self.WHOLE_FILE), ctypes.byref(windows.DURATION),
                         ctypes.byref(value))
            self.duration = value.value / self.UNITS
        except OSError:
            pass  # the tags usually say it

    def _read_format(self):

        windows, ctypes = self.windows, self.windows.ctypes
        media_type = ctypes.c_void_p()
        windows.call(self._reader, 6, ctypes.c_uint32(self.FIRST_AUDIO), ctypes.byref(media_type))
        channels, rate = ctypes.c_uint32(), ctypes.c_uint32()

        try:
            windows.call(media_type, 7, ctypes.byref(windows.NUM_CHANNELS), ctypes.byref(channels))
            windows.call(media_type, 7, ctypes.byref(windows.SAMPLE_RATE), ctypes.byref(rate))
        finally:
            windows.release(media_type)

        block = 4 * channels.value
        self._format = windows.WaveFormat(3, channels.value, rate.value, rate.value * block, block, 32, 0)

    def _read_sample(self):
        """Its time, and the sample itself, if there's any: whoever asks for it releases it."""

        windows, ctypes = self.windows, self.windows.ctypes
        flags, timestamp, sample = ctypes.c_uint32(), ctypes.c_longlong(), ctypes.c_void_p()
        windows.call(self._reader, 9, ctypes.c_uint32(self.FIRST_AUDIO), ctypes.c_uint32(0), None,
                     ctypes.byref(flags), ctypes.byref(timestamp), ctypes.byref(sample))
        self._is_started = True

        if flags.value & 1:
            windows.release(sample)
            raise OSError("the file can't be read any further")

        if flags.value & 2:
            self._is_read = True

        return timestamp.value / self.UNITS, sample

    def _read_data(self):
        """The time of the next piece, and its bytes, if there are any."""

        if self._first_piece is not None:
            (seconds, data, self._is_read), self._first_piece = self._first_piece, None
            return seconds, data

        windows, ctypes = self.windows, self.windows.ctypes
        seconds, sample = self._read_sample()

        if not sample:
            return seconds, b""

        media_buffer = ctypes.c_void_p()

        try:
            windows.call(sample, 41, ctypes.byref(media_buffer))
            data, num_bytes = ctypes.c_void_p(), ctypes.c_uint32()
            windows.call(media_buffer, 3, ctypes.byref(data), None, ctypes.byref(num_bytes))

            try:
                return seconds, ctypes.string_at(data, num_bytes.value)
            finally:
                windows.call(media_buffer, 4)
        finally:
            windows.release(media_buffer)
            windows.release(sample)


class _Song(SongFile, threading.Thread):
    """A file that sounds through the equalizer. It has a thread to itself, that decodes a little ahead of the sound;
    the others only leave here what they want, and read where it is."""

    AHEAD = 1.5          # seconds decoded before they sound: enough for the window to be busy meanwhile
    WAIT = 0.03
    END_AHEAD = 30       # when the next one has to come in over the end, which must be known before
    MAX_PIECES = 20      # of those, at once: meanwhile it doesn't listen
    MAX_QUEUED = 60      # pieces waiting in the voice: with more than 64, XAudio2 gives an error
    SENT_TIME = 0.2      # seconds in each of them, at least, while there's enough decoded
    SHORTEST_FADE = 1    # second, when the next one wasn't ready in time
    MAX_SILENCE = 15     # seconds that are left out before the song that comes in
    FADE_WAIT = 0.01     # the volume goes in steps: this small, they aren't heard
    MIN_RATE, MAX_RATE = 22050, 48000  # of the effect

    # Methods of the voices of XAudio2
    TURN_EFFECT_ON, TURN_EFFECT_OFF = 3, 4
    SET_EFFECT, SET_VOLUME, DESTROY, START, STOP, SUBMIT, GET_STATE = 6, 12, 18, 19, 20, 21, 25
    GET_PERFORMANCE = 11   # and of the engine
    GLITCHES_PLACE = 32    # in what that one gives, in bytes

    def __init__(self, windows, file_path, gains, volume, fade=0):
        """fade: seconds that it takes to be heard whole, over the end of another one."""

        threading.Thread.__init__(self, name="DigsikahEqualizer", daemon=True)
        SongFile.__init__(self, windows, file_path)
        self.gains = gains
        self.volume = volume
        self.is_wanted = False     # to sound: otherwise it's paused
        self.seek_to = None
        self.state = "loading"     # as the ones of sdaudio
        self.position = 0
        self.next_path = None      # the song to go on with, without a silence
        self.moved_to = None       # it's already in that one
        self._next_file = None
        self._refused_path = None  # one that can't come right after, because it isn't like this one or can't be read
        self._next_start = None    # its first sample, among all the ones that this voice was given
        self._first_sample = 0     # the same, of this song
        self.next_song = None      # the one that comes in while this one ends, instead: ready, and still silent
        self.is_leaving = False    # it has come in
        self.goes_on = False       # the sound doesn't end with it, it's cut
        self.fade_seconds = fade
        self._leaves_silence_out = bool(fade)
        self._meter = None         # of how loud it is
        self._meter_start = 0      # in samples of this voice
        self._fade = None          # when the other one comes in
        self._fade_start = 0       # in samples of this voice
        self._num_played = 0
        self._must_end = False
        self._wake = threading.Event()
        self._engine = self._effect = None
        self._master = self._submix = self._voice = None
        self._waiting = deque()    # decoded, but the voice doesn't have it yet
        self._buffers = deque()    # they must stay in memory until they have sounded
        self._start_time = None    # of the first sample that this voice was given
        self._asked_time = None    # where it was asked to go
        self._num_given = 0        # samples, since then
        self._num_left_out = 0     # of the silence before it
        self._is_sounding = False
        self._applied_gains = self._applied_level = None
        self._is_starved = False   # it had nothing to sound with, and the song wasn't over
        self._num_glitches = 0

    def set(self, **values):

        for name, value in values.items():
            setattr(self, name, value)

        self._wake.set()

    def end(self):
        self._must_end = True
        self._wake.set()

    def _get_fade(self):
        """How loud it is while it comes in or leaves, from 0 to 1. Two songs at once sound as loud as one. It goes by
        what has sounded, not by the clock: in a pause it waits, and the end of a song is heard at the end of it."""

        if not self.fade_seconds:
            return 1

        done = min(1, max(0, self._num_played - self._fade_start) / self._format.rate / self.fade_seconds)

        if self.is_leaving:
            return math.cos(done * math.pi / 2)

        if done == 1:
            self.fade_seconds = 0

        return math.sin(done * math.pi / 2)

    def _give_way(self):
        """The other one comes in when what is heard of this one ends. Later if it isn't ready: then it's done in what
        is left. It's known where that is, because the song has been read already."""

        next_song = self.next_song

        if (next_song is None or self.is_leaving or not self._is_read or not self.is_wanted
                or self.seek_to is not None or next_song.state != "paused" or self._fade is None):
            return

        start, duration = self._fade
        seconds_left = self._get_time_ahead(self._num_played)

        if self._num_played < start or seconds_left <= 0:
            return

        # Both take the same: if one changed faster, it would be heard as a jump
        seconds = min(seconds_left, max(self.SHORTEST_FADE, duration - (self._num_played - start) / self._format.rate))
        self._fade_start, self.fade_seconds = self._num_played, seconds
        next_song.set(fade_seconds=seconds, is_wanted=True)
        self.is_leaving = True

    def _plan_fade(self, seconds):

        powers, fade, start = [], None, 0

        if self._meter is not None:
            piece_time = self._meter.piece_samples / self._format.rate
            num_pieces = round(self.END_AHEAD / piece_time)
            powers = self._meter.powers[-num_pieces:]
            start = self._meter_start + (len(self._meter.powers) - len(powers)) * self._meter.piece_samples
            fade = plan_fade(powers, seconds, piece_time)
            self.goes_on = goes_on(powers, piece_time)

        if fade is not None:
            self._fade = start + fade.start * self._format.rate, fade.duration
        elif powers:
            # Only silence is left
            self._fade = 0, 0
        else:
            self._fade = self._num_given - seconds * self._format.rate, seconds

    def run(self):

        windows = self.windows
        windows.ole32.CoInitializeEx(None, 0)
        has_started = False

        try:
            windows.check(windows.mfplat.MFStartup(0x20070, 1))
            has_started = True
            self.open()
            self._open_sound()

            while not self._must_end:
                self._step()
                self._wake.wait(self.FADE_WAIT if self.fade_seconds else self.WAIT)
                self._wake.clear()

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Player: the equalizer can't play %s: %s", (self.file_path, error))
            self._add_note(f"the equalizer stopped ({type(error).__name__}: {error})")
            self.state = "failed"

        finally:
            self._close()

            if has_started:
                windows.mfplat.MFShutdown()

            windows.ole32.CoUninitialize()

    def _add_note(self, text):
        NOTES.append(f"{text}, at {self.position:.1f} s")

    # Opening #

    def _open_sound(self):

        windows, ctypes = self.windows, self.windows.ctypes
        engine, master, effect, submix = (ctypes.c_void_p() for _index in range(4))
        windows.check(windows.xaudio2.XAudio2Create(ctypes.byref(engine), 0, 1))
        self._engine = engine
        # 11: it's music, for Windows
        windows.call(engine, 7, ctypes.byref(master), ctypes.c_uint32(0), ctypes.c_uint32(0), ctypes.c_uint32(0),
                     ctypes.c_wchar_p(None), None, ctypes.c_int(11))
        self._master = master
        windows.check(windows.xaudio2.CreateFX(
            ctypes.byref(windows.EQUALIZER), ctypes.byref(effect), None, 0))
        self._effect = effect

        # In a step of its own, which the effect may need at another rate: XAudio2 converts what goes in and out
        rate = max(self.MIN_RATE, min(self._format.rate, self.MAX_RATE))
        effects = windows.Effects(1, ctypes.pointer(windows.Effect(effect, 1, 2)))
        windows.call(engine, 6, ctypes.byref(submix), ctypes.c_uint32(2), ctypes.c_uint32(rate), ctypes.c_uint32(0),
                     ctypes.c_uint32(0), None, ctypes.byref(effects))
        self._submix = submix
        self._open_voice()

    def _open_voice(self):

        windows, ctypes = self.windows, self.windows.ctypes
        voice = ctypes.c_void_p()
        sends = windows.Sends(1, ctypes.pointer(windows.Send(0, self._submix)))
        windows.call(self._engine, 5, ctypes.byref(voice), ctypes.byref(self._format), ctypes.c_uint32(0),
                     ctypes.c_float(1), None, ctypes.byref(sends), None)
        self._voice = voice
        self._is_sounding = self._is_read = False
        self._start_time = self._meter = self._fade = None
        self._num_given = 0
        self._first_sample = 0

    def _close_voice(self):

        if self._voice:
            self.windows.call(self._voice, self.DESTROY, result=self.windows.ctypes.c_long)

        self._voice = None
        self._waiting.clear()
        self._buffers.clear()

    def _close(self):

        try:
            self._close_voice()

            for voice in (self._submix, self._master):
                if voice:
                    self.windows.call(voice, self.DESTROY, result=self.windows.ctypes.c_long)

            self._close_next()

            for pointer in (self._effect, self._engine, self._reader):
                self.windows.release(pointer)

        except OSError as error:
            log.add_debug("Player: could not close the equalizer: %s", error)

        self._reader = self._engine = self._effect = self._master = self._submix = None

    # Playing #

    def _step(self):

        if self.seek_to is not None:
            self._seek()

        num_queued, num_played = self._get_voice_state()
        self._num_played = num_played
        self._look_for_gaps(num_queued)

        while len(self._buffers) > num_queued:
            self._buffers.popleft()

        if self._next_start is not None and num_played >= self._next_start:
            self._move_to_next()

        while not self._is_read and not self._must_end and self._get_time_ahead(num_played) < self.AHEAD:
            self._read()

        self._read_end()
        self._give_way()
        self._apply()

        if self.is_leaving and self._num_played >= self._fade_start + self.fade_seconds * self._format.rate:
            # What is left of it isn't heard
            self._must_end = True

        self._prepare_next()

        while (self._is_read and self._next_file is not None and not self._next_file.is_read and not self._must_end
               and self._get_time_ahead(num_played) < self.AHEAD):
            self._read_next()

        self._send()

        if self.is_wanted != self._is_sounding:
            self._is_sounding = self.is_wanted
            self.windows.call(self._voice, self.START if self.is_wanted else self.STOP,
                              self.windows.ctypes.c_uint32(0), self.windows.ctypes.c_uint32(0))

        if self.seek_to is None:
            self.position = (self._start_time or 0) + max(0, num_played - self._first_sample) / self._format.rate

        if self._is_read and self._next_start is None and not self._get_voice_state()[0]:
            self.state = "ended"
        else:
            self.state = "playing" if self.is_wanted else "paused"

    def _look_for_gaps(self, num_queued):
        """Whether something that isn't in the song was heard. Only to write it down."""

        is_starved = (self._is_sounding and self._start_time is not None and not self._is_read and not num_queued)

        if is_starved and not self._is_starved:
            self._add_note("the sound ran out, the computer was late")

        self._is_starved = is_starved

        # A lot of room: other versions of XAudio2 could say more things
        data = self.windows.ctypes.create_string_buffer(256)
        self.windows.call(self._engine, self.GET_PERFORMANCE, self.windows.ctypes.byref(data),
                          result=self.windows.ctypes.c_long)
        num_glitches = int.from_bytes(data.raw[self.GLITCHES_PLACE:self.GLITCHES_PLACE + 4], "little")

        if num_glitches > self._num_glitches and self._is_sounding:
            self._add_note(f"Windows left {num_glitches - self._num_glitches} gaps in the sound")

        self._num_glitches = num_glitches

    def _read_end(self):
        """Before another one comes in over the end of this one, it must be known where that is."""

        next_song = self.next_song

        if self.is_leaving:
            return

        if next_song is None:
            self._fade = None
            return

        for _index in range(self.MAX_PIECES):
            if self._is_read or self._must_end or self._get_time_ahead(self._num_played) >= self.END_AHEAD:
                break

            self._read()

        if self._is_read and self._fade is None:
            self._plan_fade(next_song.fade_seconds)

    def _apply(self):

        windows, ctypes = self.windows, self.windows.ctypes
        gains, level = self.gains, self.volume * self._get_fade() * get_headroom(self.gains)

        # In a fade the volume changes all the time: the effect isn't touched if its bands are the same
        if gains != self._applied_gains:
            # With everything at 0 it doesn't touch the sound
            windows.call(self._submix, self.TURN_EFFECT_ON if any(gains) else self.TURN_EFFECT_OFF,
                         ctypes.c_uint32(0), ctypes.c_uint32(0))
            parameters = windows.Gains(*(value for frequency, gain in zip(BANDS, gains)
                                         for value in (frequency, get_level(gain), BANDWIDTH)))
            windows.call(self._submix, self.SET_EFFECT, ctypes.c_uint32(0), ctypes.byref(parameters),
                         ctypes.c_uint32(ctypes.sizeof(parameters)), ctypes.c_uint32(0))
            self._applied_gains = gains

        if level != self._applied_level:
            windows.call(self._submix, self.SET_VOLUME, ctypes.c_float(level), ctypes.c_uint32(0))
            self._applied_level = level

    def _get_voice_state(self):

        state = self.windows.VoiceState()
        self.windows.call(self._voice, self.GET_STATE, self.windows.ctypes.byref(state),
                          self.windows.ctypes.c_uint32(0), result=self.windows.ctypes.c_long)
        return state.num_queued, state.num_played

    def _get_time_ahead(self, num_played):
        num_given = self._num_given if self._start_time is not None else 0
        return (num_given - num_played) / self._format.rate

    def _seek(self):

        self.position = seconds = self.seek_to
        self.seek_to = None
        self._close_voice()
        self._close_next()

        self.go_to(seconds)
        self._open_voice()
        self._num_played = self._fade_start = 0
        self.fade_seconds = 0
        self._leaves_silence_out = False
        self._asked_time = seconds

    # The next one, without a silence #

    def _close_next(self):

        if self._next_file is not None:
            self._next_file.close()

        self._next_file = self._next_start = None

    def _prepare_next(self):
        """It's opened before it's needed: its disk may be slow. Its sound goes after this one's, in the same voice, so
        both must have the same rate and channels, as the songs of an album."""

        next_path = self.next_path

        if self._next_file is not None:
            if self._next_file.file_path == next_path:
                return

            if self._next_start is not None:
                # Its start was waiting to sound already: this one is put again without it
                self.seek_to = self.position

            self._close_next()

        if next_path is None or next_path == self._refused_path or self.seek_to is not None:
            return

        next_file = SongFile(self.windows, next_path)

        try:
            next_file.open()
        except OSError as error:
            log.add_debug("Player: %s can't come without a silence: %s", (next_path, error))
        else:
            if next_file.sound_format == self.sound_format:
                self._next_file = next_file
                return

        next_file.close()
        self._refused_path = next_path

    def _read_next(self):

        _seconds, data = self._next_file.read_data()

        if self._next_start is None:
            self._next_start = self._num_given

        if data:
            self._num_given += len(data) // self._format.block
            self._waiting.append(data)

    def _move_to_next(self):

        next_file, self._next_file = self._next_file, None
        self.close()
        self.take(next_file)
        self._first_sample, self._next_start = self._next_start, None
        self._start_time, self._asked_time = 0, None
        self._meter = self._fade = None
        self.goes_on = False
        self._refused_path = None
        # In this order, so that nobody leaves it this same song as the next one
        self.moved_to = self.file_path
        self.next_path = None

    def _read(self):
        """Decodes one more piece of the file and leaves it in the queue of the voice."""

        _seconds, data = self.read_data()

        if not data:
            return

        if self._leaves_silence_out:
            num_silent = get_silence(data, self._format.rate, self._format.channels)
            data = data[num_silent * self._format.block:]
            self._num_left_out += num_silent
            self._leaves_silence_out = not data and self._num_left_out < self.MAX_SILENCE * self._format.rate

            if not data:
                return

        if self._start_time is None:
            self._start_time = (self._num_left_out / self._format.rate if self._asked_time is None
                                else self._asked_time)
            self._num_given = 0

        if self._meter is None:
            self._meter = PowerMeter(self._format.rate, self._format.channels)
            self._meter_start = self._num_given

        self._meter.add(data)

        self._num_given += len(data) // self._format.block
        self._waiting.append(data)

    def _send(self):
        """What is decoded goes to the voice, which only takes so many pieces: a format can cut a second of sound in
        fifty, so they're joined. What doesn't fit waits for the next time."""

        size = round(self.SENT_TIME * self._format.rate) * self._format.block

        while self._waiting and len(self._buffers) < self.MAX_QUEUED:
            pieces, num_bytes = [], 0

            while self._waiting and num_bytes < size:
                pieces.append(self._waiting.popleft())
                num_bytes += len(pieces[-1])

            self._submit(self.windows.ctypes.create_string_buffer(b"".join(pieces), num_bytes))

    def _submit(self, piece):

        windows, ctypes = self.windows, self.windows.ctypes
        self._buffers.append(piece)
        windows.call(self._voice, self.SUBMIT, ctypes.byref(windows.Buffer(
            num_bytes=len(piece), data=ctypes.addressof(piece))), None)


class EqualizedPlayer:
    """With the same methods as the players of sdaudio.py."""

    def __init__(self):

        self._windows = Windows()
        self._song = None
        self._leaving_song = None  # it goes down while the next one comes in
        self._next_song = None     # the one that will do that, already open
        self._moved_to = None      # it has, and nobody has been told yet
        self._volume = 0.7
        self._gains = (0,) * len(BANDS)

    def set_gains(self, gains):

        self._gains = tuple(gains)

        for song in (self._song, self._leaving_song, self._next_song):
            if song is not None:
                song.set(gains=self._gains)

    def open(self, file_path):

        self.close()
        self._song = _Song(self._windows, file_path, self._gains, self._get_level())
        self._song.start()
        return True

    def set_next(self, file_path, fade=0, is_same_album=False):
        """The song to go on with when this one ends, without a silence, or None. fade: seconds in which it comes in
        while this one leaves. is_same_album: if the sound goes on from one to the other, nothing comes in or leaves."""

        self._follow()
        song = self._song

        if song is not None and song.goes_on and is_same_album:
            fade = 0

        if song is None or self._moved_to is not None or song.moved_to is not None:
            return

        if self._next_song is not None and (not fade or self._next_song.file_path != file_path):
            # In this order: it could be coming in right now
            song.set(next_song=None)
            self._follow()

            if song is not self._song:
                return

            self._next_song.end()
            self._next_song = None

        if fade and file_path is not None:
            if self._next_song is None:
                # It waits open and in silence: a disk can take seconds to wake up
                self._next_song = _Song(self._windows, file_path, self._gains, self._get_level(), fade)
                self._next_song.start()

            song.set(next_path=None, next_song=self._next_song)

        elif song.next_path != file_path:
            song.set(next_path=file_path)

    def _follow(self):
        """The song that came in over the end of the other one is the one that counts now."""

        if self._next_song is not None and self._song.is_leaving:
            self._end_leaving()
            self._leaving_song, self._song, self._next_song = self._song, self._next_song, None
            self._moved_to = self._song.file_path

    def take_moved(self):
        """The song that it has gone on with, only once."""

        self._follow()

        if self._song is None:
            return None

        if self._moved_to is not None:
            moved_to, self._moved_to = self._moved_to, None
        else:
            moved_to, self._song.moved_to = self._song.moved_to, None

        return moved_to

    def _set_wanted(self, is_wanted):

        self._follow()

        # Both, in the middle of a fade: it goes on from there
        for song in (self._song, self._leaving_song):
            if song is not None:
                song.set(is_wanted=is_wanted)

    def play(self):
        self._set_wanted(True)

    def pause(self):
        self._set_wanted(False)

    def get_state(self):

        self._follow()
        song = self._song

        if song is None:
            return "empty"

        if song.state in {"playing", "paused"}:
            # What was asked for, at once
            return "playing" if song.is_wanted else "paused"

        return song.state

    def get_position(self):

        self._follow()

        if self._song is None:
            return None

        seek_to = self._song.seek_to
        return seek_to if seek_to is not None else self._song.position

    def get_duration(self):
        return self._song.duration if self._song is not None else None

    def seek(self, seconds):

        self._follow()
        self._end_leaving()

        if self._song is not None:
            self._song.set(seek_to=seconds, state="paused" if self._song.state == "ended" else self._song.state)

    def _get_level(self):
        # The slider is heard as a cube, as in the other player
        return max(0.0, min(1.0, self._volume)) ** 3

    def set_volume(self, volume):

        self._volume = volume

        for song in (self._song, self._leaving_song, self._next_song):
            if song is not None:
                song.set(volume=self._get_level())

    def _end_leaving(self):

        if self._leaving_song is not None:
            self._leaving_song.end()
            self._leaving_song = None

    def close(self):

        self._end_leaving()
        self._moved_to = None

        for song in (self._song, self._next_song):
            if song is not None:
                song.end()

        self._song = self._next_song = None


def create_player():
    """None where there's no equalizer: outside Windows, or without XAudio2."""

    if sys.platform != "win32":
        return None

    try:
        return EqualizedPlayer()

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Player: there's no equalizer on this computer: %s", error)
        return None
