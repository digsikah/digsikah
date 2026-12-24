# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What Statistics and your profile show, ready to be painted: the history with the tags of its files, the covers of
the albums, and how each thing is written."""

import os
import sqlite3
import threading

from collections import deque
from datetime import date

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.sdcovers import IMAGE_EXTENSIONS
from pynicotine.sddb import DatabaseError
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


def format_users(num_users):
    return ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}


def format_artists(num_artists):
    return ngettext("%(num)s artist", "%(num)s artists", num_artists) % {"num": humanize(num_artists)}


def format_days(num_days):
    return ngettext("%(num)s day", "%(num)s days", num_days) % {"num": humanize(num_days)}


def get_month_name(month):
    """The short name of a month, from 0."""
    return (_("Jan"), _("Feb"), _("Mar"), _("Apr"), _("May"), _("Jun"), _("Jul"), _("Aug"), _("Sep"), _("Oct"),
            _("Nov"), _("Dec"))[month]


def get_weekday_name(weekday):
    return (_("Monday"), _("Tuesday"), _("Wednesday"), _("Thursday"), _("Friday"), _("Saturday"),
            _("Sunday"))[weekday]


def get_short_weekday_name(weekday):
    return (_("Mon"), _("Tue"), _("Wed"), _("Thu"), _("Fri"), _("Sat"), _("Sun"))[weekday]


def format_day(day):
    """"Thursday, 24 Dec"."""

    moment = date.fromordinal(day)
    return _("%(weekday)s, %(day)s %(month)s") % {
        "weekday": get_weekday_name(moment.weekday()), "day": moment.day, "month": get_month_name(moment.month - 1)}


def format_month(month):
    return f"{get_month_name(month % 12)} {month // 12}"


def format_days_ago(day, today):
    """"today", "yesterday", "3 days ago", "12 Dec", or "Dec 2025" in another year."""

    if day >= today:
        return _("today").lower()  # inside a sentence elsewhere, a value by itself in some languages

    if day == today - 1:
        return _("yesterday").lower()

    if today - day < 7:
        return _("%s days ago") % (today - day)

    moment = date.fromordinal(day)

    if moment.year != date.fromordinal(today).year:
        return format_month(moment.year * 12 + moment.month - 1)

    return f"{moment.day} {get_month_name(moment.month - 1)}"


def get_short_decade(decade):
    """90, 2000: how it's said in most languages. Before 1900, whole."""
    return decade % 100 if 1900 < decade < 2000 else decade


def format_decade(decade):
    return _("%(decade)ss") % {"decade": get_short_decade(decade)}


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

    def __init__(self, on_change):
        """on_change(): more tags were read."""

        self.on_change = on_change
        self.first_day = None      # when the history begins
        self.tags = {}
        self._modified_at = {}
        self._rows = {}
        self._statistics = {}
        self._thread = None
        self._has_checked = False  # that no file changed since its tags were kept: once each time the program starts
        self._notify_id = None

    def load(self):
        """The history as it is now. Called when a page is opened."""

        database = get_database()
        self._statistics = {}

        if database is None:
            self._rows = {"up": [], "down": []}
            self.first_day = None
            return

        if not self._modified_at:
            for local_path, (tags, modified_at) in database.get_file_tags().items():
                self.tags[local_path] = tags
                self._modified_at[local_path] = modified_at

        self._rows = {direction: database.get_history(direction) for direction in ("up", "down")}
        first_time = database.get_first_transfer_time()
        self.first_day = date.fromtimestamp(first_time) if first_time else None
        self._read_tags(database)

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

        if direction not in self._statistics:
            self._statistics[direction] = Statistics(self._rows.get(direction, []), self.tags, get_user_country)

        return self._statistics[direction]

    def get_period(self, period_id):
        return Period(period_id, date.today(), self.first_day)

    def is_reading(self, direction, period):
        """The tags of some song of the period aren't known yet."""

        return self._thread is not None and any(
            row["result"] == "done" and row["local_path"] and row["local_path"] not in self.tags
            and is_audio_file(row["local_path"]) for row in self.get_rows(direction, period))

    def _read_tags(self, database):

        if self._thread is not None:
            return

        paths = {}

        for row in sorted(self._rows["up"] + self._rows["down"], key=lambda row: -(row["finished_at"] or 0)):
            if row["result"] == "done" and row["local_path"] and is_audio_file(row["local_path"]):
                paths[row["local_path"]] = self._modified_at.get(row["local_path"])

        if self._has_checked:
            paths = {local_path: None for local_path in paths if local_path not in self.tags}

        if not paths:
            return

        self._has_checked = True
        self._thread = threading.Thread(target=self._read_in_thread, args=(database, paths), name="DigsikahTags",
                                        daemon=True)
        self._thread.start()

    def _read_in_thread(self, database, paths):

        local_paths = list(paths)

        for start in range(0, len(local_paths), self.BATCH_SIZE):
            batch = local_paths[start:start + self.BATCH_SIZE]

            try:
                found = update_file_tags(database, {local_path: paths[local_path] for local_path in batch})

            except (sqlite3.Error, DatabaseError):
                # Closed while quitting
                break

            GLib.idle_add(self._on_batch_read, batch, found)

        GLib.idle_add(self._on_all_read)

    def _on_batch_read(self, batch, found):

        num_known = len(self.tags)
        self.tags.update(found)

        for local_path in batch:
            # Not there any more, and never read: nothing is known about it
            self.tags.setdefault(local_path, NO_TAGS)

        if (found or len(self.tags) != num_known) and self._notify_id is None:
            self._notify_id = GLib.timeout_add(self.NOTIFY_INTERVAL, self._notify)

        return GLib.SOURCE_REMOVE

    def _on_all_read(self):

        self._thread = None

        if self._notify_id is not None:
            GLib.source_remove(self._notify_id)
            self._notify()

        return GLib.SOURCE_REMOVE

    def _notify(self):

        self._notify_id = None
        self._statistics = {}
        self.on_change()
        return GLib.SOURCE_REMOVE


