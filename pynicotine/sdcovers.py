# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Add the cover of an album when it finishes downloading and has none (D-433, I-081), from MusicBrainz and its
Cover Art Archive (free and open databases of music). Off by default: it sends the artist and album names to
MusicBrainz. It never replaces nor deletes anything: if the folder already has a picture, it does nothing.

MusicBrainz asks for at most one request per second and a name that says who's asking; both are kept here."""

import json
import os
import queue
import re
import threading
import time

from urllib.parse import quote
from urllib.request import Request
from urllib.request import urlopen

from pynicotine import __version__
from pynicotine import sdrename
from pynicotine.config import config
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.utils import encode_path

COVER_NAME = "cover.jpg"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
AUDIO_EXTENSIONS = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".aif", ".aiff", ".wma",
                    ".ape", ".wv", ".alac"}
SEARCH_URL = "https://musicbrainz.org/ws/2/release/?query=%s&fmt=json&limit=5"
COVER_URL = "https://coverartarchive.org/release/%s/front-500"
USER_AGENT = f"Digsikah/{__version__} ( https://github.com/digsikah/digsikah )"
MIN_SCORE = 90
REQUEST_INTERVAL = 1.1
TIMEOUT = 15
# Security review 19-12 (D-836): what comes from the internet is checked before it's used or saved. A
# MusicBrainz id is a UUID; an answer is never bigger than 10 MB; the file saved as cover.jpg is a JPEG or a PNG
RELEASE_ID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MAX_RESPONSE_SIZE = 10 * 1024 * 1024


def is_enabled():
    return bool(config.sections["souldigger"].get("covers_enabled"))


def has_picture(folder_path):

    try:
        with os.scandir(encode_path(folder_path)) as entries:
            for entry in entries:
                name = entry.name.decode("utf-8", "replace") if isinstance(entry.name, bytes) else entry.name

                if entry.is_file() and os.path.splitext(name)[1].lower() in IMAGE_EXTENSIONS:
                    return True

    except OSError:
        return True  # Can't look inside: don't touch it

    return False


def read_album(folder_path):
    """(artist, album) from the tags of the first song of the folder, or None."""

    try:
        with os.scandir(encode_path(folder_path)) as entries:
            names = sorted(
                entry.name.decode("utf-8", "replace") if isinstance(entry.name, bytes) else entry.name
                for entry in entries if entry.is_file())

    except OSError:
        return None

    for name in names:
        if os.path.splitext(name)[1].lower() not in AUDIO_EXTENSIONS:
            continue

        values = sdrename.read_tags(os.path.join(folder_path, name))

        if values.get("artist") and values.get("album"):
            return values["artist"], values["album"]

    return None


def _escape(text):
    """Lucene query syntax, as MusicBrainz's search uses it."""

    for character in '\\+-&|!(){}[]^"~*?:/':
        text = text.replace(character, "\\" + character)

    return text


def find_release(artist, album, fetch):
    """The MusicBrainz id of the release that best matches, or None."""

    query = f'release:"{_escape(album)}" AND artist:"{_escape(artist)}"'
    data = json.loads(fetch(SEARCH_URL % quote(query)))

    for release in data.get("releases", []):
        if int(release.get("score", 0)) < MIN_SCORE:
            break

        release_id = release.get("id")

        if isinstance(release_id, str) and RELEASE_ID_PATTERN.match(release_id):
            return release_id

    return None


def _fetch(url):

    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})

    with urlopen(request, timeout=TIMEOUT) as response:  # nosec B310 (only the https URLs above)
        data = response.read(MAX_RESPONSE_SIZE + 1)

    if len(data) > MAX_RESPONSE_SIZE:
        raise ValueError("Answer too big")

    return data


def is_cover_image(data):
    """A JPEG or a PNG, by its first bytes (cover.jpg can be a PNG: every program opens it anyway)."""
    return data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n")


class Covers:
    """Looks for covers one album at a time, in a thread of its own."""

    def __init__(self, fetch=_fetch):

        self._fetch = fetch
        self._queue = queue.Queue()
        self._thread = None
        self._last_request_time = 0.0

        events.connect("folder-download-finished", self._folder_downloaded)
        events.connect("quit", self._quit)

    def _folder_downloaded(self, folder_path):

        if not is_enabled() or not folder_path:
            return

        self._queue.put(folder_path)

        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="CoversThread", daemon=True)
            self._thread.start()

    def _quit(self):
        self._queue.put(None)

    def _run(self):

        while True:
            try:
                folder_path = self._queue.get(timeout=30)

            except queue.Empty:
                return

            if folder_path is None:
                return

            try:
                self.add_cover(folder_path)

            except Exception as error:  # pylint: disable=broad-except
                log.add_debug("Covers: no cover for %s: %s", (folder_path, error))

    def _fetch_slowly(self, url):

        wait_time = self._last_request_time + REQUEST_INTERVAL - time.monotonic()

        if wait_time > 0:
            time.sleep(wait_time)

        try:
            return self._fetch(url)

        finally:
            self._last_request_time = time.monotonic()

    def add_cover(self, folder_path):
        """Returns the path of the new cover, or None."""

        if has_picture(folder_path):
            return None

        album = read_album(folder_path)

        if album is None:
            return None

        artist, album_name = album
        release_id = find_release(artist, album_name, self._fetch_slowly)

        if release_id is None:
            log.add_debug("Covers: MusicBrainz doesn't know %s - %s", (artist, album_name))
            return None

        image = self._fetch_slowly(COVER_URL % release_id)

        if not image or not is_cover_image(image) or has_picture(folder_path):
            return None

        cover_path = os.path.join(folder_path, COVER_NAME)

        with open(encode_path(cover_path), "xb") as file_handle:
            file_handle.write(image)

        log.add_download(_("Added the cover of %(album)s from MusicBrainz"), {"album": f"{artist} - {album_name}"})
        return cover_path
