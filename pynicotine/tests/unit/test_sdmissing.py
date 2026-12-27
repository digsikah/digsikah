# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums you don't have by artists you do (sdmissing)."""

import os
import shutil
import tempfile

from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdmissing
from pynicotine.config import config
from pynicotine.sdmissing import FoundAlbums
from pynicotine.sdmissing import arrange_albums
from pynicotine.sdmissing import find_albums
from pynicotine.sdmissing import get_name_key
from pynicotine.sdmissing import get_title_key
from pynicotine.sdmissing import rank_sources
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile

OWN_ARTISTS = {get_name_key(name): name for name in ("Pendulum", "Chase & Status", "Pink Floyd")}


def get_folder(path, num_songs=10, extension="flac", bitrate=None):

    attributes = FileAttributes(length=200, bitrate=bitrate) if bitrate else FileAttributes(
        length=200, sample_rate=44100, bit_depth=16)
    return path, [SharedFile(1, f"{number:02d} - Song {number}.{extension}", 1000 + number, None, attributes)
                  for number in range(1, num_songs + 1)]


def get_names(albums):
    return sorted((album.artist, album.title, album.year, len(album.songs)) for album in albums)


class MissingAlbumsTest(TestCase):

    def test_only_albums_by_your_artists(self):

        albums = find_albums([
            get_folder("Music\\Pendulum\\2005 - Hold Your Colour"),
            get_folder("Music\\Pendulum\\2008 - In Silico"),
            get_folder("Music\\Somebody Else\\2008 - Their Album"),
            get_folder("Music\\Chase and Status - No More Idols (2011)"),
            ("Music\\Pendulum\\2010 - Scans", [SharedFile(1, "cover.jpg", 10, None, FileAttributes())])
        ], OWN_ARTISTS)

        self.assertEqual(get_names(albums), [
            ("Chase & Status", "No More Idols", "2011", 10),
            ("Pendulum", "Hold Your Colour", "2005", 10),
            ("Pendulum", "In Silico", "2008", 10)])

    def test_what_is_not_an_album(self):
        """Singles, everything by the artist in one folder, and folders that only sort what's inside."""

        self.assertEqual(find_albums([
            get_folder("Music\\Pendulum\\2007 - Granite", num_songs=2),
            get_folder("Music\\Pendulum - Everything", num_songs=200),
            get_folder("Music\\Pendulum", num_songs=20),
            get_folder("Music\\Pendulum\\2010 - Remixes")
        ], OWN_ARTISTS), [])

    def test_best_copy(self):

        albums = find_albums([
            get_folder("Music\\Pendulum\\2008 - In Silico [MP3]", extension="mp3", bitrate=320, num_songs=12),
            get_folder("Music\\Pendulum\\2008 - In Silico [FLAC]")
        ], OWN_ARTISTS)

        self.assertEqual(get_names(albums), [("Pendulum", "In Silico", "2008", 10)])
        self.assertTrue(albums[0].is_lossless)

    def test_discs_are_one_album(self):

        albums = find_albums([
            get_folder("Music\\Pink Floyd\\1979 - The Wall\\CD2", num_songs=3),
            get_folder("Music\\Pink Floyd\\1979 - The Wall\\CD1", num_songs=4)
        ], OWN_ARTISTS)

        self.assertEqual(get_names(albums), [("Pink Floyd", "The Wall", "1979", 7)])
        self.assertTrue(albums[0].songs[0].virtual_path.endswith("The Wall\\CD1\\01 - Song 1.flac"))
        self.assertTrue(albums[0].songs[-1].folder_path.endswith("CD2"))

    def test_editions(self):

        self.assertEqual(get_title_key("Hold Your Colour (Reissue)"), get_title_key("hold your colour"))
        self.assertEqual(get_title_key("In Silico [FLAC]"), get_title_key("In Silico"))
        self.assertNotEqual(get_title_key("Brand New Machine (Remixes)"), get_title_key("Brand New Machine"))
        self.assertNotEqual(get_title_key("Hits (Vol. 2)"), get_title_key("Hits (Vol. 1)"))
        self.assertEqual(get_title_key("(1984)"), "1984")

    def test_people_together(self):

        people = {
            "anna": find_albums([
                get_folder("Music\\Pendulum\\2005 - Hold Your Colour (Reissue)"),
                get_folder("Music\\Pendulum\\2010 - Immersion"),
                get_folder("Music\\Pink Floyd\\1979 - The Wall")], OWN_ARTISTS),
            "bob": find_albums([get_folder("Music\\Pendulum - Hold Your Colour (2005)")], OWN_ARTISTS)}
        artists = arrange_albums(people, {"pendulum": {get_title_key("Immersion (Deluxe)")}})

        self.assertEqual([artist.name for artist in artists], ["Pendulum", "Pink Floyd"])
        album, = artists[0].albums
        self.assertEqual((album.title, album.year, sorted(album.sources)), ("Hold Your Colour", "2005", ["anna", "bob"]))

    def test_who_to_download_from(self):

        lossless, = find_albums([get_folder("Music\\Pendulum\\2008 - In Silico")], OWN_ARTISTS)
        lossy, = find_albums([get_folder("Music\\Pendulum\\2008 - In Silico", extension="mp3", bitrate=320)],
                             OWN_ARTISTS)
        states = {"offline": (False, None, 9), "busy": (True, False, 9), "free": (True, True, 1),
                  "unknown": (None, None, None), "lossy": (True, True, 99), "silent": (True, None, 9)}
        sources = {username: lossy if username == "lossy" else lossless for username in states}

        self.assertEqual(rank_sources(sources, states.get), ["free", "silent", "busy", "lossy", "unknown", "offline"])


