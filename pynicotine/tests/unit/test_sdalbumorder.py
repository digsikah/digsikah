# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The order of the songs of an album, when some of them say little or aren't there."""

import os

from types import SimpleNamespace
from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class AlbumOrderTest(TestCase):

    def setUp(self):
        from pynicotine.gtkgui import sdcollectionpage  # pylint: disable=import-outside-toplevel
        self.page = sdcollectionpage

    def _get_songs(self, discs):
        """Of {path: disc}, [(disc, name)] as they are shown."""

        def read_song(file_path):
            number = int(os.path.basename(file_path)[:2])
            return self.page.AlbumSong(file_path, "Song", "", number, discs[file_path], None, 0, None)

        with patch.object(self.page, "read_song", read_song):
            songs = self.page.get_album_songs(SimpleNamespace(file_paths=tuple(discs)))

        return [(song.disc, os.path.basename(song.file_path)) for song in songs]

    def test_songs_that_do_not_say_their_disc(self):

        folder = os.path.join("m", "Album")
        self.assertEqual(self._get_songs({
            os.path.join(folder, "01.mp3"): 1, os.path.join(folder, "02.mp3"): 0, os.path.join(folder, "03.mp3"): 1,
            os.path.join(folder, "04.mp3"): 2}), [(1, "01.mp3"), (1, "02.mp3"), (1, "03.mp3"), (2, "04.mp3")])

        # In the folder of the second one
        self.assertEqual(self._get_songs({
            os.path.join(folder, "CD1", "01.mp3"): 1, os.path.join(folder, "CD2", "01.mp3"): 2,
            os.path.join(folder, "CD2", "02.mp3"): 0}), [(1, "01.mp3"), (2, "01.mp3"), (2, "02.mp3")])

        # None of them says it
        self.assertEqual(self._get_songs({os.path.join(folder, "02.mp3"): 0, os.path.join(folder, "01.mp3"): 0}),
                         [(0, "01.mp3"), (0, "02.mp3")])

    def test_song_that_is_not_there(self):

        song = self.page.read_song(os.path.join("nowhere", "07 - Seventh.mp3"))
        self.assertEqual((song.number, song.title, song.size), (7, "Seventh", 0))
        # A number that is its title
        self.assertEqual(self.page.read_song(os.path.join("nowhere", "1979.mp3")).number, 0)
