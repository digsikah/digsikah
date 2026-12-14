# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-FileCopyrightText: 2021-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Gdk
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
    """Souldigger (D-450): told after each copy, to say «Copied»."""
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
