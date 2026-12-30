# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ctypes
import os
import struct
import sys

from functools import partial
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
        equalized.set_next.assert_called_once_with("b.flac", 0, False)
        equalized.take_moved.return_value = "b.flac"
        self.assertEqual(self.switch.take_moved(), "b.flac")

        self.switch.set_next("c.flac", 5, True)
        equalized.set_next.assert_called_with("c.flac", 5, True)
        # The usual player again, with the song that sounds
        self.switch.set_seamless(False)
        self.assertFalse(self.switch.is_equalized)
        self.assertEqual(self.player.opened, ["a.flac", "b.flac"])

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
        self.play(0)
        self.equalized_player.state = sdaudio.FAILED

        self.assertEqual(self.switch.get_state(), sdaudio.PLAYING)
        self.assertFalse(self.switch.is_equalized)
        self.assertEqual(self.player.opened, ["a.flac"])

        self.switch.open("b.flac")
        self.assertTrue(self.switch.is_equalized)

    def test_it_starts_again_in_the_middle_of_a_song(self):

        self.switch.set_equalizer(True, (6, 0, 0, 0))
        self.play()
        self.equalized_player.state = sdaudio.FAILED

        # At the same point, and it sounds the same
        self.assertEqual(self.switch.get_state(), sdaudio.PLAYING)
        self.assertTrue(self.switch.is_equalized)
        self.assertEqual(self.equalized_player.opened, ["a.flac", "a.flac"])
        self.assertEqual((self.equalized_player.position, self.equalized_player.volume), (30, 0.5))

        # Later on, once more
        self.equalized_player.position = 40
        self.equalized_player.state = sdaudio.FAILED
        self.assertEqual(self.switch.get_state(), sdaudio.PLAYING)
        self.assertTrue(self.switch.is_equalized)

        # But not if it stops there again
        self.equalized_player.state = sdaudio.FAILED
        self.switch.get_state()
        self.assertFalse(self.switch.is_equalized)
        self.assertEqual(self.player.position, 40)

    def test_it_starts_again_paused(self):

        self.switch.set_equalizer(True, (6, 0, 0, 0))
        self.play()
        self.switch.pause()

        for _index in range(2):
            self.equalized_player.state = sdaudio.FAILED
            self.assertEqual(self.switch.get_state(), sdaudio.PAUSED)

        self.assertFalse(self.switch.is_equalized)

    def test_without_it_a_song_is_not_louder_than_the_others(self):

        self.switch.set_equalizer(True, (6, 1, 0, 0))
        self.play(0)
        self.equalized_player.state = sdaudio.FAILED
        self.switch.get_state()
        self.assertFalse(self.switch.is_equalized)

        # What sounds is the cube of it
        self.assertAlmostEqual(self.player.volume ** 3, 0.5 ** 3 * sdequalizer.get_level(-6))
        self.switch.set_volume(1)
        self.assertAlmostEqual(self.player.volume ** 3, sdequalizer.get_level(-6))

        # With the equalizer off, the whole volume
        self.switch.set_equalizer(False, (6, 1, 0, 0))
        self.assertEqual(self.player.volume, 1)

    def test_a_song_that_nobody_can_play(self):

        self.switch.set_equalizer(True, (6, 0, 0, 0))
        self.play(0)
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
        self._waiting.clear()
        self.pieces.clear()

    def _submit(self, piece):
        self.pieces.append(piece.raw)

    def get_place(self, seconds):
        """Where it goes on after going to a point: what it says, and the second that is heard."""

        self.seek_to = seconds
        self._seek()

        while not self.pieces and not self._is_read:
            self._read()
            self._send()

        level = struct.unpack_from("<f", self.pieces[0])[0]
        return self._start_time, round(level * 32768 / 500)


