# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The covers that are missing: looked for on MusicBrainz and its Cover Art Archive (free and open databases of music),
saved as cover.jpg in the folder of the album, and put inside the songs (sdembed).

Both things are off by default when an album finishes downloading, and each goes on its own: looking for a cover sends
the names of the artist and the album to MusicBrainz, and putting it inside the songs changes your files, but sends
nothing. In "Your collection" you ask for it, and nothing is saved until you've seen the cover. A cover that is
already there is never replaced.

MusicBrainz asks for at most one request per second and a name that says who's asking; both are kept here. It often
answers that it's busy: then it's asked again, less and less often."""

import json
import os
import queue
import re
import socket
import threading
import time

from collections import deque
from http.client import HTTPException
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.error import URLError
from urllib.parse import quote
from urllib.parse import urlsplit
from urllib.request import Request
from urllib.request import urlopen

from pynicotine import __version__
from pynicotine import sdembed
from pynicotine import sdrename
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.sdcheck import get_file_stamp
from pynicotine.sddb import try_to_save
from pynicotine.sdfind import fold
from pynicotine.sdsafety import get_picture_size
from pynicotine.sdsafety import is_safe_cover
from pynicotine.sdsongs import is_song
from pynicotine.utils import encode_path

COVER = "cover"  # the kind of SongBatch
COVER_NAME = "cover.jpg"
COVER_NAMES = ("cover", "folder", "front", "album")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
AUDIO_EXTENSIONS = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".aif", ".aiff", ".wma",
                    ".ape", ".wv", ".alac"}
# Albums (release groups), not each of their editions: the first edition often has no picture of its own
SEARCH_URL = "https://musicbrainz.org/ws/2/release-group/?query=%s&fmt=json&limit=25"
COVER_URL = "https://coverartarchive.org/release-group/%s/front-1200"
USER_AGENT = f"Digsikah/{__version__} (https://github.com/digsikah/digsikah)"
MIN_SCORE = 90
MAX_CHOICES = 8
REQUEST_INTERVAL = 1.1
RETRY_WAITS = (1, 1, 2, 2, 3, 3, 4, 5)  # MusicBrainz is often too busy for everyone: half of the answers are 503
MAX_DOWN_TRIES = 3
PATIENT_WAIT = 0.2
DEFAULT_BUSY_WAIT = 5  # when they don't say how long
TIMEOUT = 15
# What comes from the internet is checked before it's used or saved. A MusicBrainz id is a UUID; an answer is never
# bigger than 10 MB; the file saved as cover.jpg is a JPEG or a PNG
RELEASE_ID_PATTERN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
MAX_RESPONSE_SIZE = 10 * 1024 * 1024
MAX_COVER_BYTES = 30 * 1024 * 1024
MAX_COVER_SIDE = 1200
MAX_KEPT_BYTES = 1024 * 1024  # a JPEG that isn't larger goes inside the songs as it is
MAX_COMPARED_SONGS = 30
MIN_ALBUM_SONGS = 7           # with as many it isn't a single, and with 3 it isn't an album
MAX_SINGLE_SONGS = 3
DISC_PATTERN = re.compile(r"[\s,:([-]*\b(?:cd|dis[ck])\s*\d+\b[)\]]?", re.IGNORECASE)
# "(Deluxe Edition)": the same album. Not "(Live)", which is another one
EDITION_PATTERN = re.compile(
    r"\s*[(\[][^)\]]*\b(?:deluxe|edition|remaster(?:ed)?|reissue|expanded|anniversary|bonus|version)\b[^)\]]*[)\]]\s*$",
    re.IGNORECASE)
VARIOUS_ARTISTS = "Various Artists"

# What a search ends in
FOUND, NOT_FOUND, NO_CONNECTION = "found", "not-found", "no-connection"

RETRY_BUSY_INTERVAL = 30   # seconds
MAX_BUSY_RETRIES = 240
MAX_QUIT_WAIT = 5  # seconds, for the song that is being changed


# What each site takes in a minute, a little less than it says
REQUEST_LIMITS = {"www.theaudiodb.com": 29}
WIKIMEDIA_API_HOSTS = {"www.wikidata.org", "commons.wikimedia.org"}


class NoConnectionError(Exception):
    pass


class FoundAlbum(NamedTuple):
    album_id: str
    title: str
    artist: str
    year: str


class CoverChoice(NamedTuple):
    title: str
    artist: str
    year: str
    image: bytes


class CoverSearch(NamedTuple):
    status: str
    choices: tuple = ()
    is_mixed: bool = False    # the folder has other songs too: an image in it would be the cover of all of them


def is_enabled():
    return bool(config.sections["souldigger"].get("covers_enabled"))


def is_embed_enabled():
    return bool(config.sections["souldigger"].get("covers_embed"))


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


def find_cover_file(folder_path):
    """The image of a folder that is its cover: by its name, or else the largest one."""

    images = []

    try:
        with os.scandir(encode_path(folder_path)) as entries:
            for entry in entries:
                name, extension = os.path.splitext(os.fsdecode(entry.name).lower())

                if extension in IMAGE_EXTENSIONS and entry.is_file():
                    rank = next((index for index, cover_name in enumerate(COVER_NAMES) if cover_name in name),
                                len(COVER_NAMES))
                    # Not entry.path: on Windows it already starts with \\?\, and it couldn't be opened
                    file_path = os.path.join(folder_path, os.fsdecode(entry.name))
                    images.append((rank, -entry.stat().st_size, file_path))

    except OSError:
        return None

    return min(images)[2] if images else None


def has_loose_songs(folder_path):
    """True for a folder with songs of different albums, by their tags. Its image can't be the cover of all of them."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        with os.scandir(encode_path(folder_path)) as entries:
            names = sorted(name for name in (os.fsdecode(entry.name) for entry in entries) if is_song(name))

    except OSError:
        return False

    known_title = None

    for name in names[:MAX_COMPARED_SONGS]:
        try:
            title = TinyTag.get(encode_path(os.path.join(folder_path, name)), tags=True, duration=False,
                                image=False).album

        except Exception:  # pylint: disable=broad-except
            continue

        # The discs of an album share the cover
        title = DISC_PATTERN.sub("", title or "").strip().casefold()

        if not title:
            continue

        if known_title is not None and title != known_title:
            return True

        known_title = title

    return False


