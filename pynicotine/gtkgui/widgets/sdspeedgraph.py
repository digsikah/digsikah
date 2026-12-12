# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A small graph of the download speed of the last 3 minutes (D-455), as the SpeedGraph of Files: next to
the download speed at the bottom of the window, only while something has been downloading. Drawn as
pixels (the Windows build has no cairo for Python)."""

from collections import deque

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.core import core

WIDTH = 60
HEIGHT = 14
SAMPLE_TIME = 3  # seconds: 60 samples are 3 minutes
PIXEL_SCALE = 2  # drawn at twice the size, so it's sharp at 125 % and 200 %


def draw(samples, color, width=WIDTH, height=HEIGHT, scale=PIXEL_SCALE):
    """RGBA pixels of the graph: one column per sample, the newest on the right, the area under the line
    faint and the line itself solid."""

    width *= scale
    height *= scale
    pixels = bytearray(width * height * 4)
    highest = max(samples, default=0)

    if not highest:
        return bytes(pixels)

    red, green, blue = color
    num_samples = len(samples)

    for x in range(width):
        index = num_samples - width // scale + x // scale

        if index < 0:
            continue

        top = height - 1 - round(samples[index] / highest * (height - 1))

        for y in range(top, height):
            alpha = 255 if y < top + scale else 70
            offset = (y * width + x) * 4
            pixels[offset:offset + 4] = bytes((red, green, blue, alpha))

    return bytes(pixels)


class _GraphPaintable(GObject.Object, Gdk.Paintable):
    """The pixels at twice the size, shown at the graph's size: sharp at 125 % and 200 %."""

    def __init__(self, texture):
        super().__init__()
        self.texture = texture

    def do_get_intrinsic_width(self):
        return WIDTH

    def do_get_intrinsic_height(self):
        return HEIGHT

    def do_snapshot(self, snapshot, width, height):
        rectangle = Graphene.Rect()
        rectangle.init(0, 0, width, height)
        snapshot.append_texture(self.texture, rectangle)


class SpeedGraph:

    def __init__(self, parent_box):

        self.samples = deque([0] * WIDTH, maxlen=WIDTH)
        self.picture = Gtk.Picture(can_shrink=False, content_fit=Gtk.ContentFit.FILL, visible=False,
                                   valign=Gtk.Align.CENTER, tooltip_text=_("Download speed, last 3 minutes"))
        self.picture.set_size_request(WIDTH, HEIGHT)
        parent_box.append(self.picture)
        self.timer_id = GLib.timeout_add_seconds(SAMPLE_TIME, self.on_sample)

    @staticmethod
    def _get_color():

        from pynicotine.gtkgui.widgets.theme import get_souldigger_accent_text_color  # pylint: disable=C0415

        rgba = Gdk.RGBA()
        rgba.parse(get_souldigger_accent_text_color())
        return round(rgba.red * 255), round(rgba.green * 255), round(rgba.blue * 255)

    def on_sample(self):

        speed = core.downloads.total_bandwidth if core.downloads is not None else 0
        self.samples.append(speed or 0)

        if not any(self.samples):
            self.picture.set_visible(False)
            return True

        width, height = WIDTH * PIXEL_SCALE, HEIGHT * PIXEL_SCALE
        texture = Gdk.MemoryTexture.new(width, height, Gdk.MemoryFormat.R8G8B8A8,
                                        GLib.Bytes.new(draw(self.samples, self._get_color())), width * 4)
        self.picture.set_paintable(_GraphPaintable(texture))
        self.picture.set_visible(True)
        return True

    def destroy(self):

        if self.timer_id is not None:
            GLib.source_remove(self.timer_id)
            self.timer_id = None
