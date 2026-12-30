# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The top of a profile, yours or someone else's: a band made of the picture, very blurred, the picture over its edge
and the name beside. And the artists, as chips with their picture."""

import os

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdfilllines import fill_lines

PICTURE_SIZE = 112
NAME_WIDTH = 144         # with the dot after it, up to the margin of the card
BAND_COLUMNS = 40        # the band is kept this small: blurred, the screen makes it larger without a difference
BAND_ROWS = 11           # 320 × 85
BLUR_RADIUS = 3
BLUR_PASSES = 3          # three averages in a row look as a Gaussian blur
CHIP_GAP = 8             # of create_wrap_box(), in px of the screen

MAX_BANDS = 12           # yours and those of the last people you looked at, of 1 kB each

_bands = {}


def _blur_line(values):
    """Each value, the average of those around it."""

    last = len(values) - 1
    size = 2 * BLUR_RADIUS + 1
    return [sum(values[min(max(index + step, 0), last)] for step in range(-BLUR_RADIUS, BLUR_RADIUS + 1)) / size
            for index in range(last + 1)]


def _blur(rows):
    """rows: a channel of the picture, as lists of numbers."""

    for _number in range(BLUR_PASSES):
        rows = [_blur_line(row) for row in rows]
        rows = [list(row) for row in zip(*(_blur_line(list(column)) for column in zip(*rows)))]

    return rows


def _create_band_texture(source):

    if isinstance(source, bytes):
        stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(source))
        pixbuf = GdkPixbuf.Pixbuf.new_from_stream_at_scale(stream, BAND_COLUMNS, -1, True, None)
    else:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(source, BAND_COLUMNS, -1, True)

    if pixbuf.get_height() < BAND_ROWS:
        # Very wide: stretched, which isn't noticed once it's blurred
        pixbuf = pixbuf.scale_simple(BAND_COLUMNS, BAND_ROWS, GdkPixbuf.InterpType.BILINEAR)

    pixels, stride, channels = pixbuf.get_pixels(), pixbuf.get_rowstride(), pixbuf.get_n_channels()
    first_row = (pixbuf.get_height() - BAND_ROWS) // 2
    blurred = [
        _blur([[pixels[(first_row + row) * stride + column * channels + channel] for column in range(BAND_COLUMNS)]
               for row in range(BAND_ROWS)])
        for channel in range(3)]
    data = bytes(round(blurred[channel][row][column])
                 for row in range(BAND_ROWS) for column in range(BAND_COLUMNS) for channel in range(3))
    return Gdk.MemoryTexture.new(
        BAND_COLUMNS, BAND_ROWS, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(data), BAND_COLUMNS * 3)


def get_band_texture(source):
    """The blurred band of a picture (its path or its bytes), made once and again only when the picture changes. None if
    it can't be read."""

    try:
        if isinstance(source, bytes):
            key = (len(source), hash(source))
        else:
            status = os.stat(source)
            key = (source, status.st_mtime, status.st_size)

        texture = _bands.pop(key, None) or _create_band_texture(source)

    except (OSError, GLib.Error):
        return None

    _bands[key] = texture

    while len(_bands) > MAX_BANDS:
        del _bands[next(iter(_bands))]

    return texture


def _create_band(picture_source, username):
    """Without a picture, in the colour of your initial."""

    texture = get_band_texture(picture_source) if picture_source else None
    # The picture goes over a box: as the child, the band would be as tall as its proportions
    band = Gtk.Overlay(child=Gtk.Box(), overflow=Gtk.Overflow.HIDDEN)
    add_css_class(band, "sd-profile-band")

    if texture is not None:
        band.add_overlay(Gtk.Picture(paintable=texture, content_fit=Gtk.ContentFit.FILL, can_shrink=True))
    else:
        add_css_class(band, f"sd-person-colour-{get_colour_index(username or '')}")

    shade = Gtk.Box()
    add_css_class(shade, "sd-profile-band-shade")
    band.add_overlay(shade)
    return band