def escape_query(text):
    """Lucene query syntax, as MusicBrainz's search uses it."""

    for character in '\\+-&|!(){}[]^"~*?:/':
        text = text.replace(character, "\\" + character)

    return text


def simplify(title):
    return re.sub(r"[\W_]+", "", fold(title or "")[0])


def _search_albums(artist, album, fetch):

    album_text, artist_text = escape_query(album), escape_query(artist)
    data = fetch(SEARCH_URL % quote(
        f'(releasegroup:"{album_text}" OR release:"{album_text}") AND artist:"{artist_text}"'))
    found = []

    for group in json.loads(data).get("release-groups", []) if data else []:
        album_id = group.get("id")

        if (int(group.get("score", 0)) < MIN_SCORE or not isinstance(album_id, str)
                or not RELEASE_ID_PATTERN.match(album_id)):
            continue

        artists = "".join(credit.get("name", "") + credit.get("joinphrase", "")
                          for credit in group.get("artist-credit") or [] if isinstance(credit, dict))
        found.append((FoundAlbum(album_id, str(group.get("title") or album), artists or artist,
                                 str(group.get("first-release-date") or "")[:4]), group.get("primary-type")))

    return found


def find_albums(artist, album, fetch, year=None, num_songs=0):
    """The albums of MusicBrainz that can be this one, the best first. More than one means that it can't be told:
    "Weezer" by Weezer is seven albums."""

    found = _search_albums(artist, album, fetch)

    if not found and EDITION_PATTERN.search(album):
        album = EDITION_PATTERN.sub("", album)
        found = _search_albums(artist, album, fetch) if album else []

    def keep(is_kept):
        return [group for group in found if is_kept(*group)] or found

    found = keep(lambda group, _kind: simplify(group.title) == simplify(album))

    # An album and its single are often called the same
    if num_songs >= MIN_ALBUM_SONGS:
        found = keep(lambda _group, kind: kind == "Album")

    elif 0 < num_songs <= MAX_SINGLE_SONGS:
        found = keep(lambda _group, kind: kind == "Single")

    if year:
        found = keep(lambda group, _kind: group.year == str(year)[:4])

    return [group for group, _kind in found]


