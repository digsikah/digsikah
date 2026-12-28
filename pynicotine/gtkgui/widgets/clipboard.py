# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2021-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk

from pynicotine.gtkgui.application import GTK_API_VERSION


# Clipboard #


if GTK_API_VERSION >= 4:
    _clipboard = Gdk.Display.get_default().get_clipboard()
else:
    _clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)


_copy_listeners = []


def add_copy_listener(callback):
    """Told after each copy, to say Copied."""
    _copy_listeners.append(callback)


def _notify_copied(notify):

    if not notify:
        return

    for callback in _copy_listeners:
        callback()


def copy_text(text, notify=True):

    if GTK_API_VERSION >= 4:
        _clipboard.set(text)
    else:
        _clipboard.set_text(text, -1)

    _notify_copied(notify)


def copy_image(image_data, notify=True):

    if GTK_API_VERSION >= 4:
        _clipboard.set(GObject.Value(Gdk.Texture, image_data))
    else:
        _clipboard.set_image(image_data)

    _notify_copied(notify)


def copy_svg(svg):
    _clipboard.set_content(Gdk.ContentProvider.new_for_bytes("image/svg+xml", svg.serialize()))


def read_image(callback):
    """callback(image): the bytes of the picture that was copied, as PNG, or None if it's something else."""

    def on_read(clipboard, result):

        try:
            texture = clipboard.read_texture_finish(result)
        except GLib.Error:
            texture = None

        callback(texture.save_to_png_bytes().get_data() if texture is not None else None)

    _clipboard.read_texture_async(None, on_read)


def watch_images(callback):
    """callback(image), as from read_image(), each time that a picture is copied in another program. Returns what to
    call to stop."""

    def on_image(image):
        if handler_ids and image:
            callback(image)

    def on_changed(clipboard):
        if not clipboard.is_local() and clipboard.get_formats().contain_gtype(Gdk.Texture):
            read_image(on_image)

    def stop():
        if handler_ids:
            _clipboard.disconnect(handler_ids.pop())

    handler_ids = [_clipboard.connect("changed", on_changed)]
    return stop
