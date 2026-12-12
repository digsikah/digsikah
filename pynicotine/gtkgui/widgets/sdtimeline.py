# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A bar of the 24 hours of the day that shows when a schedule applies (D-451), as the Timeline of PowerToys'
LightSwitch: the hours in the accent colour, a mark for now, and 0:00, 6:00, 12:00 and 18:00 under it.

Made of 96 slots of 15 minutes that share the width equally, so it needs no drawing and takes the colours of
the theme. A slot is lit when most of it is inside the schedule."""

import time

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class

SLOT_MINUTES = 15
NUM_SLOTS = 24 * 60 // SLOT_MINUTES


def parse_time(value):
    """«09:00» → 540 minutes. None if it isn't a time."""

    hours, _separator, minutes = str(value or "").partition(":")

    try:
        return (int(hours) % 24) * 60 + min(max(int(minutes or 0), 0), 59)
    except ValueError:
        return None


def is_minute_inside(minute, start, end):
    """The same rule as the schedule itself (sdslowdown): it can cross midnight; start == end is never."""

    if start is None or end is None or start == end:
        return False

    if start < end:
        return start <= minute < end

    return minute >= start or minute < end


class ScheduleTimeline:

    def __init__(self, get_times):
        """get_times() returns («HH:MM», «HH:MM») of the schedule."""

        self.get_times = get_times

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=16, margin_end=16,
                              margin_top=4, margin_bottom=12)
        add_css_class(self.widget, "sd-timeline")

        self.track = Gtk.Box(homogeneous=True, hexpand=True, overflow=Gtk.Overflow.HIDDEN)
        add_css_class(self.track, "sd-timeline-bar")
        self.slots = []

        for _index in range(NUM_SLOTS):
            slot = Gtk.Box()
            add_css_class(slot, "sd-timeline-slot")
            self.track.append(slot)
            self.slots.append(slot)

        # The hours under the bar: 0:00, 6:00, 12:00 and 18:00 where they fall, and 24:00 at the end
        hours = Gtk.Overlay()
        quarters = Gtk.Box(homogeneous=True, hexpand=True)

        for hour in (0, 6, 12, 18):
            label = Gtk.Label(label=f"{hour}:00", xalign=0)
            add_css_class(label, "sd-t2")
            add_css_class(label, "sd-small")
            quarters.append(label)

        hours.set_child(quarters)
        end_label = Gtk.Label(label="24:00", halign=Gtk.Align.END)
        add_css_class(end_label, "sd-t2")
        add_css_class(end_label, "sd-small")
        hours.add_overlay(end_label)

        self.widget.append(self.track)
        self.widget.append(hours)
        self.widget.connect("map", lambda *_args: self.refresh())

    def refresh(self):

        start_text, end_text = self.get_times()
        start = parse_time(start_text)
        end = parse_time(end_text)

        local_time = time.localtime()
        now_slot = (local_time.tm_hour * 60 + local_time.tm_min) // SLOT_MINUTES

        for index, slot in enumerate(self.slots):
            # The middle of the slot decides
            middle = index * SLOT_MINUTES + SLOT_MINUTES // 2

            if is_minute_inside(middle, start, end):
                add_css_class(slot, "sd-on")
            else:
                remove_css_class(slot, "sd-on")

            if index == now_slot:
                add_css_class(slot, "sd-now")
            else:
                remove_css_class(slot, "sd-now")

        if start is None or end is None or start == end:
            text = _("The schedule is empty: the start and end are the same")
        else:
            text = _("Uploads are limited every day from %(start)s to %(end)s") % {
                "start": start_text, "end": end_text}

        self.track.set_tooltip_text(text)
        self.track.update_property([Gtk.AccessibleProperty.LABEL], [text])
