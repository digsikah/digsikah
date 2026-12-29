# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The covers of the albums you don't have: only the right one or none, asking with the name of the artist alone, once,
and never with the option off. The network is replaced by a fake one here."""

import json
import os
import shutil
import tempfile
import time

from unittest import TestCase
from unittest.mock import patch
from urllib.parse import unquote

from pynicotine import sdmissingcovers
from pynicotine.config import config
from pynicotine.sdcovers import NoConnectionError
from pynicotine.sdmissing import MissingAlbum
from pynicotine.sdmissingcovers import MissingCovers
from pynicotine.sdmissingcovers import list_albums
from pynicotine.sdmissingcovers import pick_album

ALBUM_ID = "1a2b3c4d-0000-4000-8000-%012d"
# As little as a JPEG can say: its size, 600 × 600
IMAGE = b"\xff\xd8\xff\xc0\x00\x11\x08\x02\x58\x02\x58\x03" + bytes(9)


def _answer(*albums, count=None):
    """albums: (artist, title, year, kind)"""

    return json.dumps({"count": len(albums) if count is None else count, "release-groups": [
        {"id": ALBUM_ID % index, "title": title, "first-release-date": f"{year}-05-01" if year else "",
         "primary-type": kind, "artist-credit": [{"name": artist, "artist": {"name": artist}}]}
        for index, (artist, title, year, kind) in enumerate(albums)]}).encode()


def _pick(title, year, *albums):

    listed = list_albums("Someone", lambda _url: _answer(*(("Someone", *album) for album in albums)))
    album = pick_album(title, year, listed)
    return album and (album.title, album.year, album.kind)


class PickAlbumTest(TestCase):

    def test_written_another_way(self):

        self.assertEqual(_pick("À contresens", "2009", ("A Contresens", "2009", "Album")),
                         ("A Contresens", "2009", "Album"))
        self.assertEqual(_pick("Rock & Roll", "", ("Rock and Roll", "1975", "Album")),
                         ("Rock and Roll", "1975", "Album"))

    def test_another_title_is_another_album(self):
        self.assertIsNone(_pick("Inna", "2015", ("Inna: Greatest Hits", "2015", "Album")))

    def test_only_signs(self):
        self.assertIsNone(_pick("<|°_°|>", "2012", ("...", "2012", "Album")))

    def test_year(self):

        albums = (("Weezer", "1994", "Album"), ("Weezer", "2001", "Album"), ("Weezer", "2002", "EP"))
        self.assertEqual(_pick("Weezer", "2001", *albums), albums[1])
        self.assertEqual(_pick("Weezer", "1995", *albums), albums[0])
        self.assertIsNone(_pick("Weezer", "2010", *albums))

    def test_two_that_can_be(self):

        self.assertIsNone(_pick("Weezer", "", ("Weezer", "1994", "Album"), ("Weezer", "2001", "Album")))
        self.assertIsNone(_pick("Clash", "2004", ("Clash", "2004", "Album"), ("Clash", "2004", "EP")))

    def test_ep_in_the_name(self):

        self.assertEqual(_pick("Dynasty", "2014", ("Dynasty EP", "2014", "EP")), ("Dynasty EP", "2014", "EP"))
        self.assertEqual(_pick("Dynasty EP", "2014", ("Dynasty", "2014", "EP")), ("Dynasty", "2014", "EP"))
        # The album isn't the EP
        self.assertIsNone(_pick("Shine EP", "2007", ("Shine", "2007", "Album")))
        self.assertEqual(_pick("Shine", "2007", ("Shine EP", "2007", "EP"), ("Shine", "2007", "Album")),
                         ("Shine", "2007", "Album"))


class ListAlbumsTest(TestCase):

    def test_only_that_artist(self):

        listed = list_albums("The Beatles", lambda _url: _answer(
            ("Beatles", "Help!", "1965", "Album"), ("The Beatles Revival Band", "Help!", "1990", "Album")))
        self.assertEqual([album.year for album in listed], ["1965"])

    def test_pages(self):

        urls = []

        def fetch(url):
            urls.append(url)
            return _answer(("Someone", f"Album {len(urls)}", "2000", "Album"), count=150)

        self.assertEqual([album.title for album in list_albums("Someone", fetch)], ["Album 1", "Album 2"])
        self.assertEqual([url.rpartition("=")[2] for url in urls], ["0", "100"])

    def test_strange_answers(self):

        for answer in (None, b"{}", b'{"release-groups": [{"id": "../../x", "title": "A"}, {"title": null}]}'):
            self.assertEqual(list_albums("Someone", lambda _url, answer=answer: answer), [])


class _Covers:
    """Without a thread nor internet."""

    def __init__(self):
        self.urls = []
        self.albums = [("Someone", "One", "2001", "Album"), ("Someone", "Two", "2002", "Album"),
                       ("Someone", "Short", "2003", "EP")]
        self.image = IMAGE
        self.is_down = False

    @staticmethod
    def add_job(function, *args):
        function(*args)

    def fetch_slowly(self, url, is_patient=False, retry_waits=()):

        assert is_patient and retry_waits
        self.urls.append(unquote(url))

        if self.is_down:
            raise NoConnectionError("Busy")

        return _answer(*self.albums)

    def fetch(self, url, max_wait=0):

        assert max_wait
        self.urls.append(url)

        if self.is_down:
            raise NoConnectionError("Busy")

        return self.image


class _Events:
    """Without a main thread."""

    @staticmethod
    def invoke_main_thread(function, *args):
        function(*args)


class MissingCoversTest(TestCase):

    def setUp(self):

        self.folder_path = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder_path)
        self.options = {"artist_pictures": True}

        for patcher in (
            patch.object(config, "data_folder_path", self.folder_path),
            patch.dict(config.sections, {"souldigger": self.options}),
            patch.object(sdmissingcovers, "events", _Events),
            patch.object(MissingCovers, "_start_worker", MissingCovers._work),  # pylint: disable=protected-access
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.covers = _Covers()
        self.num_changes = 0
        self._open_again()

    def _open_again(self):

        def on_change():
            self.num_changes += 1

        self.covers.urls.clear()
        self.missing = MissingCovers(self.covers, on_change)

    def _get(self, title, year):
        return self.missing.get_cover("Someone", MissingAlbum(title, year, 2))

    def test_brought_before_they_are_shown(self):
        """With the name of the artist alone, and not the ones that you have."""

        self.missing.prepare("Someone", ["Two (Remastered)", "Two"])
        self.assertEqual(self.covers.urls[1:], [sdmissingcovers.SMALL_COVER_URL % (ALBUM_ID % 0)])
        self.assertIn('artistname:"Someone"', self.covers.urls[0])
        self.assertFalse(any(title in self.covers.urls[0] for title in ("One", "Two", "Short")))
        self.assertGreater(self.num_changes, 0)
        self.assertEqual(self._get("One", "2001"), IMAGE)
        self.assertEqual(len(self.covers.urls), 2)

    def test_the_others_when_they_are_shown(self):

        self.missing.prepare("Someone", [])
        num_urls = len(self.covers.urls)
        self.assertIsNone(self._get("Another", "2001"))
        self.assertEqual(len(self.covers.urls), num_urls)
        self._get("Short", "2003")
        self.assertEqual(self._get("Short", "2003"), IMAGE)
        self.assertEqual(len(self.covers.urls), num_urls + 1)

    def test_nothing_is_asked_twice(self):

        self.missing.prepare("Someone", [])
        self._open_again()
        self.assertEqual(self._get("One", "2001"), IMAGE)  # at once, before anything is prepared
        self.missing.prepare("Someone", [])
        self.assertEqual(self.covers.urls, [])

    def test_one_without_a_cover_is_asked_about_after_a_month(self):

        self.covers.image = None
        self.missing.prepare("Someone", [])
        self.covers.image = IMAGE
        self._open_again()
        self.assertIsNone(self._get("One", "2001"))
        self.assertEqual(self.covers.urls, [])

        old_time = time.time() - sdmissingcovers.SEARCH_AGAIN_AFTER - 10

        for entry in os.scandir(os.path.join(self.folder_path, "album-covers")):
            os.utime(entry.path, (old_time, old_time))

        self._open_again()
        self.missing.prepare("Someone", [])
        self.assertEqual(self._get("One", "2001"), IMAGE)

    def test_option_off(self):

        self.options["artist_pictures"] = False
        self.missing.prepare("Someone", [])
        self.assertIsNone(self._get("One", "2001"))
        self.assertEqual(self.covers.urls, [])

    def test_no_internet_is_not_an_answer(self):

        self.covers.is_down = True
        self.missing.prepare("Someone", [])
        self.assertIsNone(self._get("One", "2001"))
        self.covers.is_down = False
        self.missing.prepare("Someone", [])
        self.assertEqual(self._get("One", "2001"), IMAGE)

    def test_an_image_that_fails_waits_for_the_next_time(self):

        self.missing.prepare("Someone", [])
        self.covers.is_down = True
        self.covers.urls.clear()

        for _number in range(3):
            self.assertIsNone(self._get("Short", "2003"))

        self.assertEqual(len(self.covers.urls), 1)
        self.covers.is_down = False
        self.missing.prepare("Someone", [])
        self._get("Short", "2003")
        self.assertEqual(self._get("Short", "2003"), IMAGE)

    def test_what_is_not_an_image(self):

        self.covers.image = b"<html>Busy</html>"
        self.missing.prepare("Someone", [])
        self.assertIsNone(self._get("One", "2001"))

    def test_a_broken_list_is_asked_for_again(self):

        self.missing.prepare("Someone", [])
        folder_path = os.path.join(self.folder_path, "album-covers")
        list_path, = (entry.path for entry in os.scandir(folder_path) if entry.name.endswith(".json"))

        for content in ("", "[[1]]", '[["../x", "One", "2001", "Album", true]]'):
            with open(list_path, "w", encoding="utf-8") as file_handle:
                file_handle.write(content)

            self._open_again()
            self.missing.prepare("Someone", [])
            self.assertEqual(len(self.covers.urls), 1)
            self.assertEqual(self._get("One", "2001"), IMAGE)

    def test_the_oldest_go(self):

        self.missing.prepare("Someone", ["Two"])
        path = os.path.join(self.folder_path, "album-covers", f"{ALBUM_ID % 0}.jpg")
        os.utime(path, (1000, 1000))

        with patch.object(sdmissingcovers, "MAX_FOLDER_SIZE", 1000):
            self._get("Short", "2003")
            self.assertTrue(os.path.exists(path))

        with patch.object(sdmissingcovers, "MAX_FOLDER_SIZE", 30):
            self._get("Two", "2002")

        self.assertFalse(os.path.exists(path))
