# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures for the artists of your collection without choosing them, while you do something else: only the main one
that a site has of each. If you want, also for the artists that come later. You see together those it added, to change
the ones you don't like, and it never takes the place of a picture of yours."""

import time

from collections import Counter
from collections import deque

from pynicotine import sdartistplaces
from pynicotine import sdartistsearch
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.sdpicturedialog import read_picture
from pynicotine.gtkgui.sdpicturedialog import save_copy
from pynicotine.sdartistpicture import FOUND_PATH
from pynicotine.sdartistpicture import LEFT_OUT
from pynicotine.sdartistpicture import PLACED
from pynicotine.sdartistpicture import SEARCHED
from pynicotine.sdartistpicture import SKIPPED
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import add_to_list
from pynicotine.sdartistpicture import clear_list
from pynicotine.sdartistpicture import read_list
from pynicotine.sdartistpicture import set_list
from pynicotine.sdcollectionitems import list_artists
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdfind import fold_text
from pynicotine.sdprofilepicture import crop_rectangle

FIRST_WAIT = 15   # seconds, when a site doesn't answer; then twice as long each time
MAX_WAIT = 900
# What is asked: who the artists are, and at the same time, in order of preference, a picture that is known already,
# the one of TheAudioDB, and which ones Wikipedia has, of those without any
NAMES, LINKS, PHOTOS, OTHERS = KINDS = ("names", "links", "photos", "others")
LANES = ((NAMES,), (LINKS, PHOTOS, OTHERS))
GROUP_KINDS = {NAMES, OTHERS}
GROUP_SIZE = 20   # artists that are asked about at once
MAX_TRIES = 5     # for one artist, until the next time
PLACES_WAIT = 10  # seconds between groups: there's no hurry to know where they are from


def is_enabled():
    """For the artists that come."""
    return bool(config.sections["souldigger"]["artist_pictures"])


def set_enabled(is_on):

    options = config.sections["souldigger"]

    if options["artist_pictures"] != is_on:
        options["artist_pictures"] = is_on
        config.write_configuration()


def enable_for_new(chosen, artists):
    """From now on, also for the artists that come, but not for those of artists that you haven't chosen."""

    # If it was on already, those that were waiting for their turn still are
    left_out = read_list(LEFT_OUT) if is_enabled() else {ArtistPicture(artist.name).file_name for artist in artists}
    set_list(LEFT_OUT, left_out - {ArtistPicture(artist.name).file_name for artist in chosen})
    set_enabled(True)


