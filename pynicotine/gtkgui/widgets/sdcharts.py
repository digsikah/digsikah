# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The pieces Statistics draws: a bar that fills up to a fraction, in the CSS "color" it has, and a list that fades at
its edge. Drawn with GTK's snapshot, never with cairo."""

from time import monotonic

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdslide import bezier
from pynicotine.gtkgui.widgets.theme import get_ui_scale

EASE = bezier(0, 0, 0, 1)  # Windows' "fast out, slow in"
DURATION = 0.4


class Glide:
    """A number that goes to its new value little by little. on_change(value) is called on each frame; with the
    animations of Windows off, or off the screen, only once."""

    def __init__(self, widget, on_change, value=0.0, duration=DURATION):

        self.widget = widget
        self.on_change = on_change
        self.value = value
        self.goal = value
        self.duration = duration
        self.ease = EASE
        self._start_value = value
        self._started_at = 0
        self._tick_id = None
        # Off the screen there are no frames: it would stay halfway
        widget.connect("unmap", lambda *_args: self.is_moving and self.finish())

    def go(self, goal, animate=True):

        if goal == self.goal and self._tick_id is not None:
            return

        self.goal = goal

        if not animate or goal == self.value or not self.widget.get_mapped() or not animations_enabled():
            self.finish()
            return

        self._start_value = self.value
        self._started_at = monotonic()

        if self._tick_id is None:
            self._tick_id = self.widget.add_tick_callback(self._on_tick)

    @property
    def is_moving(self):
        return self._tick_id is not None

    def stop(self):
        """It stays where it is."""

        if self._tick_id is not None:
            self.widget.remove_tick_callback(self._tick_id)
            self._tick_id = None

    def finish(self):

        self.stop()
        self.value = self.goal
        self.on_change(self.value)

    def _on_tick(self, *_args):

        progress = min(1.0, (monotonic() - self._started_at) / self.duration)

        if progress >= 1:
            self._tick_id = None
            self.value = self.goal
            self.on_change(self.value)
            return GLib.SOURCE_REMOVE

        self.value = self._start_value + (self.goal - self._start_value) * self.ease(progress)
        self.on_change(self.value)
        return GLib.SOURCE_CONTINUE


class FadingScroll(Gtk.ScrolledWindow):
    """A list whose last row fades while there is more below. The list itself fades, instead of having the colour of
    the card painted over it: with Mica the card is see-through, and that left a grey strip."""

    __gtype_name__ = "SdFadingScroll"

    HEIGHT = 40

    def __init__(self, **kwargs):

        super().__init__(**kwargs)

        for signal_name in ("value-changed", "changed"):
            self.get_vadjustment().connect(signal_name, lambda *_args: self.queue_draw())

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        adjustment = self.get_vadjustment()
        remaining = adjustment.get_upper() - adjustment.get_page_size() - adjustment.get_value()
        width = self.get_width()
        height = self.get_height()

        if remaining < 1 or width <= 0 or height <= 0:
            Gtk.ScrolledWindow.do_snapshot(self, snapshot)
            return

        # The fade goes away little by little as the end comes near. Any faster, a row that almost fits would have its
        # name whole and its bar cut
        fade_height = min(self.HEIGHT * get_ui_scale(), height, 2 * remaining)
        opaque = Gdk.RGBA(red=0, green=0, blue=0, alpha=1)
        clear = Gdk.RGBA(red=0, green=0, blue=0, alpha=0)
        bounds = Graphene.Rect().init(0, 0, width, height)
        stops = []

        for offset, colour in ((0, opaque), (1 - fade_height / height, opaque), (1, clear)):
            stop = Gsk.ColorStop()
            stop.offset = offset
            stop.color = colour
            stops.append(stop)

        snapshot.push_mask(Gsk.MaskMode.ALPHA)
        snapshot.append_linear_gradient(bounds, Graphene.Point().init(0, 0), Graphene.Point().init(0, height), stops)
        snapshot.pop()
        Gtk.ScrolledWindow.do_snapshot(self, snapshot)
        snapshot.pop()


class Meter(Gtk.Widget):
    """A thin bar that fills up to a fraction, over its track (the CSS background)."""

    __gtype_name__ = "SdMeter"

    THICKNESS = 4

    def __init__(self, fraction=0.0):

        super().__init__(can_focus=False, can_target=False, hexpand=True, valign=Gtk.Align.CENTER,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.add_css_class("sd-meter")
        self._glide = Glide(self, lambda _value: self.queue_draw(), fraction)

    def set_fraction(self, fraction, start=None):
        """start: where it comes from, for a widget that showed something else before; None, from where it is."""

        fraction = max(0.0, min(1.0, fraction))

        if start is not None:
            self._glide.go(start, animate=False)

        self._glide.go(fraction)

    def do_measure(self, orientation, _for_size):

        if orientation == Gtk.Orientation.VERTICAL:
            thickness = round(self.THICKNESS * get_ui_scale())
            return thickness, thickness, -1, -1

        return 0, 0, -1, -1

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        fraction = self._glide.value
        width = self.get_width()
        height = self.get_height()

        if fraction <= 0 or width <= 0 or height <= 0:
            return

        bar_width = max(height, width * fraction)
        left = width - bar_width if self.get_direction() == Gtk.TextDirection.RTL else 0
        bounds = Graphene.Rect().init(left, 0, bar_width, height)
        corner = Graphene.Size().init(height / 2, height / 2)
        shape = Gsk.RoundedRect()
        shape.init(bounds, corner, corner, corner, corner)
        snapshot.push_rounded_clip(shape)
        snapshot.append_color(self.get_color(), bounds)
        snapshot.pop()
