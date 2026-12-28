# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The rows of a dialog (File Properties, Ban…): a picture, a name with what there is to know in grey, and a button or
a switch, if there is anything to do. They're the same in all of them."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.theme import add_css_class


class DialogRow:
    """The picture and the control are level with the middle of the texts, in one line or in several."""

    def __init__(self, start_widget, end_widget, title="", text_widget=None):

        self.widget = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8)
        start_widget.set_size_request(32, 32)
        start_widget.set_halign(Gtk.Align.CENTER)
        start_widget.set_valign(Gtk.Align.CENTER)
        self.widget.append(start_widget)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        self.title_label = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        full_text_when_cut(self.title_label)
        texts.append(self.title_label)
        texts.append(text_widget)
        self.widget.append(texts)

        if end_widget is not None:
            end_widget.set_valign(Gtk.Align.CENTER)
            self.widget.append(end_widget)


def dialog_row_icon(icon_name):
    """An icon in a row, as large as those of the cards of Settings, in the place of a person's picture."""
    return Gtk.Image(icon_name=icon_name, pixel_size=20)


class DialogRows:
    """The list of rows, with a line above each one. The line ends end_space before the edge of the list."""

    def __init__(self, end_space=0):

        self.end_space = end_space
        self.widget = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.widget.set_header_func(self._add_line)
        add_css_class(self.widget, "sd-dialog-rows")

    def create_line(self):

        line = Gtk.Box(margin_end=self.end_space)
        add_css_class(line, "sd-dialog-line")
        return line

    def _add_line(self, row, _previous_row):
        if row.get_header() is None:
            row.set_header(self.create_line())

    def append(self, row):

        self.widget.append(row.widget)
        list_row = row.widget.get_parent()
        list_row.set_activatable(False)
        list_row.set_focusable(False)
