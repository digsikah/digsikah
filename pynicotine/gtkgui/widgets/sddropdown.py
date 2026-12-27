# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The drop-down list of the whole program, shaped like WinUI's ComboBox. The field is as wide as the option
it shows, without a gap before the ⌄, and its list as wide as the longest one, lined up with the field on the side where
there's room. The chosen option only has the accent pill: GTK adds a ✓ after the text as well."""

from gi.repository import Gtk
from gi.repository import Pango


def create_dropdown(options=(), can_shrink=False, is_mixed=False, get_details=None, **properties):
    """can_shrink is for options of any length (names of folders): the field cuts them with … when there's no room, and
    the list shows them whole. With is_mixed the first option only says that the things it's about
    differ ("Mixed"): it can't be chosen from the list. get_details() gives a grey text for each option, that only the
    list shows, at its right; it's asked again each time it opens. What is clicked right beside a drop-down goes before
    it, not after: its width changes with the option."""

    dropdown = Gtk.DropDown(model=Gtk.StringList.new(list(options)), **properties)
    ellipsize = Pango.EllipsizeMode.END if can_shrink else Pango.EllipsizeMode.NONE

    def on_field_setup(_factory, list_item):
        list_item.set_child(Gtk.Label(xalign=0, ellipsize=ellipsize, max_width_chars=30 if can_shrink else -1))

    def on_field_bind(_factory, list_item):
        list_item.get_child().set_text(list_item.get_item().get_string())

    detail_labels = {}

    def on_list_setup(_factory, list_item):

        row = Gtk.Box(spacing=24)
        row.append(Gtk.Label(xalign=0, hexpand=True))
        list_item.set_child(row)

        if get_details is not None:
            detail_label = Gtk.Label(xalign=1)
            detail_label.add_css_class("sd-t2")
            row.append(detail_label)

    def on_list_bind(_factory, list_item):

        position = list_item.get_position()
        row = list_item.get_child()
        is_choice = not is_mixed or position > 0
        list_item.set_activatable(is_choice)
        list_item.set_selectable(is_choice)
        row.set_sensitive(is_choice)
        row.get_first_child().set_text(list_item.get_item().get_string())

        if get_details is not None:
            detail_labels[position] = row.get_last_child()
            update_details()

    def on_list_unbind(_factory, list_item):

        # A list that changes can get shorter: its old rows have no details any more
        position = list_item.get_position()

        if list_item.get_child() is not None and detail_labels.get(position) is list_item.get_child().get_last_child():
            del detail_labels[position]

    def update_details(*_args):

        details = get_details()

        for position, label in detail_labels.items():
            if position < len(details):
                label.set_text(details[position])

    field_factory = Gtk.SignalListItemFactory()
    field_factory.connect("setup", on_field_setup)
    field_factory.connect("bind", on_field_bind)

    list_factory = Gtk.SignalListItemFactory()
    list_factory.connect("setup", on_list_setup)
    list_factory.connect("bind", on_list_bind)
    list_factory.connect("unbind", on_list_unbind)

    if get_details is not None:
        dropdown.get_last_child().connect("show", update_details)

    dropdown.set_factory(field_factory)
    dropdown.set_list_factory(list_factory)
    return dropdown
