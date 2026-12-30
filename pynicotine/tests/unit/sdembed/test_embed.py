# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The cover goes inside a song and its sound stays the same. The songs are 0.2 seconds of a tone, one of each
format."""

import os
import shutil
import sys
import tempfile
import time

from unittest import TestCase
from unittest import skipUnless
from unittest.mock import patch

from pynicotine import sdembed
from pynicotine.external.tinytag import TinyTag

SONGS_PATH = os.path.dirname(os.path.abspath(__file__))
EXTENSIONS = ("mp3", "flac", "m4a", "ogg", "opus", "wav", "aiff", "wma", "wv")
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 400


@skipUnless(sdembed.is_available(), "mutagen is needed")
class EmbedTest(TestCase):

    def setUp(self):
        self.folder_path = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.folder_path)

    def _copy_song(self, extension):
        return shutil.copy(os.path.join(SONGS_PATH, f"song.{extension}"), self.folder_path)

    def _read(self, file_path):
        with open(file_path, "rb") as file_handle:
            return file_handle.read()

    def test_every_format(self):

        for extension in EXTENSIONS:
            with self.subTest(extension=extension):
                file_path = self._copy_song(extension)
                sound = sdembed.hash_sound(file_path)
                # tinytag can't read a WavPack
                tag = TinyTag.get(file_path) if extension != "wv" else None

                self.assertFalse(sdembed.has_picture(file_path))
                self.assertEqual(sdembed.embed_cover(file_path, JPEG, 600, 600), sdembed.DONE)
                self.assertTrue(sdembed.has_picture(file_path))
                self.assertIn(JPEG, self._read(file_path) if extension not in {"ogg", "opus"} else JPEG)
                self.assertEqual(sdembed.hash_sound(file_path), sound)

                if tag is None:
                    continue

                new_tag = TinyTag.get(file_path)
                self.assertEqual((new_tag.title, new_tag.artist), (tag.title, tag.artist))
                self.assertAlmostEqual(new_tag.duration, tag.duration, places=2)

        self.assertEqual(len(os.listdir(self.folder_path)), len(EXTENSIONS))

    def test_never_replaces_a_cover(self):

        file_path = self._copy_song("flac")
        sdembed.embed_cover(file_path, JPEG)
        before = self._read(file_path)
        self.assertEqual(sdembed.embed_cover(file_path, JPEG + b"other"), sdembed.HAS_COVER)
        self.assertEqual(self._read(file_path), before)

    def test_another_sound_is_another_hash(self):
        """What the whole thing leans on: one changed byte of the sound is seen, in every format."""

        for extension in EXTENSIONS:
            with self.subTest(extension=extension):
                file_path = self._copy_song(extension)
                sound = sdembed.hash_sound(file_path)
                data = bytearray(self._read(file_path))
                # An MP4 ends with its index; the sound of the others is always near the end
                position = data.index(b"mdat") + 100 if extension == "m4a" else len(data) - 200

                if extension == "wv":
                    position = data.index(b"wvpk") + 500

                data[position] ^= 0xFF

                with open(file_path, "wb") as file_handle:
                    file_handle.write(data)

                self.assertNotEqual(sdembed.hash_sound(file_path), sound)

    def test_a_link_to_a_song(self):
        """The song it leads to changes, and the link still leads there."""

        file_path = self._copy_song("mp3")
        link_path = os.path.join(self.folder_path, "links", "song.mp3")
        os.mkdir(os.path.dirname(link_path))

        try:
            os.symlink(file_path, link_path)

        except OSError:
            self.skipTest("Windows only lets some people create links")

        self.assertEqual(sdembed.embed_cover(link_path, JPEG), sdembed.DONE)
        self.assertTrue(os.path.islink(link_path))
        self.assertTrue(sdembed.has_picture(file_path))

    def test_a_copy_that_sounds_different_is_thrown_away(self):

        file_path = self._copy_song("mp3")
        before = self._read(file_path)

        with patch("pynicotine.sdembed.hash_sound", side_effect=[b"one", b"two"]):
            self.assertEqual(sdembed.embed_cover(file_path, JPEG), sdembed.FAILED)

        self.assertEqual(self._read(file_path), before)
        self.assertEqual(os.listdir(self.folder_path), ["song.mp3"])

    def test_a_song_in_use_waits(self):
        """On Windows, a file that is open in another program can't be replaced."""

        file_path = self._copy_song("flac")
        before = self._read(file_path)
        error = PermissionError(13, "In use")
        error.winerror = 32

        with patch("pynicotine.sdembed.os.replace", side_effect=error):
            self.assertEqual(sdembed.embed_cover(file_path, JPEG), sdembed.BUSY)

        self.assertEqual(self._read(file_path), before)
        self.assertEqual(os.listdir(self.folder_path), ["song.flac"])

    @skipUnless(sys.platform == "win32", "Only Windows keeps the date a file was created")
    def test_on_windows(self):
        """With a real file: open, it's left alone; closed, it gets the cover and is as old as it was."""

        file_path = self._copy_song("flac")
        created_at = os.stat(file_path).st_birthtime
        time.sleep(0.1)

        with open(file_path, "rb"):
            self.assertEqual(sdembed.embed_cover(file_path, JPEG), sdembed.BUSY)

        self.assertEqual(sdembed.embed_cover(file_path, JPEG), sdembed.DONE)
        self.assertAlmostEqual(os.stat(file_path).st_birthtime, created_at, places=3)

    def test_a_song_changed_meanwhile_is_left(self):

        file_path = self._copy_song("flac")

        with patch("pynicotine.sdembed._get_stamp", side_effect=[(100, 1), (100, 2)]):
            self.assertEqual(sdembed.embed_cover(file_path, JPEG), sdembed.BUSY)

        self.assertFalse(sdembed.has_picture(file_path))

    def test_what_is_not_a_song(self):

        file_path = os.path.join(self.folder_path, "song.mp3")

        with open(file_path, "wb") as file_handle:
            file_handle.write(b"<html>not a song</html>")

        self.assertIn(sdembed.embed_cover(file_path, JPEG), {sdembed.FAILED, sdembed.NOT_POSSIBLE})
        self.assertEqual(self._read(file_path), b"<html>not a song</html>")
        self.assertFalse(sdembed.can_embed("song.ape"))
        self.assertEqual(sdembed.embed_cover("song.ape", JPEG), sdembed.NOT_POSSIBLE)

    def test_more_places_than_there_is_room_for(self):
        """The song says that it has billions of pieces of sound: that much memory isn't asked for."""

        file_path = self._copy_song("m4a")
        data = self._read(file_path)
        position = data.index(b"stco") + 8

        with open(file_path, "wb") as file_handle:
            file_handle.write(data[:position] + b"\xff" * 4 + data[position + 4:])

        with self.assertRaises(sdembed.UnknownSoundError):
            sdembed.hash_sound(file_path)
