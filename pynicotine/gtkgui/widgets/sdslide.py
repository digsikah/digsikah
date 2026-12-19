# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-829: the accent line of the chosen tab slides to the new one, as the selection indicator of WinUI's
NavigationView (NavigationView.cpp, PlayIndicatorAnimations): in the first third of 600 ms the line stretches
from the old tab until it reaches the far edge of the new one (it speeds up), and in the rest it shrinks into
the new tab (it slows down). The line of each tab is still the CSS one; while it slides, the host gets the
class sd-sliding (the CSS hides the line of the chosen tab) and this piece draws the moving line over it.
With the animations of Windows off (D-443) nothing slides: the line jumps, as before."""

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

DURATION = 0.6        # seconds, as WinUI
STRETCH_PART = 0.333  # the first third stretches, the rest shrinks


def _bezier(x1, y1, x2, y2):
    """A CSS cubic-bezier(x1, y1, x2, y2) as a function of the time (0 to 1)."""

    def coordinate(t, a, b):
        return 3 * a * (1 - t) ** 2 * t + 3 * b * (1 - t) * t ** 2 + t ** 3

    def ease(x):
        low, high = 0.0, 1.0

        for _step in range(30):
            middle = (low + high) / 2

            if coordinate(middle, x1, x2) < x:
                low = middle
            else:
                high = middle

        return coordinate((low + high) / 2, y1, y2)

    return ease


EASE_STRETCH = _bezier(0.9, 0.1, 1.0, 0.2)  # c_frame1 of NavigationView
EASE_SHRINK = _bezier(0.1, 0.9, 0.2, 1.0)   # c_frame2 of NavigationView


class _Line(Gtk.Widget):

    __gtype_name__ = "SdSlidingLine"

    def __init__(self):
        super().__init__(can_target=False, can_focus=False)
        self.add_css_class("sd-sliding-line")
        self.rect = None

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self.rect is None:
            return

        x, y, width, height = self.rect
        bounds = Graphene.Rect().init(x, y, width, height)
        radius = Graphene.Size().init(min(width, height) / 2, min(width, height) / 2)
        rounded = Gsk.RoundedRect()
        rounded.init(bounds, radius, radius, radius, radius)
        snapshot.push_rounded_clip(rounded)
        snapshot.append_color(self.get_color(), bounds)
        snapshot.pop()


class SlidingLine:
    """The line that slides over a row of tabs (horizontal) or a list of sections (vertical).

    host: the widget that holds the tabs; it goes into an overlay, which is .widget (put that where the host was).
    line_rect(item): where the line of a chosen item is, in the host's coordinates, as (x, y, width, height)."""

    def __init__(self, host, line_rect, vertical=False):

        self.host = host
        self.line_rect = line_rect
        self.vertical = vertical
        self.line = _Line()
        self.widget = Gtk.Overlay(child=host)
        self.widget.add_overlay(self.line)
        self.widget.set_measure_overlay(self.line, False)
        self.host.add_css_class("sd-slide-host")
        self.tick_id = None
        self.start_time = None
        self.from_rect = self.to_rect = None

    def slide(self, from_item, to_item):

        if from_item is None or to_item is None or from_item is to_item:
            return

        settings = Gtk.Settings.get_default()

        if settings is not None and not settings.props.gtk_enable_animations:
            return

        if not (from_item.get_mapped() and to_item.get_mapped()):
            return

        from_rect = self.line_rect(from_item)
        to_rect = self.line_rect(to_item)

        if from_rect is None or to_rect is None:
            return

        self.from_rect, self.to_rect = from_rect, to_rect
        self.start_time = None
        self.host.add_css_class("sd-sliding")
        self.line.rect = from_rect
        self.line.queue_draw()

        if self.tick_id is None:
            self.tick_id = self.line.add_tick_callback(self._on_tick)

    def _on_tick(self, _widget, frame_clock):

        now = frame_clock.get_frame_time() / 1_000_000

        if self.start_time is None:
            self.start_time = now

        progress = (now - self.start_time) / DURATION

        if progress >= 1:
            self._finish()
            return GLib.SOURCE_REMOVE

        axis = 1 if self.vertical else 0
        size = 3 if self.vertical else 2
        start, end = self.from_rect[axis], self.to_rect[axis]
        length = self.to_rect[size]
        old_length = self.from_rect[size]

        if progress < STRETCH_PART:
            # The leading edge runs to the far edge of the new item, the trailing one stays
            amount = EASE_STRETCH(progress / STRETCH_PART)

            if start <= end:
                low = start
                high = start + old_length + (end + length - start - old_length) * amount
            else:
                high = start + old_length
                low = start + (end - start) * amount
        else:
            # The trailing edge catches up, and the line ends as long as the new one
            amount = EASE_SHRINK((progress - STRETCH_PART) / (1 - STRETCH_PART))

            if start <= end:
                high = end + length
                low = start + (end - start) * amount
            else:
                low = end
                high = start + old_length + (end + length - start - old_length) * amount

        rect = list(self.to_rect)
        rect[axis] = low
        rect[size] = high - low
        self.line.rect = tuple(rect)
        self.line.queue_draw()
        return GLib.SOURCE_CONTINUE

    def _finish(self):

        self.tick_id = None
        self.line.rect = None
        self.line.queue_draw()
        self.host.remove_css_class("sd-sliding")


def widget_rect(widget, host):
    """The bounds of widget in host's coordinates, or None."""

    success, bounds = widget.compute_bounds(host)

    if not success:
        return None

    return bounds.get_x(), bounds.get_y(), bounds.get_width(), bounds.get_height()

