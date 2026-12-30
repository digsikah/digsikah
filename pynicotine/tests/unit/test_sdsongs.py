# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import tempfile

from unittest import TestCase

from pynicotine.sdsongs import count_folder_songs
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdsongs import get_song_title
from pynicotine.sdsongs import is_song
from pynicotine.sdsongs import read_quality
from pynicotine.slskmessages import FileAttributes


def write_mp3(file_path, num_frames=100):
    """MPEG 1 Layer III, 320 kbps, 44.1 kHz: frames of 1044 bytes, silent."""

    with open(file_path, "wb") as file_handle:
        file_handle.write((b"\xff\xfb\xe0\x00" + bytes(1040)) * num_frames)


class SongsTest(TestCase):

    def test_is_song(self):

        self.assertTrue(is_song("music\\Album\\01 - Song.MP3"))
        self.assertFalse(is_song("music\\Album\\cover.jpg"))
        self.assertFalse(is_song("music\\Album.flac\\cover"))

    def test_quality_from_the_file(self):

        with tempfile.TemporaryDirectory() as folder_path:
            file_path = os.path.join(folder_path, "song.mp3")
            write_mp3(file_path)
            attributes = read_quality(file_path.encode())

            self.assertEqual((attributes.bitrate, attributes.sample_rate), (320, 44100))
            self.assertIsNone(attributes.bit_depth)

            with open(file_path, "wb") as file_handle:
                file_handle.write(b"not a song")

            self.assertIsNone(read_quality(file_path.encode()))
            self.assertIsNone(read_quality(os.path.join(folder_path, "missing.mp3").encode()))

    def test_covers_do_not_speak_for_the_album(self):

        quality = FileAttributes(bitrate=320)
        self.assertEqual(
            get_album_quality([("cover.jpg", FileAttributes()), ("2.mp3", quality)]),
            ("2.mp3", quality, [], 1, 1, quality, None))

    def test_folder_without_songs(self):
        """Its main format speaks for it, not its cover or its notes."""

        def get_formats(*names):
            quality = get_album_quality([(name, None) for name in names])
            return quality.name, quality.others

        self.assertEqual(get_formats("cover.jpg", "Book.pdf", "Book.epub"), ("Book.epub", ["PDF"]))
        self.assertEqual(get_formats("01.mkv", "02.mkv", "02.srt", "info.nfo"), ("01.mkv", []))
        self.assertEqual(get_formats("README.txt", "SETUP", "game.zip"), ("game.zip", []))
        self.assertEqual(get_formats("SETUP"), ("SETUP", []))
        self.assertEqual(get_formats("a.jpg", "b.jpg", "notes.txt"), ("a.jpg", ["TXT"]))

        self.assertEqual(count_folder_songs(["1.mp3", "2.mp3", "cover.jpg"]), 2)
        self.assertEqual(count_folder_songs(["1.mkv", "cover.jpg"]), 2)

    def test_one_song_does_not_speak_for_the_others(self):
        """The quality of an album is only said when that of every song of its format is known."""

        quality = FileAttributes(bitrate=320)
        self.assertEqual(
            get_album_quality([("1.mp3", FileAttributes()), ("2.mp3", quality), ("3.mp3", None), ("a.flac", None)]),
            ("2.mp3", None, ["FLAC"], 1, 3, quality, None))

    def test_song_title(self):

        for path, title in (
            ("Album\\01 - 07 - Boy on a String.flac", "Boy on a String"), ("3. Time.mp3", "Time"),
            ("1-14. Tides.mp3", "Tides"),
            ("7 Rings.mp3", "7 Rings"), ("1979.mp3", "1979"), ("05 - .mp3", "05 - .mp3")
        ):
            self.assertEqual(get_song_title(path), title)

    def test_songs_with_different_qualities(self):
        """The best one isn't that of the album."""

        good, best = FileAttributes(bit_depth=16, sample_rate=44100), FileAttributes(bit_depth=24, sample_rate=96000)
        quality = get_album_quality([("1.flac", good), ("2.flac", best), ("3.flac", good)])
        self.assertIsNone(quality.attributes)
        self.assertEqual(quality.mixed, {(16, 44100): 2, (24, 96000): 1})

        # The bitrate of a lossless file is different in each song, and says nothing
        quality = get_album_quality([
            (f"{number}.flac", FileAttributes(bit_depth=16, sample_rate=44100, bitrate=900 + number))
            for number in range(3)])
        self.assertEqual((quality.attributes.bit_depth, quality.mixed), (16, None))

    def test_mixed_formats(self):

        quality = get_album_quality([
            ("a.flac", None), ("1.mp3", None), ("2.mp3", None), ("booklet.pdf", None)])
        self.assertEqual((quality.name, quality.others), ("1.mp3", ["FLAC"]))

    def test_only_pictures(self):
        self.assertEqual(get_album_quality([("cover.jpg", None)]), ("cover.jpg", None, [], 0, 0, None, None))