class QueueTest(TestCase):
    """XAudio2 takes 64 pieces at once and gives an error with the next one. Before a fade a lot of sound is given, and
    each format cuts it in its own way."""

    # pylint: disable=protected-access

    MAX_QUEUED = 64

    def play(self, rate, piece_samples, seconds, next_song=None, next_path=None):
        """Each piece has a number, so that it's seen if one is lost or moves. Returns how many the voice had at most,
        and how much was given of the next song."""

        queue, heard, most, num_played = [], bytearray(), 0, 0
        num_pieces = round(seconds * rate / piece_samples)

        class File:
            sound_format = "same"

            def __init__(self, _windows=None, file_path="a"):
                self.file_path, self.is_read, self.place = file_path, False, 0
                self._format = SimpleNamespace(rate=rate, channels=1, block=4)

            def open(self):
                pass

            def close(self):
                pass

            def read_data(self):
                self.place += 1
                self.is_read = self.place >= num_pieces
                return 0, struct.pack("<f", self.place / 65536) * piece_samples

        source = File()

        class Song(sdequalizer._Song):
            sound_format = "same"

            def read_data(self):
                piece = source.read_data()
                self._is_read = source.is_read
                return piece

            def close(self):
                pass

            def _submit(self, piece):
                if len(queue) >= QueueTest.MAX_QUEUED:
                    raise OSError("0x88960001")

                self._buffers.append(piece)
                queue.append(len(piece) // 4)
                heard.extend(piece.raw)

            def _get_voice_state(self):
                return len(queue), num_played

            def _apply(self):
                pass

        song = Song(SimpleNamespace(ctypes=ctypes, call=lambda *_args, **_kwargs: None), "a", (0, 0, 0, 0), 1)
        song._format = source._format
        song.is_wanted, song.next_song, song.next_path = True, next_song, next_path

        with patch.object(sdequalizer, "SongFile", File):
            for _ in range(round((seconds - 0.1) / song.WAIT)):
                song._step()
                self.assertFalse(song._is_starved)
                self.assertEqual(song.state, "playing")
                most = max(most, len(queue))
                left = round(song.WAIT * rate)

                while left and queue:
                    num = min(left, queue[0])
                    queue[0] -= num
                    left -= num
                    num_played += num

                    if not queue[0]:
                        queue.pop(0)

                self.assertEqual(left, 0)

        sound = b"".join(struct.pack("<f", num / 65536) * piece_samples for num in range(1, num_pieces + 1))
        self.assertEqual(bytes(heard[:len(sound)]), sound)
        return most, len(heard) - len(sound)

    def test_before_a_fade(self):

        # FLAC has pieces of 4096 samples, or of 1152 and even less, and the rate can be high
        for rate, piece_samples in ((44100, 4096), (44100, 1152), (44100, 576), (96000, 4096), (192000, 4096)):
            with self.subTest(rate=rate, piece_samples=piece_samples):
                next_song = SimpleNamespace(state="loading", fade_seconds=5)
                self.assertLess(self.play(rate, piece_samples, 16, next_song=next_song)[0], self.MAX_QUEUED)

    def test_small_pieces(self):

        for rate, piece_samples in ((44100, 576), (192000, 1152)):
            with self.subTest(rate=rate, piece_samples=piece_samples):
                self.assertLess(self.play(rate, piece_samples, 4)[0], self.MAX_QUEUED)

    def test_the_next_one_without_a_silence(self):
        most, num_more = self.play(44100, 576, 4, next_path="b")
        self.assertLess(most, self.MAX_QUEUED)
        self.assertGreater(num_more, 0)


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

        pieces = [b"___", b"_ab", b"cdefgh", b"ij", b"...", b"..", b""]
        song._read_data = lambda: (0, pieces.pop(0))
        self.assertEqual(b"".join(song.read_data()[1] for _index in range(7)), b"abcdefghij")

    def test_silence_of_an_m4a(self):

        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")

        for name, rate, silence in (("tone.m4a", 44100, (1024, 888)), ("low_rate.m4a", 22050, (1024, 897)),
                                    ("tone.flac", 44100, (0, 0))):
            with self.subTest(name=name):
                values = sdequalizer.get_m4a_silence(os.path.join(folder_path, name))
                self.assertEqual(tuple(round(value * rate) for value in values), silence)


class PointsTest(TestCase):
    """What the files say of where each second is, for when Windows doesn't."""

    folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")

    def test_flac_without_a_table(self):

        frames = sdequalizer.FlacFrames(os.path.join(self.folder_path, "uneven.flac"))
        self.assertFalse(frames.has_table)
        self.assertEqual((frames.rate, frames.block_size), (11025, 4096))

        for seconds in (0, 0.2, 7.3, 11.9, 12.1, 25, 30.6):
            with self.subTest(seconds=seconds):
                asked, place = frames.find(seconds)
                number = place * 11025 / 4096
                self.assertAlmostEqual(number, round(number), places=6)
                self.assertTrue(place <= seconds < place + 4096 / 11025)
                self.assertTrue(0 <= asked <= seconds + 0.3)

    def test_flac_with_one(self):

        frames = sdequalizer.FlacFrames(os.path.join(self.folder_path, "far_points.flac"))
        self.assertTrue(frames.has_table)
        self.assertEqual(frames.points, [0, 106496, 217088, 327680])

        song = sdequalizer.SongFile(None, "a.flac")
        song._flac_frames = frames  # pylint: disable=protected-access

        for seconds, is_true in ((9.6595011, True), (0, True), (29.256827, False)):
            self.assertEqual(song._is_true(seconds), is_true)  # pylint: disable=protected-access

    def test_uneven_mp3(self):

        self.assertTrue(sdequalizer.is_uneven_mp3(os.path.join(self.folder_path, "uneven.mp3")))
        self.assertFalse(sdequalizer.is_uneven_mp3(os.path.join(self.folder_path, "tone.mp3")))

    @staticmethod
    def read_piece(song, pieces, says):
        song._is_read = len(pieces) == 1  # pylint: disable=protected-access
        return says, pieces.pop(0)

    def test_what_is_before_the_point_is_left_out(self):

        # pylint: disable=protected-access
        for place, says, expected in ((None, 1, b"defghijkl"), (0, 7, b"hijkl"), (None, 2.6, b"abcdefghijkl")):
            with self.subTest(place=place, says=says):
                song = sdequalizer.SongFile(None, "song.mp3")
                song._format = SimpleNamespace(block=1, rate=5)
                song._wanted, song._place = (1.6 if place is None else 1.4), place
                pieces = [b"", b"abc", b"defgh", b"ij", b"kl"]

                song._read_data = partial(self.read_piece, song, pieces, says)
                seconds, data = song.read_data()
                self.assertEqual(seconds, 1.6 if place is None else 1.4)

                while not song.is_read:
                    data += song.read_data()[1]

                self.assertEqual(data, expected)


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

        windows = SimpleNamespace(ctypes=ctypes, call=lambda *_args, **_kwargs: None)
        song = self.song = Song(windows, "a", (0, 0, 0, 0), 1)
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
        """The other one comes in when what is left is what it takes, and this one ends in silence at its very end."""

        song = self.song
        other = song.next_song = Mock(fade_seconds=1, state="loading")
        other.set = Mock(side_effect=lambda **values: other.configure_mock(**values))
        song.source._number = 0x3f  # loud

        self.play(1.6)
        self.assertFalse(song.is_leaving)
        self.assertEqual(self.voice, [0x3f] * 25)
        self.assertTrue(song.goes_on)

        # It wasn't ready until now: it's done in what is left
        other.state = "paused"
        self.play(0.1)
        self.assertTrue(song.is_leaving)
        other.set.assert_called_once_with(fade_seconds=0.9, is_wanted=True)
        self.assertGreater(song._get_fade(), 0.98)
        self.play(0.8)
        self.assertAlmostEqual(song._get_fade(), 0)
        self.assertEqual(song.state, "ended")

    def test_the_one_that_comes_in(self):

        song = self.song
        song.fade_seconds = 2
        self.assertEqual(song._get_fade(), 0)
        self.play(1)
        self.assertAlmostEqual(song._get_fade() ** 2, 0.5)
        self.play(1.2)
        self.assertEqual((song._get_fade(), song.fade_seconds), (1, 0))

    def test_the_silence_is_left_out(self):
        """The one before it, and the one after it."""

        song = self.song
        song._leaves_silence_out = True
        pieces = [[0] * 3, [0, 0, 0x3f], [0x3f] * 3, [0x3f] * 14, [0] * 20]
        song.read_data = lambda: self._read_piece(song, pieces)
        song.next_song = Mock(fade_seconds=1, state="paused", goes_on=False)
        self.play(0.1)
        self.assertEqual(self.voice, [0] + [0x3f] * 18 + [0] * 20)
        self.assertFalse(song.goes_on)
        self.assertAlmostEqual(song.position, 0.5)

        self.play(0.7)
        self.assertFalse(song.is_leaving)
        self.play(0.2)
        self.assertTrue(song.is_leaving)
        self.play(1)
        self.assertTrue(song._must_end)

    @staticmethod
    def _read_piece(song, pieces):

        piece = pieces.pop(0)
        song._is_read = not pieces
        return 0, b"".join(bytes([number] * 4) for number in piece)


class ApplyTest(TestCase):
    """What is asked of the effect and of the volume."""

    # pylint: disable=protected-access

    def setUp(self):

        self.calls = []
        self.num_glitches = 0
        windows = SimpleNamespace(ctypes=ctypes, call=self.call, Gains=ctypes.c_float * 12)
        self.song = sdequalizer._Song(windows, "a", (6, 1, 0, 0), 1, fade=5)
        self.song._format = SimpleNamespace(rate=10)
        sdequalizer.NOTES.clear()

    def call(self, _pointer, index, *args, **_kwargs):

        self.calls.append(index)

        if index == self.song.GET_PERFORMANCE:
            place = self.song.GLITCHES_PLACE
            args[0]._obj[place:place + 4] = self.num_glitches.to_bytes(4, "little")

    def test_a_fade_leaves_the_effect_alone(self):

        for self.song._num_played in range(60):
            self.song._apply()

        self.assertEqual(self.calls.count(self.song.SET_EFFECT), 1)
        self.assertEqual(self.calls.count(self.song.SET_VOLUME), 51)

        self.song.gains = (0, 0, 0, 0)
        self.song._apply()
        self.assertEqual(self.calls.count(self.song.SET_EFFECT), 2)
        self.assertEqual(self.calls.count(self.song.TURN_EFFECT_OFF), 1)

    def test_gaps_are_written_down_once(self):

        self.song._is_sounding, self.song._start_time, self.song.position = True, 0, 12
        self.song._look_for_gaps(3)
        self.assertFalse(sdequalizer.NOTES)

        self.num_glitches = 2
        self.song._look_for_gaps(3)
        self.song._look_for_gaps(3)
        self.assertEqual(list(sdequalizer.NOTES), ["Windows left 2 gaps in the sound, at 12.0 s"])

        self.song._look_for_gaps(0)
        self.song._look_for_gaps(0)
        self.assertEqual(len(sdequalizer.NOTES), 2)


class FakeSong:
    """What the player asks of each one."""

    made = []

    def __init__(self, _windows, file_path, _gains, _volume, fade=0):

        self.file_path, self.fade_seconds = file_path, fade
        self.is_wanted = self.is_leaving = self.is_over = self.goes_on = False
        self.next_path = self.next_song = self.moved_to = self.seek_to = None
        self.state, self.position, self.duration = "paused", 0, 40
        self.made.append(self)

    def start(self):
        pass

    def set(self, **values):
        for name, value in values.items():
            setattr(self, name, value)

    def end(self):
        self.is_over = True


class FadeTest(TestCase):

    def setUp(self):

        FakeSong.made = []

        for name, value in (("_Song", FakeSong), ("Windows", Mock())):
            patcher = patch.object(sdequalizer, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.player = sdequalizer.EqualizedPlayer()
        self.player.open("a")
        self.player.play()
        self.player.set_next("b", 5)
        self.player.set_next("b", 5)
        self.first, self.second = FakeSong.made[0], FakeSong.made[1]
        self.assertEqual(len(FakeSong.made), 2)

    def test_it_waits_open(self):

        self.assertIs(self.first.next_song, self.second)
        self.assertFalse(self.second.is_wanted)
        self.assertIsNone(self.player.take_moved())

        # Another one comes next, or none
        self.player.set_next("c", 5)
        self.assertTrue(self.second.is_over)
        self.player.set_next(None)
        self.assertTrue(FakeSong.made[2].is_over)
        self.assertIsNone(self.first.next_song)
        self.assertFalse(self.first.is_over)

    def test_an_album_that_does_not_stop(self):

        self.first.goes_on = True
        self.player.set_next("b", 5, is_same_album=False)
        self.assertIs(self.first.next_song, self.second)

        self.player.set_next("b", 5, is_same_album=True)
        self.assertTrue(self.second.is_over)
        self.assertEqual((self.first.next_song, self.first.next_path), (None, "b"))

    def test_the_other_one_is_the_one_that_counts(self):

        self.first.is_leaving = self.second.is_wanted = True
        self.first.position, self.second.position = 36, 1
        self.assertEqual(self.player.get_position(), 1)
        self.assertEqual(self.player.take_moved(), "b")
        self.assertIsNone(self.player.take_moved())

        # A pause stops both, and they go on together
        self.player.pause()
        self.assertEqual((self.first.is_wanted, self.second.is_wanted), (False, False))
        self.player.play()
        self.assertEqual((self.first.is_wanted, self.second.is_wanted), (True, True))

        # Nothing of the first one is left after going to a point of the second
        self.player.seek(20)
        self.assertEqual((self.first.is_over, self.second.is_over, self.second.seek_to), (True, False, 20))

    def test_it_comes_in_just_when_it_is_called_off(self):

        def set_values(**values):
            FakeSong.set(self.first, is_leaving=True, **values)

        self.first.set = set_values
        self.player.set_next(None)
        self.assertFalse(self.second.is_over)
        self.assertEqual(self.player.take_moved(), "b")

    def test_another_song_ends_all(self):

        self.first.is_leaving = True
        self.player.open("c")
        self.assertTrue(self.first.is_over and self.second.is_over)
        self.assertIsNone(self.player.take_moved())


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

    def test_the_engine_says_how_many_gaps_it_has_left(self):

        # pylint: disable=protected-access
        windows = sdequalizer.Windows()
        windows.ole32.CoInitializeEx(None, 0)
        engine = ctypes.c_void_p()
        windows.check(windows.xaudio2.XAudio2Create(ctypes.byref(engine), 0, 1))
        self.addCleanup(windows.release, engine)

        song = sdequalizer._Song(windows, "a", (0, 0, 0, 0), 1)
        song._engine = engine
        song._look_for_gaps(0)
        self.assertEqual(song._num_glitches, 0)

    def test_it_goes_to_the_very_sample(self):
        """What is heard after going to a point is the same as when the song gets there by itself."""

        # pylint: disable=protected-access
        windows = sdequalizer.Windows()
        windows.ole32.CoInitializeEx(None, 0)
        windows.check(windows.mfplat.MFStartup(0x20070, 1))
        self.addCleanup(windows.mfplat.MFShutdown)
        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")

        def read_all(song):

            data = b""

            while not song.is_read:
                data += song.read_data()[1]

            return data

        for name, seconds, error in (
                ("far_points.flac", 30.7, 0), ("uneven.flac", 30.7, 0),
                ("uneven.mp3", 20.3, 0.1), ("low_rate.m4a", 20.3, 0.1)):
            song = sdequalizer.SongFile(windows, os.path.join(folder_path, name))
            song.open()
            whole = read_all(song)
            block, rate = song._format.block, song._format.rate

            with self.subTest(name=name):
                self.assertAlmostEqual(len(whole) / block / rate, seconds, delta=0.1)

            for asked in (18.5, 7.3, seconds - 1.7, 0, 0.3, 12.1, seconds - 0.2):
                with self.subTest(name=name, asked=asked):
                    song.go_to(asked)
                    data = read_all(song)
                    self.assertAlmostEqual((len(whole) - len(data)) / block / rate, asked, delta=error + 0.0001)

                    if not error:
                        self.assertTrue(data == whole[len(whole) - len(data):])

            song.close()

    def test_songs_come_without_the_silence_of_their_format(self):
        """A tone of two seconds: nothing before it nor after it."""

        # pylint: disable=protected-access
        windows = sdequalizer.Windows()
        windows.ole32.CoInitializeEx(None, 0)
        windows.check(windows.mfplat.MFStartup(0x20070, 1))
        self.addCleanup(windows.mfplat.MFShutdown)
        folder_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sdequalizer")

        for name in ("tone.flac", "tone.mp3", "tone.m4a"):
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
                self.assertGreater(samples[0], 0.3 if name == "tone.m4a" else 0.4)
                self.assertGreater(samples[-1], 0.4)
