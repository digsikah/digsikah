# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A time of the day in one control, as WinUI's TimePicker: the field shows "9:00" and its flyout has a column of hours
and one of minutes. A click is enough, as in the drop-down lists beside it: there's no ✓ to press at the end."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import FIELD_LIST_GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap

MINUTE_STEP = 5


def parse_time(value):
    """"09:30" → (9, 30). Midnight if it isn't a time."""

    hours, _separator, minutes = str(value or "").partition(":")

    try:
        return min(max(int(hours), 0), 23), min(max(int(minutes), 0), 59)
    except ValueError:
        return 0, 0


def format_time(value):
    """"09:30" → "9:30", as the hours are written everywhere."""

    hours, minutes = parse_time(value)
    return f"{hours}:{minutes:02d}"


class TimePicker(Gtk.MenuButton):

    __gtype_name__ = "DigsikahTimePicker"

    LIST_HEIGHT = 240  # Seven rows and a half: the cut one says there's more below

    def __init__(self, name, value, on_changed):

        super().__init__(valign=Gtk.Align.CENTER)
        self.sd_name = name
        self.on_changed = on_changed
        self._updating = False
        self.hours, self.minutes = parse_time(value)
        # A minute set by hand in the config file stays on the list
        self.minute_values = sorted(set(range(0, 60, MINUTE_STEP)) | {self.minutes})

        content = Gtk.Box(spacing=8)
        self.label = Gtk.Label(xalign=0, hexpand=True, width_chars=5)
        content.append(self.label)
        arrow = Gtk.Image(icon_name="sd-chevron-down-symbolic")
        add_css_class(arrow, "sd-field-arrow")
        content.append(arrow)
        self.set_child(content)
        add_css_class(self, "sd-field-button")
        add_css_class(self, "sd-time-picker")
        add_css_class(self, "sd-chevron-menu")

        columns = Gtk.Box(spacing=4)
        self.hour_list = self._create_column(columns, _("Hour"), [str(hour) for hour in range(24)])
        columns.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        self.minute_list = self._create_column(columns, _("Minute"), [f"{value:02d}" for value in self.minute_values])

        popover = Gtk.Popover(child=columns, has_arrow=False)
        add_css_class(popover, "sd-time-flyout")
        set_flyout_gap(popover, FIELD_LIST_GAP)
        popover.connect("map", self._on_map)
        self.set_popover(popover)
        self._show_time()

        self.hour_list.connect("row-selected", self._on_selected)
        self.minute_list.connect("row-selected", self._on_selected)
        # The minutes are the last thing to choose
        self.minute_list.connect("row-activated", lambda *_args: self.popdown())

    def _create_column(self, columns, name, texts):

        list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        list_box.update_property([Gtk.AccessibleProperty.LABEL], [name])
        add_css_class(list_box, "sd-time-list")

        for text in texts:
            list_box.append(Gtk.ListBoxRow(child=Gtk.Label(label=text, xalign=0.5)))

        scrolled = Gtk.ScrolledWindow(child=list_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      vscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                      height_request=self.LIST_HEIGHT)
        list_box.sd_scrolled = scrolled
        columns.append(scrolled)
        return list_box

    def _show_time(self):

        text = f"{self.hours}:{self.minutes:02d}"
        self.label.set_label(text)
        set_name(self, f"{self.sd_name} {text}")
        self._updating = True
        self.hour_list.select_row(self.hour_list.get_row_at_index(self.hours))
        self.minute_list.select_row(self.minute_list.get_row_at_index(self.minute_values.index(self.minutes)))
        self._updating = False

    def set_time(self, value):
        """From outside: a minute that isn't on the list keeps the time there was."""

        hours, minutes = parse_time(value)

        if minutes in self.minute_values:
            self.hours, self.minutes = hours, minutes
            self._show_time()

    def _on_selected(self, _list_box, row):

        hour_row, minute_row = self.hour_list.get_selected_row(), self.minute_list.get_selected_row()

        if self._updating or row is None or hour_row is None or minute_row is None:
            return

        hours, minutes = hour_row.get_index(), self.minute_values[minute_row.get_index()]

        if (hours, minutes) == (self.hours, self.minutes):
            return

        self.hours, self.minutes = hours, minutes
        self._show_time()
        self.on_changed(f"{hours:02d}:{minutes:02d}")

    def _on_map(self, *_args):
        """The chosen hour and minute in the middle of their columns, with the focus on the hour."""

        def centre():

            for list_box in (self.hour_list, self.minute_list):
                row = list_box.get_selected_row()
                adjustment = list_box.sd_scrolled.get_vadjustment()
                height = row.get_height()
                adjustment.set_value(row.get_index() * height - (adjustment.get_page_size() - height) / 2)

            self.hour_list.get_selected_row().grab_focus()
            return GLib.SOURCE_REMOVE

        idle_add(centre)
