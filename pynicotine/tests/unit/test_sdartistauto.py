# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures added to the artists without you: one after another, never over one of yours, and only what you allowed."""

import os
import tempfile

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.gtkgui import sdartistauto
from pynicotine.sdartistpicture import PLACED
from pynicotine.sdartistpicture import SEARCHED
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import read_list
from pynicotine.sdartistplaces import ArtistPlace
from pynicotine.sdartistsearch import ArtistPhoto
from pynicotine.sdcollectionitems import ArtistTitles
from pynicotine.sdcovers import NO_CONNECTION

PHOTO = ArtistPhoto(b"", "Ann")


class PictureFillerTest(TestCase):

    def setUp(self):

        folder = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(folder.cleanup)
        self.options = {"artist_pictures": False}
        self.config = Mock(data_folder_path=folder.name, sections={"souldigger": self.options})
        self.groups = []     # [([name], callback, is_wanted)], of which it's asked who they are
        self.asked = []      # the same, of one whose photo is asked for
        self.others = []     # the same, of those that Wikipedia is asked about
        self.links = []      # the same, of one whose address is known
        self.places = []     # the same, of those that it's asked where they are from
        self.known_places = {}
        self.unknown = set()
        self.photo_wait = 0
        self.now = 1000.0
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
            # Without covers there are no places to find, whatever other tests have left in the core
            ("pynicotine.gtkgui.sdartistauto.core", Mock(covers=None)),
            ("pynicotine.gtkgui.sdartistauto.events", self.events),
            ("pynicotine.gtkgui.sdartistauto.read_picture", lambda _image: pixbuf),
            ("pynicotine.gtkgui.sdartistauto.save_copy", save_copy),
            ("pynicotine.gtkgui.sdartistauto.sdartistsearch.identify",
             lambda artists, callback, is_wanted: self.groups.append(
                 ([artist.name for artist in artists], callback, is_wanted))),
            ("pynicotine.gtkgui.sdartistauto.sdartistsearch.search_main",
             lambda artist_id, callback, is_wanted: self.asked.append((artist_id, callback, is_wanted))),
            ("pynicotine.gtkgui.sdartistauto.sdartistsearch.search_links", lambda *args: self.others.append(args)),
            ("pynicotine.gtkgui.sdartistauto.sdartistsearch.open_link", lambda *args: self.links.append(args)),
            ("pynicotine.gtkgui.sdartistauto.sdartistsearch.get_main_wait", lambda: self.photo_wait),
            ("pynicotine.gtkgui.sdartistauto.sdartistsearch.search_places", lambda *args: self.places.append(args)),
            ("pynicotine.gtkgui.sdartistauto.sdartistplaces.is_available", lambda: True),
            ("pynicotine.gtkgui.sdartistauto.sdartistplaces.get_places", lambda: self.known_places),
            ("pynicotine.gtkgui.sdartistauto.time", Mock(monotonic=lambda: self.now)),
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

    def _identify(self):
        """The id is the name, here."""

        names, callback, _is_wanted = self.groups[-1]
        callback({name: name for name in names if name not in self.unknown})

    def _answer(self, found):
        self.asked[-1][1](found)

    def _get_asked(self):
        return [name for name, *_args in self.asked]

    def _wait(self):

        call = self.events.schedule.call_args
        self.now += call.kwargs["delay"]
        self.photo_wait = 0
        call.kwargs["callback"]()
        return call.kwargs["delay"]

    def test_all_known_at_once_and_one_photo_after_another(self):

        self.unknown = {"Mishima"}
        self.filler.start(self.artists)
        self.assertEqual([names for names, *_args in self.groups], [["Manel", "Boris", "Mishima"]])
        self.assertEqual((self.filler.number, self.filler.num_total), (1, 3))

        self._identify()
        self.assertEqual(self._get_asked(), ["Manel"])
        self.assertEqual((self.filler.number, self.filler.num_total), (2, 3))
        self.assertEqual(read_list(SEARCHED), {ArtistPicture("Mishima").file_name})

        self._answer(PHOTO)
        self.assertEqual(self._get_asked(), ["Manel", "Boris"])
        self.on_added.assert_called_once_with("Manel")

        # The top of a tall photo, where the face is
        self.assertEqual(self.saved, [(ArtistPicture("Manel").file_name, True, (0, 0, 600, 600))])

        # The other site
        self._answer(None)
        self.on_finished.assert_not_called()
        self.assertEqual(self.others[0][0], ["Boris"])
        self.others[0][1]({"Boris": "link"})
        self.assertEqual(self.links[0][0], "link")
        self.links[0][1](PHOTO)
        self.on_finished.assert_called_once_with(2, True)
        self.assertFalse(self.filler.is_running)

    @patch("pynicotine.gtkgui.sdartistauto.core", Mock())
    def test_where_those_with_a_picture_are_from(self):
        """Once, when there are no pictures to search for, and only if you let it ask on its own."""

        def get_names():
            return [artist.name for artist in self.places[-1][0]]

        for artist in self.artists:
            self._put_picture(ArtistPicture(artist.name))

        # It's known that Manel are from Spain, but not yet from which region of it
        self.known_places = {"boris": ArtistPlace("JP", regions=()), "manel": ArtistPlace("ES")}
        self.filler.search_new()
        self.events.schedule.assert_not_called()

        self.options["artist_pictures"] = True
        self.filler.search_new()
        self.assertEqual(self.places, [])
        self._wait()
        self.assertEqual(get_names(), ["Manel", "Mishima"])

        # While it's asked already, not again
        self.filler.search_new()
        self.assertEqual(self.events.schedule.call_count, 1)

        # A busy site: later
        self.places[0][1](NO_CONNECTION)
        self.assertEqual(read_list(PLACED), set())
        self.assertGreater(self._wait(), sdartistauto.PLACES_WAIT)
        self.assertEqual((len(self.places), get_names()), (2, ["Manel", "Mishima"]))
        self.places[1][1](True)
        self.assertEqual(read_list(PLACED), {ArtistPicture(name).file_name for name in ("Manel", "Mishima")})
        self.assertEqual((self.saved, self.groups), ([], []))

        # Known or not, never again
        self.filler.search_new()
        self.assertEqual(self.events.schedule.call_count, 2)

    @patch("pynicotine.gtkgui.sdartistauto.core", Mock())
    def test_pictures_go_before_places(self):

        self.options["artist_pictures"] = True
        self._put_picture(ArtistPicture("Manel"))
        self.filler.start(self.artists[1:])
        self.assertEqual(self.places, [])
        self.unknown = {"Boris", "Mishima"}
        self._identify()
        self.on_finished.assert_called_once_with(0, True)
        self._wait()

        # Also those without a picture: the site may not have answered where they are from
        self.assertEqual([artist.name for artist in self.places[0][0]], ["Manel", "Boris", "Mishima"])

        # Another search, or the switch off in Settings, stops it
        self.filler.start(self.artists[1:])
        self.assertFalse(self.places[0][2]())
        self._identify()
        self._wait()
        self.assertTrue(self.places[1][2]())
        self.options["artist_pictures"] = False
        self.filler.option_changed()
        self.assertFalse(self.places[1][2]())
        self.places[1][1](True)
        self.assertEqual(read_list(PLACED), set())

    def test_others_are_asked_about_together(self):

        self.filler.start(self.artists)
        self._identify()

        for _artist in self.artists:
            self.assertEqual(self.others, [])
            self._answer(None)

        names, callback, _is_wanted = self.others[0]
        self.assertEqual(names, ["Manel", "Boris", "Mishima"])
        self.assertEqual(self.filler.number, 1)
        callback({"Mishima": "link"})
        self.assertEqual(self.filler.number, 3)

        # Too small
        self.links[0][1](None)
        self.on_finished.assert_called_once_with(0, True)
        self.assertEqual(len(read_list(SEARCHED)), 3)

    def test_next_ones_while_no_photo_can_be_asked_for(self):

        with patch("pynicotine.gtkgui.sdartistauto.GROUP_SIZE", 2):
            self.filler.start(self.artists)
            self.photo_wait = 7
            self._identify()
            self.assertEqual([names for names, *_args in self.groups], [["Manel", "Boris"], ["Mishima"]])
            self.assertEqual(self.asked, [])

            self._identify()
            self.assertEqual(self._wait(), 7)

        for name in ("Manel", "Boris", "Mishima"):
            self.assertEqual(self.asked[-1][0], name)
            self._answer(PHOTO)

        self.on_finished.assert_called_once_with(3, True)

    def test_photos_do_not_wait_for_the_names(self):

        with patch("pynicotine.gtkgui.sdartistauto.GROUP_SIZE", 2):
            self.filler.start(self.artists)
            self._identify()
            self.assertEqual((self._get_asked(), self.groups[-1][0]), (["Manel"], ["Mishima"]))
            self._answer(PHOTO)
            self._answer(None)

            # One more may come without a photo
            self.assertEqual((self.others, self.filler.is_running), ([], True))
            self._identify()
            self._answer(None)
            self.assertEqual(self.others[0][0], ["Boris", "Mishima"])

    def test_yours_chosen_meanwhile(self):

        self.filler.start(self.artists)
        self._put_picture(ArtistPicture("Boris"))
        self._identify()
        self._put_picture(ArtistPicture("Manel"))
        self._answer(PHOTO)
        self.assertEqual(self._get_asked(), ["Manel", "Mishima"])
        self.assertEqual(self.saved, [])

        self._answer(None)
        self.others[0][1]({})
        self.on_finished.assert_called_once_with(0, True)

        # Nobody is asked about them any more
        self.filler.start(self.artists)
        self.assertEqual(self.groups[-1][0], ["Mishima"])

    def test_stopped(self):

        self.options["artist_pictures"] = True
        self.filler.start(self.artists)
        self._identify()
        self.filler.stop()
        self.assertFalse(self.options["artist_pictures"])
        self.assertFalse(self.groups[0][2]())
        self.assertFalse(self.asked[0][2]())

        # Its answer was on the way
        self._answer(PHOTO)
        self._identify()
        self.assertEqual((len(self.asked), self.saved), (1, []))
        self.assertEqual(read_list(SEARCHED), set())

    def test_only_one_genre(self):
        """Those of the others that you already had are not the ones that come."""

        manel, boris, mishima = self.artists

        def search_new():
            num_groups = len(self.groups)

            with patch("pynicotine.gtkgui.sdartistauto.core", covers=Mock()):
                self.filler.search_new()

            names = [names for names, *_args in self.groups[num_groups:]]

            if names:
                self.unknown = set(names[0])
                self._identify()

            return names

        sdartistauto.enable_for_new([manel], self.artists)
        self.assertTrue(self.options["artist_pictures"])

        # Closed before it was their turn: it goes on with the ones you chose
        self.assertEqual(search_new(), [["Manel"]])
        self.artists.append(ArtistTitles("Antònia Font", set(), ["Alegria"], []))
        self.assertEqual(search_new(), [["Antònia Font"]])

        # Another genre
        sdartistauto.enable_for_new([boris], [boris, mishima])
        self.assertEqual(search_new(), [["Boris"]])
        self.assertEqual(search_new(), [])

        # In Settings it's for all of them
        with patch("pynicotine.gtkgui.sdartistauto.core", covers=Mock()):
            self.filler.option_changed()

        self.assertEqual(self.groups[-1][0], ["Mishima"])

    def test_places_are_found_after_the_photos(self):
        """Which city they're from is asked for last: that the photos are over doesn't stop it."""

        self.options["artist_pictures"] = True
        self.filler.start(self.artists[:1], is_yours=False)
        self._identify()
        self._answer(PHOTO)
        self.on_finished.assert_called_once_with(1, False)
        self.assertTrue(self.groups[0][2]())

        # Turned off in Settings
        self.options["artist_pictures"] = False
        self.filler.option_changed()
        self.assertFalse(self.groups[0][2]())
        self.on_finished.assert_called_once()

    def test_busy_sites_are_left_alone(self):

        self.filler.start(self.artists[:2])
        waits = []

        for num_tries in range(1, sdartistauto.MAX_TRIES + 1):
            self.assertEqual(self.groups[-1][0], ["Manel", "Boris"])
            self.assertEqual(len(self.groups), num_tries)
            self.groups[-1][1](NO_CONNECTION)

            if self.filler.is_running:
                waits.append(self._wait())

        self.assertEqual(waits, [15, 30, 60, 120])
        self.on_finished.assert_called_once_with(0, True)

        # It isn't known that there's none
        self.assertEqual(read_list(SEARCHED), set())

    def test_only_the_one_that_is_busy(self):

        with patch("pynicotine.gtkgui.sdartistauto.GROUP_SIZE", 1):
            self.filler.start(self.artists[:2])
            self._identify()
            self._answer(NO_CONNECTION)

            # Meanwhile, who the next one is, and then nothing until the pause ends
            self.assertEqual(self.groups[-1][0], ["Boris"])
            self._identify()
            self.assertEqual(self._get_asked(), ["Manel"])
            self.assertEqual(self._wait(), 15)

            for name in ("Manel", "Boris"):
                self.assertEqual(self.asked[-1][0], name)
                self._answer(PHOTO)

        self.on_finished.assert_called_once_with(2, True)

    def test_those_that_come(self):

        self.unknown = {"Manel", "Boris", "Mishima"}

        with patch("pynicotine.gtkgui.sdartistauto.core", covers=Mock()):
            self.filler.search_new()
            self.assertEqual(self.groups, [])

            self.options["artist_pictures"] = True
            self.filler.search_new()
            self._identify()
            self.on_finished.assert_called_once_with(0, False)

            # Nothing new
            self.filler.search_new()
            self.assertEqual(len(self.groups), 1)

            self.artists.append(ArtistTitles("Antònia Font", set(), ["Alegria"], []))
            self.filler.search_new()
            self.assertEqual(self.groups[-1][0], ["Antònia Font"])

            # Turned off in Settings
            self.options["artist_pictures"] = False
            self.filler.option_changed()
            self.assertFalse(self.filler.is_running)
