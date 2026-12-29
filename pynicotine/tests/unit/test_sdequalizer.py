# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ctypes
import os
import struct
import sys

from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest import skipUnless
from unittest.mock import Mock
from unittest.mock import patch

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

    def test_one_song_after_another_needs_it_too(self):

        equalized = self.equalized_player
        equalized.set_next, equalized.take_moved = Mock(), Mock(return_value=None)
        self.play()
        self.switch.set_next("b.flac")
        self.assertIsNone(self.switch.take_moved())
        equalized.set_next.assert_not_called()

        # With no change in how they sound
        self.switch.set_equalizer(False, (6, 0, 0, 0))
        self.switch.set_seamless(True)
        self.assertTrue(self.switch.is_equalized)
        self.assertEqual((equalized.opened, equalized.gains), (["a.flac"], [0, 0, 0, 0]))
        self.switch.set_next("b.flac")
        equalized.set_next.assert_called_once_with("b.flac")
        equalized.take_moved.return_value = "b.flac"
        self.assertEqual(self.switch.take_moved(), "b.flac")

        equalized.open = Mock(return_value=True)
        self.assertTrue(self.switch.open_over("c.flac", 5))
        equalized.open.assert_called_once_with("c.flac", 5)

        # The usual player again, with the song that sounds
        self.switch.set_seamless(False)
        self.assertFalse(self.switch.is_equalized)
        self.assertEqual(self.player.opened, ["a.flac", "c.flac"])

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

    def test_off_again_it_asks_until_the_song_is_in_place(self):

        self.play()
        self.switch.set_equalizer(True, (6, 0, 0, 0))
        seeks = []
        self.player.seek = seeks.append  # it doesn't listen

        with patch.object(sdaudio.time, "monotonic", return_value=100) as clock:
            self.switch.set_equalizer(False, (6, 0, 0, 0))
            self.assertTrue(self.switch.is_landing())
            self.assertEqual((seeks, self.player.volume, self.switch.get_position()), ([30], 0, 30))

            clock.return_value = 100.5
            self.assertTrue(self.switch.is_landing())
            self.assertEqual(seeks, [30, 30])

            self.player.position = 29.9
            self.assertFalse(self.switch.is_landing())
            self.assertEqual(self.player.volume, 0.5)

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

    def get_place(self, seconds):
        """Where it goes on after going to a point: what it says, and the second that is heard."""

        self.seek_to = seconds
        self._seek()

        while not self.pieces:
            self._read()

        level = struct.unpack_from("<f", self.pieces[0])[0]
        return self._start_time, round(level * 32768 / 500)


class SilenceTest(TestCase):

    def test_silence_of_an_mp3(self):

        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")

        with open(os.path.join(folder_path, "tone.mp3"), "rb") as file:
            data = file.read()

        self.assertEqual(data[:3], b"ID3")
        sound = data[10 + data[9] + (data[8] << 7):]
        cases = (
            (data, (1729, 551)),
            (sound, (1729, 551)),
            (b"ID3\x04\x00\x00\x00\x00\x02\x01" + bytes(257) + sound, (1729, 551)),
            (sound.replace(b"Info", b"none", 1), (0, 0)),
            (sound[:100], (0, 0)),
            (b"", (0, 0)),
            (bytes(1000), (0, 0)))

        with TemporaryDirectory() as temp_path:
            file_path = os.path.join(temp_path, "song.mp3")

            for content, silence in cases:
                with self.subTest(silence=silence, size=len(content)):
                    with open(file_path, "wb") as file:
                        file.write(content)

                    self.assertEqual(sdequalizer.get_mp3_silence(file_path), silence)

    def test_it_is_left_out(self):

        # pylint: disable=protected-access
        song = sdequalizer.SongFile(None, "song.mp3")
        song._format, song._silence = SimpleNamespace(block=1), (4, 5)

        def read(is_at_start):
            song._skip_silence(is_at_start)
            pieces = [b"___", b"_ab", b"cdefgh", b"ij", b"...", b"..", b""]
            song._read_data = lambda: (0, pieces.pop(0))
            return b"".join(song.read_data()[1] for _index in range(7))

        self.assertEqual(read(True), b"abcdefghij")
        self.assertEqual(read(False), b"____abcdefghij")


