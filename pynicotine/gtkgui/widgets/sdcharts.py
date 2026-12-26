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


class SplitBar(Gtk.Widget):
    """A bar shared out: a piece for each part, with a gap between them."""

    __gtype_name__ = "SdSplitBar"

    THICKNESS = 8
    GAP = 2
    MIN_PIECE = 4

    def __init__(self):
        super().__init__(hexpand=True, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.pieces = []  # (widget, fraction)

    def set_pieces(self, pieces):
        """pieces: [(widget, fraction)], in order."""

        for widget, _fraction in self.pieces:
            widget.unparent()

        self.pieces = list(pieces)

        for widget, _fraction in self.pieces:
            widget.set_parent(self)

    def do_measure(self, orientation, _for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            return 0, 0, -1, -1

        thickness = round(self.THICKNESS * get_ui_scale())
        return thickness, thickness, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        sizes = split_width([fraction for _widget, fraction in self.pieces], width, self.GAP, self.MIN_PIECE)
        left = 0

        for (widget, _fraction), size in zip(self.pieces, sizes):
            _allocate(widget, width - left - size if self.get_direction() == Gtk.TextDirection.RTL else left, 0, size,
                      height)
            left += size + self.GAP

    def do_dispose(self):

        for widget, _fraction in self.pieces:
            widget.unparent()

        self.pieces = []


def split_width(fractions, width, gap, minimum):
    """How wide each piece is, together with the gaps as wide as the bar. The small ones can still be seen, and what
    they take in excess comes from the largest."""

    if not fractions:
        return []

    free = max(len(fractions), width - gap * (len(fractions) - 1))
    sizes = [max(minimum, round(free * fraction)) for fraction in fractions]
    largest = sizes.index(max(sizes))
    sizes[largest] = max(1, sizes[largest] + free - sum(sizes))
    return sizes


class HourGrid(Gtk.Grid):
    """The days of the week in rows and the hours in columns, by twos: the more there is, the stronger the colour. One
    stop of the Tab key: the arrows go from one to another."""

    __gtype_name__ = "SdHourGrid"

    NUM_DAYS = 7
    NUM_HOURS = 12
    MAX_LEVEL = 4

    def __init__(self, day_names, on_click):

        super().__init__(column_spacing=2, row_spacing=2, hexpand=True, vexpand=True)
        self.on_click = on_click
        self.cells = {}
        self._empty = set()
        self._current = (0, 0)

        for day, name in enumerate(day_names):
            self.attach(self._create_label(name, margin_end=8), 0, day, 1, 1)

            for hours in range(self.NUM_HOURS):
                cell = Gtk.Button(hexpand=True, vexpand=True, focusable=(day, hours) == self._current)
                cell.add_css_class("flat")
                cell.add_css_class("sd-hour-cell")
                cell.connect("clicked", self._on_clicked, day, hours)
                self.attach(cell, hours + 1, day, 1, 1)
                self.cells[day, hours] = cell

        for hours in range(0, self.NUM_HOURS, 2):
            self.attach(self._create_label(f"{hours * 2} h"), hours + 1, self.NUM_DAYS, 2, 1)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed)
        self.add_controller(keys)

    @staticmethod
    def _create_label(text, **kwargs):

        label = Gtk.Label(label=text, xalign=0, can_target=False, **kwargs)
        label.add_css_class("sd-t2")
        label.add_css_class("sd-small")
        return label

    @classmethod
    def get_level(cls, value, maximum):
        """0, for nothing, to 4."""
        return min(cls.MAX_LEVEL, 1 + int(cls.MAX_LEVEL * value / maximum)) if value else 0

    @classmethod
    def create_scale(cls, less_text, more_text):
        """What the colours mean: "Less ▪▪▪▪▪ More"."""

        box = Gtk.Box(spacing=2, halign=Gtk.Align.END)
        box.append(cls._create_label(less_text, margin_end=4))

        for level in range(cls.MAX_LEVEL + 1):
            sample = Gtk.Box(valign=Gtk.Align.CENTER)

            for css_class in ("sd-hour-cell", "sd-hour-sample", f"sd-level-{level}"):
                sample.add_css_class(css_class)

            box.append(sample)

        box.append(cls._create_label(more_text, margin_start=4))
        return box

    def set_values(self, values, tooltips, is_chosen):
        """values: {(day, hours): number}. tooltips: {(day, hours): text}. is_chosen(day, hours): whether the page
        shows it; the others go paler."""

        maximum = max(values.values(), default=0)
        self._empty = {place for place in self.cells if not values.get(place)}

        for place, cell in self.cells.items():
            level = self.get_level(values.get(place, 0), maximum)

            for known_level in range(self.MAX_LEVEL + 1):
                if known_level != level:
                    cell.remove_css_class(f"sd-level-{known_level}")

            cell.add_css_class(f"sd-level-{level}")
            cell.set_tooltip_text(tooltips[place])
            cell.update_property([Gtk.AccessibleProperty.LABEL], [tooltips[place].split("\n")[0]])

            for css_class, is_set in (("sd-dim", not is_chosen(*place)), ("sd-empty", place in self._empty)):
                if is_set:
                    cell.add_css_class(css_class)
                else:
                    cell.remove_css_class(css_class)

    def _on_clicked(self, _button, day, hours):

        self._set_current(day, hours)

        if (day, hours) not in self._empty:
            # An empty one would leave the whole page empty
            self.on_click(day, hours)

    def _set_current(self, day, hours):

        self.cells[self._current].set_focusable(False)
        self._current = (day, hours)
        self.cells[self._current].set_focusable(True)

    def _on_key_pressed(self, _controller, keyval, _keycode, _state):

        step = {Gdk.KEY_Left: (0, -1), Gdk.KEY_Right: (0, 1), Gdk.KEY_Up: (-1, 0), Gdk.KEY_Down: (1, 0)}.get(keyval)

        if step is None:
            return Gdk.EVENT_PROPAGATE

        day_step, hours_step = step

        if self.get_direction() == Gtk.TextDirection.RTL:
            hours_step = -hours_step

        day = max(0, min(self.NUM_DAYS - 1, self._current[0] + day_step))
        hours = max(0, min(self.NUM_HOURS - 1, self._current[1] + hours_step))
        self._set_current(day, hours)
        self.cells[day, hours].grab_focus()
        return Gdk.EVENT_STOP


def _allocate(widget, left, top, width, height):

    # GTK complains about a widget that is given a size without having been asked for it
    minimum = widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    width = max(width, minimum)
    height = max(height, widget.measure(Gtk.Orientation.VERTICAL, width)[0])
    widget.allocate(width, height, -1, Gsk.Transform().translate(Graphene.Point().init(left, top)))
