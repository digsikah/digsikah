# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The accent line of the chosen tab goes from the old one to the new one without crossing the bar: it shrinks to
nothing where it was and grows from the middle in the new place, as the pill of the chosen row of a list does. The line
of each tab is still the CSS one; while it moves, the host gets the class sd-sliding (the CSS hides the line of the
chosen tab) and this piece draws both lines over it. With the animations of Windows off, it jumps.

A click on the tab where you already are gives the same line a knock: it shrinks and springs back (knock)."""

import math

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdmotion import Motion

# Seconds. The new line starts before the old one is gone, so there's always something to look at
SHRINK_TIME = 0.12
GROW_START = 0.05
GROW_TIME = 0.25
DURATION = GROW_START + GROW_TIME


# A knock on what is already chosen: a spring that gives way at once, goes a little past its place and stays there
KNOCK_DURATION = 0.5
KNOCK_FADE = 7          # 1/s
KNOCK_SPEED = 12        # rad/s
KNOCK_DEEPEST = 0.47    # how far that spring gets with a push of 1
LINE_KNOCK = 0.55       # the part of its length that the line loses


def get_knock(progress):
    """How far in it is: 1 at the deepest, a bit under 0 on its way back, 0 at both ends."""

    elapsed = progress * KNOCK_DURATION
    return math.exp(-KNOCK_FADE * elapsed) * math.sin(KNOCK_SPEED * elapsed) / KNOCK_DEEPEST


def bezier(x1, y1, x2, y2):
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


# For what crosses a part of the screen: a piece of a selector, a page, the bar of a list. Not WinUI's
# (0.55, 0.55, 0, 1): it covers more than half of the way in three frames, and in something large that looks like a
# leap. This one is halfway as soon, at an even pace
EASE_EVEN = bezier(0.25, 0.1, 0.25, 1)
EASE_AWAY = bezier(0.3, 0, 1, 1)          # speeds up
EASE_GROW = bezier(0, 0, 0, 1)            # Windows' "fast out, slow in"
EASE_SHRINK = bezier(0.1, 0.9, 0.2, 1.0)  # c_frame2 of WinUI's NavigationView

# An icon that turns into another one is a drawing to look at, not an answer to wait for: longer than the 0.25 s of the
# controls, and at an even pace. With their curve, almost all of it goes by in the first 0.1 s
ICON_DURATION = 0.45
ICON_EASE = bezier(0.4, 0.1, 0.3, 1)


class _Line(Gtk.Widget):

    __gtype_name__ = "SdSlidingLine"

    def __init__(self, is_round):
        super().__init__(can_target=False, can_focus=False)
        self.add_css_class("sd-sliding-line")
        self.is_round = is_round
        self.rects = ()

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        for x, y, width, height in self.rects:
            bounds = Graphene.Rect().init(x, y, width, height)
            corner = min(width, height) / 2 if self.is_round else 0
            radius = Graphene.Size().init(corner, corner)
            rounded = Gsk.RoundedRect()
            rounded.init(bounds, radius, radius, radius, radius)
            snapshot.push_rounded_clip(rounded)
            snapshot.append_color(self.get_color(), bounds)
            snapshot.pop()


class SlidingLine:
    """The line that goes from one to another in a row of tabs (horizontal) or a list of sections (vertical).

    host: the widget that holds the tabs; it goes into an overlay, which is .widget (put that where the host was).
    line_rect(item): where the line of a chosen item is, in the host's coordinates, as (x, y, width, height)."""

    def __init__(self, host, line_rect, vertical=False):

        self.host = host
        self.line_rect = line_rect
        self.vertical = vertical
        self.line = _Line(is_round=vertical)  # as each of them is in the CSS: the ends don't change as it stops
        self.widget = Gtk.Overlay(child=host)
        self.widget.add_overlay(self.line)
        self.widget.set_measure_overlay(self.line, False)
        self.host.add_css_class("sd-slide-host")
        self.motion = Motion(self.line, DURATION, self._on_step, self._finish)
        self.knock_motion = Motion(self.line, KNOCK_DURATION, self._on_knock_step, self._finish, delays_work=False)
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

        self.knock_motion.stop()
        self.from_rect, self.to_rect = from_rect, to_rect
        self.host.add_css_class("sd-sliding")
        self.line.rects = (from_rect,)
        self.line.queue_draw()

        self.motion.start()

    def knock(self, item):
        """You are already there: the line shrinks towards its middle and springs back."""

        settings = Gtk.Settings.get_default()

        if settings is not None and not settings.props.gtk_enable_animations:
            return

        if self.motion.is_running() or self.knock_motion.is_running() or not item.get_mapped():
            return

        self.to_rect = self.line_rect(item)

        if self.to_rect is None:
            return

        self.host.add_css_class("sd-sliding")
        self.line.rects = (self.to_rect,)
        self.line.queue_draw()
        self.knock_motion.start(is_ready=True)

    def _on_knock_step(self, progress):
        self.line.rects = (self._from_the_middle(self.to_rect, 1 - LINE_KNOCK * get_knock(progress)),)
        self.line.queue_draw()

    def _on_step(self, progress):

        elapsed = progress * DURATION
        old_size = 1 - EASE_AWAY(min(elapsed / SHRINK_TIME, 1))
        new_size = EASE_GROW(max(0, elapsed - GROW_START) / GROW_TIME)
        self.line.rects = tuple(
            self._from_the_middle(rect, size)
            for rect, size in ((self.from_rect, old_size), (self.to_rect, new_size)) if size > 0)
        self.line.queue_draw()

    def _from_the_middle(self, rect, size):
        """The line with a part of its length (0 to 1), centred where it was."""

        x, y, width, height = rect

        if self.vertical:
            return x, y + height * (1 - size) / 2, width, height * size

        return x + width * (1 - size) / 2, y, width * size, height

    def _finish(self):

        self.line.rects = ()
        self.line.queue_draw()
        self.host.remove_css_class("sd-sliding")


def widget_rect(widget, host):
    """The bounds of widget in host's coordinates, or None."""

    success, bounds = widget.compute_bounds(host)

    if not success:
        return None

    return bounds.get_x(), bounds.get_y(), bounds.get_width(), bounds.get_height()
