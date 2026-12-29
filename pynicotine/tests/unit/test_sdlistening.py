# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil
import sqlite3
import tempfile
import time

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdlistening
from pynicotine.sdcollectionitems import LATELY
from pynicotine.sdcollectionitems import LONG_AGO
from pynicotine.sdcollectionitems import NEVER_PLAYED
from pynicotine.sdcollectionitems import PLAYED
from pynicotine.sdcollectionitems import CollectionItem
from pynicotine.sdcollectionitems import arrange_items
from pynicotine.sddb import DatabaseError
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdlistening import Listening
from pynicotine.sdlistening import PlayedSongs
from pynicotine.sdlists import SongLists


def get_path(*names):
    return os.path.join(os.sep, *names)


class ListeningTest(TestCase):

    def setUp(self):

        self.options = {"save_plays": True}
        patcher = patch.dict(sdlistening.config.sections, {"souldigger": self.options})
        patcher.start()
        self.addCleanup(patcher.stop)

        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.database = SouldiggerDatabase(os.path.join(folder, "souldigger.db"))
        self.database.open()
        self.addCleanup(self.database.close)
        self.listening = Listening(lambda: self.database)

    def listen(self, start, end, duration=200.0):
        """Twice a second, as the player does."""

        for half_second in range(start * 2, end * 2 + 1):
            self.listening.update(half_second / 2, duration)

    def play(self):
        self.listening.start(get_path("m", "a.flac"), "King Tubby", "Dub", "Roots")

    def get_seconds(self):
        return [row["seconds"] for row in self.database.get_plays()]

    def test_half_of_a_song_counts_once(self):

        self.play()
        self.listen(0, 99)
        self.assertEqual(self.get_seconds(), [])

        self.listen(99, 200)
        self.assertEqual(len(self.get_seconds()), 1)

        self.listening.stop()
        row, = self.database.get_plays()
        self.assertEqual((row["artist"], row["title"], row["album"], row["seconds"]),
                         ("King Tubby", "Dub", "Roots", 200))

    def test_four_minutes_are_enough_of_a_long_one(self):

        self.play()
        self.listen(0, 239, duration=3600)
        self.assertEqual(self.get_seconds(), [])

        self.listen(239, 241, duration=3600)
        self.assertEqual(len(self.get_seconds()), 1)

    def test_jumping_to_the_end_is_not_listening(self):

        self.play()
        self.listen(0, 10)
        self.listen(150, 200)
        self.listening.stop()
        self.assertEqual(self.get_seconds(), [])

    def test_the_same_song_again_is_another_time(self):

        for _number in range(2):
            self.play()
            self.listen(0, 200)

        self.listening.stop()
        self.assertEqual(self.get_seconds(), [200, 200])

    def test_a_song_of_unknown_length(self):

        self.play()
        self.listening.update(None, None)
        self.listen(0, 241, duration=None)
        self.assertEqual(len(self.get_seconds()), 1)

    def test_turned_off_it_saves_nothing(self):

        self.options["save_plays"] = False
        self.play()
        self.listen(0, 200)
        self.listening.stop()
        self.assertEqual(self.get_seconds(), [])

    def test_the_music_goes_on_without_the_database(self):

        for error in (DatabaseError("closed"), sqlite3.OperationalError("full")):
            database = Mock(add_play=Mock(side_effect=error))
            self.listening = Listening(lambda database=database: database)

            with patch.object(sdlistening, "log_storage_error") as log_error:
                self.play()
                self.listen(0, 200)

            # Not again twice a second
            log_error.assert_called_once_with(error)

        self.listening = Listening(lambda: None)
        self.play()
        self.listen(0, 200)

    def test_clearing_and_undoing(self):

        self.play()
        self.listen(0, 200)
        self.listening.stop()
        rows = self.database.clear_plays()
        self.assertEqual(self.get_seconds(), [])

        self.database.restore_plays(rows)
        self.assertEqual(self.get_seconds(), [200])

    def test_a_song_that_moves_takes_its_times_along(self):

        for path in (get_path("m", "a.flac"), get_path("m", "a.flac"), get_path("n", "b.flac")):
            self.database.add_play(path, "", "Dub", "", 0, 100)

        self.database.move_path(get_path("m"), get_path("o"))
        moved_path = os.path.normpath(get_path("o", "a.flac"))
        self.assertEqual([row["path"] for row in self.database.get_plays()],
                         [get_path("n", "b.flac"), moved_path, moved_path])