class FakeFile:
    """A second of it is ten samples of four bytes, all of them with its number."""

    files = {}  # path: (number, how many samples, format)

    def __init__(self, _windows, file_path):

        self.file_path = file_path
        self.duration = None
        self._reader = self._format = None
        self._is_started = self._is_read = False
        self._place = 0

    def open(self):

        if self.file_path not in self.files:
            raise OSError("it isn't there")

        self._number, self._num_samples, self.sound_format = self.files[self.file_path]
        self._format = SimpleNamespace(rate=10, channels=1, block=4)
        self.duration = self._num_samples / 10

    is_read = property(lambda self: self._is_read)

    def read_data(self):
        """Three samples at a time."""

        num_samples = min(3, self._num_samples - self._place)
        seconds = self._place / 10
        self._place += num_samples
        self._is_read = self._place == self._num_samples
        return seconds, bytes([self._number] * 4 * num_samples)

    def close(self):
        pass


class SeamlessTest(TestCase):
    """The voice is a list of samples, and the test says how many of them have sounded."""

    # pylint: disable=protected-access

    def setUp(self):

        FakeFile.files = {"a": (1, 25, "44"), "b": (2, 25, "44"), "c": (3, 25, "44"), "other": (4, 25, "96")}
        test = self
        self.voice, self.num_played = [], 0

        class Song(sdequalizer._Song):

            def read_data(self):
                piece = self.source.read_data()
                self._is_read = self.source.is_read
                return piece

            sound_format = property(lambda self: self.source.sound_format)

            def close(self):
                pass

            def take(self, other):
                self.source, self.file_path, self._is_read = other, other.file_path, other.is_read

            def _close_voice(self):
                test.voice.clear()
                test.num_played = 0

            def _open_voice(self):
                self._start_time, self._first_sample, self._is_read = None, 0, False

            def _seek(self):
                self._asked_time, self.seek_to = self.seek_to, None
                self._close_voice()
                self._close_next()
                self._open_voice()
                self.source._place, self.source._is_read = round(self._asked_time * 10), False

            def _submit(self, piece):
                self._buffers.append(piece)
                test.voice.extend(piece.raw[::4])

            def _get_voice_state(self):
                return int(test.num_played < len(test.voice)), test.num_played

            def _apply(self):
                pass

        song = self.song = Song(SimpleNamespace(ctypes=ctypes, call=lambda *_args: None), "a", (0, 0, 0, 0), 1)
        patcher = patch.object(sdequalizer, "SongFile", FakeFile)
        patcher.start()
        self.addCleanup(patcher.stop)
        song.source = FakeFile(None, "a")
        song.source.open()
        song._format = song.source._format
        song.is_wanted = True

    def play(self, seconds):

        for _ in range(round(seconds * 10)):
            self.song._step()
            self.num_played = min(self.num_played + 1, len(self.voice))

        self.song._step()

    def test_the_next_one_comes_right_after(self):

        self.song.set(next_path="b")
        self.play(1.5)
        # Its first samples wait already, but it's still the first song
        self.assertEqual((self.song.file_path, self.song.position, self.song.moved_to), ("a", 1.5, None))
        self.assertEqual(self.voice, [1] * 25 + [2] * 6)

        self.play(1)
        self.assertEqual((self.song.file_path, self.song.position, self.song.moved_to), ("b", 0, "b"))

        # And another one after it
        self.song.set(next_path="c", moved_to=None)
        self.play(3)
        self.assertEqual((self.song.file_path, self.song.position, self.song.state), ("c", 0.5, "playing"))
        self.play(3)
        self.assertEqual(self.voice, [1] * 25 + [2] * 25 + [3] * 25)
        self.assertEqual(self.song.state, "ended")

    def test_another_one_when_the_first_was_waiting(self):

        self.song.set(next_path="b")
        self.play(1.5)
        self.song.set(next_path="c")
        self.play(1.2)

        self.assertEqual(self.song.file_path, "c")
        self.assertEqual(self.voice[:10], [1] * 10)
        self.assertNotIn(2, self.voice)

        self.song.set(next_path="b", moved_to=None)
        self.play(1.3)
        self.song.set(next_path=None)
        self.play(3)
        self.assertEqual((self.song.file_path, self.song.state), ("c", "ended"))

    def test_the_ones_that_can_not_follow(self):

        for next_path in ("other", "missing"):
            with self.subTest(next_path=next_path):
                self.song.set(next_path=next_path)
                self.play(3)
                self.assertEqual((self.song.file_path, self.song.state), ("a", "ended"))
                self.assertEqual(self.voice, [1] * 25)

    def test_fade(self):

        song = self.song

        with patch.object(sdequalizer.time, "monotonic", return_value=100) as clock:
            self.assertEqual(song._get_fade(), 1)
            song.leave(4)
            clock.return_value = 102
            self.assertAlmostEqual(song._get_fade() ** 2, 0.5)
            self.assertFalse(song._must_end)
            clock.return_value = 104
            self.assertAlmostEqual(song._get_fade(), 0)
            self.assertTrue(song._must_end)

            entering = sdequalizer._Song(None, "b", (0, 0, 0, 0), 1, fade=4)
            self.assertEqual(entering._get_fade(), 0)
            entering.is_wanted = True
            self.assertEqual(entering._get_fade(), 0)
            clock.return_value = 106
            self.assertAlmostEqual(entering._get_fade() ** 2, 0.5)
            clock.return_value = 109
            self.assertEqual((entering._get_fade(), entering._get_fade()), (1, 1))