class PlaceFinder:
    """Where the artists are from, of those that have a picture, also one that you put, or that no picture was found
    for: when a picture is searched for it's known along with it, if the site answers. Once for each, slowly, while no
    pictures are searched for, and the pictures stay as they are."""

    def __init__(self, get_summary):

        self.get_summary = get_summary
        self._queue = deque()
        self._num_runs = 0
        self._num_failed = 0
        self._timer_id = None

    def start(self):

        if not is_enabled() or self._queue or core.covers is None or not sdartistplaces.is_available():
            return

        summary = self.get_summary(self.start)

        if not summary or not summary.get("items"):
            # It's called again when the tags are read
            return

        asked, searched = read_list(PLACED), read_list(SEARCHED)
        places = sdartistplaces.get_places()
        self._queue.extend(
            artist for artist in list_artists(*summary["items"], summary.get("artists", {}))
            if ((place := places.get(fold_text(artist.name))) is None or place.regions is None)
            and (store := ArtistPicture(artist.name)).file_name not in asked
            and (store.file_name in searched or store.get_source_path() is not None))
        self._num_failed = 0

        if self._queue:
            self._wait(PLACES_WAIT)

    def stop(self):

        self._num_runs += 1
        self._queue.clear()
        events.cancel_scheduled(self._timer_id)
        self._timer_id = None

    def _wait(self, seconds):
        self._timer_id = events.schedule(delay=seconds, callback=self._ask)

    def _ask(self):

        self._timer_id = None
        run = self._num_runs
        artists = [self._queue[index] for index in range(min(GROUP_SIZE, len(self._queue)))]
        sdartistsearch.search_places(
            artists, lambda answer: self._on_answer(run, artists, answer), lambda: run == self._num_runs)

    def _on_answer(self, run, artists, answer):

        if run != self._num_runs:
            return

        if answer == NO_CONNECTION:
            self._num_failed += 1

            if self._num_failed < MAX_TRIES:
                self._wait(FIRST_WAIT * 2 ** self._num_failed)
            else:
                # The next time that Digsikah opens
                self.stop()

            return

        self._num_failed = 0

        for artist in artists:
            self._queue.popleft()
            add_to_list(PLACED, ArtistPicture(artist.name).file_name)

        if self._queue:
            self._wait(PLACES_WAIT)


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
        self._queues = {kind: deque() for kind in KINDS}   # [(artist, what is known: nothing, the id or a link)]
        self._num_done = 0
        self._busy_lanes = set()
        self._tries = Counter()
        self._num_failed = Counter()   # one after another, of each kind
        self._pauses = {}         # kind: until when its sites are left alone
        self._timer_id = None
        self._is_yours = False    # started by you, not by an artist that came
        self._num_runs = 0        # an answer for one that was stopped is not for the next one
        self._places = PlaceFinder(get_summary)

        PictureFiller.current = self
        events.connect("shares-ready", self.search_new)
        events.connect("quit", self._quit)

    @property
    def is_running(self):
        return bool(self._busy_lanes) or any(self._queues.values())

    @property
    def number(self):
        """Of the artist that is being searched for, from 1."""
        return min(self._num_done + 1, self.num_total)

    def start(self, artists, is_yours=True):
        """artists: [ArtistTitles]"""

        self._places.stop()

        if self.is_running:
            self._stop()

        self._queues[NAMES].extend((artist, None) for artist in artists)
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

        known = read_list(SEARCHED) | read_list(SKIPPED) | read_list(LEFT_OUT)
        artists = [artist for artist in list_artists(*summary["items"], summary.get("artists", {}))
                   if (store := ArtistPicture(artist.name)).file_name not in known and store.get_source_path() is None]

        if artists:
            self.start(artists, is_yours=False)
        else:
            self._places.start()

    def stop(self):
        """Also for the artists that come: nothing else is asked until you say so."""

        set_enabled(False)

        self._cancel()

    def option_changed(self):
        """In Settings, where it's for all of them."""

        if is_enabled():
            clear_list(LEFT_OUT)
            self.search_new()
            return

        self._places.stop()

        if not self._is_yours:
            self._cancel()

    def _cancel(self):
        """Also what is asked for after the photos: where the artists are from."""

        self._places.stop()
        is_running = self.is_running
        self._stop()

        if is_running:
            self._finish()

    def _stop(self):

        self._num_runs += 1

        for queue in self._queues.values():
            queue.clear()

        self._busy_lanes.clear()
        events.cancel_scheduled(self._timer_id)
        self._timer_id = None

    def _finish(self):
        self.on_finished(self.num_added, self._is_yours)
        self._places.start()

    def _quit(self):
        self._places.stop()
        self._stop()

    def _take(self, kind):
        """The next ones, without those whose picture you have chosen meanwhile."""

        items = []
        queue = self._queues[kind]

        while queue and len(items) < (GROUP_SIZE if kind in GROUP_KINDS else 1):
            item = queue.popleft()

            if self._has_picture(item[0]):
                self._num_done += 1
            else:
                items.append(item)

        return items

    @staticmethod
    def _has_picture(artist):
        return ArtistPicture(artist.name).get_source_path() is not None

    def _get_wait(self, kind):

        wait_time = max(0, self._pauses.get(kind, 0) - time.monotonic())
        return max(wait_time, sdartistsearch.get_main_wait()) if kind == PHOTOS else wait_time

    def _search_next(self):

        events.cancel_scheduled(self._timer_id)
        self._timer_id = None
        waits = [wait_time for lane in LANES if lane not in self._busy_lanes and (wait_time := self._start_lane(lane))]

        if not waits and not self._busy_lanes:
            self._finish()
            return

        self.on_progress()

        if waits:
            self._timer_id = events.schedule(delay=min(waits), callback=self._search_next)

    def _start_lane(self, lane):
        """One request, or the seconds until there can be one, or None when there's nothing to ask."""

        waits = []

        for kind in lane:
            queue = self._queues[kind]

            if kind == OTHERS and len(queue) < GROUP_SIZE and (
                    self._queues[PHOTOS] or self._queues[NAMES] or LANES[0] in self._busy_lanes):
                # They wait to be asked about together
                continue

            if queue and (wait_time := self._get_wait(kind)):
                waits.append(wait_time)

            elif items := self._take(kind):
                self._busy_lanes.add(lane)
                self._ask(kind, items)
                return None

        return min(waits, default=None)

    def _ask(self, kind, items):

        run = self._num_runs

        search, asked = {
            LINKS: (sdartistsearch.open_link, items[0][1]),
            PHOTOS: (sdartistsearch.search_main, items[0][1]),
            NAMES: (sdartistsearch.identify, [artist for artist, _known in items]),
            OTHERS: (sdartistsearch.search_links, [artist_id for _artist, artist_id in items])
        }[kind]
        search(asked, lambda answer: self._on_answer(run, kind, items, answer), lambda: run == self._num_runs)

    def _on_answer(self, run, kind, items, answer):

        if run != self._num_runs:
            return

        self._busy_lanes.discard(LANES[kind != NAMES])

        if answer == NO_CONNECTION:
            self._try_later(kind, items)
            return

        self._num_failed[kind] = 0

        for artist, known in items:
            if kind in GROUP_KINDS:
                next_kind = PHOTOS if kind == NAMES else LINKS
                next_known = answer.get(artist.name if kind == NAMES else known)
            else:
                next_kind = OTHERS if kind == PHOTOS and answer is None else None
                next_known = known

            if next_kind is not None and next_known is not None:
                self._queues[next_kind].append((artist, next_known))
                continue

            self._num_done += 1
            add_to_list(SEARCHED, ArtistPicture(artist.name).file_name)

            if (kind not in GROUP_KINDS and answer is not None and not self._has_picture(artist)
                    and self._save(artist.name, answer)):
                self.num_added += 1
                self.on_added(artist.name)

        self._search_next()

    def _try_later(self, kind, items):
        """A site is busy, or there's no internet: it's left alone for a while, and meanwhile the others are asked."""

        for item in items:
            self._tries[item[0].name] += 1

            if self._tries[item[0].name] < MAX_TRIES:
                self._queues[kind].append(item)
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
