# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from types import SimpleNamespace
from unittest import TestCase

from pynicotine.sdautoplay import pick_similar


def create_songs(genre, num_songs, num_artists=4):
    return [SimpleNamespace(file_path=f"{genre} {i}.mp3", genre=genre, sort_name=f"{genre} artist {i % num_artists}")
            for i in range(num_songs)]


class PickSimilarTest(TestCase):

    def test_same_genre_first_and_then_its_family(self):

        songs = [*create_songs("Jungle", 6), *create_songs("jungle", 2), *create_songs("Drum & Bass", 30),
                 *create_songs("Salsa", 30)]
        picked = pick_similar(songs, "Jungle 0.mp3")

        self.assertEqual(len(picked), 20)
        self.assertEqual(len(set(picked)), 20)
        self.assertTrue(all(file_path.lower().startswith("jungle") for file_path in picked[:7]))
        self.assertTrue(all(file_path.startswith("Drum & Bass") for file_path in picked[7:]))
        self.assertNotIn("Jungle 0.mp3", picked)

    def test_the_ones_heard_do_not_come_again(self):

        songs = create_songs("Salsa", 10)
        heard = [f"Salsa {i}.mp3" for i in range(8)]

        self.assertEqual(sorted(pick_similar(songs, "Salsa 7.mp3", heard)), ["Salsa 8.mp3", "Salsa 9.mp3"])
        self.assertEqual(pick_similar(songs, "Salsa 7.mp3", [song.file_path for song in songs]), ())

    def test_not_two_in_a_row_by_the_same_artist(self):

        songs = create_songs("Salsa", 12, num_artists=3)
        artists = {song.file_path: song.sort_name for song in songs}

        for _ in range(20):
            picked = [artists[file_path] for file_path in pick_similar(songs, "Salsa 0.mp3", num_songs=4)]
            self.assertEqual(len(picked), 4)

            if len(set(picked)) == 3:
                self.assertNotEqual(picked[0], picked[1])

    def test_nothing_to_go_by(self):

        songs = [*create_songs("Other", 5), *create_songs("", 5), *create_songs("Zzyzx", 3)]

        self.assertEqual(pick_similar(songs, "elsewhere.mp3"), ())
        self.assertEqual(pick_similar(songs, "Other 1.mp3"), ())
        self.assertEqual(pick_similar(songs, " 1.mp3"), ())
        # A genre that isn't in any family goes only with itself
        self.assertEqual(sorted(pick_similar(songs, "Zzyzx 0.mp3")), ["Zzyzx 1.mp3", "Zzyzx 2.mp3"])