def _fetch(url):

    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})

    try:
        with urlopen(request, timeout=TIMEOUT) as response:  # nosec B310 (only the https URLs above)
            data = response.read(MAX_RESPONSE_SIZE + 1)
            num_missing = response.length

    except HTTPException as error:
        raise OSError(f"Answer cut off: {error!r}") from error

    if len(data) > MAX_RESPONSE_SIZE:
        raise ValueError("Answer too big")

    if num_missing:
        # The connection was lost halfway, and read() says nothing: it would be half a picture
        raise OSError(f"Answer cut off: {num_missing} bytes missing")

    return data


def get_busy_wait(headers):
    """Seconds, from the Retry-After of a site that is busy."""

    try:
        return max(1, int(headers["Retry-After"]))
    except (KeyError, TypeError, ValueError):
        return DEFAULT_BUSY_WAIT


def is_cover_image(data):
    """A JPEG or a PNG, by its first bytes (cover.jpg can be a PNG: every program opens it anyway)."""
    return data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n")


def read_image(file_path):
    """The bytes of an image of yours, if it's one that can be opened without harm."""

    try:
        with open(encode_path(file_path), "rb") as file_handle:
            data = file_handle.read(MAX_COVER_BYTES + 1)

    except OSError:
        return None

    return data if len(data) <= MAX_COVER_BYTES and is_safe_cover(data) else None


def prepare_image(data):
    """(JPEG, width, height) to put inside songs: a large one gets smaller, as every song carries it. None if it isn't
    an image."""

    size = get_picture_size(data) if data and is_safe_cover(data) else None

    if size is None:
        return None

    if data.startswith(b"\xff\xd8\xff") and max(size) <= MAX_COVER_SIDE and len(data) <= MAX_KEPT_BYTES:
        return data, *size

    try:
        from gi.repository import GdkPixbuf  # pylint: disable=import-outside-toplevel

        loader = GdkPixbuf.PixbufLoader()
        scale = min(1, MAX_COVER_SIDE / max(size))
        loader.connect("size-prepared", lambda loader, width, height: loader.set_size(
            max(1, round(width * scale)), max(1, round(height * scale))))
        loader.write(data)
        loader.close()
        pixbuf = loader.get_pixbuf()

        if pixbuf.get_has_alpha():
            # On white: a JPEG has no transparency
            pixbuf = pixbuf.composite_color_simple(
                pixbuf.get_width(), pixbuf.get_height(), GdkPixbuf.InterpType.NEAREST, 255, 8, 0xFFFFFF, 0xFFFFFF)

        is_saved, image = pixbuf.save_to_bufferv("jpeg", ["quality"], ["90"])

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Covers: can't read an image: %s", error)
        return None

    return (bytes(image), pixbuf.get_width(), pixbuf.get_height()) if is_saved else None


def is_sure_cover(file_path):
    """An image called as covers are, or the only one of the folder. The largest of several could be the back."""

    name = os.path.splitext(os.path.basename(file_path))[0].lower()

    if any(cover_name in name for cover_name in COVER_NAMES):
        return "back" not in name

    with os.scandir(encode_path(os.path.dirname(file_path))) as entries:
        return sum(os.path.splitext(os.fsdecode(entry.name))[1].lower() in IMAGE_EXTENSIONS for entry in entries) == 1


