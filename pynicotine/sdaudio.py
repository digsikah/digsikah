# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sound for the small player.

On Windows it uses Media Foundation (MFPlay), which comes with Windows itself: nothing is added to the program,
and it plays what Windows plays (MP3, M4A/AAC, FLAC, ALAC, WAV; Opus and Ogg with Windows' extensions). Elsewhere
it uses GStreamer if it's installed. Without either, the player isn't offered.

Every backend has the same small interface: open(), play(), pause(), get_state(), get_position(), get_duration(),
seek() and set_volume(). Times are in seconds, the volume goes from 0 to 1."""

import os
import sys
import time

from pynicotine import sdequalizer
from pynicotine.logfacility import log

# get_state()
EMPTY = "empty"
LOADING = "loading"
PLAYING = "playing"
PAUSED = "paused"
ENDED = "ended"
FAILED = "failed"

AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".m4a", ".aac", ".alac", ".wav", ".wave", ".aif", ".aiff", ".ogg", ".oga", ".opus", ".wma"
}


def is_audio_file(file_path):
    return os.path.splitext(file_path)[1].lower() in AUDIO_EXTENSIONS


class _MediaFoundationPlayer:
    """IMFPMediaPlayer (mfplay.h) through ctypes. Without a callback: the state is read by polling,
    which the bar already does twice a second to move the position."""

    # Index of each method in the IMFPMediaPlayer vtable (IUnknown takes 0-2)
    _PLAY, _PAUSE, _STOP = 3, 4, 5
    _SET_POSITION, _GET_POSITION, _GET_DURATION = 7, 8, 9
    _GET_STATE = 13
    _SET_VOLUME = 20
    _SHUTDOWN = 38
    _RELEASE = 2

    # MFP_MEDIAPLAYER_STATE
    _STATE_EMPTY, _STATE_STOPPED, _STATE_PLAYING, _STATE_PAUSED = 0, 1, 2, 3
    _VT_I8, _VT_UI8 = 20, 21  # GetPosition gives VT_I8, GetDuration gives VT_UI8
    _UNITS_PER_SECOND = 10_000_000  # 100 ns
    _OPEN_TIMEOUT = 8  # seconds
    _ORDER_TIME = 1  # seconds Windows has to obey play() or pause(), which only ask for it and return at once

    def __init__(self):

        import ctypes  # pylint: disable=import-outside-toplevel

        self._ctypes = ctypes
        self._mfplay = ctypes.WinDLL("mfplay.dll")
        self._mfplay.MFPCreateMediaPlayer.restype = ctypes.c_long
        self._mfplay.MFPCreateMediaPlayer.argtypes = (
            ctypes.c_wchar_p, ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p))

        # COM must be ready on this (GTK's) thread; if it already is, this changes nothing
        ctypes.windll.ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED

        class PropVariant(ctypes.Structure):
            _fields_ = [("vt", ctypes.c_ushort), ("reserved1", ctypes.c_ushort), ("reserved2", ctypes.c_ushort),
                        ("reserved3", ctypes.c_ushort), ("value", ctypes.c_longlong),
                        ("padding", ctypes.c_void_p)]

        class Guid(ctypes.Structure):
            _fields_ = [("data", ctypes.c_byte * 16)]

        self._PropVariant = PropVariant  # pylint: disable=invalid-name
        self._position_type = Guid()     # MFP_POSITIONTYPE_100NS is GUID_NULL
        self._player = None
        self._started = False
        self._paused = False
        self._failed = False
        self._ordered_at = None
        self._volume = 0.7
        self._opened_at = 0
        self.last_times = {}  # index: (HRESULT, vt, raw value), to write in the log what Windows answers

    def _call(self, index, *args, argtypes=()):

        ctypes = self._ctypes
        vtable = ctypes.cast(self._player, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        function = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[index])
        return function(self._player, *args)

    def _close(self):

        if self._player is None:
            return

        try:
            self._call(self._SHUTDOWN)
            self._call(self._RELEASE)
        except OSError as error:
            log.add_debug("Player: could not close Media Foundation: %s", error)

        self._player = None

    def open(self, file_path):

        self._close()
        self._started = self._paused = self._failed = False
        self._ordered_at = None
        player = self._ctypes.c_void_p()
        result = self._mfplay.MFPCreateMediaPlayer(file_path, 1, 0, None, None, self._ctypes.byref(player))

        if result < 0 or not player.value:
            log.add(_("Player: Windows can't play %(file)s (error 0x%(code)08X)"),
                    {"file": file_path, "code": result & 0xFFFFFFFF})
            self._failed = True
            return False

        self._player = player.value
        self._opened_at = time.monotonic()
        self.set_volume(self._volume)
        return True

    def play(self):
        if self._player is not None:
            self._paused = False
            self._ordered_at = time.monotonic()
            self._call(self._PLAY)

    def pause(self):
        if self._player is not None:
            self._paused = True
            self._ordered_at = time.monotonic()
            self._call(self._PAUSE)

    def _get_raw_state(self):

        state = self._ctypes.c_int(0)

        if self._player is None or self._call(self._GET_STATE, self._ctypes.byref(state),
                                              argtypes=(self._ctypes.c_void_p,)) < 0:
            return self._STATE_EMPTY

        return state.value

    def get_state(self):

        if self._failed:
            return FAILED

        if self._player is None:
            return EMPTY

        state = self._get_raw_state()

        if (state in {self._STATE_PLAYING, self._STATE_PAUSED} and self._ordered_at is not None
                and time.monotonic() - self._ordered_at < self._ORDER_TIME):
            # Right after an order Windows still answers the state of before: what was asked for is what counts.
            # Otherwise the button changed late, and a second quick click repeated the first one
            state = self._STATE_PAUSED if self._paused else self._STATE_PLAYING

        if state == self._STATE_PLAYING:
            self._started = True
            return PLAYING

        if state == self._STATE_PAUSED or self._paused:
            return PAUSED

        if state == self._STATE_STOPPED and self._started:
            # Nobody stopped it: the song came to its end
            return ENDED

        if not self._started and time.monotonic() - self._opened_at > self._OPEN_TIMEOUT:
            # Without a callback we don't hear about errors: a file that never starts can't be played
            self._failed = True
            return FAILED

        return LOADING

    def _get_time(self, index):

        value = self._PropVariant()

        if self._player is None:
            return None

        result = self._call(index, self._ctypes.byref(self._position_type), self._ctypes.byref(value),
                            argtypes=(self._ctypes.c_void_p, self._ctypes.c_void_p))
        self.last_times[index] = (result & 0xFFFFFFFF, value.vt, value.value)

        if result < 0:
            return None

        if value.vt not in {self._VT_I8, self._VT_UI8}:
            return None

        return max(0, value.value) / self._UNITS_PER_SECOND

    def get_position(self):
        return self._get_time(self._GET_POSITION)

    def get_duration(self):
        return self._get_time(self._GET_DURATION)

    def describe_times(self):
        """What Windows answered last for the position and the length, for the log."""
        return ", ".join(
            f"{name}: hr=0x{result:08X} vt={vt} raw={raw}"
            for name, index in (("position", self._GET_POSITION), ("duration", self._GET_DURATION))
            for result, vt, raw in [self.last_times.get(index, (0, 0, 0))])

    def seek(self, seconds):

        if self._player is None:
            return

        value = self._PropVariant()
        value.vt = self._VT_I8
        value.value = int(max(0, seconds) * self._UNITS_PER_SECOND)
        self._call(self._SET_POSITION, self._ctypes.byref(self._position_type), self._ctypes.byref(value),
                   argtypes=(self._ctypes.c_void_p, self._ctypes.c_void_p))

    def set_volume(self, volume):

        self._volume = volume

        if self._player is not None:
            # The slider is heard as a cube (as in Windows), not straight
            level = max(0.0, min(1.0, volume)) ** 3
            self._call(self._SET_VOLUME, self._ctypes.c_float(level), argtypes=(self._ctypes.c_float,))

    def close(self):
        self._close()


class _GStreamerPlayer:

    def __init__(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst  # pylint: disable=import-outside-toplevel

        Gst.init(None)
        self._gst = Gst
        self._playbin = Gst.ElementFactory.make("playbin", "souldigger-player")

        if self._playbin is None:
            raise RuntimeError("GStreamer has no playbin")

        # Audio only: no video window for files that have one
        self._playbin.set_property("flags", 0x2)  # GST_PLAY_FLAG_AUDIO
        self._state = EMPTY

    def _check_bus(self):

        bus = self._playbin.get_bus()

        while True:
            message = bus.pop_filtered(self._gst.MessageType.EOS | self._gst.MessageType.ERROR)

            if message is None:
                break

            if message.type == self._gst.MessageType.EOS:
                self._state = ENDED
            else:
                error, _debug = message.parse_error()
                log.add_debug("Player: GStreamer error: %s", error)
                self._state = FAILED

    def open(self, file_path):

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel

        self._playbin.set_state(self._gst.State.NULL)
        self._playbin.set_property("uri", GLib.filename_to_uri(os.path.abspath(file_path)))
        self._state = LOADING
        return True

    def play(self):
        if self._playbin.set_state(self._gst.State.PLAYING) == self._gst.StateChangeReturn.FAILURE:
            self._state = FAILED
        elif self._state != FAILED:
            self._state = PLAYING

    def pause(self):
        self._playbin.set_state(self._gst.State.PAUSED)

        if self._state not in {FAILED, ENDED}:
            self._state = PAUSED

    def get_state(self):
        self._check_bus()
        return self._state

    def get_position(self):
        found, position = self._playbin.query_position(self._gst.Format.TIME)
        return position / self._gst.SECOND if found else None

    def get_duration(self):
        found, duration = self._playbin.query_duration(self._gst.Format.TIME)
        return duration / self._gst.SECOND if found and duration > 0 else None

    def seek(self, seconds):
        if self._state == ENDED:
            self._state = PAUSED

        self._playbin.seek_simple(
            self._gst.Format.TIME, self._gst.SeekFlags.FLUSH | self._gst.SeekFlags.KEY_UNIT,
            int(max(0, seconds) * self._gst.SECOND))

    def set_volume(self, volume):
        # The slider is heard as a cube (as in Windows), not straight
        self._playbin.set_property("volume", max(0.0, min(1.0, volume)) ** 3)

    def close(self):
        self._playbin.set_state(self._gst.State.NULL)
        self._state = EMPTY


class EqualizerSwitch:
    """The usual player and, while the equalizer is on, the one that goes through it: with it off, everything sounds
    exactly as without one. If it stops in the middle of a song, it's started again from there, and only if it can't
    the usual one goes on, as loud as before. Songs that follow without a silence, or over the end of the one before,
    go through it too, with all its bands at 0. Changing from one to the other goes on from the same point of the
    song. A file that the equalizer can't play goes through the usual one."""

    SEEK_TIME = 0.3    # seconds given to Windows to get to a point, before it's asked again
    MAX_SEEK_TIME = 2  # and in all
    SEEK_ERROR = 2     # seconds of the song: this near is near enough
    RESTART_TIME = 1   # seconds of the song that it must have gone on, to start the equalizer once more

    def __init__(self, player, equalized_player):

        self._player = player
        self._equalized_player = equalized_player
        self._current = self._wanted_player = player
        self._is_on = False
        self._is_seamless = False
        self._gains = ()
        self._file_path = None
        self._volume = 0.7
        self._is_paused = False
        self._restarted_at = None  # the point of the song where the equalizer was started again
        self._landing = None  # (state, position) to reach, while the usual player loads the song again
        self._first_seek_at = self._last_seek_at = None

    @property
    def is_equalized(self):
        """What sounds now goes through the equalizer."""
        return self._current is self._equalized_player

    def set_equalizer(self, is_on, gains):

        self._is_on, self._gains = is_on, gains
        self._update_player()

    def set_seamless(self, is_seamless):
        """Whether the songs can follow one another without a silence."""

        self._is_seamless = is_seamless
        self._update_player()

    def _get_wanted_player(self):
        return self._equalized_player if self._is_on or self._is_seamless else self._player

    def _update_player(self):

        self._equalized_player.set_gains(self._gains if self._is_on else [0] * len(sdequalizer.BANDS))
        player = self._get_wanted_player()

        if self._landing is None:
            self._apply_volume()

        # A song that the equalizer couldn't play stays in the usual player until something changes
        if player is not self._wanted_player:
            self._wanted_player = player

            if self._file_path is not None:
                self._change_to(player)

    def set_next(self, file_path, fade=0, is_same_album=False):
        """fade: seconds in which it takes the place of the one that sounds. Without them, it comes right after."""

        if self.is_equalized and self._wanted_player is self._equalized_player:
            self._equalized_player.set_next(file_path, fade, is_same_album)

    def take_moved(self):
        """The song it has gone on with by itself, if it has."""

        moved_to = self._equalized_player.take_moved() if self.is_equalized else None

        if moved_to is not None:
            self._file_path = moved_to
            self._restarted_at = None

        return moved_to

    def _apply_volume(self):
        """The equalizer makes everything softer, so that what goes up fits. A song that can't go through it does the
        same: otherwise it would sound much louder than the others, or all of a sudden if it was at the middle."""

        volume = self._volume

        if self._is_on and not self.is_equalized:
            # The players make a cube of it
            volume *= sdequalizer.get_headroom(self._gains) ** (1 / 3)

        self._current.set_volume(volume)

    def _recover(self):
        """The equalizer has stopped. If the song was going on, it's started again at the same point: it may be Windows
        that took the sound away for a moment. If it stops there again, the usual player goes on."""

        position = self._current.get_position() or 0
        last = self._restarted_at or 0

        if position <= last + self.RESTART_TIME:
            sdequalizer.NOTES.append(f"it goes on without the equalizer, at {position:.1f} s")
            self._change_to(self._player)
            return

        sdequalizer.NOTES.append(f"the equalizer is started again, at {position:.1f} s")
        self._restarted_at = position
        self._current.close()
        self._current.open(self._file_path)
        self._apply_volume()
        self._current.seek(position)
        (self._current.pause if self._is_paused else self._current.play)()

    def _change_to(self, player):

        if player is self._current:
            return

        state = self._landing[0] if self._landing is not None else self._current.get_state()
        position = self.get_position()

        if state in {EMPTY, ENDED}:
            return  # the next song that opens goes through the other one

        self._landing = None
        self._current.close()
        self._current = player

        if not player.open(self._file_path):
            return

        if state == FAILED and self._is_paused:
            state = PAUSED

        if state != PAUSED:
            state = PLAYING

        if self.is_equalized:
            self._apply_volume()
            player.seek(position or 0)
            (player.pause if state == PAUSED else player.play)()
            return

        # Windows can't go to a point of a song, nor pause it, until it has loaded it: it's silent until then
        self._landing = state, position
        self._first_seek_at = self._last_seek_at = None
        player.set_volume(0)
        player.play()

    def is_landing(self):
        """Call it often after a change, until it's False."""

        if self._landing is None:
            return False

        real_state = self._current.get_state()

        if real_state == LOADING:
            return True

        state, position = self._landing

        if real_state != FAILED:
            if position and not self._has_arrived(position):
                return True

            if state == PAUSED:
                self._current.pause()

        self._landing = None
        self._apply_volume()
        return False

    def _has_arrived(self, position):
        """Windows is asked again if it didn't listen. After a while it goes on from wherever it is."""

        now = time.monotonic()

        if self._last_seek_at is None or now - self._last_seek_at > self.SEEK_TIME:
            if self._first_seek_at is None:
                self._first_seek_at = now

            elif now - self._first_seek_at > self.MAX_SEEK_TIME:
                return True

            self._last_seek_at = now
            self._current.seek(position)

        return (self._current.get_position() or 0) > position - self.SEEK_ERROR

    def open(self, file_path):

        self._landing = None
        self._file_path = file_path
        self._current.close()
        self._current = self._wanted_player
        self._restarted_at = None
        self._is_paused = False
        self._apply_volume()
        return self._current.open(file_path)

    def play(self):

        self._is_paused = False

        if self._landing is not None:
            self._landing = PLAYING, self._landing[1]
        else:
            self._current.play()

    def pause(self):

        self._is_paused = True

        if self._landing is not None:
            self._landing = PAUSED, self._landing[1]
        else:
            self._current.pause()

    def get_state(self):

        if self.is_landing():
            return self._landing[0]

        state = self._current.get_state()

        if state == FAILED and self.is_equalized:
            self._recover()
            return self.get_state()

        return state

    def get_position(self):
        return self._landing[1] if self._landing is not None else self._current.get_position()

    def get_duration(self):
        return self._current.get_duration()

    def describe_times(self):
        return "equalizer" if self.is_equalized else getattr(self._player, "describe_times", str)()

    def seek(self, seconds):
        if self._landing is not None:
            self._landing = self._landing[0], seconds
            self._first_seek_at = self._last_seek_at = None
        else:
            self._current.seek(seconds)

    def set_volume(self, volume):

        self._volume = volume

        if self._landing is None:
            self._apply_volume()

    def close(self):
        self._landing = None
        self._current.close()
        self._file_path = None


_BACKEND = None
_BACKEND_TRIED = False


def get_backend():
    """The player that sounds on this computer, or None if there's no way to play anything."""

    global _BACKEND, _BACKEND_TRIED  # pylint: disable=global-statement

    if _BACKEND_TRIED:
        return _BACKEND

    _BACKEND_TRIED = True
    backends = (_MediaFoundationPlayer,) if sys.platform == "win32" else (_GStreamerPlayer,)

    for backend in backends:
        try:
            _BACKEND = backend()
            break

        except Exception as error:  # pylint: disable=broad-except
            log.add(_("Player: it can't start on this computer: %s"), error)

    if _BACKEND is not None and (equalized_player := sdequalizer.create_player()) is not None:
        _BACKEND = EqualizerSwitch(_BACKEND, equalized_player)

    return _BACKEND


def is_available():
    return get_backend() is not None


def has_equalizer():
    return isinstance(get_backend(), EqualizerSwitch)