class FoundAlbumsTest(TestCase):

    def setUp(self):

        self.old_path = config.data_folder_path
        config.data_folder_path = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(config.data_folder_path)
        config.data_folder_path = self.old_path

    def test_kept_for_the_next_day(self):

        found = FoundAlbums()
        first_disc = get_folder("Music\\Pink Floyd\\1979 - The Wall\\CD1")
        first_disc[1].append(SharedFile(1, "cover.jpg", 10, None, FileAttributes()))
        albums = find_albums([
            first_disc, get_folder("Music\\Pink Floyd\\1979 - The Wall\\CD2")
        ], OWN_ARTISTS)
        found.add("anna", albums)
        found.add("bob", [])
        found.save()

        loaded = FoundAlbums()
        loaded.load()
        self.assertEqual(loaded.people["bob"], [])
        self.assertEqual(get_names(loaded.people["anna"]), get_names(albums))
        self.assertEqual([(song.virtual_path, song.size, song.attributes.bit_depth)
                          for song in loaded.people["anna"][0].songs],
                         [(song.virtual_path, song.size, 16) for song in albums[0].songs])
        self.assertEqual([song.name for song in loaded.people["anna"][0].others], ["cover.jpg"])
        self.assertEqual(loaded.get_people(), ["anna"])
        self.assertTrue(loaded.was_looked_at("bob"))

        with patch.object(FoundAlbums, "_get_today", return_value=FoundAlbums._get_today() + 8):
            self.assertFalse(loaded.was_looked_at("anna"))

        with patch.object(FoundAlbums, "_get_today", return_value=FoundAlbums._get_today() + 31):
            later = FoundAlbums()
            later.load()
            self.assertEqual(later.people, {})

    def test_broken_file(self):

        with open(FoundAlbums.get_path(), "w", encoding="utf-8") as file_handle:
            file_handle.write('{"people": {"anna": [1')

        found = FoundAlbums()
        found.load()
        self.assertEqual(found.people, {})

    def test_not_for_ever(self):

        found = FoundAlbums()
        album, = find_albums([get_folder("Music\\Pendulum\\2008 - In Silico")], OWN_ARTISTS)
        found.add("first", [album])

        for number in range(sdmissing.MAX_KEPT_PEOPLE):
            found.add(f"nothing {number}", [])

        self.assertIn("first", found.people)
        self.assertEqual(len(found.people), sdmissing.MAX_KEPT_PEOPLE)
        found.save()
        self.assertTrue(os.path.isfile(FoundAlbums.get_path()))
