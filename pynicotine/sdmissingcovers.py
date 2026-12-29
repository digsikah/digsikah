# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Small covers for the albums that you don't have, on the page of an artist (gtkgui/sdmorealbums). Only when "Add
pictures to the artists of your collection" is on. MusicBrainz is asked once, with the name of the artist alone, and
the pictures come from its Cover Art Archive.

It all starts when you open the artist, while the others are still answering what they have: those of the albums that
you don't have are brought then, several at a time, so they're often here before the names.

Nobody looks at them before they're shown, so it's stricter than when you search for a cover: the same artist, the same
title and nearly the same year, and only one album that is like that. No cover is better than the wrong one.

They're kept in the folder of data, never among your music, and the oldest ones go when there are too many."""

import hashlib
import json
import os
import threading
import time

from collections import deque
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
RETRY_WAITS = (0,) * 20     # MusicBrainz is too busy for a few seconds at a time: once per second, to be there after
IMAGE_WAIT = 10             # seconds, for a busy site
MAX_WORKERS = 6             # images at a time
MAX_EARLY = 12              # brought before it's known which ones are shown
MAX_FOLDER_SIZE = 50 * 1024 * 1024  # some 2000 covers
SEARCH_AGAIN_AFTER = 30 * 24 * 3600  # seconds, for the albums of an artist, and for one that had no cover


