# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures for the artists of your collection without choosing them, while you do something else: only the main one
that a site has of each. If you want, also for the artists that come later. You see together those it added, to change
the ones you don't like, and it never takes the place of a picture of yours."""

from collections import Counter
from collections import deque

from pynicotine import sdartistsearch
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdpicturedialog import read_picture
from pynicotine.gtkgui.sdpicturedialog import save_copy
from pynicotine.sdartistpicture import FOUND_PATH
from pynicotine.sdartistpicture import SEARCHED
from pynicotine.sdartistpicture import SKIPPED
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import add_to_list
from pynicotine.sdartistpicture import read_list
from pynicotine.sdcollectionitems import list_artists
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdprofilepicture import crop_rectangle

FIRST_WAIT = 60   # seconds, when a site doesn't answer; then twice as long each time
MAX_WAIT = 900
MAX_TRIES = 5     # for one artist, until the next time


def is_enabled():
    """For the artists that come."""
    return bool(config.sections["souldigger"]["artist_pictures"])


def set_enabled(is_on):

    options = config.sections["souldigger"]

    if options["artist_pictures"] != is_on:
        options["artist_pictures"] = is_on
        config.write_configuration()


class PictureFiller:

    current = None

    def __init__(self, get_summary, on_progress, on_added, on_finished):
        """get_summary(on_read): the collection, as sdprofile.get_collection_summary. on_added(name of the artist).
        on_finished(number of pictures added, whether you started it)."""

        self.get_summary = get_summary
        self.on_progress = on_progress
        self.on_added = on_added
        self.on_finished = on_finished
        self.num_total = 0
        self.num_added = 0
        self._waiting = deque()
        self._current = None      # the artist that is being searched for
        self._tries = Counter()
        self._num_failed = 0      # one after another
        self._timer_id = None
        self._is_yours = False    # started by you, not by an artist that came
        self._num_runs = 0        # an answer for one that was stopped is not for the next one

        PictureFiller.current = self
        events.connect("shares-ready", self.search_new)
        events.connect("quit", self._quit)

    @property
    def is_running(self):
        return self._current is not None or bool(self._waiting)

    @property
    def number(self):
        """Of the artist that is being searched for, from 1."""
        return self.num_total - len(self._waiting)

    def start(self, artists, is_yours=True):
        """artists: [ArtistTitles]"""

        if self.is_running:
            self._stop()

        self._waiting = deque(artists)
        self.num_total = len(artists)
        self.num_added = self._num_failed = 0
        self._tries.clear()
        self._is_yours = is_yours
        self._search_next()

    def search_new(self, *_args):
        """Those that came since the last time. Of the others it's known already that there's none."""

        if not is_enabled() or self.is_running or core.covers is None:
            return

        summary = self.get_summary(self.search_new)

        if not summary or not summary.get("items"):
            # It's called again when the tags are read
            return

        known = read_list(SEARCHED) | read_list(SKIPPED)
        artists = [artist for artist in list_artists(*summary["items"], summary.get("artists", {}))
                   if (store := ArtistPicture(artist.name)).file_name not in known and store.get_source_path() is None]

        if artists:
            self.start(artists, is_yours=False)

    def stop(self):
        """Also for the artists that come: nothing else is asked until you say so."""

        set_enabled(False)

        if self.is_running:
            self._finish()

    def option_changed(self):
        """In Settings."""

        if is_enabled():
            self.search_new()
        elif self.is_running and not self._is_yours:
            self._finish()

    def _stop(self):

        self._num_runs += 1
        self._waiting.clear()
        self._current = None
        events.cancel_scheduled(self._timer_id)
        self._timer_id = None

    def _finish(self):
        self._stop()
        self.on_finished(self.num_added, self._is_yours)

    def _quit(self):
        self._stop()

    def _search_next(self):

        self._timer_id = None

        while self._waiting:
            artist = self._waiting.popleft()

            if ArtistPicture(artist.name).get_source_path() is not None:
                # You have chosen one meanwhile
                continue

            run = self._num_runs
            self._current = artist
            self.on_progress()
            sdartistsearch.search_main(
                artist.name, artist.albums, artist.songs, lambda found: self._on_found(run, artist, found),
                is_wanted=lambda: run == self._num_runs)
            return

        self._finish()

    def _on_found(self, run, artist, found):

        if run != self._num_runs:
            return

        self._current = None

        if found.status == NO_CONNECTION:
            self._try_later(artist)
            return

        self._num_failed = 0
        store = ArtistPicture(artist.name)
        add_to_list(SEARCHED, store.file_name)

        if found.photos and store.get_source_path() is None and self._save(artist.name, found.photos[0]):
            self.num_added += 1
            self.on_added(artist.name)

        self._search_next()

    def _try_later(self, artist):
        """The sites are busy, or there's no internet: they're left alone for a while."""

        self._tries[artist.name] += 1

        if self._tries[artist.name] < MAX_TRIES:
            self._waiting.append(artist)

        if not self._waiting:
            self._finish()
            return

        wait_time = min(FIRST_WAIT * 2 ** self._num_failed, MAX_WAIT)
        self._num_failed = min(self._num_failed + 1, 10)
        self._timer_id = events.schedule(delay=wait_time, callback=self._search_next)

    @staticmethod
    def _save(artist, photo):

        pixbuf = read_picture(photo.image)

        if pixbuf is None:
            return False

        width, height = pixbuf.get_width(), pixbuf.get_height()
        zoom, center_x, center_y = ArtistPicture.get_last_crop(FOUND_PATH)
        crop = crop_rectangle(width, height, zoom, width * center_x, height * center_y)
        return save_copy(pixbuf, crop, FOUND_PATH, None, ArtistPicture(artist, photo.credit, is_automatic=True))