def create_name_label(username):
    """A long name goes a step down in size before being cut: beside the picture there's room for a dozen letters."""

    from pynicotine.gtkgui.sdcommon import new_label  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

    label = full_text_when_cut(new_label(username, css_classes=("sd-user-card-name", "sd-profile-name")))

    if label.measure(Gtk.Orientation.HORIZONTAL, -1)[1] > NAME_WIDTH * get_ui_scale():
        add_css_class(label, "sd-long-name")

    return label


def create_profile_header(picture, picture_source, username, texts):
    """picture: the circle, of PICTURE_SIZE. picture_source: its path or its bytes, or nothing. texts: the box with
    the name and what goes under it."""

    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    column.append(_create_band(picture_source, username))
    add_css_class(texts, "sd-profile-names")
    column.append(texts)

    ring = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.START)
    add_css_class(ring, "sd-profile-ring")
    ring.append(picture)

    header = Gtk.Overlay(child=column)
    add_css_class(header, "sd-profile-header")
    header.add_overlay(ring)
    return header


def _create_chip(name, covers, has_initial=False):
    """An artist with their picture, when they have one, or a genre. has_initial: it's an artist for sure, and without a
    picture there's their initial."""

    from pynicotine.gtkgui.sdartistcell import ArtistCircle  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.sdcommon import new_label  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import ArtistPicture  # pylint: disable=import-outside-toplevel

    chip = Gtk.Box(spacing=6, halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
    add_css_class(chip, "sd-profile-like")

    if has_initial or ArtistPicture(name).get_source_path() is not None:
        circle = ArtistCircle(24)
        circle.show_artist(name, covers)
        chip.append(circle)
        add_css_class(chip, "sd-with-picture")

    chip.append(full_text_when_cut(new_label(name, css_classes=("sd-small",))))
    return chip


def _create_chip_box():

    from pynicotine.gtkgui.sddiscover import create_wrap_box  # pylint: disable=import-outside-toplevel

    box = create_wrap_box()

    if hasattr(box, "set_natural_line_length"):
        # They wrap at the width of the card, instead of widening it
        box.set_natural_line_length(200)

    return box


def _get_filling_order(chips, width):
    widths = [min(chip.measure(Gtk.Orientation.HORIZONTAL, -1)[1], width) for chip in chips]
    return fill_lines(widths, width, CHIP_GAP)


def create_artist_chips(names, covers, width, has_initials=False, on_click=None, tooltip=None):
    """The artists of someone else, in the order that fills the lines (width: of a line, in px of the screen). A click
    runs on_click(button, name)."""

    box = _create_chip_box()
    chips = [_create_chip(name, covers, has_initials) for name in names]

    for index in _get_filling_order(chips, width):
        chip = chips[index]

        if on_click is not None:
            button = Gtk.Button(child=chip, tooltip_text=tooltip, valign=Gtk.Align.CENTER)
            add_css_class(button, "sd-profile-like-button")
            button.connect("clicked", on_click, names[index])
            chip = button

        box.append(chip)

    return box


def create_likes(keys, covers, width, sorted_keys=(), on_remove=None):
    """Your Likes one after the other, in the order that fills the lines (width: of a line, in px of the screen), and
    that order. While you edit they don't change places: those in sorted_keys go first, and each has its ✕."""

    from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

    box = _create_chip_box()
    likes = {key: _create_chip(get_like_name(key), covers) for key in keys}

    if sorted_keys:
        order = [key for key in sorted_keys if key in likes]
        order += [key for key in likes if key not in order]
    else:
        keys = list(likes)
        order = [keys[index] for index in _get_filling_order(list(likes.values()), width)]

    for key in order:
        if on_remove is not None:
            remove_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Remove"),
                                       valign=Gtk.Align.CENTER)
            add_css_class(remove_button, "flat")
            add_css_class(remove_button, "sd-profile-like-remove")
            remove_button.connect("clicked", on_remove, key)
            likes[key].append(remove_button)
            add_css_class(likes[key], "sd-removable")

        box.append(likes[key])

    return box, order