def list_songs(folder_path):

    try:
        with os.scandir(encode_path(folder_path)) as entries:
            return sorted(os.path.join(folder_path, os.fsdecode(entry.name)) for entry in entries
                          if entry.is_file() and is_song(os.fsdecode(entry.name)))

    except OSError:
        return []


def read_song_cover(file_path):
    """The image a song has inside, or None."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        image = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=True).images.any

    except Exception:  # pylint: disable=broad-except
        return None

    return image.data if image is not None else None


def has_song_cover(file_path):
    return bool(read_song_cover(file_path))


def save_cover(folder_path, image):
    """Returns its path. Raises FileExistsError rather than write over anything."""

    cover_path = os.path.join(folder_path, COVER_NAME)

    # Outside of what follows: what fails here is that there's one already, and it isn't ours to delete
    file_handle = open(encode_path(cover_path), "xb")  # pylint: disable=consider-using-with

    try:
        with file_handle:
            file_handle.write(image)

    except OSError:
        # The disk is full: half a cover would never be replaced
        try:
            os.remove(encode_path(cover_path))

        except OSError:
            pass

        raise

    return cover_path


class SongBatch:
    """The songs that get the same change."""

    __slots__ = ("kind", "change", "results", "num_left", "callback")

    def __init__(self, kind, change, num_files, callback):
        self.kind = kind           # COVER, or those of sdtags: a song waits once for each
        self.change = change       # change(path), in the thread: what sdembed answers
        self.results = {}          # {path: what sdembed answered}
        self.num_left = num_files
        self.callback = callback

    def count(self, result):
        return sum(value == result for value in self.results.values())


class Covers:
    """One thread does everything, one thing at a time, also the changes of sdtags: two at once in the same song would
    lose one. What it finds is told in the main thread."""

    def __init__(self, fetch=_fetch):

        self._fetch = fetch
        self._queue = queue.Queue()
        self._thread = None
        self._last_request_time = 0.0
        self._busy_until = {}  # site: when it can be asked again
        self._request_times = {site: deque(maxlen=limit) for site, limit in REQUEST_LIMITS.items()}
        self._is_quitting = threading.Event()
        self._change_lock = threading.Lock()  # while a song changes and what's known of it is saved
        self._busy_files = {}      # {(kind, path): (change, tries left)}, in use when their turn came
        self._busy_timer_id = None

        events.connect("folder-download-finished", self._folder_downloaded)
        events.connect("quit", self._quit)

    def _quit(self):

        self._is_quitting.set()
        self._busy_files.clear()
        events.cancel_scheduled(self._busy_timer_id)
        self._queue.put(None)

        # The song that is being changed ends, with the database still open, and no other one starts. If it takes too
        # long (a slow disk) it stays as it was: what it had can't be saved any more
        if self._change_lock.acquire(timeout=MAX_QUIT_WAIT):  # pylint: disable=consider-using-with
            self._change_lock.release()

    def add_job(self, function, *args):
        """function(*args), in the thread."""

        self._queue.put((function, args))

        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="CoversThread", daemon=True)
            self._thread.start()

    def let_others_pass(self):
        """In the thread, from a long job: those that came after it are done now."""

        while not self._queue.empty():
            job = self._queue.get()

            if job is None:
                # Time to quit
                self._queue.put(None)
                return

            self._do_job(*job)

    @staticmethod
    def _do_job(function, args):

        try:
            function(*args)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Covers: %s", error)

    def _run(self):

        while True:
            job = self._queue.get()

            if job is None:
                return

            self._do_job(*job)

    # When an album finishes downloading #

    def _folder_downloaded(self, folder_path, *_args):

        if folder_path and (is_enabled() or is_embed_enabled()):
            self.add_job(self._complete_folder, folder_path)

    def _complete_folder(self, folder_path):

        if is_enabled():
            try:
                self.add_cover(folder_path)

            except Exception as error:  # pylint: disable=broad-except
                log.add_debug("Covers: no cover for %s: %s", (folder_path, error))

        if not is_embed_enabled() or not sdembed.is_available():
            return

        cover_path = find_cover_file(folder_path)

        if cover_path is None or not is_sure_cover(cover_path) or has_loose_songs(folder_path):
            return

        image = prepare_image(read_image(cover_path))
        file_paths = [file_path for file_path in list_songs(folder_path) if sdembed.can_embed(file_path)]

        if image is not None and file_paths:
            events.invoke_main_thread(self.embed, file_paths, image)

    def add_cover(self, folder_path):
        """Saves the cover of an album that has none anywhere. Returns its path, or None. When it could be one of
        several albums there's nobody to ask, so nothing is saved."""

        if has_picture(folder_path):
            return None

        album = read_album(folder_path)
        songs = list_songs(folder_path)

        if album is None or has_loose_songs(folder_path) or any(map(has_song_cover, songs[:1])):
            return None

        artist, album_name = album
        year = sdrename.read_tags(songs[0]).get("year") if songs else None
        found = find_albums(artist, album_name, self.fetch_slowly, year, len(songs))

        if len(found) != 1:
            log.add_debug("Covers: MusicBrainz has %s albums like %s - %s", (len(found), artist, album_name))
            return None

        image = self.fetch_slowly(COVER_URL % found[0].album_id)

        if not image or not is_cover_image(image) or has_picture(folder_path):
            return None

        cover_path = save_cover(folder_path, image)
        log.add_download(_("Added the cover of %(album)s from MusicBrainz"), {"album": f"{artist} - {album_name}"})
        return cover_path

    # MusicBrainz #

    def is_quitting(self):
        return self._is_quitting.is_set()

    def get_wait_time(self, site, num_kept=0):
        """Seconds until a site can be asked again. num_kept: requests of this minute that are left for others."""

        now = time.monotonic()
        wait_time = self._busy_until.get(site, 0) - now
        times = tuple(self._request_times.get(site, ()))

        if times and len(times) >= REQUEST_LIMITS[site] - num_kept:
            # The one that has to be a minute old
            wait_time = max(wait_time, times[num_kept - REQUEST_LIMITS[site]] + 60 - now)

        return max(0, wait_time)

    def fetch(self, url, max_wait=0, is_wanted=lambda: True):
        """From the others, that can be asked one thing after another. None when there's no such thing. Raises
        NoConnectionError when nobody answers, or they're busy for longer than max_wait. A busy site says when to ask
        again: until then nothing else is asked of it. is_wanted(): asked while waiting."""

        host = urlsplit(url).hostname or ""
        # The same limit for all of them
        site = "wikimedia" if host in WIKIMEDIA_API_HOSTS else host
        end_time = time.monotonic() + max_wait

        while True:
            busy_until = time.monotonic() + self.get_wait_time(site)

            if busy_until > max(end_time, time.monotonic()):
                raise NoConnectionError(f"{site} is busy")

            while (wait_time := busy_until - time.monotonic()) > 0 and is_wanted() and not self.is_quitting():
                self._is_quitting.wait(min(wait_time, 0.5))

            if self.is_quitting() or not is_wanted():
                raise NoConnectionError("Not wanted any more")

            if site in self._request_times:
                self._request_times[site].append(time.monotonic())

            try:
                return self._fetch(url)

            except HTTPError as error:
                log.add_debug("Covers: %s says %s", (url, error))

                if error.code in {400, 404, 410}:
                    return None

                if error.code not in {429, 503}:
                    raise NoConnectionError(str(error)) from error

                self._busy_until[site] = time.monotonic() + get_busy_wait(error.headers)

            except (OSError, ValueError) as error:
                log.add_debug("Covers: %s doesn't answer: %s", (url, error))
                raise NoConnectionError(str(error)) from error

    def fetch_slowly(self, url, is_patient=False, retry_waits=RETRY_WAITS):
        """None when there's no such thing. Raises NoConnectionError when nobody answers. is_patient: the jobs that
        came later are done while it waits. retry_waits: seconds, besides the ones between two requests."""

        num_down = 0

        for retry_wait in (*retry_waits, None):
            if is_patient:
                self.let_others_pass()

            wait_time = self._last_request_time + REQUEST_INTERVAL - time.monotonic()

            if wait_time > 0:
                self._is_quitting.wait(wait_time)

            if self._is_quitting.is_set():
                raise NoConnectionError("Quitting")

            try:
                return self._fetch(url)

            except HTTPError as error:
                if error.code in {400, 404}:
                    return None

                last_error = error

            except (URLError, OSError) as error:
                last_error = error
                num_down += 1

                if num_down >= MAX_DOWN_TRIES or isinstance(getattr(error, "reason", None), socket.gaierror):
                    # Not even the name is found: there's no internet
                    break

            finally:
                self._last_request_time = time.monotonic()

            if retry_wait is not None:
                end_time = time.monotonic() + retry_wait

                while is_patient and time.monotonic() < end_time - PATIENT_WAIT and not self._is_quitting.is_set():
                    self._is_quitting.wait(PATIENT_WAIT)
                    self.let_others_pass()

                self._is_quitting.wait(max(0, end_time - time.monotonic()))

        raise NoConnectionError(str(last_error))

    def search(self, folder_path, artist, album, callback, year=None, num_songs=0):
        """callback(CoverSearch), in the main thread. artist: "" for a compilation."""
        self.add_job(self._search, folder_path, artist or VARIOUS_ARTISTS, album, callback, year, num_songs)

    def _search(self, folder_path, artist, album, callback, year, num_songs):

        choices = []
        status = NOT_FOUND

        try:
            albums = find_albums(artist, album, self.fetch_slowly, year, num_songs)[:MAX_CHOICES]

            # MusicBrainz gives those called the same in no order
            for found in sorted(albums, key=lambda found: found.year or "9999"):
                image = self.fetch_slowly(COVER_URL % found.album_id)

                if image and is_cover_image(image) and is_safe_cover(image):
                    choices.append(CoverChoice(found.title, found.artist, found.year, image))

        except Exception as error:  # pylint: disable=broad-except
            # Whatever it is, who asked is waiting for the answer
            log.add_debug("Covers: MusicBrainz doesn't answer: %s", error)
            status = NO_CONNECTION

        if choices:
            status = FOUND

        events.invoke_main_thread(
            callback, CoverSearch(status, tuple(choices), bool(choices) and has_loose_songs(folder_path)))

    def read_choice(self, folder_path, file_path, title, artist, year, callback):
        """An image of yours, or the one in the folder, as if it had been found. callback(CoverSearch)."""
        self.add_job(self._read_choice, folder_path, file_path, title, artist, year, callback)

    @staticmethod
    def _read_choice(folder_path, file_path, title, artist, year, callback):

        image = prepare_image(read_image(file_path))
        choices = (CoverChoice(title, artist, str(year or ""), image[0]),) if image is not None else ()
        events.invoke_main_thread(callback, CoverSearch(
            FOUND if choices else NOT_FOUND, choices, bool(choices) and has_loose_songs(folder_path)))

    def read_own(self, folder_path, file_paths, callback):
        """The cover an album has, in its folder or in one of its songs, and the songs without it: callback(image as
        from prepare_image or None, [path])."""
        self.add_job(self._read_own, folder_path, file_paths, callback)

    @staticmethod
    def _read_own(folder_path, file_paths, callback):

        cover_path = find_cover_file(folder_path)
        image = None

        if cover_path is not None and not has_loose_songs(folder_path):
            image = prepare_image(read_image(cover_path))

        for file_path in file_paths:
            if image is None:
                image = prepare_image(read_song_cover(file_path))

        events.invoke_main_thread(callback, image, [
            file_path for file_path in file_paths if sdembed.can_embed(file_path) and not has_song_cover(file_path)])

    def place(self, folder_path, image, callback):
        """Saves the cover you said yes to. folder_path: None if it only goes inside the songs. callback(whether it's
        saved, the image as from prepare_image)."""
        self.add_job(self._place, folder_path, image, callback)

    @staticmethod
    def _place(folder_path, image, callback):

        is_saved = False

        if folder_path is not None:
            try:
                save_cover(folder_path, image)
                is_saved = True

            except OSError as error:
                log.add_debug("Covers: can't save the cover in %s: %s", (folder_path, error))

        events.invoke_main_thread(callback, is_saved, prepare_image(image))

    # Inside the songs #

    def embed(self, file_paths, image, callback=None):
        """image: as from prepare_image. See change_songs."""
        self.change_songs(COVER, file_paths, lambda file_path: sdembed.embed_cover(file_path, *image), callback)

    def change_songs(self, kind, file_paths, change, callback=None):
        """change(path), in the thread, for each song. callback(SongBatch) once all of them had their turn. The ones in
        use wait until they aren't."""

        batch = SongBatch(kind, change, len(file_paths), callback)
        used_paths = self._get_used_paths()

        for file_path in file_paths:
            if _get_path_key(file_path) in used_paths:
                self._song_changed(batch, file_path, sdembed.BUSY)
            else:
                self.add_job(self._change_song, batch, file_path)

    def stop_waiting(self, kind, file_paths):
        """The songs in use don't get this change any more."""

        for file_path in file_paths:
            self._busy_files.pop((kind, file_path), None)

    @staticmethod
    def _get_used_paths():
        """The songs that someone is downloading from you or is waiting for, and those being checked. Who has half of a
        song would get the rest from a file that is no longer the same."""

        paths = set()

        if core.uploads is not None:
            for users in (core.uploads.active_users, core.uploads.queued_users):
                for transfers in users.values():
                    for transfer in transfers.values():
                        paths.add(_get_path_key(core.shares.virtual2real(
                            transfer.virtual_path, transfer.is_backslash_path, transfer.is_lowercase_path)))

        if core.filechecker is not None:
            paths.update(_get_path_key(file_path) for file_path in core.filechecker.get_queued_paths())

        return paths

    def _change_song(self, batch, file_path):

        with self._change_lock:
            if self.is_quitting():
                return

            old_stamp = get_file_stamp(file_path)

            try:
                result = batch.change(file_path)

            except Exception as error:  # pylint: disable=broad-except
                # The others go on, and who asked is told in the end
                log.add_debug("Covers: can't change %s: %s", (file_path, error))
                result = sdembed.FAILED

            new_stamp = get_file_stamp(file_path)

            if (result == sdembed.DONE and old_stamp is not None and new_stamp is not None
                    and old_stamp[0] != new_stamp[0]):
                database = getattr(core.souldigger, "db", None)

                if database is not None:
                    try_to_save(database.set_original_size, file_path, old_stamp[0], new_stamp[0])

        events.invoke_main_thread(self._song_changed, batch, file_path, result, old_stamp, new_stamp)

    def _song_changed(self, batch, file_path, result, old_stamp=None, new_stamp=None):

        batch.results[file_path] = result
        batch.num_left -= 1
        key = (batch.kind, file_path)

        if result == sdembed.DONE:
            if core.filechecker is not None:
                core.filechecker.file_rewritten(file_path, old_stamp, new_stamp)

        elif result == sdembed.BUSY:
            _change, num_tries = self._busy_files.get(key, (None, MAX_BUSY_RETRIES))
            self._busy_files[key] = (batch.change, num_tries - 1)

            if self._busy_timer_id is None:
                self._busy_timer_id = events.schedule(delay=RETRY_BUSY_INTERVAL, callback=self._retry_busy)

        if result != sdembed.BUSY:
            self._busy_files.pop(key, None)

        if not batch.num_left and batch.callback is not None:
            batch.callback(batch)

    def _retry_busy(self):

        self._busy_timer_id = None

        for (kind, file_path), (change, num_tries) in list(self._busy_files.items()):
            if num_tries > 0:
                self.change_songs(kind, [file_path], change)
            else:
                del self._busy_files[(kind, file_path)]


def _get_path_key(file_path):
    return os.path.normcase(os.path.normpath(file_path))
