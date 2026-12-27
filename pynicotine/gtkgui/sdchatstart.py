# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The beginning of a conversation: that it begins there, and the last album one had from the other, if any."""

import os

from types import SimpleNamespace

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdtitles import split_album_folder

COVER_SIZE = 48


class ChatStart:

    covers = CoverLoader(max_covers=100)

    def __init__(self, username):

        self.username = username
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=16, margin_bottom=8)

        # Without their picture, which is in the profile beside
        title = Gtk.Label(label=_("This is the beginning of your conversation with %s") % username, xalign=0,
                          wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        add_css_class(title, "sd-subtitle")
        self.widget.append(title)

        # The same card as the folders and the transfers between the messages
        self.card = Gtk.Box(spacing=12, halign=Gtk.Align.START, visible=False)
        add_css_class(self.card, "sd-bubble-transfer")
        self.cover = Cover(COVER_SIZE)
        self.cover.set_valign(Gtk.Align.CENTER)
        self.card.append(self.cover)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        self.album_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=48)
        add_css_class(self.album_label, "sd-bubble-transfer-title")
        texts.append(self.album_label)
        self.last_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=60)
        add_css_class(self.last_label, "sd-bubble-transfer-subtitle")
        texts.append(self.last_label)
        self.card.append(texts)
        self.widget.append(self.card)

        # It changes while the conversation is closed
        self.widget.connect("map", lambda *_args: self.refresh())
        self.widget.sd_start = self

    def refresh(self):

        from pynicotine.gtkgui.sdcommon import get_database  # pylint: disable=import-outside-toplevel

        database = get_database()

        if database is None:
            return

        # How many files each has from the other is in the profile beside. This is something to talk about
        last = next((row for row in database.get_transfers(username=self.username, limit=100)
                     if row["result"] == "done"), None)
        folder_path = last["virtual_path"].rpartition("\\")[0] if last is not None else ""

        if not folder_path:
            self.card.set_visible(False)
            return

        artist, album, _disc = split_album_folder(folder_path)
        text = (_("The last thing you downloaded from them") if last["direction"] == "down"
                else _("The last thing they downloaded from you"))
        self.album_label.set_text(album)
        self.last_label.set_text(" · ".join(part for part in (artist, text) if part))
        self.card.set_visible(True)
        local_path = last["local_path"]

        if local_path:
            self.cover.show_album(local_path, SimpleNamespace(
                cover_kind="album", folder_paths=[os.path.dirname(local_path)], file_path=local_path), self.covers)
        else:
            self.cover.clear()
