# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The beginning of a conversation: who it's with, and the last music one had from the other, if any."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdtitles import split_album_folder


class ChatStart:

    def __init__(self, username):

        self.username = username
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=16, margin_bottom=8)
        add_css_class(self.widget, "sd-chat-start")

        avatar = PersonAvatar(username, size="large")
        avatar.widget.set_halign(Gtk.Align.START)
        self.widget.append(avatar.widget)

        title = Gtk.Label(label=_("This is the beginning of your conversation with %s") % username, xalign=0,
                          wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, margin_top=12)
        add_css_class(title, "sd-subtitle")
        self.widget.append(title)

        self.last_label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                    visible=False, margin_top=4)
        add_css_class(self.last_label, "sd-t2")
        self.widget.append(self.last_label)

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

        if last is None:
            self.last_label.set_visible(False)
            return

        artist, album, _disc = split_album_folder(last["virtual_path"].rpartition("\\")[0])
        name = f"{artist} — {album}" if artist else album
        text = (_("The last thing you downloaded from them: %s") if last["direction"] == "down"
                else _("The last thing they downloaded from you: %s"))
        self.last_label.set_text(text % name)
        self.last_label.set_visible(bool(name))
