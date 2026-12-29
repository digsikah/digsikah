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
import time

from collections import deque

from pynicotine.logfacility import log
from pynicotine.sdcom import ComCaller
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

    @property
    def is_read(self):
        return self._is_read

    @property
    def sound_format(self):
        return self._format.channels, self._format.rate

    def open(self):

        self._open_file()

        if self.file_path.lower().endswith(".mp3"):
            self._silence = get_mp3_silence(self.file_path)

    def read_data(self):
        """The next piece of the song, without the silence of its format."""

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

    def _skip_silence(self, is_at_start):
        """After going to another point."""

        self._num_skipped = 0 if is_at_start else self._silence[0] * self._format.block
        self._last_data = b""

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

        media_type = ctypes.c_void_p()
        windows.call(reader, 6, first_audio, ctypes.byref(media_type))
        channels, rate = ctypes.c_uint32(), ctypes.c_uint32()

        try:
            windows.call(media_type, 7, ctypes.byref(windows.NUM_CHANNELS), ctypes.byref(channels))
            windows.call(media_type, 7, ctypes.byref(windows.SAMPLE_RATE), ctypes.byref(rate))
        finally:
            windows.release(media_type)

        block = 4 * channels.value
        self._format = windows.WaveFormat(3, channels.value, rate.value, rate.value * block, block, 32, 0)

        value = windows.PropVariant()

        try:
            windows.call(reader, 12, ctypes.c_uint32(self.WHOLE_FILE), ctypes.byref(windows.DURATION),
                         ctypes.byref(value))
            self.duration = value.value / self.UNITS
        except OSError:
            pass  # the tags usually say it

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
    MAX_TIME_ERROR = 1   # seconds
    MIN_RATE, MAX_RATE = 22050, 48000  # of the effect

    # Methods of the voices of XAudio2
    TURN_EFFECT_ON, TURN_EFFECT_OFF = 3, 4
    SET_EFFECT, SET_VOLUME, DESTROY, START, STOP, SUBMIT, GET_STATE = 6, 12, 18, 19, 20, 21, 25

    def __init__(self, windows, file_path, gains, volume, fade=0):
        """fade: seconds that it takes to be heard whole."""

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
        self._fade_seconds = fade
        self._fade_start = None
        self._is_leaving = False
        self._must_end = False
        self._wake = threading.Event()
        self._engine = self._effect = None
        self._master = self._submix = self._voice = None
        self._buffers = deque()    # they must stay in memory until they have sounded
        self._start_time = None    # of the first sample that this voice was given
        self._asked_time = None    # where it was asked to go
        self._num_given = 0        # samples, since then
        self._is_sounding = False
        self._applied = None

    def set(self, **values):

        for name, value in values.items():
            setattr(self, name, value)

        self._wake.set()

    def end(self):
        self._must_end = True
        self._wake.set()

    def leave(self, seconds):
        """It goes down little by little, and ends."""

        # The seconds go last: its thread looks at them first
        self._fade_seconds = 0
        self._fade_start, self._is_leaving = time.monotonic(), True
        self._fade_seconds = seconds
        self._wake.set()

    def _get_fade(self):
        """How loud it is while it comes in or leaves, from 0 to 1. Two songs at once sound as loud as one."""

        if not self._fade_seconds:
            return 1

        if self._fade_start is None:
            if not self.is_wanted:
                return 0

            self._fade_start = time.monotonic()

        done = min(1, (time.monotonic() - self._fade_start) / self._fade_seconds)

        if self._is_leaving:
            self._must_end = self._must_end or done == 1
            return math.cos(done * math.pi / 2)

        if done == 1:
            self._fade_seconds = 0

        return math.sin(done * math.pi / 2)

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
                self._wake.wait(self.WAIT)
                self._wake.clear()

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Player: the equalizer can't play %s: %s", (self.file_path, error))
            self.state = "failed"

        finally:
            self._close()

            if has_started:
                windows.mfplat.MFShutdown()

            windows.ole32.CoUninitialize()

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
        self._start_time = None
        self._first_sample = 0

    def _close_voice(self):

        if self._voice:
            self.windows.call(self._voice, self.DESTROY, result=self.windows.ctypes.c_long)

        self._voice = None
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

        self._apply()

        if self.seek_to is not None:
            self._seek()

        num_queued, num_played = self._get_voice_state()

        while len(self._buffers) > num_queued:
            self._buffers.popleft()

        if self._next_start is not None and num_played >= self._next_start:
            self._move_to_next()

        while not self._is_read and not self._must_end and self._get_time_ahead(num_played) < self.AHEAD:
            self._read()

        self._prepare_next()

        while (self._is_read and self._next_file is not None and not self._next_file.is_read and not self._must_end
               and self._get_time_ahead(num_played) < self.AHEAD):
            self._read_next()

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

    def _apply(self):

        values = self.gains, self.volume * self._get_fade()

        if values == self._applied:
            return

        windows, ctypes = self.windows, self.windows.ctypes

        # With everything at 0 it doesn't touch the sound
        windows.call(self._submix, self.TURN_EFFECT_ON if any(self.gains) else self.TURN_EFFECT_OFF,
                     ctypes.c_uint32(0), ctypes.c_uint32(0))
        parameters = windows.Gains(*(value for frequency, gain in zip(BANDS, self.gains)
                                     for value in (frequency, get_level(gain), BANDWIDTH)))
        windows.call(self._submix, self.SET_EFFECT, ctypes.c_uint32(0), ctypes.byref(parameters),
                     ctypes.c_uint32(ctypes.sizeof(parameters)), ctypes.c_uint32(0))
        windows.call(self._submix, self.SET_VOLUME, ctypes.c_float(values[1] * get_headroom(self.gains)),
                     ctypes.c_uint32(0))
        self._applied = values

    def _get_voice_state(self):

        state = self.windows.VoiceState()
        self.windows.call(self._voice, self.GET_STATE, self.windows.ctypes.byref(state),
                          self.windows.ctypes.c_uint32(0), result=self.windows.ctypes.c_long)
        return state.num_queued, state.num_played

    def _get_time_ahead(self, num_played):
        num_given = self._num_given if self._start_time is not None else 0
        return (num_given - num_played) / self._format.rate

    def _seek(self):

        windows, ctypes = self.windows, self.windows.ctypes
        self.position = seconds = self.seek_to
        self.seek_to = None
        self._close_voice()
        self._close_next()

        if not self._is_started:
            # Until something is read, Windows says yes and stays at the start
            windows.release(self._read_sample()[1])

        value = windows.PropVariant(vt=20, value=int(max(0, seconds) * self.UNITS))
        windows.call(self._reader, 8, ctypes.byref(windows.NO_GUID), ctypes.byref(value))
        self._open_voice()
        self._skip_silence(is_at_start=seconds <= 0)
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
            self._submit(self.windows.ctypes.create_string_buffer(data, len(data)))

    def _move_to_next(self):

        next_file, self._next_file = self._next_file, None
        self.close()
        self.take(next_file)
        self._first_sample, self._next_start = self._next_start, None
        self._start_time, self._asked_time = 0, None
        self._refused_path = None
        # In this order, so that nobody leaves it this same song as the next one
        self.moved_to = self.file_path
        self.next_path = None

    def _read(self):
        """Decodes one more piece of the file and leaves it in the queue of the voice."""

        seconds, data = self.read_data()

        if not data:
            return

        if self._start_time is None:
            # A FLAC without a table of points goes to the right place, but the time it gives is another one
            is_wrong = self._asked_time is not None and abs(seconds - self._asked_time) > self.MAX_TIME_ERROR
            self._start_time = self._asked_time if is_wrong else seconds
            self._num_given = 0

        self._num_given += len(data) // self._format.block
        self._submit(self.windows.ctypes.create_string_buffer(data, len(data)))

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
        self._volume = 0.7
        self._gains = (0,) * len(BANDS)

    def set_gains(self, gains):

        self._gains = tuple(gains)

        if self._song is not None:
            self._song.set(gains=self._gains)

    def open(self, file_path, fade=0):
        """fade: seconds in which it takes the place of the one that sounds."""

        if fade and self._song is not None and self.get_state() == "playing":
            self._end_leaving()
            self._leaving_song, self._song = self._song, None
            self._leaving_song.leave(fade)
        else:
            fade = 0
            self.close()

        self._song = _Song(self._windows, file_path, self._gains, self._get_level(), fade)
        self._song.start()
        return True

    def set_next(self, file_path):
        """The song to go on with when this one ends, without a silence, or None."""

        if self._song is not None and self._song.next_path != file_path and self._song.moved_to is None:
            self._song.set(next_path=file_path)

    def take_moved(self):
        """The song that it has gone on with, only once."""

        if self._song is None:
            return None

        moved_to, self._song.moved_to = self._song.moved_to, None
        return moved_to

    def play(self):
        if self._song is not None:
            self._song.set(is_wanted=True)

    def pause(self):

        self._end_leaving()

        if self._song is not None:
            self._song.set(is_wanted=False)

    def get_state(self):

        song = self._song

        if song is None:
            return "empty"

        if song.state in {"playing", "paused"}:
            # What was asked for, at once
            return "playing" if song.is_wanted else "paused"

        return song.state

    def get_position(self):

        if self._song is None:
            return None

        seek_to = self._song.seek_to
        return seek_to if seek_to is not None else self._song.position

    def get_duration(self):
        return self._song.duration if self._song is not None else None

    def seek(self, seconds):
        if self._song is not None:
            self._song.set(seek_to=seconds, state="paused" if self._song.state == "ended" else self._song.state)

    def _get_level(self):
        # The slider is heard as a cube, as in the other player
        return max(0.0, min(1.0, self._volume)) ** 3

    def set_volume(self, volume):

        self._volume = volume

        for song in (self._song, self._leaving_song):
            if song is not None:
                song.set(volume=self._get_level())

    def _end_leaving(self):

        if self._leaving_song is not None:
            self._leaving_song.end()
            self._leaving_song = None

    def close(self):

        self._end_leaving()

        if self._song is not None:
            self._song.end()
            self._song = None


def create_player():
    """None where there's no equalizer: outside Windows, or without XAudio2."""

    if sys.platform != "win32":
        return None

    try:
        return EqualizedPlayer()

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Player: there's no equalizer on this computer: %s", error)
        return None
