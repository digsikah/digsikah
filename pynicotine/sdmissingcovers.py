# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small covers for the albums that you don't have, on the page of an artist (gtkgui/sdmorealbums). Only when "Add
pictures to the artists of your collection" is on. MusicBrainz is asked once, with the name of the artist alone, and
the pictures come from its Cover Art Archive.

Nobody looks at them before they're shown, so it's stricter than when you search for a cover: the same artist, the same
title and nearly the same year, and only one album that is like that. No cover is better than the wrong one.

They're kept in the folder of data, never among your music, and the oldest ones go when there are too many."""

import hashlib
import json
import os
import time

from typing import NamedTuple
from urllib.parse import quote

from pynicotine.config import config
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sdcovers import RELEASE_ID_PATTERN
from pynicotine.sdcovers import escape_query
from pynicotine.sdcovers import is_cover_image
from pynicotine.sdmissing import get_artist_key
from pynicotine.sdmissing import get_name_key
from pynicotine.sdsafety import is_safe_cover
from pynicotine.utils import encode_path

FOLDER_NAME = "album-covers"
ALBUMS_URL = "https://musicbrainz.org/ws/2/release-group/?query=%s&fmt=json&limit=100&offset=%i"
SMALL_COVER_URL = "https://coverartarchive.org/release-group/%s/front-250"
NUM_IN_PAGE = 100
MAX_PAGES = 3               # of albums of an artist; only a few have so many
MAX_YEARS_APART = 1         # who shares it often writes the year of their edition
IMAGE_WAIT = 10             # seconds, for a busy site
MAX_FOLDER_SIZE = 50 * 1024 * 1024  # some 2000 covers
SEARCH_AGAIN_AFTER = 30 * 24 * 3600  # seconds, for an album that had none


class ListedAlbum(NamedTuple):
    album_id: str
    title: str
    year: str
    kind: str


def is_enabled():
    return bool(config.sections["souldigger"]["artist_pictures"])


def _join(key):
    """"AC/DC" and "ACDC" are the same."""
    return key.replace(" ", "")


def _get_title_key(title, is_ep=False):
    """"Dynasty EP" is "Dynasty", but only against an EP: there could be an album called the same."""

    words = get_name_key(title).split()

    if is_ep and len(words) > 1 and words[-1] == "ep":
        words.pop()

    return "".join(words)


def _is_by(artist_key, group):

    for credit in group.get("artist-credit") or []:
        if not isinstance(credit, dict):
            continue

        for name in (credit.get("name"), (credit.get("artist") or {}).get("name")):
            if isinstance(name, str) and _join(get_artist_key(name)) == artist_key:
                return True

    return False


def list_albums(artist, fetch):
    """[ListedAlbum], all that MusicBrainz has by someone called this."""

    artist_key = _join(get_artist_key(artist))

    if not artist_key:
        return []

    query = quote(f'artistname:"{escape_query(artist)}" AND (primarytype:album OR primarytype:ep)')
    albums = []

    for page in range(MAX_PAGES):
        data = fetch(ALBUMS_URL % (query, page * NUM_IN_PAGE))
        answer = json.loads(data) if data else {}

        for group in answer.get("release-groups") or []:
            album_id, title = group.get("id"), group.get("title")

            if (isinstance(album_id, str) and RELEASE_ID_PATTERN.match(album_id) and isinstance(title, str)
                    and _is_by(artist_key, group)):
                albums.append(ListedAlbum(album_id, title, str(group.get("first-release-date") or "")[:4],
                                          str(group.get("primary-type") or "")))

        if int(answer.get("count") or 0) <= (page + 1) * NUM_IN_PAGE:
            break

    return albums


def pick_album(title, year, albums):
    """The only one of these that can be it, or None."""

    title_key = _get_title_key(title)

    if not title_key:
        # Only signs: nothing to compare
        return None

    found = [album for album in albums if _get_title_key(album.title) == title_key] or [
        album for album in albums
        if album.kind == "EP" and _get_title_key(album.title, is_ep=True) == _get_title_key(title, is_ep=True)]

    if year.isdigit():
        near = [album for album in found
                if album.year.isdigit() and abs(int(album.year) - int(year)) <= MAX_YEARS_APART]
        found = [album for album in near if album.year == year] or near

    return found[0] if len(found) == 1 else None


