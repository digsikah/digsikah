# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-609 (away from the whole computer), D-612 (port in use), D-613 (Music folder suggestion)."""

import os
import tempfile

from unittest import TestCase

from pynicotine import sdidle
from pynicotine import sdmusicfolder


class AwayTest(TestCase):

    def test_goes_away_when_idle_or_locked(self):

        self.assertEqual(sdidle.decide(True, False, 15, 15 * 60, False), "away")
        self.assertIsNone(sdidle.decide(True, False, 15, 60, False))
        self.assertEqual(sdidle.decide(True, False, 15, 0, True), "away")

    def test_never_means_never(self):
        self.assertIsNone(sdidle.decide(True, False, 0, 10 ** 6, True))

    def test_comes_back_only_from_automatic_away(self):

        self.assertEqual(sdidle.decide(False, True, 15, 2, False), "back")
        self.assertIsNone(sdidle.decide(False, True, 15, 2, True))        # still locked
        self.assertIsNone(sdidle.decide(False, True, 15, 600, False))     # still away from the computer
        self.assertIsNone(sdidle.decide(False, False, 15, 0, False))      # «Away» chosen by hand

    def test_unknown_idle_time(self):

        self.assertIsNone(sdidle.decide(True, False, 15, None, False))
        self.assertIsNone(sdidle.decide(False, True, 15, None, False))


class MusicFolderTest(TestCase):

    def test_counts_only_music(self):

        with tempfile.TemporaryDirectory() as folder_path:
            os.makedirs(os.path.join(folder_path, "Artist", "Album"))

            for name in ("01.flac", "02.MP3", "cover.jpg", "notes.txt"):
                with open(os.path.join(folder_path, "Artist", "Album", name), "wb"):
                    pass

            self.assertEqual(sdmusicfolder.count_local_music(folder_path), 2)

    def test_already_shared(self):

        music = os.path.join(os.sep, "home", "me", "Music")
        self.assertTrue(sdmusicfolder.is_already_shared(music, [music]))
        self.assertTrue(sdmusicfolder.is_already_shared(music, [os.path.dirname(music)]))
        self.assertTrue(sdmusicfolder.is_already_shared(music, [os.path.join(music, "Jazz")]))
        self.assertFalse(sdmusicfolder.is_already_shared(music, [os.path.join(os.sep, "home", "me", "Musica")]))
        self.assertFalse(sdmusicfolder.is_already_shared(music, []))

    def test_no_suggestion_without_music(self):

        with tempfile.TemporaryDirectory() as folder_path:
            original = sdmusicfolder.get_music_folder
            sdmusicfolder.get_music_folder = lambda: folder_path

            try:
                self.assertIsNone(sdmusicfolder.find_suggestion([]))

                with open(os.path.join(folder_path, "song.ogg"), "wb"):
                    pass

                self.assertEqual(sdmusicfolder.find_suggestion([]), (folder_path, 1))
                self.assertIsNone(sdmusicfolder.find_suggestion([folder_path]))

            finally:
                sdmusicfolder.get_music_folder = original
