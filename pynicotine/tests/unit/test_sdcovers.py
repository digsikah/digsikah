# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The cover of an album that finishes without one, from MusicBrainz. Never replaces a picture, and never asks
MusicBrainz while it's off. The network is replaced by a fake one here."""

import errno
import json
import os
import shutil
import struct
import tempfile
import threading

from http.server import BaseHTTPRequestHandler
from http.server import HTTPServer
from unittest import TestCase
from unittest import skipUnless
from unittest.mock import MagicMock
from unittest.mock import patch
from urllib.error import HTTPError

from pynicotine import sdcovers
from pynicotine import sdembed
from pynicotine.config import config
from pynicotine.core import core


def _flac_bytes(tags):
    """A tiny FLAC file with only its STREAMINFO and Vorbis comments, enough to read the tags."""

    streaminfo = struct.pack(">HH", 4096, 4096) + b"\x00" * 6 + bytes.fromhex("0ac442f00000ac44") + b"\x00" * 16
    comments = [f"{key}={value}".encode() for key, value in tags.items()]
    vendor = b"souldigger"
    body = struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(comments))
    body += b"".join(struct.pack("<I", len(comment)) + comment for comment in comments)
    return (b"fLaC" + bytes([0]) + len(streaminfo).to_bytes(3, "big") + streaminfo
            + bytes([0x84]) + len(body).to_bytes(3, "big") + body)


ALBUM_ID = "1a2b3c4d-0000-4000-8000-%012d"
RELEASE_ID = ALBUM_ID % 1
# As little as a JPEG can say: its size, 600 × 600
IMAGE = b"\xff\xd8\xff\xc0\x00\x11\x08\x02\x58\x02\x58\x03" + bytes(9)


def _albums(*albums):
    """What MusicBrainz answers. albums: (title, kind, year), or with a score too."""

    return json.dumps({"release-groups": [
        {"id": ALBUM_ID % (index + 1), "title": title, "primary-type": kind, "first-release-date": f"{year}-05-01",
         "score": score[0] if score else 100, "artist-credit": [{"name": "Someone"}]}
        for index, (title, kind, year, *score) in enumerate(albums)]}).encode()


class _Events:
    """Without a main thread nor time."""

    @staticmethod
    def invoke_main_thread(function, *args):
        function(*args)

    @staticmethod
    def schedule(**_options):
        return 1


class CoversTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        self.requests = []
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "temp_config"))
        core.init_components(enabled_components=set())
        flac = _flac_bytes({"ARTIST": "Stereolab", "ALBUM": "Dots and Loops", "TITLE": "Brakhage"})

        self.album_path = os.path.join(self.temp_path, "Stereolab", "1997 - Dots and Loops")
        os.makedirs(self.album_path)

        with open(os.path.join(self.album_path, "03 - Brakhage.flac"), "wb") as file_handle:
            file_handle.write(flac)

        self.covers = sdcovers.Covers(fetch=self._fetch)
        self.covers._last_request_time = -10  # pylint: disable=protected-access

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def _fetch(self, url):

        self.requests.append(url)

        if url.startswith("https://musicbrainz.org/"):
            return _albums(("Dots and Loops", "Album", 1997))

        return IMAGE

    def test_adds_missing_cover(self):

        cover_path = self.covers.add_cover(self.album_path)

        self.assertEqual(cover_path, os.path.join(self.album_path, "cover.jpg"))

        with open(cover_path, "rb") as file_handle:
            self.assertEqual(file_handle.read(), IMAGE)

        self.assertIn("Dots%20and%20Loops", self.requests[0])
        self.assertIn("Stereolab", self.requests[0])
        self.assertEqual(self.requests[1], sdcovers.COVER_URL % RELEASE_ID)

    def test_keeps_existing_picture(self):

        with open(os.path.join(self.album_path, "folder.png"), "wb") as file_handle:
            file_handle.write(b"mine")

        self.assertIsNone(self.covers.add_cover(self.album_path))
        self.assertEqual(self.requests, [])

    def test_weak_match_is_ignored(self):

        self.assertEqual(sdcovers.find_albums(
            "Stereolab", "Dots", lambda _url: _albums(("Dots", "Album", 1997, 60))), [])

    def test_off_by_default(self):

        self.assertFalse(sdcovers.is_enabled())
        self.covers._folder_downloaded(self.album_path)  # pylint: disable=protected-access
        self.assertTrue(self.covers._queue.empty())  # pylint: disable=protected-access

    def test_what_comes_from_the_internet_is_checked(self):
        """A strange id isn't put in an address, and only a picture is saved."""

        self.assertEqual(sdcovers.find_albums(
            "Stereolab", "Dots and Loops",
            lambda _url: json.dumps({"release-groups": [{"id": "../../evil", "score": 100}]}).encode()), [])

        self.covers._fetch = lambda url: (  # pylint: disable=protected-access
            _albums(("Dots and Loops", "Album", 1997))
            if url.startswith("https://musicbrainz.org/") else b"<html>not a picture</html>")

        self.assertIsNone(self.covers.add_cover(self.album_path))
        self.assertFalse(os.path.exists(os.path.join(self.album_path, "cover.jpg")))

    def test_which_album_it_is(self):

        def find(*albums, **known):
            return [album.year for album in sdcovers.find_albums(
                "Someone", known.pop("album", "Weezer"), lambda _url: _albums(*albums), **known)]

        weezers = (("Weezer", "Album", 1994), ("Weezer", "Album", 2001), ("Weezer", "Album", 2008))
        self.assertEqual(find(*weezers), ["1994", "2001", "2008"])
        self.assertEqual(find(*weezers, year="2001"), ["2001"])
        # A year of a later edition says nothing
        self.assertEqual(find(*weezers, year=2016), ["1994", "2001", "2008"])

        # An album and its single, called the same
        thrillers = (("Weezer", "Single", 1983), ("Weezer", "Album", 1982))
        self.assertEqual(find(*thrillers, num_songs=9), ["1982"])
        self.assertEqual(find(*thrillers, num_songs=2), ["1983"])
        self.assertEqual(find(*thrillers, num_songs=5), ["1983", "1982"])

        # Case, accents and signs don't count, another title does
        self.assertEqual(find(("WÉEZER!", "Album", 1994), ("Weezer Live", "Album", 2005)), ["1994"])

    def test_deluxe_edition_is_the_same_album(self):

        asked = []

        def fetch(url):
            asked.append(url)
            return _albums() if "Deluxe" in url else _albums(("Second Nature", "Album", 2012))

        self.assertEqual(len(sdcovers.find_albums("Netsky", "Second Nature (Deluxe Edition)", fetch)), 1)
        self.assertEqual(len(asked), 2)
        self.assertEqual(sdcovers.find_albums("Netsky", "Deluxe (Live)", fetch), [])
        self.assertEqual(len(asked), 3)

    def test_nothing_is_saved_when_in_doubt(self):

        self.covers._fetch = lambda url: (  # pylint: disable=protected-access
            _albums(("Dots and Loops", "Album", 1997), ("Dots and Loops", "Album", 2019))
            if url.startswith("https://musicbrainz.org/") else IMAGE)
        self.assertIsNone(self.covers.add_cover(self.album_path))

    def test_busy_musicbrainz_is_asked_again(self):

        answers = [HTTPError("", 503, "Busy", {}, None), ConnectionResetError(), b"fine"]

        def fetch(_url):
            answer = answers.pop(0)

            if isinstance(answer, Exception):
                raise answer

            return answer

        # pylint: disable=protected-access
        self.covers._fetch = fetch

        with patch.object(self.covers._is_quitting, "wait"):
            self.assertEqual(self.covers.fetch_slowly("https://musicbrainz.org/"), b"fine")

            answers[:] = [HTTPError("", 404, "Not found", {}, None)]
            self.assertIsNone(self.covers.fetch_slowly("https://musicbrainz.org/"))

            answers[:] = [HTTPError("", 503, "Busy", {}, None) for _try in range(10)]

            with self.assertRaises(sdcovers.NoConnectionError):
                self.covers.fetch_slowly("https://musicbrainz.org/")

            self.assertEqual(len(answers), 10 - 1 - len(sdcovers.RETRY_WAITS))

    def test_search_says_how_it_ended(self):

        ends = []

        # pylint: disable=protected-access
        with patch.object(self.covers, "add_job", lambda function, *args: function(*args)), \
                patch("pynicotine.sdcovers.events", _Events()), \
                patch.object(self.covers._is_quitting, "wait"):
            self.covers.search(self.album_path, "Stereolab", "Dots and Loops", ends.append)
            self.covers._fetch = lambda _url: _albums()
            self.covers.search(self.album_path, "Stereolab", "Nothing", ends.append)

            def fail(_url):
                raise ConnectionResetError

            self.covers._fetch = fail
            self.covers.search(self.album_path, "Stereolab", "Dots and Loops", ends.append)

        self.assertEqual([end.status for end in ends],
                         [sdcovers.FOUND, sdcovers.NOT_FOUND, sdcovers.NO_CONNECTION])
        self.assertEqual(ends[0].choices, (sdcovers.CoverChoice("Dots and Loops", "Someone", "1997", IMAGE),))
        self.assertFalse(os.path.exists(os.path.join(self.album_path, "cover.jpg")))

    def test_answers_cut_off(self):
        """When the connection is lost halfway, half a picture isn't one, and who asked is told."""

        class Handler(BaseHTTPRequestHandler):

            def log_message(self, *_args):  # pylint: disable=arguments-differ
                pass

            def do_GET(self):  # pylint: disable=invalid-name

                self.send_response(200)

                if self.path == "/chunked":
                    self.protocol_version = "HTTP/1.1"
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    self.wfile.write(b"5000\r\nhalf")
                else:
                    self.send_header("Content-Length", str(len(IMAGE) + (1000 if self.path == "/cut" else 0)))
                    self.end_headers()
                    self.wfile.write(IMAGE)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{server.server_port}"

        with patch.dict(os.environ, {"no_proxy": "127.0.0.1"}):
            self.assertEqual(sdcovers._fetch(address + "/whole"), IMAGE)  # pylint: disable=protected-access

            for path in ("/cut", "/chunked"):
                with self.assertRaises(OSError):
                    sdcovers._fetch(address + path)  # pylint: disable=protected-access

    def test_a_strange_answer_is_an_answer(self):

        ends = []

        # pylint: disable=protected-access
        with patch.object(self.covers, "add_job", lambda function, *args: function(*args)), \
                patch("pynicotine.sdcovers.events", _Events()):
            self.covers._fetch = lambda _url: b'["busy"]'
            self.covers.search(self.album_path, "Stereolab", "Dots and Loops", ends.append)

        self.assertEqual(ends[0].status, sdcovers.NO_CONNECTION)

    def test_no_half_cover_with_the_disk_full(self):

        cover_path = os.path.join(self.album_path, "cover.jpg")

        def open_full(*args):
            file_handle = open(*args)  # pylint: disable=consider-using-with,unspecified-encoding
            file_handle.write(IMAGE[:5])
            full_file = MagicMock()
            full_file.write.side_effect = OSError(errno.ENOSPC, "No space left on device")
            full_file.__exit__.side_effect = lambda *_args: file_handle.close()
            return full_file

        with patch("pynicotine.sdcovers.open", open_full, create=True), self.assertRaises(OSError):
            sdcovers.save_cover(self.album_path, IMAGE)

        self.assertFalse(os.path.exists(cover_path))
        sdcovers.save_cover(self.album_path, IMAGE)

        with self.assertRaises(FileExistsError):
            sdcovers.save_cover(self.album_path, b"other")

        with open(cover_path, "rb") as file_handle:
            self.assertEqual(file_handle.read(), IMAGE)

    def test_choices_go_by_year(self):

        ends = []

        # pylint: disable=protected-access
        with patch.object(self.covers, "add_job", lambda function, *args: function(*args)), \
                patch("pynicotine.sdcovers.events", _Events()), patch.object(self.covers._is_quitting, "wait"):
            self.covers._fetch = lambda url: (
                _albums(("Weezer", "Album", 2008), ("Weezer", "Album", 1994), ("Weezer", "Album", 2001))
                if url.startswith("https://musicbrainz.org/") else IMAGE)
            self.covers.search(self.album_path, "Weezer", "Weezer", ends.append)

        self.assertEqual([choice.year for choice in ends[0].choices], ["1994", "2001", "2008"])

    def test_back_of_an_album_is_not_its_cover(self):

        def save(name):
            with open(os.path.join(self.album_path, name), "wb") as file_handle:
                file_handle.write(IMAGE)

            return os.path.join(self.album_path, name)

        scan = save("scan01.jpg")
        self.assertTrue(sdcovers.is_sure_cover(scan))
        self.assertTrue(sdcovers.is_sure_cover(save("Folder.jpg")))
        self.assertFalse(sdcovers.is_sure_cover(scan))
        self.assertFalse(sdcovers.is_sure_cover(save("back cover.jpg")))


