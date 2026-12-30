# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The pictures other people sent in their profiles, made small when they come and kept on disk (sdpeoplepictures)."""

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib

from pynicotine import sdpeoplepictures
from pynicotine.config import config
from pynicotine.core import core

MAX_SIDE = 512  # px of the shortest side: the circle of a profile takes 128, up to 256 at 200 %
MAX_KEPT_BYTES = 150 * 1024  # under this, and no bigger than MAX_SIDE, it stays as it came
MAX_PICTURES = 40  # in memory; the others are read from disk
MAX_TEXTURES = 200  # 32 px each in the lists

_PICTURES = {}  # username: bytes, or None if they have none. The last one used is at the end
_TEXTURES = {}  # (username, pixels): texture, or None


def _get_followed_usernames():

    usernames = {row[0] for row in config.sections["server"].get("userlist", ()) if row}

    if core.buddies is not None:
        usernames.update(core.buddies.users)

    return usernames


def _keep_last(cache, key, value, max_items):

    cache.pop(key, None)
    cache[key] = value

    while len(cache) > max_items:
        del cache[next(iter(cache))]

    return value


def _load_pixbuf(data):

    loader = GdkPixbuf.PixbufLoader()

    try:
        loader.write(data)
    finally:
        loader.close()

    pixbuf = loader.get_pixbuf()
    return pixbuf.apply_embedded_orientation() or pixbuf


def make_small(data):
    """A photo straight from a camera takes megabytes, on disk and each time it's shown."""

    try:
        pixbuf = _load_pixbuf(data)
        side = min(pixbuf.get_width(), pixbuf.get_height())

        if side <= MAX_SIDE and len(data) <= MAX_KEPT_BYTES:
            return data

        scale = min(1, MAX_SIDE / side)
        pixbuf = pixbuf.scale_simple(max(1, round(pixbuf.get_width() * scale)),
                                     max(1, round(pixbuf.get_height() * scale)), GdkPixbuf.InterpType.HYPER)

        if pixbuf.get_has_alpha():
            _success, small_data = pixbuf.save_to_bufferv("png", [], [])
        else:
            _success, small_data = pixbuf.save_to_bufferv("jpeg", ["quality"], ["90"])

    except GLib.Error:
        # A format this computer can't read here (WebP): GTK may still show it
        return data

    return small_data if len(small_data) < len(data) else data


def keep_picture(username, data):
    """What came in their profile. None: they have no picture, or no longer have one."""

    from pynicotine.gtkgui.widgets.sdavatar import refresh_picture  # pylint: disable=import-outside-toplevel

    data = make_small(data) if data else None
    is_new = data != get_picture(username)
    _keep_last(_PICTURES, username, data, MAX_PICTURES)
    sdpeoplepictures.save(username, data)
    sdpeoplepictures.prune(_get_followed_usernames())

    if is_new:
        for key in [key for key in _TEXTURES if key[0] == username]:
            del _TEXTURES[key]

        refresh_picture(username)


def get_picture(username):
    """Their last picture as bytes, or None."""

    if username not in _PICTURES:
        _PICTURES[username] = sdpeoplepictures.load(username, is_followed=username in _get_followed_usernames())

    return _keep_last(_PICTURES, username, _PICTURES[username], MAX_PICTURES)


def get_small_texture(username, pixels):
    """Their picture as a square of these pixels, for the circles of the lists, or None."""

    key = (username, pixels)

    if key in _TEXTURES:
        return _keep_last(_TEXTURES, key, _TEXTURES[key], MAX_TEXTURES)

    data = get_picture(username)
    texture = None

    if data:
        try:
            pixbuf = _load_pixbuf(data)
            side = min(pixbuf.get_width(), pixbuf.get_height())
            pixbuf = pixbuf.new_subpixbuf(
                (pixbuf.get_width() - side) // 2, (pixbuf.get_height() - side) // 2, side, side)
            # The best filter, once, to the pixels of the screen (see sdownpicture)
            texture = Gdk.Texture.new_for_pixbuf(pixbuf.scale_simple(pixels, pixels, GdkPixbuf.InterpType.HYPER))

        except GLib.Error:
            pass

    return _keep_last(_TEXTURES, key, texture, MAX_TEXTURES)
