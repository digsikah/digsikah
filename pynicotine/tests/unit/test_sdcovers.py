# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The cover of an album that finishes without one, from MusicBrainz (D-433). Never replaces a picture, and
never asks MusicBrainz while it's off. The network is replaced by a fake one here."""

import json
import os
import shutil
import struct
import tempfile

from unittest import TestCase

from pynicotine import sdcovers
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


RELEASE_ID = "1a2b3c4d-0000-4000-8000-000000000001"
IMAGE = b"\xff\xd8\xff\xe0 a JPEG"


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
            return json.dumps({"releases": [{"id": RELEASE_ID, "score": 100}]}).encode()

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

        self.assertIsNone(sdcovers.find_release(
            "Stereolab", "Dots", lambda _url: json.dumps({"releases": [{"id": RELEASE_ID, "score": 60}]})))

    def test_off_by_default(self):

        self.assertFalse(sdcovers.is_enabled())
        self.covers._folder_downloaded(self.album_path)  # pylint: disable=protected-access
        self.assertTrue(self.covers._queue.empty())  # pylint: disable=protected-access

    def test_what_comes_from_the_internet_is_checked(self):
        """Security review 19-12 (D-835): a strange id isn't put in an address, and only a picture is saved."""

        self.assertIsNone(sdcovers.find_release(
            "Stereolab", "Dots and Loops",
            lambda _url: json.dumps({"releases": [{"id": "../../evil", "score": 100}]}).encode()))

        self.covers._fetch = lambda url: (  # pylint: disable=protected-access
            json.dumps({"releases": [{"id": RELEASE_ID, "score": 100}]}).encode()
            if url.startswith("https://musicbrainz.org/") else b"<html>not a picture</html>")

        self.assertIsNone(self.covers.add_cover(self.album_path))
        self.assertFalse(os.path.exists(os.path.join(self.album_path, "cover.jpg")))
