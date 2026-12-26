# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The drop-down list of the whole program, shaped like WinUI's ComboBox. The field is as wide as the option
it shows, without a gap before the ⌄, and its list as wide as the longest one, lined up with the field on the side where
there's room. The chosen option only has the accent pill: GTK adds a ✓ after the text as well."""

from gi.repository import Gtk
from gi.repository import Pango


def create_dropdown(options=(), can_shrink=False, is_mixed=False, keeps_width=False, get_details=None, **properties):
    """can_shrink is for options of any length (names of folders): the field cuts them with … when there's no room, and
    the list shows them whole. With is_mixed the first option only says that the things it's about
    differ ("Mixed"): it can't be chosen from the list. keeps_width makes the field as wide as its longest option,
    whichever is chosen: for the ones with something to click right after them, which would move. get_details()
    gives a grey text for each option, that only the list shows, at its right; it's asked again each time it opens."""

    dropdown = Gtk.DropDown(model=Gtk.StringList.new(list(options)), **properties)
    ellipsize = Pango.EllipsizeMode.END if can_shrink else Pango.EllipsizeMode.NONE

    # With keeps_width. Never shown: it holds every option, one per line, so it's as wide as the longest one
    sizer = Gtk.Label(ellipsize=ellipsize, max_width_chars=30 if can_shrink else -1,
                      accessible_role=Gtk.AccessibleRole.PRESENTATION)

    def update_sizer(*_args):
        model = dropdown.get_model()
        options = [model.get_string(index) for index in range(model.get_n_items())] if model is not None else []
        sizer.set_text("\n".join(options))

    def on_field_setup(_factory, list_item):

        stack = Gtk.Stack(hhomogeneous=True, vhomogeneous=False, accessible_role=Gtk.AccessibleRole.GENERIC)
        label = Gtk.Label(xalign=0, ellipsize=ellipsize, max_width_chars=30 if can_shrink else -1)
        stack.add_named(label, "option")

        if keeps_width:
            if sizer.get_parent() is not None:
                sizer.get_parent().remove(sizer)

            stack.add_named(sizer, "sizer")

        stack.sd_label = label
        list_item.set_child(stack)

    def on_field_bind(_factory, list_item):
        list_item.get_child().sd_label.set_text(list_item.get_item().get_string())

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

    def update_details(*_args):

        details = get_details()

        for position, label in detail_labels.items():
            label.set_text(details[position])

    field_factory = Gtk.SignalListItemFactory()
    field_factory.connect("setup", on_field_setup)
    field_factory.connect("bind", on_field_bind)

    list_factory = Gtk.SignalListItemFactory()
    list_factory.connect("setup", on_list_setup)
    list_factory.connect("bind", on_list_bind)

    if get_details is not None:
        dropdown.get_last_child().connect("show", update_details)

    update_sizer()
    dropdown.connect("notify::model", update_sizer)
    dropdown.set_factory(field_factory)
    dropdown.set_list_factory(list_factory)
    return dropdown