@skipUnless(sdembed.is_available(), "mutagen is needed")
class EmbedInAlbumTest(TestCase):
    """What the rest of the program knows of a song still counts once its cover is inside."""

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(self.temp_path)
        config.set_config_file(os.path.join(self.temp_path, "temp_config"))
        core.init_components(enabled_components={
            "error_handler", "signal_handler", "database", "shares", "uploads", "downloads", "souldigger",
            "filechecker"})
        core.start()
        self.file_path = os.path.join(self.temp_path, "song.flac")
        shutil.copy(os.path.join(os.path.dirname(__file__), "sdembed", "song.flac"), self.file_path)
        self.covers = sdcovers.Covers(fetch=None)
        self.batches = []

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def _embed(self):

        with patch.object(self.covers, "add_job", lambda function, *args: function(*args)), \
                patch("pynicotine.sdcovers.events", _Events()):
            self.covers.embed([self.file_path], (IMAGE + bytes(20000), 600, 600), self.batches.append)

        return self.batches[-1].results[self.file_path]

    def test_it_is_still_the_download_it_was(self):

        old_size = os.path.getsize(self.file_path)
        core.filechecker._load_results()  # pylint: disable=protected-access
        core.filechecker._file_checked(   # pylint: disable=protected-access
            None, None, self.file_path, "ok", sdcovers.get_file_stamp(self.file_path))
        self.assertEqual(self._embed(), sdembed.DONE)
        self.assertNotEqual(os.path.getsize(self.file_path), old_size)

        self.assertEqual(core.filechecker.get_file_result(self.file_path), "ok")
        self.assertTrue(core.downloads._is_downloaded_size(  # pylint: disable=protected-access
            self.file_path, old_size))
        self.assertFalse(core.downloads._is_downloaded_size(  # pylint: disable=protected-access
            self.file_path, old_size + 1))

        # Moved, with its folder
        core.souldigger.db.move_path(self.file_path, self.file_path + ".moved")
        self.assertEqual(core.souldigger.db.get_original_size(
            self.file_path + ".moved", os.path.getsize(self.file_path)), old_size)

    def test_a_song_being_checked_waits(self):

        core.filechecker._queued_paths[self.file_path] += 1  # pylint: disable=protected-access
        self.assertEqual(self._embed(), sdembed.BUSY)
        self.assertFalse(sdembed.has_picture(self.file_path))

        core.filechecker._queued_paths.clear()  # pylint: disable=protected-access

        with patch.object(self.covers, "add_job", lambda function, *args: function(*args)), \
                patch("pynicotine.sdcovers.events", _Events()):
            self.covers._retry_busy()  # pylint: disable=protected-access

        self.assertTrue(sdembed.has_picture(self.file_path))
        self.assertEqual(self.covers._busy_files, {})  # pylint: disable=protected-access
