# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bar of the position with the shape of the song in place of its track.

It's still the same bar: the mouse, the keys and the screen readers find what they had, and its thumb becomes a line as
tall as the shape. Until the shape is known, or if it can't be, the usual track is seen, in the same place."""

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import EASE_GROW
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sdwaveform import fit_levels

BAR_WIDTH = 2
BAR_GAP = 1
LINE_WIDTH = 2       # of the thumb, as in the CSS
LINE_REACH = 3       # over and under the tallest bar
GROW_TIME = 0.25     # seconds
REST_OPACITY = 0.5   # of the part still to go


def get_bars(width, scale):
    """Where the bars go, in pixels: (width of one, from one to the next, start of the first, how many)."""

    bar_width = max(1, round(BAR_WIDTH * scale))
    step = bar_width + max(1, round(BAR_GAP * scale))
    num_bars = max(0, (width + step - bar_width) // step)
    start = (width - (num_bars * step - (step - bar_width))) // 2
    return bar_width, step, start, num_bars


class WaveformShape(Gtk.Widget):

    __gtype_name__ = "DigsikahWaveformShape"

    def __init__(self, adjustment):

        super().__init__(can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        add_css_class(self, "sd-waveform")
        self.levels = ()
        self._growth = 1
        self._adjustment = adjustment
        self._motion = Motion(self, GROW_TIME, self._on_step, self._on_end)
        self._handlers = [adjustment.connect(name, self._on_moved) for name in ("value-changed", "changed")]

    def disconnect_adjustment(self):

        for handler in self._handlers:
            self._adjustment.disconnect(handler)

        self._handlers.clear()

    def show(self, levels):

        self.levels = levels
        self._growth = 1

        if levels and self.get_mapped() and animations_enabled():
            self._growth = 0
            self._motion.start(is_ready=True)

        self.queue_draw()

    def _on_step(self, progress):
        self._growth = EASE_GROW(progress)
        self.queue_draw()

    def _on_end(self):
        self._growth = 1
        self.queue_draw()

    def _on_moved(self, *_args):
        if self.levels:
            self.queue_draw()

    def get_fraction(self):

        lower, upper = self._adjustment.get_lower(), self._adjustment.get_upper()
        return max(0, min((self._adjustment.get_value() - lower) / (upper - lower), 1)) if upper > lower else 0

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if not self.levels:
            return

        scale = get_ui_scale()
        width, height = self.get_width(), self.get_height()
        bar_width, step, start, num_bars = get_bars(width, scale)
        room = height - 2 * LINE_REACH * scale
        line = self.get_fraction() * (width - LINE_WIDTH * scale) + LINE_WIDTH * scale / 2
        heard = self.get_color()
        rest = self.get_parent().get_color()
        rest.alpha *= REST_OPACITY

        for index, level in enumerate(fit_levels(self.levels, num_bars)):
            # The same pixels over and under the middle
            half = max(bar_width / 2, round(room * level * self._growth / 2))
            left = start + index * step

            if abs(left + bar_width / 2 - line) < (bar_width + LINE_WIDTH * scale) / 2 + step - bar_width:
                # Its place is the line's, with the gap there is between the others
                continue

            bounds = Graphene.Rect().init(left, height / 2 - half, bar_width, 2 * half)
            shape = Gsk.RoundedRect()
            shape.init_from_rect(bounds, bar_width / 2)
            snapshot.push_rounded_clip(shape)
            snapshot.append_color(heard if left + bar_width / 2 <= line else rest, bounds)
            snapshot.pop()


class WaveformScale:

    def __init__(self, scale):

        self.scale = scale
        self.shape = WaveformShape(scale.get_adjustment())
        self.widget = Gtk.Overlay(child=self.shape, hexpand=True, valign=Gtk.Align.CENTER)
        add_css_class(self.widget, "sd-waveform-box")
        scale.set_valign(Gtk.Align.CENTER)
        self.widget.add_overlay(scale)
        self.widget.set_measure_overlay(scale, True)

    def set_enabled(self, is_enabled):
        """Without it, the bar takes the little height it needs."""
        self.shape.set_visible(is_enabled)

    def show(self, levels):
        """levels: empty for the usual track."""

        (add_css_class if levels else remove_css_class)(self.scale, "sd-over-waveform")
        self.shape.show(levels)

    def destroy(self):
        self.shape.disconnect_adjustment()
