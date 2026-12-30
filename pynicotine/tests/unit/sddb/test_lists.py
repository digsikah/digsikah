# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your own lists of songs."""

import os
import shutil
import sqlite3
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine.sdcollectionitems import CollectionItem
from pynicotine.sdcollectionitems import find_items
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdlists import ARTIST
from pynicotine.sdlists import FAVORITES
from pynicotine.sdlists import NEWEST
from pynicotine.sdlists import OWN_ORDER
from pynicotine.sdlists import TITLE
from pynicotine.sdlists import YEAR
from pynicotine.sdlists import SongLists
from pynicotine.sdlists import get_file_name
from pynicotine.sdlists import write_m3u


def create_song(path, title, artist="Someone"):

    path = os.path.join(os.sep, *path.split("/"))
    return CollectionItem((path,), os.path.dirname(path), title, artist, False, 2000, "House", 0, True,
                          artist.lower(), f"{title} {artist}".lower())


class SongListsTest(TestCase):

    def setUp(self):

        self.folder = tempfile.mkdtemp()
        self.db = SouldiggerDatabase(os.path.join(self.folder, "souldigger.db"))
        self.db.open()
        self.songs = [create_song(f"music/{number}.mp3", f"Song {number}") for number in range(6)]
        self.lists = SongLists(lambda: self.db)
        self.lists.set_songs(self.songs)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.folder)

    def get_titles(self, list_id):
        return [song.title for song in self.lists.get_item(list_id).songs]

    def test_create_and_add(self):

        list_id = self.lists.create("  For   the car ", self.songs[:2])
        self.assertEqual(self.lists.get_item(list_id).title, "For the car")
        self.assertEqual(self.lists.find_name("for the CAR"), list_id)
        self.assertIsNone(self.lists.find_name("For the bike"))

        # Only the ones that it doesn't have
        num_added, undo = self.lists.add_songs(list_id, self.songs[1:4])
        self.assertEqual(num_added, 2)
        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 1", "Song 2", "Song 3"])
        self.assertEqual(self.lists.add_songs(list_id, self.songs[:3]), (0, None))
        self.assertTrue(undo())
        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 1"])

    def test_order_by_name(self):

        for name in ("trance", "Òpera", "Ambient"):
            self.lists.create(name)

        self.assertEqual([item.title for item in self.lists.get_items()], ["Ambient", "Òpera", "trance"])
        self.assertEqual([item.title for item in find_items(self.lists.get_items(), "opera")], ["Òpera"])
        # An empty one has no file, and isn't a compilation
        self.assertEqual(self.lists.get_items()[0].file_path, "")
        self.assertEqual(find_items(self.lists.get_items(), "va"), [])

    def test_favorites(self):

        path = self.songs[1].file_path
        self.assertFalse(self.lists.is_favorite(path))
        self.lists.create("Ambient", self.songs[:1])
        undo = self.lists.add_favorite(self.songs[1])
        self.assertTrue(self.lists.is_favorite(path))
        self.assertFalse(self.lists.is_favorite(self.songs[0].file_path))
        self.lists.add_favorite(self.songs[3])

        # Always the first one, and no other can have its name
        self.assertEqual([item.title for item in self.lists.get_items()], ["Favorites", "Ambient"])
        self.assertEqual(self.lists.find_name("favorites"), FAVORITES)
        self.assertEqual(self.get_titles(FAVORITES), ["Song 1", "Song 3"])

        # Before the collection is read, as the player asks
        lists = SongLists(lambda: self.db)
        self.assertTrue(lists.is_favorite(path))
        undo_remove = lists.remove_favorite(path)
        self.assertFalse(lists.is_favorite(path))
        self.assertTrue(undo_remove())
        self.assertTrue(lists.is_favorite(path))

        # In another folder now, it's still one
        moved = create_song("other/1.mp3", "Song 1")
        self.lists.set_songs([moved])
        self.assertTrue(self.lists.is_favorite(moved.file_path))
        self.lists.remove_favorite(moved.file_path)
        self.assertFalse(self.lists.is_favorite(moved.file_path))
        self.assertTrue(undo())
        self.assertIsNone(self.lists.get_item(FAVORITES))

    def test_move(self):

        list_id = self.lists.create("Party", self.songs[:4])
        paths = [song.file_path for song in self.songs]
        undo = self.lists.move_song(list_id, paths[0], paths[2])
        self.assertEqual(self.get_titles(list_id), ["Song 1", "Song 2", "Song 0", "Song 3"])
        self.lists.move_song(list_id, paths[3], paths[1])
        self.assertEqual(self.get_titles(list_id), ["Song 3", "Song 1", "Song 2", "Song 0"])
        self.assertIsNone(self.lists.move_song(list_id, paths[0], paths[5]))
        self.assertTrue(undo())
        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 1", "Song 2", "Song 3"])

    def test_remove_and_bring_back(self):

        list_id = self.lists.create("Party", self.songs[:3])
        undo_song = self.lists.remove_song(list_id, self.songs[1].file_path)
        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 2"])
        undo_song()
        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 1", "Song 2"])

        undo = self.lists.remove(list_id)
        self.assertEqual(self.lists.get_items(), [])
        # A new one doesn't take its place
        other_id = self.lists.create("Other")
        self.assertNotEqual(other_id, list_id)
        self.assertTrue(undo())
        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 1", "Song 2"])
        self.assertEqual(len(self.lists.get_items()), 2)

    def test_rename(self):

        list_id = self.lists.create("Party", self.songs[:2])
        self.lists.rename(list_id, "Fiesta")
        self.assertEqual(self.lists.get_item(list_id).title, "Fiesta")
        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 1"])

    def test_songs_in_another_folder(self):

        list_id = self.lists.create("Party", self.songs[:3])
        moved = create_song("other/disk/1.mp3", "Song 1")
        same_title = create_song("other/remix.mp3", "Song 1")
        self.lists.set_songs([self.songs[0], same_title, moved])

        # The one with the same name of file, and what isn't there is remembered
        self.assertEqual(self.lists.get_item(list_id).file_paths, (self.songs[0].file_path, moved.file_path))
        self.assertEqual(self.lists.get_num_missing(list_id), 1)

        # Taking one out, or changing the order, doesn't lose it
        self.lists.move_song(list_id, moved.file_path, self.songs[0].file_path)
        self.lists.remove_song(list_id, self.songs[0].file_path)
        self.lists.set_songs(list(self.songs))
        self.assertEqual(self.get_titles(list_id), ["Song 1", "Song 2"])

        self.lists.set_songs(self.songs[:2])
        undo = self.lists.remove_missing(list_id)
        self.assertEqual(self.lists.get_num_missing(list_id), 0)
        undo()
        self.assertEqual(self.lists.get_num_missing(list_id), 1)

    def test_moved_folder(self):
        """With Digsikah, the lists know it at once."""

        list_id = self.lists.create("Party", self.songs[:2])
        other_id = self.lists.create("Other", self.songs[:1])
        self.db.move_path(os.path.join(os.sep, "music"), os.path.join(os.sep, "tunes"))
        self.lists.set_songs([create_song(f"tunes/{number}.mp3", f"Renamed {number}") for number in range(2)])
        self.assertEqual(self.get_titles(list_id), ["Renamed 0", "Renamed 1"])
        self.assertEqual(self.get_titles(other_id), ["Renamed 0"])

    def test_no_room(self):

        list_id = self.lists.create("Party", self.songs[:2])

        error = sqlite3.OperationalError("database or disk is full")
        error.sqlite_errorcode = sqlite3.SQLITE_FULL

        with (patch.object(SouldiggerDatabase, "save_song_list", side_effect=error),
              patch("pynicotine.sdlists.log_storage_error")):
            self.assertIsNone(self.lists.create("Other"))
            self.assertEqual(self.lists.add_songs(list_id, self.songs[2:4]), (2, None))

        self.assertEqual(self.get_titles(list_id), ["Song 0", "Song 1"])

    def test_m3u(self):

        self.assertEqual(get_file_name('Best: "AC/DC" ?'), "Best_ _AC_DC_ _.m3u8")
        self.assertEqual(get_file_name(" .. "), "lists.m3u8")
        file_path = os.path.join(self.folder, "list.m3u8")
        songs = [create_song("music/ò.mp3", "Òpera"), create_song("music/x.mp3", "X", "")]
        write_m3u(file_path, songs, {songs[0].file_path: 61.6})

        with open(file_path, encoding="utf-8") as file_handle:
            self.assertEqual(file_handle.read().splitlines(), [
                "#EXTM3U", "#EXTINF:62,Someone - Òpera", songs[0].file_path, "#EXTINF:-1,X", songs[1].file_path])

    def test_m3u_with_lines_in_a_title(self):
        """Each line without "#" is a file to open, so a tag can't add one."""

        file_path = os.path.join(self.folder, "list.m3u8")
        song = create_song("music/a.mp3", "One\r\nother.mp3\u2028x")
        write_m3u(file_path, [song], {})

        with open(file_path, encoding="utf-8") as file_handle:
            self.assertEqual(file_handle.read().splitlines(), [
                "#EXTM3U", "#EXTINF:-1,Someone - One other.mp3 x", song.file_path])

    def test_orders(self):

        songs = [
            create_song("music/a.mp3", "Òpera", "Zoe")._replace(year=1999),
            create_song("music/b.mp3", "Amber", "Ana")._replace(year=2014),
            create_song("music/c.mp3", "Untagged", "")._replace(year=None),
            create_song("music/d.mp3", "Zebra", "Ana")._replace(year=1999)]
        self.lists.set_songs(songs)
        list_id = self.lists.create("Party", songs)
        cover_songs = self.lists.get_item(list_id).cover_songs

        for order, titles in ((NEWEST, ["Zebra", "Untagged", "Amber", "Òpera"]),
                              (ARTIST, ["Amber", "Zebra", "Òpera", "Untagged"]),
                              (TITLE, ["Amber", "Òpera", "Untagged", "Zebra"]),
                              (YEAR, ["Amber", "Zebra", "Òpera", "Untagged"])):
            self.lists.set_order(list_id, order)
            self.assertEqual(self.get_titles(list_id), titles)
            # What it's played by, and its cover, that doesn't change
            self.assertEqual(self.lists.get_item(list_id).file_paths,
                             tuple(song.file_path for song in self.lists.get_item(list_id).songs))
            self.assertEqual(self.lists.get_item(list_id).cover_songs, cover_songs)

        # One more, in its place. Yours is still there
        self.lists.set_songs([*songs, self.songs[0]])
        self.lists.add_songs(list_id, [self.songs[0]])
        self.assertEqual(self.get_titles(list_id)[1], "Song 0")
        self.lists.set_order(list_id, OWN_ORDER)
        self.assertEqual(self.get_titles(list_id), ["Òpera", "Amber", "Untagged", "Zebra", "Song 0"])
        self.assertEqual(self.lists.get_order(list_id), OWN_ORDER)
