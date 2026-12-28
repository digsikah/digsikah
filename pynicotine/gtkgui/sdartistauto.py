# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures for the artists of your collection without choosing them, while you do something else: only the main one
that a site has of each. If you want, also for the artists that come later. You see together those it added, to change
the ones you don't like, and it never takes the place of a picture of yours."""

import time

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

FIRST_WAIT = 15   # seconds, when a site doesn't answer; then twice as long each time
MAX_WAIT = 900
NAMES, PHOTOS = "names", "photos"   # what is waited for
GROUP_SIZE = 20   # artists that MusicBrainz is asked about at once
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
        self._identified = deque()   # [(artist, id)], whose photo can be searched for
        self._num_done = 0
        self._is_searching = False
        self._tries = Counter()
        self._num_failed = Counter()   # one after another, of each queue
        self._pauses = {}         # queue: until when its sites are left alone
        self._timer_id = None
        self._is_yours = False    # started by you, not by an artist that came
        self._num_runs = 0        # an answer for one that was stopped is not for the next one

        PictureFiller.current = self
        events.connect("shares-ready", self.search_new)
        events.connect("quit", self._quit)

    @property
    def is_running(self):
        return self._is_searching or bool(self._waiting) or bool(self._identified)

    @property
    def number(self):
        """Of the artist that is being searched for, from 1."""
        return min(self._num_done + 1, self.num_total)

    def start(self, artists, is_yours=True):
        """artists: [ArtistTitles]"""

        if self.is_running:
            self._stop()

        self._waiting = deque(artists)
        self.num_total = len(artists)
        self.num_added = self._num_done = 0

        for memory in (self._tries, self._num_failed, self._pauses):
            memory.clear()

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
        self._identified.clear()
        self._is_searching = False
        events.cancel_scheduled(self._timer_id)
        self._timer_id = None

    def _finish(self):
        self._stop()
        self.on_finished(self.num_added, self._is_yours)

    def _quit(self):
        self._stop()

    def _get_group(self):
        """The next ones, without those whose picture you have chosen meanwhile."""

        group = []

        while self._waiting and len(group) < GROUP_SIZE:
            artist = self._waiting.popleft()

            if self._has_picture(artist):
                self._num_done += 1
            else:
                group.append(artist)

        return group

    @staticmethod
    def _has_picture(artist):
        return ArtistPicture(artist.name).get_source_path() is not None

    def _search_next(self):
        """The photo of one, or who the next ones are while the site of the photos takes no more."""

        self._timer_id = None

        while self._identified and self._has_picture(self._identified[0][0]):
            self._identified.popleft()
            self._num_done += 1

        photo_wait = max(sdartistsearch.get_main_wait(), self._get_pause(PHOTOS)) if self._identified else None
        group = self._get_group() if photo_wait != 0 and not self._get_pause(NAMES) else []

        if not group and not self._waiting and not self._identified:
            self._finish()
            return

        run = self._num_runs
        self.on_progress()

        if group:
            self._is_searching = True
            sdartistsearch.identify(
                group, lambda ids: self._on_identified(run, group, ids), is_wanted=lambda: run == self._num_runs)

        elif photo_wait == 0:
            artist, artist_id = self._identified.popleft()
            self._is_searching = True
            sdartistsearch.search_main(
                artist_id, lambda found: self._on_found(run, artist, artist_id, found),
                is_wanted=lambda: run == self._num_runs)

        else:
            waits = [self._get_pause(NAMES)] if self._waiting else []
            waits += [photo_wait] if self._identified else []
            self._timer_id = events.schedule(delay=min(waits), callback=self._search_next)

    def _get_pause(self, kind):
        return max(0, self._pauses.get(kind, 0) - time.monotonic())

    def _on_identified(self, run, group, ids):

        if run != self._num_runs:
            return

        self._is_searching = False

        if ids is None:
            self._try_later(NAMES, self._waiting, [(artist, artist) for artist in group])
            return

        self._num_failed[NAMES] = 0

        for artist in group:
            if artist.name in ids:
                self._identified.append((artist, ids[artist.name]))
            else:
                self._set_done(artist)

        self._search_next()

    def _on_found(self, run, artist, artist_id, found):

        if run != self._num_runs:
            return

        self._is_searching = False

        if found.status == NO_CONNECTION:
            self._try_later(PHOTOS, self._identified, [(artist, (artist, artist_id))])
            return

        self._num_failed[PHOTOS] = 0
        self._set_done(artist)

        if found.photos and not self._has_picture(artist) and self._save(artist.name, found.photos[0]):
            self.num_added += 1
            self.on_added(artist.name)

        self._search_next()

    def _set_done(self, artist):
        self._num_done += 1
        add_to_list(SEARCHED, ArtistPicture(artist.name).file_name)

    def _try_later(self, kind, queue, items):
        """The sites are busy, or there's no internet: they're left alone for a while, and meanwhile the others are
        asked. items: [(artist, what goes to the queue again)]"""

        for artist, item in items:
            self._tries[artist.name] += 1

            if self._tries[artist.name] < MAX_TRIES:
                queue.append(item)
            else:
                self._num_done += 1

        self._pauses[kind] = time.monotonic() + min(FIRST_WAIT * 2 ** self._num_failed[kind], MAX_WAIT)
        self._num_failed[kind] = min(self._num_failed[kind] + 1, 10)
        self._search_next()

    @staticmethod
    def _save(artist, photo):

        pixbuf = read_picture(photo.image)

        if pixbuf is None:
            return False

        width, height = pixbuf.get_width(), pixbuf.get_height()
        zoom, center_x, center_y = ArtistPicture.get_last_crop(FOUND_PATH)
        crop = crop_rectangle(width, height, zoom, width * center_x, height * center_y)
        return save_copy(pixbuf, crop, FOUND_PATH, None, ArtistPicture(artist, photo.credit, is_automatic=True))