@skipUnless(sys.platform == "win32", "It's for Windows")
class WindowsSongTest(TestCase):
    """Each second of the files is louder than the one before, so what is heard says where it is."""

    def test_it_goes_on_from_the_point_asked_for(self):

        # pylint: disable=protected-access
        windows = sdequalizer.Windows()
        windows.ole32.CoInitializeEx(None, 0)
        windows.check(windows.mfplat.MFStartup(0x20070, 1))
        self.addCleanup(windows.mfplat.MFShutdown)
        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")

        # With a table of points, as most programs leave it, and without
        for name in ("table.flac", "seconds.flac"):
            for first in (0, 10.5, 40.5):
                song = SilentSong(windows, os.path.join(folder_path, name))
                song._open_file()

                # The first one is the hard one, with nothing read yet
                for seconds in (first, 20.5, 5.5):
                    with self.subTest(name=name, first=first, seconds=seconds):
                        shown, heard = song.get_place(seconds)
                        self.assertAlmostEqual(shown, seconds, delta=1)
                        self.assertEqual(heard, int(seconds))

                windows.release(song._reader)

    def test_it_does_not_stay_at_a_point_of_the_table(self):
        """The points can be ten seconds apart: the ones asked for here aren't near any of them."""

        # pylint: disable=protected-access
        windows = sdequalizer.Windows()
        windows.ole32.CoInitializeEx(None, 0)
        windows.check(windows.mfplat.MFStartup(0x20070, 1))
        self.addCleanup(windows.mfplat.MFShutdown)
        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")
        places = []

        for name in ("far_points.flac", "table.flac", "seconds.flac"):
            song = SilentSong(windows, os.path.join(folder_path, name))
            song._open_file()
            said = []
            read_data = song.read_data

            def keep_time(read_data=read_data, said=said):
                seconds, data = read_data()
                said.append(seconds)
                return seconds, data

            song.read_data = keep_time

            for seconds in (18.5, 48.5, 7.5, 33.5, 58.5):
                said.clear()
                shown, heard = song.get_place(seconds)
                places.append((name, seconds, said[0], shown, heard))

            windows.release(song._reader)

        wrong = [place for place in places if place[4] != int(place[1])]
        self.assertEqual(wrong, [], f"(file, asked, what Windows says, shown, heard): {places}")

    def test_songs_come_without_the_silence_of_their_format(self):
        """A tone of two seconds: nothing before it nor after it."""

        # pylint: disable=protected-access
        windows = sdequalizer.Windows()
        windows.ole32.CoInitializeEx(None, 0)
        windows.check(windows.mfplat.MFStartup(0x20070, 1))
        self.addCleanup(windows.mfplat.MFShutdown)
        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")

        for name in ("tone.flac", "tone.mp3"):
            with self.subTest(name=name):
                song = sdequalizer.SongFile(windows, os.path.join(folder_path, name))
                song.open()
                data = b""

                while not song.is_read:
                    data += song.read_data()[1]

                song.close()
                samples = struct.unpack(f"<{len(data) // 4}f", data)
                self.assertEqual(song.sound_format, (1, 44100))
                self.assertEqual(len(samples), 88200)
                self.assertGreater(samples[0], 0.4)
                self.assertGreater(samples[-1], 0.4)
