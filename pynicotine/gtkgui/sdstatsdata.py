# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What Statistics and your profile show, ready to be painted: the history with the tags of its files, the covers of
the albums, and how each thing is written."""

import sqlite3
import threading
import time

from collections import deque
from datetime import date
from weakref import WeakSet

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.sdartistnames import apply_artist_names
from pynicotine.sdartistnames import find_artist_names
from pynicotine.sdartistnames import get_collection_names
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdcovers import find_cover_file
from pynicotine.sdcovers import has_loose_songs
from pynicotine.sddates import format_day_month
from pynicotine.sddates import format_month_year
from pynicotine.sddates import format_long_weekday_day_month
from pynicotine.sddates import format_weekday_day_month
from pynicotine.sddb import DatabaseError
from pynicotine.sdsafety import is_safe_cover
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import Period
from pynicotine.sdstats import Statistics
from pynicotine.sdstats import is_audio_file
from pynicotine.sdstats import update_file_tags
from pynicotine.utils import encode_path
from pynicotine.utils import humanize


def get_user_country(username):
    """The country now if Soulseek told us, otherwise the last one we saw (kept in the database)."""

    if core.souldigger is not None:
        return core.souldigger.get_country(username)

    return core.users.countries.get(username) if core.users is not None else None


def get_country_name(country_code):

    names = core.network_filter.COUNTRIES if core.network_filter is not None else {}
    return names.get(country_code, country_code)


# How things are written #

def format_files(num_files):
    return ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}


def format_songs(num_songs):
    return ngettext("%(num)s song", "%(num)s songs", num_songs) % {"num": humanize(num_songs)}


def format_times(num_times):
    return ngettext("%(num)s time", "%(num)s times", num_times) % {"num": humanize(num_times)}


def format_plays(num_plays):
    """The same song twice is two."""
    return ngettext("%(num)s play", "%(num)s plays", num_plays) % {"num": humanize(num_plays)}


def format_duration(seconds):
    """"47 min", "5 h 8 min", "2 h"."""

    hours, minutes = divmod(max(1, round(seconds / 60)), 60)

    if not hours:
        return _("%s min") % minutes

    if not minutes:
        return _("%s h") % hours

    return _("%(hours)s h %(minutes)s min") % {"hours": hours, "minutes": minutes}


def format_users(num_users):
    return ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}


def format_days(num_days):
    return ngettext("%(num)s day", "%(num)s days", num_days) % {"num": humanize(num_days)}


def format_day(day):
    """"Thursday, Dec 24"."""

    moment = date.fromordinal(day)
    return format_weekday_day_month(moment.weekday(), moment.day, moment.month - 1)


def format_long_day(day):
    """"Thursday, December 24"."""

    moment = date.fromordinal(day)
    return format_long_weekday_day_month(moment.weekday(), moment.day, moment.month - 1)


def format_short_day(day):
    """"Dec 24"."""

    moment = date.fromordinal(day)
    return format_day_month(moment.day, moment.month - 1)


def format_month(month):
    return format_month_year(month % 12, month // 12)


def format_period(period):
    """The days it goes over, "Dec 11 – Dec 26", as "30 days" doesn't say which ones."""

    texts = [format_month(day.year * 12 + day.month - 1) if period.by_month else format_short_day(day.toordinal())
             for day in (max(period.start, period.first_day or period.start), period.today)]
    return " – ".join(dict.fromkeys(texts))


def format_decade(decade):
    """Its first and last year, "1990–1999": the same in every language."""
    return f"{decade}–{decade + 9}"


def format_hours(hours):
    """A block of two hours, "22–24 h"."""
    return f"{hours * 2}–{hours * 2 + 2} h"


def format_format(key, with_bits):

    extension, bits = key

    if bits:
        return _("%(format)s %(bits)s-bit") % {"format": extension, "bits": bits}

    if extension in with_bits:
        # Beside "FLAC 16-bit", only "FLAC" would look like another format
        return _("%s, unknown bits") % extension

    return extension or _("Other")