class PlayedSongsTest(TestCase):

    def setUp(self):

        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        self.database = SouldiggerDatabase(os.path.join(folder, "souldigger.db"))
        self.database.open()
        self.addCleanup(self.database.close)

        self.songs = [self.create_item(f"{number}.mp3") for number in range(5)]
        lists = SongLists(lambda: self.database)
        lists.set_songs(self.songs)
        self.played = PlayedSongs(lambda: self.database, lists.find_song)

    @staticmethod
    def create_item(*names, is_song=True):

        file_paths = tuple(get_path("m", name) for name in names)
        return CollectionItem(file_paths, get_path("m"), names[0], "King Tubby", False, 1976, "Dub", 0, is_song,
                              "king tubby", "")

    def play(self, name, days_ago=1, seconds=100, folder="m"):
        self.database.add_play(get_path(folder, name), "King Tubby", name, "", int(time.time()) - days_ago * 86400,
                               seconds)

    def test_nothing_yet(self):
        self.assertFalse(self.played.update(self.songs))
        self.assertEqual(self.played.get(self.songs[0].file_paths), (0, 0, 0))

    def test_an_album_adds_up_its_songs(self):

        self.play("0.mp3")
        self.play("0.mp3", seconds=50)
        self.play("1.mp3")
        # It was in another folder
        self.play("2.mp3", folder="old")
        # Not in the collection any more
        self.play("gone.mp3")

        self.assertTrue(self.played.update(self.songs))
        self.assertEqual(self.played.get(self.songs[0].file_paths)[:2], (2, 150))
        self.assertEqual(self.played.get([song.file_path for song in self.songs])[:2], (4, 350))

    def test_what_is_new_is_seen(self):

        self.play("0.mp3")
        self.played.update(self.songs)
        self.play("0.mp3")
        self.played.update(self.songs)
        self.assertEqual(self.played.get(self.songs[0].file_paths)[0], 2)

        self.database.clear_plays()
        self.assertFalse(self.played.update(self.songs))

    def arrange(self, items, **options):
        self.played.update(self.songs)
        return [(section.name, [item.title for item in section.items]) for section in arrange_items(
            items, PLAYED, get_played=lambda item: self.played.get(item.file_paths), **options)]

    def test_songs_by_how_many_times(self):

        self.play("0.mp3", seconds=1000)
        self.play("1.mp3")
        self.play("1.mp3")
        self.play("2.mp3", days_ago=120)
        self.play("3.mp3", days_ago=200)
        self.assertEqual(self.arrange(self.songs), [
            (LATELY, ["1.mp3", "0.mp3"]), (LONG_AGO, ["3.mp3", "2.mp3"]), (NEVER_PLAYED, ["4.mp3"])])
        self.assertEqual(self.arrange(self.songs, is_flat=True), [
            (None, ["1.mp3", "0.mp3", "3.mp3", "2.mp3", "4.mp3"])])

    def test_albums_by_how_long(self):

        for name in ("0.mp3", "1.mp3", "2.mp3"):
            self.play(name)

        self.play("3.mp3", seconds=1000)
        self.assertEqual(self.arrange([
            self.create_item("0.mp3", "1.mp3", "2.mp3", is_song=False), self.create_item("3.mp3", is_song=False)
        ]), [(LATELY, ["3.mp3", "0.mp3"])])