class MissingCovers:

    def __init__(self, covers):
        """covers: sdcovers.Covers, whose thread does it."""

        self.covers = covers
        self._listed = {}  # artist key: [ListedAlbum], until you close the program

    @staticmethod
    def _get_path(artist, album, extension):

        key = "\n".join((get_artist_key(artist), get_name_key(album.title), album.year))
        name = hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:32]
        return os.path.join(config.data_folder_path, FOLDER_NAME, f"{name}.{extension}")

    def read(self, artist, album):
        """The image that was found, or None."""

        path = encode_path(self._get_path(artist, album, "jpg"))

        try:
            with open(path, "rb") as file_handle:
                data = file_handle.read()

            # The ones you see are the last to go
            os.utime(path)

        except OSError:
            return None

        return data if is_cover_image(data) and is_safe_cover(data) else None

    def _is_known(self, artist, album):

        if os.path.isfile(encode_path(self._get_path(artist, album, "jpg"))):
            return True

        try:
            asked_at = os.path.getmtime(encode_path(self._get_path(artist, album, "none")))
        except OSError:
            return False

        return time.time() - asked_at < SEARCH_AGAIN_AFTER

    def search(self, artist, albums, on_found, on_failed):
        """In the main thread: on_found(album, image) for each one, and on_failed(albums) for those that nobody could
        answer about. albums: [MissingAlbum]"""

        albums = [album for album in albums if not self._is_known(artist, album)]

        if albums and is_enabled():
            self.covers.add_job(self._search, artist, albums, on_found, on_failed)

    def _search(self, artist, albums, on_found, on_failed):

        left = list(albums)

        try:
            for album in albums:
                if not is_enabled():
                    # Turned off meanwhile
                    break

                image = self._find(artist, album)
                self._save(artist, album, image)
                left.remove(album)

                if image is not None:
                    events.invoke_main_thread(on_found, album, image)

                self.covers.let_others_pass()

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Covers: none for the other albums of %s: %s", (artist, error))

        self._remove_oldest()

        if left:
            events.invoke_main_thread(on_failed, left)

    def _find(self, artist, album):

        key = get_artist_key(artist)

        if key not in self._listed:
            self._listed[key] = list_albums(
                artist, lambda url: self.covers.fetch_slowly(url, is_patient=True))

        listed = pick_album(album.title, album.year, self._listed[key])

        if listed is None:
            return None

        image = self.covers.fetch(SMALL_COVER_URL % listed.album_id, max_wait=IMAGE_WAIT)
        return image if image and is_cover_image(image) and is_safe_cover(image) else None

    def _save(self, artist, album, image):
        """Without an image, that there is none."""

        path = self._get_path(artist, album, "jpg" if image is not None else "none")

        try:
            os.makedirs(encode_path(os.path.dirname(path)), exist_ok=True)

            # Never half a picture
            with open(encode_path(f"{path}.part"), "wb") as file_handle:
                file_handle.write(image or b"")

            os.replace(encode_path(f"{path}.part"), encode_path(path))

        except OSError as error:
            log.add_debug("Covers: can't keep a small cover: %s", error)

    @staticmethod
    def _remove_oldest():

        files = []

        try:
            with os.scandir(encode_path(os.path.join(config.data_folder_path, FOLDER_NAME))) as entries:
                for entry in entries:
                    stat = entry.stat()
                    files.append((stat.st_mtime, stat.st_size, entry.path))

            size = sum(file_size for _time, file_size, _path in files)

            for _time, file_size, path in sorted(files):
                if size <= MAX_FOLDER_SIZE:
                    break

                os.remove(path)
                size -= file_size

        except OSError as error:
            log.add_debug("Covers: can't remove old small covers: %s", error)