# The history #

class StatisticsSource:
    """The history of each direction with the tags of its files. The tags are kept in the database; only new or changed
    files are read, in a thread, the newest first."""

    BATCH_SIZE = 50
    NOTIFY_INTERVAL = 1500  # ms
    MAX_ONE_BY_ONE = 5000

    def __init__(self, on_change):
        """on_change(): more tags were read."""

        self.on_change = on_change
        self.first_day = None      # when the history begins
        self.tags = {}
        self._modified_at = {}
        self._rows = {}
        self._last_id = 0
        self._read_from = None     # the database, and how many edits it had when the history was read
        self._statistics = {}
        self._plays_state = None
        self._names = None  # the ones of your collection, when they were counted
        self._thread = None
        self._has_checked = False  # that no file changed since its tags were kept: once each time the program starts
        self._notify_id = None
        self._is_awaited = False   # a page shows that the tags are being read

    def load(self):
        """The history as it is now. Called when a page is opened."""

        database = get_database()

        if database is None:
            self._rows = {"up": [], "down": [], "played": []}
            self._read_from = self._plays_state = None
            self._statistics = {}
            self.first_day = None
            return

        self._statistics = {
            direction: statistics for direction, statistics in self._statistics.items()
            if all(get_user_country(username) == country for username, country in statistics.countries.items())}

        has_new_plays = self._load_plays(database)

        if not self._load_rows(database) and not has_new_plays:
            # Years of history take a while, and it's the same as the last time
            return

        if (unknown_paths := self._get_unknown_paths()):
            # The tags of a transfer are kept when it finishes: what finished since the last time is already there.
            # The same table has your whole collection, so a few are read one by one
            found = (database.get_tags_of_files(unknown_paths) if len(unknown_paths) < self.MAX_ONE_BY_ONE
                     else database.get_file_tags())
            self._statistics = {}

            for local_path, (tags, modified_at) in found.items():
                self.tags[local_path] = tags
                self._modified_at[local_path] = modified_at

        first_time = min(filter(None, (database.get_first_transfer_time(), *(
            row["finished_at"] for row in self._rows["played"][-1:]))), default=None)
        self.first_day = date.fromtimestamp(first_time) if first_time else None
        self._read_tags(database)

    def _load_plays(self, database):
        """What you've listened to, as if they were transfers: each time is a file, and its size is how long it was
        listened to. Returns whether there is anything new."""

        state = (database, database.get_plays_state())

        if state == self._plays_state:
            return False

        self._plays_state = state
        self._statistics.pop("played", None)
        self._rows["played"] = [
            {"direction": "played", "result": "done", "username": "", "virtual_path": row["path"],
             "local_path": row["path"], "size": row["seconds"], "quality": None, "finished_at": row["played_at"]}
            for row in database.get_plays()]
        return True

    def _load_rows(self, database):
        """Only what was added since the last time, unless something else changed. Returns whether there is anything
        new."""

        read_from = (database, database.num_history_edits)

        if self._read_from == read_from:
            added = database.get_history_after(self._last_id)

            if not added:
                return False

            oldest_time = added[-1]["finished_at"] or 0

            if all((rows[0]["finished_at"] or 0) <= oldest_time for direction, rows in self._rows.items()
                   if rows and direction != "played"):
                for direction in {row["direction"] for row in added}:
                    self._rows[direction] = [row for row in added if row["direction"] == direction] + \
                        self._rows[direction]
                    self._statistics.pop(direction, None)

                self._last_id = max(row["id"] for row in added)
                return True

        self._statistics = {}
        self._read_from = read_from
        self._rows = {"up": [], "down": [], "played": self._rows.get("played", [])}
        self._last_id = 0

        for row in database.get_history_after(0):
            self._rows[row["direction"]].append(row)
            self._last_id = max(self._last_id, row["id"])

        return True

    @property
    def has_history(self):
        return self.first_day is not None

    def get_rows(self, direction, period=None):
        """The rows of the history, with what didn't finish too."""

        rows = self._rows.get(direction, [])

        if period is None or period.covers_everything:
            return rows

        since = GLib.DateTime.new_local(period.start.year, period.start.month, period.start.day, 0, 0, 0).to_unix()
        return [row for row in rows if (row["finished_at"] or 0) >= since]

    def get_statistics(self, direction):

        names = get_collection_names()

        if names is not self._names:
            self._names = names
            self._statistics = {}

        if direction not in self._statistics:
            tags = apply_artist_names(self.tags, names)
            tags = apply_artist_names(tags, find_artist_names(tags, preferred=names))
            self._statistics[direction] = Statistics(
                self._rows.get(direction, []), tags, get_user_country, is_down=direction == "down")

        return self._statistics[direction]

    def get_period(self, period_id):
        return Period(period_id, date.today(), self.first_day)

    def is_reading(self, direction, period):
        """The tags of some song of the period aren't known yet."""

        is_reading = self._thread is not None and any(
            row["result"] == "done" and row["local_path"] and row["local_path"] not in self.tags
            and is_audio_file(row["local_path"]) for row in self.get_rows(direction, period))
        self._is_awaited = self._is_awaited or is_reading
        return is_reading

    def _get_song_paths(self):
        """The songs of the history, the newest first."""

        rows = sorted((row for rows in self._rows.values() for row in rows), key=lambda row: -(row["finished_at"] or 0))
        return list(dict.fromkeys(
            row["local_path"] for row in rows
            if row["result"] == "done" and row["local_path"] and is_audio_file(row["local_path"])))

    def _get_unknown_paths(self):
        return [local_path for local_path in self._get_song_paths() if local_path not in self.tags]

    def _read_tags(self, database):

        if self._thread is not None:
            # What is new since it started is read when it ends
            return

        if self._has_checked:
            paths = dict.fromkeys(self._get_unknown_paths())
        else:
            paths = {local_path: self._modified_at.get(local_path) for local_path in self._get_song_paths()}

        if not paths:
            return

        self._has_checked = True
        self._thread = threading.Thread(target=self._read_in_thread, args=(database, paths), name="DigsikahTags",
                                        daemon=True)
        self._thread.start()

    def _read_in_thread(self, database, paths):

        local_paths = list(paths)

        is_complete = False

        try:
            for start in range(0, len(local_paths), self.BATCH_SIZE):
                batch = local_paths[start:start + self.BATCH_SIZE]
                found = update_file_tags(database, {local_path: paths[local_path] for local_path in batch})
                call_from_thread(self._on_batch_read, batch, found)

            is_complete = True

        except (sqlite3.Error, DatabaseError):
            # Closed while quitting
            pass

        finally:
            # Whatever happens, nobody is left waiting
            call_from_thread(self._on_all_read, is_complete)

    def _on_batch_read(self, batch, found):

        num_known = len(self.tags)
        self.tags.update(found)

        for local_path in batch:
            # Not there any more, and never read: nothing is known about it
            self.tags.setdefault(local_path, NO_TAGS)

        if (found or len(self.tags) != num_known) and self._notify_id is None:
            self._notify_id = GLib.timeout_add(self.NOTIFY_INTERVAL, self._notify)

    def _on_all_read(self, is_complete):

        self._thread = None
        database = get_database()

        if is_complete and database is not None:
            self._read_tags(database)

        if self._notify_id is not None:
            GLib.source_remove(self._notify_id)

        elif not self._is_awaited:
            return

        self._notify()

    def _notify(self):

        self._notify_id = None
        self._is_awaited = False
        self._statistics = {}
        self.on_change()
        return GLib.SOURCE_REMOVE


