# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""New music by the artists of your collection that you choose, with the bell on their page.

Once a day MusicBrainz is asked for the albums and EPs of each one, one at a time. What there was when you turned the
bell on is only the starting point. Something new goes to the activity center, and nothing downloads on its own."""

import json
import time

from datetime import date
from datetime import timedelta
from typing import NamedTuple

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.notifications import make_target
from pynicotine.notifications import show_note
from pynicotine.sdactivity import is_do_not_disturb
from pynicotine.sdactivity import is_kind_enabled
from pynicotine.sdartistnames import get_other_names
from pynicotine.sdartistsearch import find_artist_ids
from pynicotine.sdcollectionitems import ArtistTitles
from pynicotine.sdcovers import RELEASE_ID_PATTERN
from pynicotine.sdcovers import NoConnectionError
from pynicotine.sddb import try_to_save
from pynicotine.sdfind import fold_text
from pynicotine.sdmissing import get_title_key

RELEASES_URL = ("https://musicbrainz.org/ws/2/release-group?artist=%s&type=album|ep&limit=100&offset=%i&fmt=json")
PAGE_SIZE = 100
MAX_PAGES = 10
KINDS = {"Album", "EP"}
MAX_TITLES = 20         # that are kept to tell who the artist is
MAX_TITLE_LENGTH = 200
LATE_DAYS = 90          # people often add a record to MusicBrainz some weeks after it's out
DAY = 24 * 60 * 60

OK, UNKNOWN = "ok", "unknown"


class Release(NamedTuple):
    release_id: str
    title: str
    date: str           # "2026-06-05", "2026-06", "2026" or ""


class WatchedArtist(NamedTuple):
    key: str            # from fold_text()
    name: str
    titles: dict        # {"genres", "albums", "songs"}, what tells who they are
    artist_id: str      # in MusicBrainz, or "" when it isn't known yet
    known_ids: set      # of the releases that aren't news, or None before the first answer
    checked_at: int


def get_period(text):
    """(first day, last day) of "2026-06-05", "2026-06" or "2026", or None."""

    try:
        parts = [int(part) for part in text.split("-")]

        if len(parts) == 3:
            return date(*parts), date(*parts)

        if len(parts) == 2:
            year, month = parts
            return date(year, month, 1), date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)

        return date(parts[0], 1, 1), date(parts[0], 12, 31)

    except (ValueError, OverflowError):
        return None


def read_releases(data):
    """[Release] of an answer. Without live records, compilations, remixes..."""

    releases = []

    for item in data.get("release-groups") or ():
        release_id, title = item.get("id"), item.get("title")

        if (isinstance(release_id, str) and RELEASE_ID_PATTERN.match(release_id) and isinstance(title, str)
                and title.strip() and item.get("primary-type") in KINDS and not item.get("secondary-types")):
            releases.append(Release(
                release_id, " ".join(title.split())[:MAX_TITLE_LENGTH], str(item.get("first-release-date") or "")))

    return releases


def find_releases(artist_id, fetch):
    """[Release], or None when MusicBrainz no longer has that artist. fetch(address) raises NoConnectionError when
    nobody answers, and this one ValueError when what comes isn't an answer."""

    releases = []

    for page in range(MAX_PAGES):
        answer = fetch(RELEASES_URL % (artist_id, page * PAGE_SIZE))

        if answer is None:
            return None

        try:
            data = json.loads(answer)
            total = int(data["release-group-count"])
            releases += read_releases(data)

        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise ValueError("Odd answer") from error

        if (page + 1) * PAGE_SIZE >= total:
            break

    return releases


def get_first_known(releases, today):
    """The ids of those that were already out. One announced for later is news on its day."""
    return {release.release_id for release in releases
            if (period := get_period(release.date)) is not None and period[0] <= today}


