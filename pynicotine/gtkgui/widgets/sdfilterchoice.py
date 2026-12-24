# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A filter of the search results picked from a list in plain words ("5 to 8 min"), instead of writing its condition
(">5:00 <=8:00"). "Customize…", at the end, swaps the list for the field where any condition can be written."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import set_name


class FilterChoice:
    """combobox is the editable field of the filter, which keeps the condition; options are (condition, words)."""

    def __init__(self, name, combobox, field, options, on_changed):

        self.combobox = combobox
        self.options = options
        self.on_changed = on_changed
        self._updating = False

        self.dropdown = create_dropdown(
            [_("Any value")] + [text for _condition, text in options] + [_("Customize…")])
        self.dropdown.set_valign(Gtk.Align.CENTER)
        set_name(self.dropdown, name)
        self.dropdown.connect("notify::selected", self._on_selected)

        # As narrow as the list: one takes the place of the other
        self.widget = Gtk.Stack(hexpand=True, hhomogeneous=True, vhomogeneous=True)
        self.widget.add_named(self.dropdown, "list")
        self.widget.add_named(field, "field")

    def reset(self):
        """Shows the list if it has words for the condition, otherwise the field."""

        condition = self.combobox.get_text().strip()
        position = next((index for index, (option, _text) in enumerate(self.options, start=1)
                         if option == condition), 0)

        self._updating = True
        self.dropdown.set_selected(position)
        self._updating = False
        self.widget.set_visible_child_name("field" if condition and not position else "list")

    def sync(self):
        """The filters have changed. A field that's being written in isn't taken away."""

        if self.widget.get_visible_child_name() == "list":
            self.reset()

    def _on_selected(self, *_args):

        if self._updating:
            return

        position = self.dropdown.get_selected()

        if position > len(self.options):
            # The field starts with the condition there was, as an example to change
            self.widget.set_visible_child_name("field")
            GLib.idle_add(self._focus_field)
            return

        self.combobox.set_text(self.options[position - 1][0] if position else "")
        self.on_changed()

    def _focus_field(self):
        self.combobox.grab_focus()
        self.combobox.entry.set_position(-1)
        return False
