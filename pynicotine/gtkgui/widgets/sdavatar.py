# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A person in the Chat, like the round PersonPicture of Windows 11: their picture if they've sent one or, if not,
their initial on a soft colour that is always the same for the same name, and a dot with their status at the bottom
right. Someone you banned is grey, with a grey ⊘ in the place of the dot: whether they're connected no longer
matters."""

import weakref
import zlib

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdfade import fade_in
from pynicotine.gtkgui.widgets.sdownpicture import round_picture
from pynicotine.gtkgui.widgets.sdpersonpicture import get_small_texture
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.slskmessages import UserStatus

NUM_COLOURS = 12  # With 6, names side by side often shared one
SIZES = {"small": 32, "normal": 40, "large": 72}  # px, as in the CSS
STATUS_CLASSES = {
    UserStatus.ONLINE: "sd-online",
    UserStatus.AWAY: "sd-absent",
    UserStatus.OFFLINE: "sd-offline"
}

_AVATARS = weakref.WeakSet()  # to follow a ban or a new picture wherever the person shows


def get_initial(username):
    """The letter on a picture with no photo: the first letter or digit of the name, so a name in quotes shows its
    first letter and not a quote mark."""

    for character in username or "":
        if character.isalnum():
            return character.upper()

    return (username or "?")[:1].upper()


def get_colour_index(username):
    """The same colour for the same name, in every list and on every computer."""
    return zlib.crc32(username.lower().encode("utf-8", "replace")) % NUM_COLOURS


def refresh_bans(username):
    """Someone was banned, or their ban was removed: every picture of them says it at once."""

    for avatar in list(_AVATARS):
        if avatar.username == username:
            avatar.refresh_ban()


def refresh_picture(username):
    """Their picture has come, or they've changed it."""

    for avatar in list(_AVATARS):
        if avatar.username == username:
            avatar.refresh_picture(is_new=True)


class PersonAvatar:

    def __init__(self, username, size="normal", status=None, shows_ban=True, shows_picture=True):
        """shows_ban: False in the list of banned users, where every picture would be grey. shows_picture: False where
        the page puts it itself."""

        self.widget = Gtk.Overlay(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        add_css_class(self.widget, "sd-person-avatar-box")

        self.label = Gtk.Label(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        add_css_class(self.label, "sd-person-avatar")
        add_css_class(self.label, f"sd-person-avatar-{size}")
        self.widget.set_child(self.label)

        self.picture = None  # made when there's one to show: most people have none
        self.picture_size = SIZES[size]
        self.shows_picture = shows_picture

        self.dot = Gtk.Box(halign=Gtk.Align.END, valign=Gtk.Align.END, visible=False, can_target=False)
        add_css_class(self.dot, "sd-person-avatar-dot")
        self.widget.add_overlay(self.dot)

        self.ban_icon = Gtk.Image(icon_name="sd-prohibited-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.END,
                                  visible=False, can_target=False)
        add_css_class(self.ban_icon, "sd-person-avatar-ban")
        self.widget.add_overlay(self.ban_icon)

        self.username = None
        self.status = None
        self.shows_ban = shows_ban
        self.is_banned = False
        # Many places keep only the widget: this keeps the rest for as long as it lives
        self.widget.sd_avatar = self
        _AVATARS.add(self)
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
        self.refresh_picture()
        self.refresh_ban()

    def refresh_picture(self, *_args, is_new=False):
        """is_new: it has just come, so it appears little by little over the initial."""

        if not self.shows_picture:
            return

        texture = None

        if self.username:
            size = round(self.picture_size * get_ui_scale())
            texture = get_small_texture(self.username, size * max(1, self.widget.get_scale_factor()))

        if self.picture is None:
            if texture is None:
                return

            self.picture = round_picture(self.picture_size)
            self.widget.add_overlay(self.picture)
            self.widget.connect("notify::scale-factor", self.refresh_picture)

            # Under the dot and the ⊘
            for badge in (self.dot, self.ban_icon):
                self.widget.remove_overlay(badge)
                self.widget.add_overlay(badge)

        self.picture.sd_picture.set_from_paintable(texture)
        self.picture.set_visible(texture is not None)

        if (is_new and texture is not None and self.widget.get_mapped()
                and fade_in(self.picture, ("avatar", id(self), id(texture)), on_end=self._hide_initial)):
            return

        self._hide_initial()

    def _hide_initial(self):
        # Nothing of it shows around the edge of the picture
        self.label.set_opacity(0 if self.picture.get_visible() else 1)

    def refresh_ban(self):

        from pynicotine.gtkgui.sdusers import get_ban_tooltip  # pylint: disable=import-outside-toplevel

        text = get_ban_tooltip(self.username) if self.shows_ban else None
        was_banned = self.is_banned
        self.is_banned = text is not None
        self.ban_icon.set_visible(self.is_banned)
        self.dot.set_visible(self.status is not None and not self.is_banned)

        if self.is_banned:
            add_css_class(self.widget, "sd-banned")
            self.widget.set_tooltip_text(text)

        elif was_banned:
            remove_css_class(self.widget, "sd-banned")
            self.widget.set_tooltip_text(None)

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
        self.dot.set_visible(not self.is_banned)