def pick_new(releases, known_ids, last_day, today):
    """([Release] that came out since, the ids that aren't news any more). last_day: when it was last asked. An old
    record that someone has just added to MusicBrainz isn't new music."""

    oldest = min(last_day, today) - timedelta(days=LATE_DAYS)
    found = []
    ids = set(known_ids)

    for release in releases:
        period = get_period(release.date)

        if release.release_id in ids or period is None or period[1] > today:
            # Without the day, it may not be out yet
            continue

        ids.add(release.release_id)

        if period[1] >= oldest:
            found.append(release)

    return sorted(found, key=lambda release: release.date), ids


class NewMusic:
    __slots__ = ("_timer_id", "_first_timer_id", "_watched_keys", "_pending_keys")

    CHECK_EVERY = 30 * 60           # who is due, also after having had no connection
    FIRST_CHECK = 2 * 60            # after opening, when the rest has settled

    def __init__(self):

        self._timer_id = self._first_timer_id = None
        self._watched_keys = set()  # also read in the thread
        self._pending_keys = set()

        events.connect("start", self._start)
        events.connect("quit", self._quit)

    @property
    def db(self):

        souldigger = core.souldigger

        if souldigger is None or souldigger.db is None or not souldigger.db.is_open:
            return None

        return souldigger.db

    def _start(self):

        if not self.is_available():
            return

        self._watched_keys = {watched.key for watched in self._get_watched()}
        self._timer_id = events.schedule(delay=self.CHECK_EVERY, callback=self.check, repeat=True)
        self._first_timer_id = events.schedule(delay=self.FIRST_CHECK, callback=self.check)

    def _quit(self):

        events.cancel_scheduled(self._timer_id)
        events.cancel_scheduled(self._first_timer_id)
        self._timer_id = self._first_timer_id = None
        self._watched_keys = set()

    # The artists you choose #

    def is_available(self):
        return self.db is not None and core.covers is not None

    def _get_watched(self):

        watched = []

        for row in self.db.get_watched_artists():
            known_ids = json.loads(row["known_ids"]) if row["known_ids"] else None
            watched.append(WatchedArtist(
                row["artist"], row["name"], json.loads(row["titles"]), row["artist_id"] or "",
                set(known_ids) if known_ids is not None else None, row["checked_at"]))

        return watched

    def _find_key(self, artist):
        """Also when you turned it on under another way to write the name."""

        keys = [fold_text(name) for name in (artist, *get_other_names(artist))]
        return next((key for key in keys if key in self._watched_keys), None)

    def is_watching(self, artist):
        return self._find_key(artist) is not None

    def watch(self, artist):
        """artist: ArtistTitles. Returns whether it could be saved."""

        key = fold_text(artist.name)
        titles = {
            "genres": sorted(genre for genre in artist.genres if genre)[:MAX_TITLES],
            "albums": artist.albums[:MAX_TITLES], "songs": artist.songs[:MAX_TITLES]}

        if self.is_watching(artist.name):
            return True

        if not self.is_available() or not try_to_save(
                self.db.add_watched_artist, key, artist.name, json.dumps(titles, ensure_ascii=False)):
            return False

        self._watched_keys.add(key)
        self.check()
        show_note(_("You'll get a notice when %s releases new music") % artist.name)
        return True

    def unwatch(self, artist):

        if (key := self._find_key(artist)) is None or not self._remove(key):
            return

        show_note(_("No more notices about new music by %s") % artist)

    def _remove(self, key):
        """What was known about it goes too."""

        if self.db is None or not try_to_save(self.db.remove_watched_artist, key):
            return False

        self._watched_keys.discard(key)
        return True

    # Asking #

    def check(self):
        """Those that weren't asked about today."""

        if not self.is_available():
            return

        now = time.time()
        # In the future: it was asked with the clock wrong
        due = [watched for watched in self._get_watched()
               if watched.key not in self._pending_keys and not 0 <= now - watched.checked_at < DAY]

        if due:
            due.sort(key=lambda watched: watched.checked_at)
            self._pending_keys.update(watched.key for watched in due)
            core.covers.add_job(self._ask, due)

    def _ask(self, due):
        """In the thread of the covers. Whatever is asked for meanwhile goes first."""

        answers = []

        def fetch(url):
            return core.covers.fetch_slowly(url, is_patient=True)

        try:
            for watched in due:
                if watched.key not in self._watched_keys:
                    continue

                try:
                    answers.append((watched, *self._ask_about(watched, fetch)))

                except ValueError as error:
                    # The others don't wait for this one
                    log.add_debug("New music: %s: %s", (watched.name, error))

        except NoConnectionError as error:
            # The rest, the next time
            log.add_debug("New music: MusicBrainz doesn't answer: %s", error)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("New music: %s", error)

        finally:
            events.invoke_main_thread(self._on_answers, [watched.key for watched in due], answers)

    @staticmethod
    def _ask_about(watched, fetch):
        """(OK or UNKNOWN, id of the artist, [Release])"""

        artist_id = watched.artist_id
        releases = find_releases(artist_id, fetch) if artist_id else None

        if releases is None:
            # Not known yet, or put together with another one in MusicBrainz
            titles = watched.titles
            artist = ArtistTitles(watched.name, set(titles["genres"]), titles["albums"], titles["songs"])
            artist_id = find_artist_ids([artist], fetch).get(watched.name)
            releases = find_releases(artist_id, fetch) if artist_id else None

        return (UNKNOWN, "", []) if releases is None else (OK, artist_id, releases)

    def _on_answers(self, asked_keys, answers):

        self._pending_keys.difference_update(asked_keys)

        if self.db is None:
            return

        found = []

        for watched, status, artist_id, releases in answers:
            if watched.key not in self._watched_keys:
                # You turned it off meanwhile
                continue

            if status == UNKNOWN and watched.known_ids is None:
                if self._remove(watched.key):
                    events.emit("souldigger-watched-artist-lost", watched.name)
                    show_note(_("MusicBrainz can't tell which artist %s is, so you won't get notices about their "
                                "new music") % watched.name, is_error=True)

                continue

            found += self._save_answer(watched, artist_id, releases)

        if found:
            self._tell(found)

    def _save_answer(self, watched, artist_id, releases):
        """[(name, title)] of what is new and you don't have."""

        now = int(time.time())
        today = date.fromtimestamp(now)
        new_releases = []

        if watched.known_ids is None:
            known_ids = get_first_known(releases, today)
        else:
            new_releases, known_ids = pick_new(
                releases, watched.known_ids, date.fromtimestamp(watched.checked_at), today)

        # Saved first: otherwise, with a full disk, the same notice would come every half an hour
        if not try_to_save(self.db.set_watched_answer, watched.key, artist_id, json.dumps(sorted(known_ids)), now):
            return []

        own_keys = self._get_own_keys(watched.key) if new_releases else ()
        return [(watched.name, release.title) for release in new_releases
                if get_title_key(release.title) not in own_keys]

    def _get_own_keys(self, artist_key):
        """The albums you already have by them."""
        return {get_title_key(tags.album) for tags, _modified_at in self.db.get_file_tags().values()
                if tags.album and any(name and artist_key in fold_text(name)
                                      for name in (tags.artist, tags.album_artist))}

    @staticmethod
    def _tell(found):
        """In the bell, and one notice for all of them."""

        if core.activity is None:
            return

        for name, title in found:
            core.activity.add("music", artist=name, title=title)

        if not is_kind_enabled("music") or is_do_not_disturb() or core.notifications is None:
            return

        if len(found) == 1:
            name, text = found[0]
            title = _("New music by %s") % name
        else:
            title = _("New music")
            text = ", ".join(f"{name} — {release}" for name, release in found)

        core.notifications.show_notification(text, title=title, target=make_target("activity"))