class ListedAlbum(NamedTuple):
    album_id: str
    title: str
    year: str
    kind: str
    is_plain: bool  # not live, a compilation, remixes…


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
                                          str(group.get("primary-type") or ""), not group.get("secondary-types")))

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
    """What is known is only touched in the main thread. MusicBrainz is asked in the thread of sdcovers, which waits
    between requests, and the images are brought in others."""

    def __init__(self, covers, on_change):
        """covers: sdcovers.Covers. on_change(): get_cover() may give more."""

        self.covers = covers
        self.on_change = on_change
        self._listed = {}      # artist key: [ListedAlbum]
        self._asking = set()   # artist keys
        self._queue = deque()  # ids of albums, for the workers
        self._loading = set()  # those in the queue and those being brought
        self._failed = set()   # nobody answered: the next time you open an artist
        self._num_workers = 0

    @staticmethod
    def _get_path(name, extension):
        return os.path.join(config.data_folder_path, FOLDER_NAME, f"{name}.{extension}")

    def _get_list_path(self, artist_key):
        return self._get_path(hashlib.sha256(artist_key.encode("utf-8", "replace")).hexdigest()[:32], "json")

    # Which albums there are #

    def prepare(self, artist, own_titles):
        """You've opened this artist. own_titles: of the albums that you have by them, that need no cover."""

        key = get_artist_key(artist)
        self._failed.clear()

        if not is_enabled() or key in self._asking:
            return

        if key not in self._listed:
            albums = self._read_list(key)

            if albums is None:
                self._asking.add(key)
                self.covers.add_job(self._list, key, artist, own_titles)
                return

            self._listed[key] = albums

        self._load_early(key, own_titles)

    def _list(self, key, artist, own_titles):

        albums = None

        try:
            if is_enabled():
                albums = list_albums(artist, lambda url: self.covers.fetch_slowly(
                    url, is_patient=True, retry_waits=RETRY_WAITS))
                self._write(self._get_list_path(key), json.dumps(albums).encode("utf-8"))

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Covers: MusicBrainz doesn't say the albums of %s: %s", (artist, error))

        events.invoke_main_thread(self._on_listed, key, own_titles, albums)

    def _on_listed(self, key, own_titles, albums):

        self._asking.discard(key)

        if albums is not None:
            self._listed[key] = albums
            self.on_change()  # first the ones in sight
            self._load_early(key, own_titles)

    def _read_list(self, key):

        path = encode_path(self._get_list_path(key))

        try:
            if time.time() - os.path.getmtime(path) > SEARCH_AGAIN_AFTER:
                return None

            with open(path, encoding="utf-8") as file_handle:
                albums = [ListedAlbum(*album) for album in json.load(file_handle)]

        except (OSError, TypeError, ValueError):
            return None

        return albums if all(RELEASE_ID_PATTERN.match(str(album.album_id)) for album in albums) else None

    def _load_early(self, key, own_titles):

        own_keys = {_get_title_key(title) for title in own_titles}
        albums = [album for album in self._listed[key]
                  if album.kind == "Album" and album.is_plain and _get_title_key(album.title) not in own_keys]
        albums.sort(key=lambda album: album.year, reverse=True)
        self._load([album.album_id for album in albums[:MAX_EARLY]])

    # Their covers #

    def get_cover(self, artist, album):
        """The image, or None. If it isn't here yet, it's asked for. album: MissingAlbum"""

        key = get_artist_key(artist)
        albums = self._listed.get(key)

        if albums is None and (albums := self._read_list(key)) is not None:
            # From another day
            self._listed[key] = albums

        listed = pick_album(album.title, album.year, albums) if albums else None

        if listed is None:
            return None

        image = self._read(listed.album_id)

        if image is None:
            self._load([listed.album_id], is_first=True)

        return image

    def _read(self, album_id):

        path = encode_path(self._get_path(album_id, "jpg"))

        try:
            with open(path, "rb") as file_handle:
                data = file_handle.read()

            # The ones you see are the last to go
            os.utime(path)

        except OSError:
            return None

        return data if is_cover_image(data) and is_safe_cover(data) else None

    def _is_known(self, album_id):

        if os.path.isfile(encode_path(self._get_path(album_id, "jpg"))):
            return True

        try:
            asked_at = os.path.getmtime(encode_path(self._get_path(album_id, "none")))
        except OSError:
            return False

        return time.time() - asked_at < SEARCH_AGAIN_AFTER

    def _load(self, album_ids, is_first=False):

        if not is_enabled():
            return

        for album_id in album_ids:
            if album_id in self._loading:
                if not is_first:
                    continue

                try:
                    # In sight now: before the others
                    self._queue.remove(album_id)
                except ValueError:
                    # It's being brought
                    continue

            elif album_id in self._failed or self._is_known(album_id):
                continue

            self._loading.add(album_id)
            (self._queue.appendleft if is_first else self._queue.append)(album_id)

        for _number in range(min(len(self._queue), MAX_WORKERS - self._num_workers)):
            self._num_workers += 1
            self._start_worker()

    def _start_worker(self):
        threading.Thread(target=self._work, name="DigsikahSmallCovers", daemon=True).start()

    def _work(self):

        while True:
            try:
                album_id = self._queue.popleft()
            except IndexError:
                break

            image = None
            is_answered = False

            try:
                if is_enabled():
                    image = self.covers.fetch(SMALL_COVER_URL % album_id, max_wait=IMAGE_WAIT)
                    is_answered = True

                    if not image or not is_cover_image(image) or not is_safe_cover(image):
                        image = None

                    self._write(self._get_path(album_id, "none" if image is None else "jpg"), image or b"")

            except Exception as error:  # pylint: disable=broad-except
                log.add_debug("Covers: no small cover: %s", error)

            events.invoke_main_thread(self._on_loaded, album_id, image is not None, is_answered)

        events.invoke_main_thread(self._on_worker_finished)

    def _on_loaded(self, album_id, has_image, is_answered):

        self._loading.discard(album_id)

        if not is_answered:
            self._failed.add(album_id)

        if has_image:
            self.on_change()

    def _on_worker_finished(self):

        self._num_workers -= 1

        if self._queue:
            # It came when the worker was leaving
            self._load([])

        elif not self._num_workers:
            self._remove_oldest()

    @staticmethod
    def _write(path, data):

        try:
            os.makedirs(encode_path(os.path.dirname(path)), exist_ok=True)

            # Never half a picture
            with open(encode_path(f"{path}.part"), "wb") as file_handle:
                file_handle.write(data)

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