# Covers #

COVER_SIZE = 320
QUIET_TIME = 60          # seconds
MAX_QUIET_COVERS = 40    # of each list that nobody has moved for that long
MAX_COVER_BYTES = 30 * 1024 * 1024


def _read_folder_cover(folder_paths, is_for_songs, size):
    """The image of the first folder that has one."""

    for folder_path in folder_paths[:3]:
        file_path = find_cover_file(folder_path)

        if file_path is None or (is_for_songs and has_loose_songs(folder_path)):
            continue

        pixbuf = _read_image(file_path, size)

        if pixbuf is not None:
            return pixbuf

    return None


def _read_song_cover(file_path, size):
    """The image inside a song."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

    try:
        image = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=True).images.any

    except Exception:  # pylint: disable=broad-except
        return None

    return _load_image(image.data, size) if image is not None and image.data else None


def _read_cover(album, size=COVER_SIZE):
    """The cover of a song, an album or a folder from your disk, never from the internet. As a tuple with the image, or
    None. A song has its own inside, and the image of its folder only counts when everything there is of the same
    album: with none that is surely its own, better the icon than the cover of another one."""

    kind = getattr(album, "cover_kind", "folder")

    if kind == "artist":
        # The picture you chose for them: a cover isn't the artist
        picture_path = ArtistPicture(album.name).get_source_path()
        pixbuf = _read_image(picture_path, size) if picture_path is not None else None
        return (pixbuf,) if pixbuf is not None else None

    if kind == "pile":
        pixbuf = _read_mosaic(album.cover_songs, size)

    elif kind == "song":
        pixbuf = (_read_song_cover(album.file_path, size)
                  or _read_folder_cover(album.folder_paths, is_for_songs=True, size=size))
    else:
        pixbuf = (_read_folder_cover(album.folder_paths, is_for_songs=kind == "album", size=size)
                  or _read_song_cover(album.file_path, size))

    return (pixbuf,) if pixbuf is not None else None


def _read_mosaic(songs, size):
    """Four different covers of these songs, two by two. With fewer, only the first one: three and a hole would look
    broken."""

    covers = []
    seen = set()

    for song in songs:
        images = _read_cover(song, size)
        digest = hash(images[0].get_pixels()) if images else None

        if not images or digest in seen:
            continue

        seen.add(digest)
        covers.append(images[0])

        if len(covers) == 4:
            break

    if len(covers) < 4:
        return covers[0] if covers else None

    half = size // 2
    mosaic = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 2 * half, 2 * half)
    mosaic.fill(0x000000ff)

    for index, cover in enumerate(covers):
        side = min(cover.get_width(), cover.get_height())
        square = cover.new_subpixbuf((cover.get_width() - side) // 2, (cover.get_height() - side) // 2, side, side)
        row, column = divmod(index, 2)
        square.composite(mosaic, column * half, row * half, half, half, column * half, row * half, half / side,
                         half / side, GdkPixbuf.InterpType.BILINEAR, 255)

    return mosaic


def _read_image(file_path, size):

    try:
        with open(encode_path(file_path), "rb") as file_handle:
            return _load_image(file_handle.read(MAX_COVER_BYTES), size)

    except OSError:
        return None


def _load_image(data, size):

    if not is_safe_cover(data):
        return None

    try:
        loader = GdkPixbuf.PixbufLoader()
        loader.connect("size-prepared", _on_size_prepared, size)
        loader.write(data)
        loader.close()
        return loader.get_pixbuf()

    except GLib.Error:
        return None


def _on_size_prepared(loader, width, height, size):

    scale = size / max(1, min(width, height))

    if scale < 1:
        loader.set_size(max(1, round(width * scale)), max(1, round(height * scale)))


class CoverLoader:
    """The covers of the albums, read one by one in a thread as they come into sight.

    They are kept to go back to them without waiting, but only while you move: after a minute, those that aren't on
    the screen take up memory for nothing. What shows has its own hold of its image, and stays."""

    loaders = WeakSet()  # all there are, so that a cover that is added shows everywhere
    _quiet_timer_id = None

    def __init__(self, max_covers=None, size=COVER_SIZE):
        """max_covers: how many are remembered, where each song has one. The oldest are read again. size: the pixels
        of their shorter side, at most: a smaller image stays as it is."""

        self.loaders.add(self)
        self.max_covers = max_covers
        self.size = size
        self._covers = {}    # album key: (texture,) or None
        self._digests = {}   # album key: the same for the same image
        self._waiting = deque()
        self._callbacks = {}
        self._thread = None
        self._last_time = 0

    def get(self, key, album, callback):
        """callback((texture,) or None), at once if the cover is known."""

        self._last_time = time.monotonic()

        if key in self._covers:
            callback(self._covers[key])
            return

        callbacks = self._callbacks.setdefault(key, [])
        callbacks.append(callback)

        if len(callbacks) > 1:
            return

        self._waiting.append((key, album))

        if self._thread is None:
            self._thread = threading.Thread(target=self._read_waiting, name="DigsikahCovers", daemon=True)
            self._thread.start()

    def forget_missing(self):
        """The albums that had no cover are looked at again."""

        for key in [key for key, textures in self._covers.items() if textures is None]:
            del self._covers[key]
            del self._digests[key]

    def forget(self, key):
        """It has another one."""
        self._covers.pop(key, None)
        self._digests.pop(key, None)

    @classmethod
    def _watch(cls):
        """Until all of them are quiet: with nothing to forget, nothing wakes the program up."""

        if CoverLoader._quiet_timer_id is None:
            CoverLoader._quiet_timer_id = GLib.timeout_add_seconds(QUIET_TIME, cls._forget_quiet)

    @classmethod
    def _forget_quiet(cls):

        latest_time = time.monotonic() - QUIET_TIME
        is_any_left = False

        for loader in cls.loaders:
            if loader._last_time > latest_time or loader._waiting:
                is_any_left = is_any_left or loader._has_many()
            else:
                loader.forget_old()

        if is_any_left:
            return GLib.SOURCE_CONTINUE

        CoverLoader._quiet_timer_id = None
        return GLib.SOURCE_REMOVE

    def _has_many(self):
        return len(self._covers) > MAX_QUIET_COVERS

    def forget_old(self):
        """All but the newest. Their digests are kept, to know which ones are the same, and those without a cover."""

        keys = [key for key, textures in self._covers.items() if textures is not None]

        for key in keys[:-MAX_QUIET_COVERS]:
            del self._covers[key]

    def is_same_cover(self, key, other_key):
        """Whether two known covers are the same image, as those of the songs of an album."""
        return self._digests.get(key) == self._digests.get(other_key)

    def _read_waiting(self):

        while self._waiting:
            key, album = self._waiting.popleft()
            images = _read_cover(album, self.size)
            call_from_thread(self._on_read, key, images, hash(images[0].get_pixels()) if images else None)

        call_from_thread(self._on_finished)

    def _on_read(self, key, images, digest):

        while self.max_covers is not None and len(self._covers) >= self.max_covers:
            oldest_key = next(iter(self._covers))
            del self._covers[oldest_key]
            self._digests.pop(oldest_key, None)

        self._digests[key] = digest
        self._covers[key] = tuple(Gdk.Texture.new_for_pixbuf(image) for image in images) if images else None

        if self._has_many():
            self._watch()

        for callback in self._callbacks.pop(key, ()):
            callback(self._covers[key])

    def _on_finished(self):

        self._thread = None

        if self._waiting:
            # Asked for while the thread was ending
            self._thread = threading.Thread(target=self._read_waiting, name="DigsikahCovers", daemon=True)
            self._thread.start()


def forget_missing_covers():

    for loader in CoverLoader.loaders:
        loader.forget_missing()
