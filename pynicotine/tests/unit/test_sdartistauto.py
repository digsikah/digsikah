# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures added to the artists without you: one after another, never over one of yours, and only what you allowed."""

import os
import tempfile

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.gtkgui import sdartistauto
from pynicotine.sdartistpicture import SEARCHED
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import read_list
from pynicotine.sdartistsearch import ArtistPhoto
from pynicotine.sdartistsearch import PhotoSearch
from pynicotine.sdcollectionitems import ArtistTitles
from pynicotine.sdcovers import FOUND
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdcovers import NOT_FOUND

PHOTO = PhotoSearch(FOUND, (ArtistPhoto(b"", "Ann"),))


class PictureFillerTest(TestCase):

    def setUp(self):

        folder = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(folder.cleanup)
        self.options = {"artist_pictures": False}
        self.config = Mock(data_folder_path=folder.name, sections={"souldigger": self.options})
        self.asked = []      # [(name, callback, is_wanted)]
        self.saved = []
        self.events = Mock()
        self.on_finished = Mock()

        def save_copy(_pixbuf, crop, _source_path, _last_crop, store):
            self.saved.append((store.file_name, store.is_automatic, crop))
            self._put_picture(store)
            return True

        pixbuf = Mock(get_width=lambda: 600, get_height=lambda: 900)

        for target, value in (
            ("pynicotine.sdartistpicture.config", self.config), ("pynicotine.gtkgui.sdartistauto.config", self.config),
            ("pynicotine.gtkgui.sdartistauto.events", self.events),
            ("pynicotine.gtkgui.sdartistauto.read_picture", lambda _image: pixbuf),
            ("pynicotine.gtkgui.sdartistauto.save_copy", save_copy),
            ("pynicotine.gtkgui.sdartistauto.sdartistsearch.search_main",
             lambda name, _albums, _songs, callback, is_wanted: self.asked.append((name, callback, is_wanted))),
            ("pynicotine.gtkgui.sdartistauto.list_artists", lambda *_args: self.artists)
        ):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.artists = [ArtistTitles(name, set(), ["Album"], []) for name in ("Manel", "Boris", "Mishima")]
        self.on_added = Mock()
        self.filler = sdartistauto.PictureFiller(
            lambda _on_read: {"items": ([], [])}, Mock(), self.on_added, self.on_finished)

    @staticmethod
    def _put_picture(store):

        path = store.get_saved_path("jpg")
        os.makedirs(os.path.dirname(path), exist_ok=True)

        with open(path, "wb"):
            pass

    def _answer(self, found):
        self.asked[-1][1](found)

    def test_one_after_another(self):

        self.filler.start(self.artists)
        self.assertEqual([name for name, *_args in self.asked], ["Manel"])
        self.assertEqual((self.filler.number, self.filler.num_total), (1, 3))

        # You choose the one of Boris meanwhile
        self._put_picture(ArtistPicture("Boris"))
        self._answer(PHOTO)
        self.assertEqual([name for name, *_args in self.asked], ["Manel", "Mishima"])
        self.on_added.assert_called_once_with("Manel")

        # The top of a tall photo, where the face is
        self.assertEqual(self.saved, [(ArtistPicture("Manel").file_name, True, (0, 0, 600, 600))])

        self._answer(PhotoSearch(NOT_FOUND))
        self.on_finished.assert_called_once_with(1, True)
        self.assertFalse(self.filler.is_running)

    def test_yours_chosen_during_its_search(self):

        self.filler.start(self.artists[:1])
        self._put_picture(ArtistPicture("Manel"))
        self._answer(PHOTO)
        self.assertEqual(self.saved, [])

    def test_stopped(self):

        self.options["artist_pictures"] = True
        self.filler.start(self.artists)
        self.filler.stop()
        self.assertFalse(self.options["artist_pictures"])
        self.assertFalse(self.asked[0][2]())

        # Its answer was on the way
        self._answer(PHOTO)
        self.assertEqual((len(self.asked), self.saved), (1, []))
        self.assertEqual(read_list(SEARCHED), set())

    def test_busy_sites_are_left_alone(self):

        self.filler.start(self.artists[:2])

        for index in range(sdartistauto.MAX_TRIES * 2):
            self.assertEqual(self.asked[-1][0], ("Manel", "Boris")[index % 2])
            num_asked = len(self.asked)
            self._answer(PhotoSearch(NO_CONNECTION))
            self.assertEqual(len(self.asked), num_asked)

            if self.filler.is_running:
                self.events.schedule.call_args.kwargs["callback"]()

        waits = [call.kwargs["delay"] for call in self.events.schedule.call_args_list]
        self.assertEqual(waits[:5], [60, 120, 240, 480, 900])
        self.assertEqual(max(waits), 900)
        self.on_finished.assert_called_once_with(0, True)
        # It isn't known that there's none
        self.assertEqual(read_list(SEARCHED), set())

    def test_those_that_come(self):

        with patch("pynicotine.gtkgui.sdartistauto.core", covers=Mock()):
            self.filler.search_new()
            self.assertEqual(self.asked, [])

            self.options["artist_pictures"] = True
            self.filler.search_new()

            for _artist in self.artists:
                self._answer(PhotoSearch(NOT_FOUND))

            self.on_finished.assert_called_once_with(0, False)

            # Nothing new
            self.filler.search_new()
            self.assertEqual(len(self.asked), 3)

            self.artists.append(ArtistTitles("Antònia Font", set(), ["Alegria"], []))
            self.filler.search_new()
            self.assertEqual([name for name, *_args in self.asked[3:]], ["Antònia Font"])

            # Turned off in Settings
            self.options["artist_pictures"] = False
            self.filler.option_changed()
            self.assertFalse(self.filler.is_running)
