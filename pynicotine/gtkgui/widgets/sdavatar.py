# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-520: a person in the Chat, as the round PersonPicture of Windows 11: their initial on a soft colour that
is always the same for the same name, and a dot with their status at the bottom right."""

import zlib

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.slskmessages import UserStatus

NUM_COLOURS = 12  # D-562: with 6, names side by side often shared one
STATUS_CLASSES = {
    UserStatus.ONLINE: "sd-online",
    UserStatus.AWAY: "sd-absent",
    UserStatus.OFFLINE: "sd-offline"
}


def get_initial(username):
    """The letter on a picture with no photo: the first letter or digit of the name, so «"seb512"» shows «S»
    and not a quote mark (PC test of e0f5d4a)."""

    for character in username or "":
        if character.isalnum():
            return character.upper()

    return (username or "?")[:1].upper()


def get_colour_index(username):
    """The same colour for the same name, in every list and on every computer."""
    return zlib.crc32(username.lower().encode("utf-8", "replace")) % NUM_COLOURS


class PersonAvatar:

    def __init__(self, username, size="normal", status=None):

        self.widget = Gtk.Overlay(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        add_css_class(self.widget, "sd-person-avatar-box")

        self.label = Gtk.Label(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        add_css_class(self.label, "sd-person-avatar")
        add_css_class(self.label, f"sd-person-avatar-{size}")
        self.widget.set_child(self.label)

        self.dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END, visible=False, can_target=False)
        add_css_class(self.dot, "sd-person-avatar-dot")
        self.widget.add_overlay(self.dot)

        self.username = None
        self.status = None
        self.set_username(username)
        self.set_status(status)

    def set_username(self, username):

        if username == self.username:
            return

        if self.username is not None:
            remove_css_class(self.label, f"sd-person-colour-{get_colour_index(self.username)}")

        self.username = username
        self.label.set_text(get_initial(username))
        add_css_class(self.label, f"sd-person-colour-{get_colour_index(username)}")

    def set_status(self, status):
        """None hides the dot (a person whose status doesn't matter there)."""

        if status == self.status:
            return

        for css_class in STATUS_CLASSES.values():
            remove_css_class(self.dot, css_class)

        self.status = status

        if status is None:
            self.dot.set_visible(False)
            return

        add_css_class(self.dot, STATUS_CLASSES.get(status, "sd-offline"))
        self.dot.set_visible(True)
