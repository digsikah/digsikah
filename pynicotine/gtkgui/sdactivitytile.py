# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What each notice of the bell and of its page starts with: the cover of the album that arrived, or the icon of the
kind of notice, with the dot of the ones you haven't read on its corner."""

import os

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import LooseSong
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdquality import unpack_quality


LOCK_KINDS = {"request", "locked_download", "access_granted"}
ERROR_KINDS = {"disk", "backup", "data"}
ROW_PADDING = 12             # .sd-activity-item and .sd-activity-page-row


class ActivityTiles:

    def __init__(self, size, icons):

        self.size = size
        self.icons = icons
        self.albums = {}        # folder: (username, what its quality is read from, one of its songs)
        self.covers = CoverLoader(size=size * 2)

    def read_albums(self):
        """Who each folder came from and in what quality. Only the history knows it, not the notice."""

        self.albums = {}

        if core.activity is None or core.activity.db is None:
            return

        for row in core.activity.db.get_recent_download_paths():
            folder_path = os.path.dirname(row["local_path"])
            username, files, song_path = self.albums.get(folder_path, (row["username"], [], row["local_path"]))
            files.append((os.path.basename(row["local_path"]), unpack_quality(row["quality"])))
            # From several people: nobody in particular
            self.albums[folder_path] = (username if username == row["username"] else None, files, song_path)

    def get_album(self, item):
        return self.albums.get(item["data"].get("path", "").rstrip("\\/"), (None, (), ""))

    def create(self, item):
        """Returns (tile, its dot)."""

        if item["kind"] == "done":
            tile = self._create_cover(item)
        else:
            tile = Gtk.CenterBox(valign=Gtk.Align.CENTER)
            add_css_class(tile, "sd-activity-tile")
            tile.set_size_request(self.size, self.size)
            icon = Gtk.Image(icon_name=self.icons.get(item["kind"], "sd-info-symbolic"))
            add_css_class(icon, "sd-t2")

            if item["kind"] in LOCK_KINDS:
                add_css_class(icon, "sd-activity-lock")

            tile.set_center_widget(icon)

        dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.START)
        # Beside a sentence in several lines, level with the first one
        lead = Gtk.Overlay(child=tile, valign=Gtk.Align.START if item["kind"] in ERROR_KINDS else Gtk.Align.CENTER)
        lead.add_overlay(dot)
        return lead, dot

    def create_line(self):
        """Between two notices, from their text on."""

        line = Gtk.Separator(margin_start=ROW_PADDING + self.size + 12, margin_end=ROW_PADDING)
        add_css_class(line, "sd-activity-line")
        return line

    def _create_cover(self, item):

        cover = Cover(self.size)
        cover.set_valign(Gtk.Align.CENTER)
        folder_path = item["data"].get("path", "")

        if not item["data"].get("is_album"):
            cover.set_icon_name("sd-music-note-symbolic")

        if folder_path:
            _username, _files, song_path = self.get_album(item)
            cover.show_album(("activity", folder_path), LooseSong("", "", (folder_path,), song_path), self.covers)

        return cover
