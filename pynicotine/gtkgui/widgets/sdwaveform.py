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

    def __init__(self):

        super().__init__(can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        add_css_class(self, "sd-waveform")
        self.levels = ()
        self._growth = 1
        self._line = (0, 0)  # where the thumb is, and its width
        self._nodes = (None, None, None)  # what they were made for, and the bars as heard and as still to go
        self._motion = Motion(self, GROW_TIME, self._on_step, self._on_end)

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

    def set_line(self, left, width):
        """Where the thumb is, between what has been heard and what is still to go."""

        if (left, width) != self._line:
            self._line = (left, width)

            if self.levels:
                self.queue_draw()

    def _get_nodes(self, heard, rest):
        """All the bars in each of the two colors. They're made once: moving the line only changes how much is seen of
        each."""

        scale = get_ui_scale()
        width, height = self.get_width(), self.get_height()
        made_for = (self.levels, self._growth, scale, width, height, heard.to_string(), rest.to_string())

        if self._nodes[0] == made_for:
            return self._nodes[1:]

        bar_width, step, start, num_bars = get_bars(width, scale)
        room = height - 2 * LINE_REACH * scale
        snapshots = (Gtk.Snapshot(), Gtk.Snapshot())

        for index, level in enumerate(fit_levels(self.levels, num_bars)):
            # The same pixels over and under the middle
            half = max(bar_width / 2, round(room * level * self._growth / 2))
            bounds = Graphene.Rect().init(start + index * step, height / 2 - half, bar_width, 2 * half)
            shape = Gsk.RoundedRect()
            shape.init_from_rect(bounds, bar_width / 2)

            for snapshot, color in zip(snapshots, (heard, rest)):
                snapshot.push_rounded_clip(shape)
                snapshot.append_color(color, bounds)
                snapshot.pop()

        self._nodes = (made_for, *(snapshot.to_node() for snapshot in snapshots))
        return self._nodes[1:]

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if not self.levels:
            return

        width, height = self.get_width(), self.get_height()
        line, line_width = self._line
        gap = max(1, round(BAR_GAP * get_ui_scale()))
        rest = self.get_parent().get_color()
        rest.alpha *= REST_OPACITY
        ends = ((0, line - gap), (line + line_width + gap, width))  # the line keeps the gap there is between the bars

        for node, (left, right) in zip(self._get_nodes(self.get_color(), rest), ends):
            if node is not None and right > left:
                snapshot.push_clip(Graphene.Rect().init(left, 0, right - left, height))
                snapshot.append_node(node)
                snapshot.pop()


class WaveformScale:

    def __init__(self, scale):

        self.scale = scale
        self.shape = WaveformShape()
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
