# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import struct
import sys

from unittest import TestCase
from unittest import skipUnless

from pynicotine import sdaudio
from pynicotine import sdequalizer


class FakePlayer:
    """is_slow: it's loading until it's told otherwise, as Windows' player."""

    def __init__(self, is_slow=False):

        self.is_slow = is_slow
        self.state = sdaudio.EMPTY
        self.position = 0
        self.volume = None
        self.gains = None
        self.opened = []

    def open(self, file_path):
        self.opened.append(file_path)
        self.position = 0
        self.state = sdaudio.LOADING
        return True

    def play(self):
        if not self.is_slow:
            self.state = sdaudio.PLAYING

    def pause(self):
        self.state = sdaudio.PAUSED

    def get_state(self):
        return self.state

    def get_position(self):
        return self.position

    def seek(self, seconds):
        self.position = seconds

    def set_volume(self, volume):
        self.volume = volume

    def set_gains(self, gains):
        self.gains = gains

    def close(self):
        self.state = sdaudio.EMPTY


class EqualizerTest(TestCase):

    def setUp(self):
        self.player = FakePlayer()
        self.equalized_player = FakePlayer()
        self.switch = sdaudio.EqualizerSwitch(self.player, self.equalized_player)

    def play(self, position=30):
        self.switch.open("a.flac")
        self.switch.set_volume(0.5)
        self.switch.play()
        self.switch.seek(position)

    def test_off_nothing_goes_through_it(self):

        self.play()

        self.assertEqual(self.player.opened, ["a.flac"])
        self.assertEqual(self.equalized_player.opened, [])
        self.assertFalse(self.switch.is_equalized)

    def test_on_the_song_goes_on_from_where_it_was(self):

        self.play()
        self.switch.set_equalizer(True, (6, 0, 0, 0))

        self.assertTrue(self.switch.is_equalized)
        self.assertEqual(self.player.state, sdaudio.EMPTY)
        self.assertEqual(self.switch.get_state(), sdaudio.PLAYING)
        self.assertEqual(self.switch.get_position(), 30)
        self.assertEqual(self.equalized_player.volume, 0.5)
        self.assertEqual(self.equalized_player.gains, (6, 0, 0, 0))

        # Another band, with the song in place
        self.switch.set_equalizer(True, (0, 0, 0, 3))
        self.assertEqual(self.equalized_player.opened, ["a.flac"])

    def test_off_again_it_waits_in_silence_for_the_song_to_load(self):

        self.play()
        self.switch.set_equalizer(True, (6, 0, 0, 0))
        self.switch.pause()
        self.player.is_slow = True
        self.switch.set_equalizer(False, (6, 0, 0, 0))

        self.assertTrue(self.switch.is_landing())
        self.assertEqual(self.player.volume, 0)
        self.assertEqual((self.switch.get_state(), self.switch.get_position()), (sdaudio.PAUSED, 30))

        self.player.state = sdaudio.PLAYING

        self.assertFalse(self.switch.is_landing())
        self.assertEqual((self.player.state, self.player.position, self.player.volume), (sdaudio.PAUSED, 30, 0.5))

    def test_what_it_cannot_play_sounds_without_it(self):

        self.switch.set_equalizer(True, (6, 0, 0, 0))
        self.play()
        self.equalized_player.state = sdaudio.FAILED

        self.assertEqual(self.switch.get_state(), sdaudio.PLAYING)
        self.assertFalse(self.switch.is_equalized)
        self.assertEqual(self.player.opened, ["a.flac"])

        self.switch.open("b.flac")
        self.assertTrue(self.switch.is_equalized)

    def test_a_song_that_nobody_can_play(self):

        self.switch.set_equalizer(True, (6, 0, 0, 0))
        self.play()
        self.player.is_slow = True
        self.equalized_player.state = self.player.state = sdaudio.FAILED
        self.switch.get_state()
        self.player.state = sdaudio.FAILED

        self.assertEqual(self.switch.get_state(), sdaudio.FAILED)

    def test_gains(self):

        self.assertEqual(sdequalizer.clean_gains([99, -99, "2", 0]), (12, -12, 2, 0))

        for wrong in ([], None, [1, 2], ["a", 0, 0, 0]):
            self.assertEqual(sdequalizer.clean_gains(wrong), (0, 0, 0, 0))

        for gains in sdequalizer.PRESETS.values():
            self.assertEqual(len(gains), len(sdequalizer.BANDS))
            # Whatever goes up the most ends where it was: it never crackles
            self.assertLessEqual(sdequalizer.get_headroom(gains) * sdequalizer.get_level(max(gains)), 1.0000001)


class SilentSong(sdequalizer._Song):  # pylint: disable=protected-access
    """It decodes, and keeps what would sound."""

    def __init__(self, windows, file_path):
        super().__init__(windows, file_path, (0, 0, 0, 0), 1)
        self.pieces = []

    def _open_voice(self):
        self._start_time = None
        self._is_read = False

    def _close_voice(self):
        self.pieces.clear()

    def _submit(self, piece):
        self.pieces.append(piece.raw)

    def get_first_second(self, seconds):
        """Where it goes on after going to a point, by what the file says and by what is heard."""

        self.seek_to = seconds
        self._seek()

        while not self.pieces:
            self._read()

        level = struct.unpack_from("<f", self.pieces[0])[0]
        return round(self._start_time, 2), round(level * 32768 / 500)


@skipUnless(sys.platform == "win32", "It's for Windows")
class WindowsSongTest(TestCase):
    """Each second of the file is louder than the one before, so what is heard says where it is."""

    def test_it_goes_on_from_the_point_asked_for(self):

        windows = sdequalizer._Windows()  # pylint: disable=protected-access
        windows.ole32.CoInitializeEx(None, 0)
        windows.check(windows.mfplat.MFStartup(0x20070, 1))
        file_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer", "seconds.flac")
        found = {}

        for seconds in (0, 10.5, 40.5):
            song = SilentSong(windows, file_path)
            song._open_file()  # pylint: disable=protected-access
            found[seconds] = [song.get_first_second(seconds), song.get_first_second(20.5)]
            windows.release(song._reader)  # pylint: disable=protected-access

        print("SEEK", found)
        self.assertEqual({seconds: [place[1] for place in places] for seconds, places in found.items()},
                         {0: [0, 20], 10.5: [10, 20], 40.5: [40, 20]})
