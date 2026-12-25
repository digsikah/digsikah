# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The pieces Statistics draws: a bar that fills up to a fraction, and a bar chart with a click on each bar. Their
colour is the CSS "color" of each one. Drawn with GTK's snapshot, never with cairo."""

from time import monotonic
from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk
from gi.repository import Pango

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

        self.value = self._start_value + (self.goal - self._start_value) * EASE(progress)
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

        # The fade goes away little by little as the end comes near
        fade_height = min(self.HEIGHT * get_ui_scale(), height, remaining)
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
    """A thin bar that fills up to a fraction: from the left, over its track (the CSS background), or from the bottom,
    as the bar of a chart."""

    __gtype_name__ = "SdMeter"

    THICKNESS = 4
    BAR_WIDTH = 16          # thin, but with a few bars wider ones, so that they aren't lost far from each other
    MAX_BAR_WIDTH = 36
    BAR_SHARE = 0.65        # of its column
    MIN_LENGTH = 2

    def __init__(self, fraction=0.0, vertical=False):

        super().__init__(can_focus=False, can_target=False, hexpand=True, vexpand=vertical,
                         valign=Gtk.Align.FILL if vertical else Gtk.Align.CENTER,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.vertical = vertical
        self.add_css_class("sd-meter-bar" if vertical else "sd-meter")
        self._glide = Glide(self, lambda _value: self.queue_draw(), fraction)

    def set_fraction(self, fraction, start=None):
        """start: where it comes from, for a widget that showed something else before; None, from where it is."""

        fraction = max(0.0, min(1.0, fraction))

        if start is not None:
            self._glide.go(start, animate=False)

        self._glide.go(fraction)

    def do_measure(self, orientation, _for_size):

        if orientation == Gtk.Orientation.VERTICAL and not self.vertical:
            thickness = round(self.THICKNESS * get_ui_scale())
            return thickness, thickness, -1, -1

        return 0, 0, -1, -1

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        fraction = self._glide.value
        width = self.get_width()
        height = self.get_height()

        if fraction <= 0 or width <= 0 or height <= 0:
            return

        none = Graphene.Size().init(0, 0)

        if self.vertical:
            scale = get_ui_scale()
            bar_width = min(width, max(round(self.BAR_WIDTH * scale),
                                       min(round(self.MAX_BAR_WIDTH * scale), round(width * self.BAR_SHARE))))
            bar_height = max(self.MIN_LENGTH, height * fraction)
            bounds = Graphene.Rect().init((width - bar_width) / 2, height - bar_height, bar_width, bar_height)
            corner = Graphene.Size().init(min(2, bar_width / 2), min(2, bar_width / 2))
            corners = (corner, corner, none, none)
        else:
            bar_width = max(height, width * fraction)
            left = width - bar_width if self.get_direction() == Gtk.TextDirection.RTL else 0
            bounds = Graphene.Rect().init(left, 0, bar_width, height)
            corner = Graphene.Size().init(height / 2, height / 2)
            corners = (corner, corner, corner, corner)

        shape = Gsk.RoundedRect()
        shape.init(bounds, *corners)
        snapshot.push_rounded_clip(shape)
        snapshot.append_color(self.get_color(), bounds)
        snapshot.pop()


class Bar(NamedTuple):
    key: object
    value: float
    name: str               # for screen readers, with its value
    tooltip: "str | None" = None
    axis_text: str = ""     # under the bar; "" when it has none
    is_top: bool = False    # painted in the accent colour in a quiet chart
    is_empty: bool = False  # nothing to filter by: it is only said


class BarChart(Gtk.Widget):
    """Bars side by side, as wide as the box allows, with some texts under them and, if asked, a dashed line at the
    average. One stop of the Tab key: the arrows go from bar to bar."""

    __gtype_name__ = "SdBarChart"

    AXIS_HEIGHT = 20

    def __init__(self, on_click, gap=2, has_average=False):

        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.add_css_class("sd-bar-chart")
        self.on_click = on_click
        self.gap = gap
        self.bars = []
        self.buttons = []
        self.labels = []
        self._current = 0  # the bar the Tab key goes to

        self.average_line = None

        if has_average:
            self.average_line = Gtk.Box(can_target=False)
            self.average_line.add_css_class("sd-chart-average")
            self.average_line.set_parent(self)

        self._average = Glide(self, lambda _value: self.queue_allocate())

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed)
        self.add_controller(keys)

    def set_bars(self, bars, selected=None, average=0):
        """selected: the key of the chosen bar, or None; the others go paler. average: the value of the dashed line."""

        if len(bars) != len(self.bars):
            self._create_buttons(len(bars))

        self.bars = bars
        maximum = max((chart_bar.value for chart_bar in bars), default=0) or 1

        for chart_bar, button, label in zip(bars, self.buttons, self.labels):
            button.get_child().set_fraction(chart_bar.value / maximum)
            button.set_tooltip_text(chart_bar.tooltip)
            button.update_property([Gtk.AccessibleProperty.LABEL], [chart_bar.name])
            label.set_label(chart_bar.axis_text)

            for css_class, is_set in (
                ("sd-on", selected is not None and chart_bar.key == selected),
                ("sd-dim", selected is not None and chart_bar.key != selected),
                ("sd-top", chart_bar.is_top),
                ("sd-empty", chart_bar.is_empty)
            ):
                if is_set:
                    button.add_css_class(css_class)
                else:
                    button.remove_css_class(css_class)

        if self.average_line is not None:
            self._average.go(average / maximum)

        self.queue_allocate()

    def _create_buttons(self, num_bars):

        for widget in self.buttons + self.labels:
            widget.unparent()

        self.buttons = []
        self.labels = []
        self._current = num_bars - 1

        for index in range(num_bars):
            button = Gtk.Button(child=Meter(vertical=True), focusable=index == self._current)
            button.add_css_class("flat")
            button.add_css_class("sd-chart-column")
            button.connect("clicked", self._on_clicked, index)
            # Under the line of the average
            button.insert_before(self, self.average_line)
            self.buttons.append(button)

            label = Gtk.Label(can_target=False, ellipsize=Pango.EllipsizeMode.NONE)
            label.add_css_class("sd-t2")
            label.add_css_class("sd-small")
            label.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
            label.set_parent(self)
            self.labels.append(label)

    def _on_clicked(self, _button, index):

        self._set_current(index)

        if not self.bars[index].is_empty or self.buttons[index].has_css_class("sd-on"):
            # Only an empty day would leave the whole page empty
            self.on_click(self.bars[index].key)

    def _set_current(self, index):

        self.buttons[self._current].set_focusable(False)
        self._current = index
        self.buttons[index].set_focusable(True)

    def _on_key_pressed(self, _controller, keyval, _keycode, _state):

        step = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1}.get(keyval)

        if step is None or not self.buttons:
            return Gdk.EVENT_PROPAGATE

        if self.get_direction() == Gtk.TextDirection.RTL:
            step = -step

        index = max(0, min(len(self.buttons) - 1, self._current + step))
        self._set_current(index)
        self.buttons[index].grab_focus()
        return Gdk.EVENT_STOP

    def _get_column(self, index, width):
        """Where a bar starts, and how wide it is."""

        num_bars = max(1, len(self.buttons))
        gap = self.gap if width >= num_bars * (self.gap + 3) else 1
        column_width = max(1.0, (width - gap * (num_bars - 1)) / num_bars)
        start = index * (column_width + gap)
        return round(start), max(1, round(start + column_width) - round(start))

    def do_measure(self, orientation, _for_size):
        return (48, 48, -1, -1) if orientation == Gtk.Orientation.HORIZONTAL else (64, 96, -1, -1)

    def do_size_allocate(self, width, height, _baseline):

        axis_height = round(self.AXIS_HEIGHT * get_ui_scale())
        bars_height = max(1, height - axis_height)
        taken_until = 0

        for index, (button, label) in enumerate(zip(self.buttons, self.labels)):
            left, column_width = self._get_column(index, width)
            _allocate(button, left, 0, column_width, bars_height)
            text_width = label.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
            label_left = max(0, min(width - text_width, round(left + (column_width - text_width) / 2)))
            # A text that would touch the one before it gives way
            is_shown = bool(label.get_label()) and label_left >= taken_until and text_width <= width
            label.set_child_visible(is_shown)

            if is_shown:
                taken_until = label_left + text_width + 8

            _allocate(label, label_left, bars_height, text_width, axis_height)

        if self.average_line is not None:
            top = round(bars_height * (1 - self._average.value))
            self.average_line.set_child_visible(self._average.value > 0)
            _allocate(self.average_line, 0, max(0, min(bars_height - 1, top)), width, 1)

    def do_dispose(self):

        for widget in self.buttons + self.labels + [self.average_line]:
            if widget is not None:
                widget.unparent()

        self.buttons = []
        self.labels = []
        self.average_line = None


def _allocate(widget, left, top, width, height):

    # GTK complains about a widget that is given a size without having been asked for it
    minimum = widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    width = max(width, minimum)
    height = max(height, widget.measure(Gtk.Orientation.VERTICAL, width)[0])
    widget.allocate(width, height, -1, Gsk.Transform().translate(Graphene.Point().init(left, top)))