# Covers #

COVER_SIZE = 320
COVER_NAMES = ("cover", "folder", "front", "album")
MAX_COVER_BYTES = 30 * 1024 * 1024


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


def _read_cover(album):
    """The cover of an album from your disk, never from the internet: the image of its folder, or the one inside the
    song. As (sharp, blurred) images, or None."""

    pixbuf = None

    for folder_path in album.folder_paths[:3]:
        file_path = find_cover_file(folder_path)

        if file_path is None:
            continue

        try:
            with open(encode_path(file_path), "rb") as file_handle:
                pixbuf = _load_image(file_handle.read(MAX_COVER_BYTES))

        except OSError:
            continue

        if pixbuf is not None:
            break

    if pixbuf is None:
        from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

        try:
            image = TinyTag.get(encode_path(album.file_path), tags=True, duration=False, image=True).images.any

        except Exception:  # pylint: disable=broad-except
            image = None

        if image is not None and image.data:
            pixbuf = _load_image(image.data)

    if pixbuf is None:
        return None

    # Down to a few pixels and up again: a soft blur that costs nothing to paint
    blurred = pixbuf.scale_simple(6, 6, GdkPixbuf.InterpType.BILINEAR).scale_simple(
        96, 96, GdkPixbuf.InterpType.BILINEAR)
    return pixbuf, blurred


def _load_image(data):

    try:
        loader = GdkPixbuf.PixbufLoader()
        loader.connect("size-prepared", _on_size_prepared)
        loader.write(data)
        loader.close()
        return loader.get_pixbuf()

    except GLib.Error:
        return None


def _on_size_prepared(loader, width, height):

    scale = COVER_SIZE / max(1, min(width, height))

    if scale < 1:
        loader.set_size(max(1, round(width * scale)), max(1, round(height * scale)))


class CoverLoader:
    """The covers of the albums, read one by one in a thread as they come into sight."""

    def __init__(self):

        self._covers = {}    # album key: (texture, blurred texture) or None
        self._waiting = deque()
        self._callbacks = {}
        self._thread = None

    def get(self, key, album, callback):
        """callback((texture, blurred) or None), at once if the cover is known."""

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

    def _read_waiting(self):

        while self._waiting:
            key, album = self._waiting.popleft()
            GLib.idle_add(self._on_read, key, _read_cover(album))

        GLib.idle_add(self._on_finished)

    def _on_read(self, key, images):

        self._covers[key] = tuple(Gdk.Texture.new_for_pixbuf(image) for image in images) if images else None

        for callback in self._callbacks.pop(key, ()):
            callback(self._covers[key])

        return GLib.SOURCE_REMOVE

    def _on_finished(self):

        self._thread = None

        if self._waiting:
            # Asked for while the thread was ending
            self._thread = threading.Thread(target=self._read_waiting, name="DigsikahCovers", daemon=True)
            self._thread.start()

        return GLib.SOURCE_REMOVE
