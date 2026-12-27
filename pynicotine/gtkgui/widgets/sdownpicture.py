# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your picture in a circle, wherever you show: the account button, its menu and your messages. Without a picture the
frame is hidden, and the initial under it shows."""

import os
import weakref

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.widgets.theme import add_css_class

_TEXTURES = {}  # by file, date and pixels: a conversation shows the same one in many messages
_FRAMES = weakref.WeakSet()  # the ones in messages, to follow a change of picture


def round_picture(size):

    frame = Gtk.Box(overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                    visible=False, can_target=False)
    frame.set_size_request(size, size)
    add_css_class(frame, "sd-me-picture")
    # Not a Gtk.Picture: its height depends on its width, and beside one a message of two lines was measured as one
    picture = Gtk.Image(pixel_size=size)
    frame.append(picture)
    frame.sd_picture = picture
    return frame


def own_message_picture(size):
    """A frame with your picture that changes with it."""

    frame = round_picture(size)
    show_own_picture(frame)
    frame.connect("notify::scale-factor", lambda frame, *_args: show_own_picture(frame))
    _FRAMES.add(frame)
    return frame


def refresh_own_pictures():
    for frame in list(_FRAMES):
        show_own_picture(frame)


def show_own_picture(frame):

    picture_path = config.sections["userinfo"]["pic"]
    picture_path = os.path.expandvars(picture_path) if picture_path else ""
    texture = None

    if picture_path and os.path.isfile(picture_path):
        width, _height = frame.get_size_request()
        texture = _get_texture(picture_path, max(1, width * max(1, frame.get_scale_factor())))

    if frame.sd_picture.get_paintable() is not texture:
        frame.sd_picture.set_from_paintable(texture)

    frame.set_visible(texture is not None)


def _get_texture(picture_path, pixels):
    """The 512 px copy, shrunk once with the best filter (HYPER averages every pixel) to the exact pixels the
    circle takes on screen (its size × the screen's scale). Left to GTK, 512 → 22 px would be redrawn at every
    frame with a plain linear filter, which skips pixels: grainy, with jagged edges."""

    try:
        key = (picture_path, os.stat(picture_path).st_mtime_ns, pixels)
    except OSError:
        return None

    if key in _TEXTURES:
        return _TEXTURES[key]

    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(picture_path)
        pixbuf = pixbuf.apply_embedded_orientation() or pixbuf
        side = min(pixbuf.get_width(), pixbuf.get_height())
        pixbuf = pixbuf.new_subpixbuf((pixbuf.get_width() - side) // 2, (pixbuf.get_height() - side) // 2, side, side)

        if side > pixels:
            pixbuf = pixbuf.scale_simple(pixels, pixels, GdkPixbuf.InterpType.HYPER)

        texture = Gdk.Texture.new_for_pixbuf(pixbuf)

    except GLib.Error:
        texture = None

    for old_key in [old_key for old_key in _TEXTURES if old_key[:2] != key[:2]]:
        del _TEXTURES[old_key]  # another picture, or the same file before a change

    _TEXTURES[key] = texture
    return texture
