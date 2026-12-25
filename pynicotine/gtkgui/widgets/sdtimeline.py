# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A bar of the 24 hours of the day that shows when a schedule applies, as the Timeline of PowerToys' LightSwitch:
the hours in the accent colour, a mark for now, and the hours under it, each one centred under its point."""

import time

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class

DAY_MINUTES = 24 * 60
NOW_WIDTH = 2


def parse_time(value):
    """"09:00" → 540 minutes. None if it isn't a time."""

    hours, _separator, minutes = str(value or "").partition(":")

    try:
        return (int(hours) % 24) * 60 + min(max(int(minutes or 0), 0), 59)
    except ValueError:
        return None


def get_lit_ranges(start, end):
    """The parts of the day inside the schedule, in minutes. The same rule as the schedule itself (sdslowdown): it can
    cross midnight, and start == end is never."""

    if start is None or end is None or start == end:
        return []

    if start < end:
        return [(start, end)]

    return [(minutes_from, minutes_to) for minutes_from, minutes_to in ((0, end), (start, DAY_MINUTES))
            if minutes_from < minutes_to]


def get_position(minute, width):
    """How far along a bar of this width a minute of the day is."""
    return round(minute * width / DAY_MINUTES)


class DayLine(Gtk.Widget):
    """Puts its children where they fall on a day. GTK's boxes can't: they give the pixels left over by the division to
    the first children, which moved everything up to 20 minutes to the right."""

    __gtype_name__ = "DigsikahDayLine"

    def __init__(self, **properties):
        super().__init__(hexpand=True, **properties)
        self.children = []  # (widget, start, end) in minutes; with end None, it's centred on start

    def add(self, widget, start, end=None):
        widget.set_parent(self)
        self.children.append((widget, start, end))

    def clear(self):

        for widget, _start, _end in self.children:
            widget.unparent()

        self.children = []

    def do_measure(self, orientation, _for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            return 0, 0, -1, -1

        height = max((widget.measure(orientation, -1)[1] for widget, _start, _end in self.children), default=0)
        return height, height, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        for widget, start, end in self.children:
            minimum, natural, _min_baseline, _nat_baseline = widget.measure(Gtk.Orientation.HORIZONTAL, -1)

            if end is None:
                # Whole at both ends of the day
                child_width = natural
                left = max(min(get_position(start, width) - child_width // 2, width - child_width), 0)
            else:
                left = get_position(start, width)
                child_width = max(get_position(end, width) - left, minimum)

            position = Graphene.Point()
            position.x = left
            position.y = 0
            widget.allocate(child_width, height, -1, Gsk.Transform().translate(position))

    def do_dispose(self):
        self.clear()


class ScheduleTimeline:

    def __init__(self, get_times):
        """get_times() returns ("HH:MM", "HH:MM") of the schedule."""

        self.get_times = get_times

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=16, margin_end=16,
                              margin_top=4, margin_bottom=12)
        add_css_class(self.widget, "sd-timeline")

        self.track = DayLine(overflow=Gtk.Overflow.HIDDEN, accessible_role=Gtk.AccessibleRole.IMG)
        add_css_class(self.track, "sd-timeline-bar")

        hours = DayLine(accessible_role=Gtk.AccessibleRole.PRESENTATION)

        for hour in (0, 6, 12, 18, 24):
            label = Gtk.Label(label=f"{hour}:00")
            add_css_class(label, "sd-t2")
            add_css_class(label, "sd-small")
            hours.add(label, hour * 60)

        self.widget.append(self.track)
        self.widget.append(hours)
        self.widget.connect("map", lambda *_args: self.refresh())

    def refresh(self):

        start_text, end_text = self.get_times()
        start = parse_time(start_text)
        end = parse_time(end_text)

        self.track.clear()

        for minutes_from, minutes_to in get_lit_ranges(start, end):
            lit = Gtk.Box()
            add_css_class(lit, "sd-timeline-lit")
            self.track.add(lit, minutes_from, minutes_to)

        local_time = time.localtime()
        now = Gtk.Box(width_request=NOW_WIDTH)
        add_css_class(now, "sd-timeline-now")
        self.track.add(now, local_time.tm_hour * 60 + local_time.tm_min)

        if start is None or end is None or start == end:
            text = _("The schedule is empty: the start and end are the same")
        else:
            text = _("Uploads are limited every day from %(start)s to %(end)s") % {
                "start": start_text, "end": end_text}

        self.track.set_tooltip_text(text)
        self.track.update_property([Gtk.AccessibleProperty.LABEL], [text])
