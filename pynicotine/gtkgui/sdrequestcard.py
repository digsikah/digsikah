# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What someone asks you for, in the pane of Shared folders: the cover, the record and its artist. A click opens it in
the list beside it, with the request still there to answer it."""

import os
import threading

from collections import deque

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdcollectionitems import VARIOUS
from pynicotine.sdquality import get_shared_file
from pynicotine.sdrequested import read_requested_item
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdtastes import is_compilations_name
from pynicotine.utils import human_size
from pynicotine.utils import humanize

COVER_SIZE = 48
MAX_QUALITY_SONGS = 500
MAX_COVERS = 100
COMPILATIONS_ICON = "sd-fl-stack-symbolic"  # of a folder of them: with no artist, it has no picture to show
LARGE_COMPILATIONS_ICON = "sd-cover-compilations-symbolic"


class BackgroundReader:
    """Reads files in a thread, and remembers what it read until your folders are scanned again."""

    def __init__(self, read):
        """read(path, *args) runs in the thread."""

        self._read = read
        self._items = {}
        self._callbacks = {}
        self._asked = {}      # {path: how many times everything had been forgotten when it was last asked for}
        self._num_forgotten = 0
        self._waiting = deque()
        self._thread = None

    def forget(self):
        self._items.clear()
        self._num_forgotten += 1

    def get(self, path, *args, callback):
        """callback(item), at once if it's known."""

        if path in self._items:
            callback(self._items[path])
            return

        callbacks = self._callbacks.setdefault(path, [])
        callbacks.append(callback)

        if self._asked.get(path) == self._num_forgotten:
            return

        # The first time, or it was asked for before a scan and what is being read may not be true any more
        self._asked[path] = self._num_forgotten
        self._waiting.append((path, args, self._num_forgotten))
        self._start()

    def _start(self):

        if self._thread is None:
            self._thread = threading.Thread(target=self._read_waiting, name="DigsikahRequested", daemon=True)
            self._thread.start()

    def _read_waiting(self):

        while self._waiting:
            path, args, num_forgotten = self._waiting.popleft()
            idle_add(self._on_read, path, self._read(path, *args), num_forgotten)

        idle_add(self._on_finished)

    def _on_read(self, path, item, num_forgotten):

        if self._asked.get(path) != num_forgotten:
            # It's being read again
            return GLib.SOURCE_REMOVE

        del self._asked[path]

        if num_forgotten == self._num_forgotten:
            self._items[path] = item

        for callback in self._callbacks.pop(path, ()):
            callback(item)

        return GLib.SOURCE_REMOVE

    def _on_finished(self):

        self._thread = None

        if self._waiting:
            # Asked for while the thread was ending
            self._start()

        return GLib.SOURCE_REMOVE


class RequestedItems(BackgroundReader):
    """What each request asks for, and its covers."""

    def __init__(self):
        super().__init__(read_requested_item)
        self.covers = CoverLoader(MAX_COVERS)

    def forget(self):
        super().forget()
        self.covers = CoverLoader(MAX_COVERS)


def get_artist_text(item, with_year=True):
    """"Pulp · 1995", "V.A. · 1996", "5 folders"; "" when nothing is known."""

    parts = []

    if item.artist is not None and not item.artist:
        parts.append(VARIOUS)

    elif item.artist and item.artist.casefold() != item.title.casefold():
        parts.append(item.artist)

    if item.num_albums > 1:
        parts.append(ngettext("%(num)s folder", "%(num)s folders", item.num_albums) % {
            "num": humanize(item.num_albums)})

    elif item.year and with_year:
        parts.append(str(item.year))

    return " · ".join(parts)


def get_full_title(item):
    """"Pulp — Different Class", "V.A. — Disco 2001"."""

    if item.artist is not None and not item.artist:
        return f"{VARIOUS} — {item.title}"

    return item.full_title


def get_facts(item):
    """(contents, quality) of what's asked for, as the songs of a record in Discover: "11 songs · 47 min"."""

    songs = []

    if core.shares is not None:
        for file_path in item.song_paths[:MAX_QUALITY_SONGS]:
            shared_file = get_shared_file(core.shares.share_dbs, file_path)

            if shared_file is not None:
                songs.append(shared_file)

    contents = []

    if item.song_paths:
        contents.append(ngettext("%s song", "%s songs", len(item.song_paths)) % humanize(len(item.song_paths)))
    else:
        contents.append(
            ngettext("%(num)s file", "%(num)s files", item.num_files) % {"num": humanize(item.num_files)})

    lengths = [attributes.length for _virtual_path, attributes in songs if attributes.length]
    num_minutes = round(sum(lengths) / 60)

    if num_minutes and len(lengths) == len(item.song_paths):  # part of them would say less than there is
        contents.append(_("%s min") % humanize(num_minutes))

    return " · ".join(contents), format_album_quality(get_album_quality(songs)) if songs else ""


class RequestedCard(Gtk.Button):
    """The cover, the name and whose it is. With is_short, for several things: how much there is goes there too."""

    __gtype_name__ = "SdRequestedCard"

    def __init__(self, name, covers, is_short=False):

        super().__init__(hexpand=True)
        self.covers = covers
        self.is_short = is_short
        self.cover = Cover(COVER_SIZE)
        self.cover.set_valign(Gtk.Align.CENTER)
        self.title = new_label(name, css_classes=("sd-body-strong",))
        self.artist = new_label(css_classes=("sd-t2", "sd-small"))
        self.artist.set_visible(False)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(self.title)
        texts.append(self.artist)

        content = Gtk.Box(spacing=12)
        content.append(self.cover)
        content.append(texts)
        self.chevron = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        content.append(self.chevron)
        self.set_child(content)
        add_css_class(self, "sd-requested-card")
        sdkeyboard.set_name(self, name)

    def show_item(self, path, item, is_shared):

        details = get_artist_text(item, with_year=not self.is_short)  # with the switch beside it there's less room

        if not is_shared or not item.exists:
            self.set_sensitive(False)
            self.chevron.set_visible(False)
            details = _("You don't share it now")

        elif self.is_short:
            details = " · ".join(text for text in (details, human_size(item.size)) if text)

        self.title.set_text(item.title)
        self.artist.set_text(details)
        self.artist.set_visible(bool(details))
        full_details = details

        if details.startswith(VARIOUS):
            full_details = details.replace(VARIOUS, _("Various artists"), 1)

        self.artist.set_tooltip_text(full_details if full_details != details else None)
        sdkeyboard.set_name(self, ", ".join(text for text in (item.title, full_details) if text))

        if item.is_folder and item.title == os.path.basename(path) and is_compilations_name(item.title):
            # Where the compilations are, not one of them
            self.cover.set_icon_name(COMPILATIONS_ICON)

        elif item.file_path:
            self.cover.show_album(path, item, self.covers)

        elif not item.is_folder:
            self.cover.set_icon_name("sd-document-symbolic")

        else:
            self.cover.set_icon_name("sd-folder-symbolic")
