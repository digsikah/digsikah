# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Statistics counts everything it says it counts, and invents nothing."""

from unittest import TestCase

from pynicotine.sdstats import FileTags
from pynicotine.sdstats import count_albums
from pynicotine.sdstats import count_spellings
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import get_album_artist
from pynicotine.sdstats import is_audio_file


def row(local_path, username="anna", size=10):
    return {"local_path": local_path, "username": username, "size": size}


class StatsTest(TestCase):

    def test_every_artist_is_counted(self):

        artists = count_spellings([f"Artist {number}" for number in range(40)] + ["artist 1", None])

        self.assertEqual(len(artists), 40)
        self.assertEqual(sum(artists.values()), 41)

    def test_most_usual_spelling_wins(self):
        self.assertEqual(dict(count_spellings(["scooter", "Scooter", "Scooter"])), {"Scooter": 3})

    def test_compilation_is_one_album(self):

        tags = {f"/m/hits/{number}.mp3": FileTags(None, f"Artist {number}", "Hits") for number in range(4)}
        albums = count_albums([row(path) for path in tags], tags, by_people=True)

        self.assertEqual([(album.title, album.artist, album.num_files) for album in albums], [("Hits", "", 4)])

    def test_artist_of_an_album(self):

        for files, expected in (
            ([FileTags(None, "A", "X"), FileTags(None, "A feat. B", "X")], ("A", False)),
            ([FileTags(None, "B", "X", "A")], ("A", False)),
            # One song of a compilation: its artist isn't the album's
            ([FileTags(None, "A", "X", "Various Artists")], ("", True)),
            ([FileTags(None, "A", "X"), FileTags(None, "B", "X")], ("", True)),
            # Not known: not made up, and not called a compilation
            ([FileTags(None, None, "X")], ("", False)),
            ([FileTags(None, "A", "X"), FileTags(None, None, "X"), FileTags(None, None, "X")], ("", False))
        ):
            self.assertEqual(get_album_artist(files), expected)

    def test_a_song_taken_many_times_is_one_song(self):

        tags = {"/m/1.mp3": FileTags(None, "A", "Hits"), "/m/2.mp3": FileTags(None, "B", "Hits")}
        album, = count_albums([row("/m/1.mp3")] * 5 + [row("/m/2.mp3")], tags, by_people=True)

        self.assertEqual((album.artist, album.is_compilation), ("", True))

    def test_same_title_of_two_artists_is_two_albums(self):

        tags = {"/m/a/1.mp3": FileTags(None, "A", "Greatest Hits", "A"),
                "/m/b/1.mp3": FileTags(None, "B", "Greatest Hits", "B")}

        self.assertEqual(len(count_albums([row(path) for path in tags], tags, by_people=True)), 2)

    def test_discs_of_an_album_are_together(self):

        tags = {"/m/a/cd1/1.mp3": FileTags(None, "A", "Live", "A"),
                "/m/a/cd2/1.mp3": FileTags(None, "A", "Live", "A")}

        self.assertEqual(len(count_albums([row(path) for path in tags], tags, by_people=False)), 1)

    def test_folder_name_is_not_an_album(self):

        tags = {"/m/Playlists/1.mp3": FileTags(None, "A", None)}
        self.assertEqual(count_albums([row("/m/Playlists/1.mp3")], tags, by_people=True), [])

    def test_albums_by_people_or_by_files(self):

        tags = {"/x/1.mp3": FileTags(None, "X", "X"), "/y/1.mp3": FileTags(None, "Y", "Y")}
        rows = [row("/x/1.mp3")] * 5 + [row("/y/1.mp3", "pol"), row("/y/1.mp3", "marta")]

        self.assertEqual(count_albums(rows, tags, by_people=True)[0].title, "Y")
        self.assertEqual(count_albums(rows, tags, by_people=False)[0].title, "X")

    def test_covers_are_not_songs(self):

        self.assertTrue(is_audio_file("C:\\Music\\01.FLAC"))
        self.assertFalse(is_audio_file("C:\\Music\\cover.jpg"))
        self.assertFalse(is_audio_file("C:\\Music\\list.m3u"))

    def test_something_is_never_zero_percent(self):

        self.assertEqual(format_percent(1, 697), "<1 %")
        self.assertEqual(format_percent(0, 697), "0 %")
        self.assertEqual(format_percent(1, 4), "25 %")
        self.assertEqual(format_percent(0, 0), "0 %")
