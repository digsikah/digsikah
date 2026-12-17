# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-777: the template of Social's pages (Rooms; Following and Discover after it): a list box of 360 px on the left,
with its 48 px header, view chips and two-line rows, and the chosen item on the right, with its 48 px header, a few
grey facts and the empty/waiting state. The same pieces everywhere (D-751)."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import shrinkable
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize

LIST_WIDTH = 360  # D-623: side lists are 360 px


def _card_header(title_label, trailing=None):
    """A box's 48 px header (D-625) with the line under it. Returns (holder to append, header box)."""

    header = Gtk.Box(spacing=8, visible=True)
    add_css_class(header, "sd-card-header")
    add_css_class(header, "sd-template-header")
    header.append(title_label)

    if trailing is not None:
        header.append(trailing)

    holder = shrinkable(header)
    holder.set_vexpand(False)
    line = Gtk.Box(can_target=False, visible=True)
    add_css_class(line, "sd-header-line")
    return holder, line, header


class ListCard:
    """The left box: title, an optional button on the right of the header, view chips and the list.

    chips: [(key, label, tooltip or None)]; on_chip(key) runs when another one is chosen."""

    def __init__(self, title, trailing=None, chips=None, on_chip=None):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-list")
        self.widget.set_size_request(LIST_WIDTH, -1)

        self.title = Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3, visible=True)
        add_css_class(self.title, "sd-box-title")
        holder, line, self.header = _card_header(self.title, trailing)
        self.widget.append(holder)
        self.widget.append(line)

        self.chips = {}
        self.chip_counts = {}
        self.current_chip = None
        self._on_chip = on_chip

        if chips:
            row = Gtk.Box(spacing=8, visible=True)
            add_css_class(row, "sd-template-chips")
            group = None

            for key, label, tooltip in chips:
                content = Gtk.Box(spacing=6, visible=True)
                content.append(Gtk.Label(label=label, visible=True))
                count = Gtk.Label(visible=False)
                add_css_class(count, "sd-t2")
                content.append(count)
                chip = Gtk.ToggleButton(child=content, valign=Gtk.Align.CENTER, visible=True,
                                        tooltip_text=tooltip, active=group is None)
                add_css_class(chip, "sd-chip")
                add_css_class(chip, "sd-view-chip")  # D-394: picks a view, so neutral

                if group is None:
                    group = chip
                    self.current_chip = key
                else:
                    chip.set_group(group)

                chip.connect("toggled", self._on_chip_toggled, key)
                row.append(chip)
                self.chips[key] = chip
                self.chip_counts[key] = count

            self.widget.append(row)

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False,
                                visible=True)
        add_css_class(self.list, "sd-discover-people")  # D-760: the two-line rows of Discover
        add_css_class(self.list, "sd-template-rows")
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        self.body.append(self.list)
        self.state = StateView()
        self.state.widget.set_visible(False)
        self.body.append(self.state.widget)
        self.scrolled = Gtk.ScrolledWindow(child=self.body, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                           visible=True)
        self.widget.append(self.scrolled)

    def _on_chip_toggled(self, chip, key):

        if not chip.get_active():
            return

        self.current_chip = key

        if self._on_chip is not None:
            self._on_chip(key)

    def set_chip_count(self, key, count):

        label = self.chip_counts[key]
        label.set_text(humanize(count) if count else "")
        label.set_visible(bool(count))

    def select_chip(self, key):
        self.chips[key].set_active(True)

    def show_state(self, show):
        """The list's empty/waiting/error screen instead of its rows (the caller fills self.state)."""
        self.list.set_visible(not show)
        self.state.widget.set_visible(show)


def two_line_row(icon_name, title, line, tags=()):
    """A row of the template: a 32 px round icon (the place of a picture), the title over a grey line, and small
    widgets (a «You're in» tag, a pin) after the title. Returns (row, title label, grey line label)."""

    row = Gtk.ListBoxRow(visible=True)
    box = Gtk.Box(spacing=10, margin_top=8, margin_bottom=8, visible=True)
    add_css_class(box, "sd-template-row")

    icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER, visible=True)
    add_css_class(icon, "sd-template-row-icon")
    box.append(icon)

    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                    visible=True)
    top = Gtk.Box(spacing=6, visible=True)
    title_label = Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3, visible=True)
    add_css_class(title_label, "sd-person-name")
    top.append(title_label)

    for tag in tags:
        top.append(tag)

    texts.append(top)
    line_label = Gtk.Label(label=line, xalign=0, ellipsize=3, visible=True, tooltip_text=line)
    add_css_class(line_label, "sd-t2")
    texts.append(line_label)
    box.append(texts)
    row.set_child(box)
    return row, title_label, line_label


class DetailCard:
    """The right box: the chosen item's name and its buttons in the 48 px header, the facts we know in grey
    under it, and the state screen for what we don't (no invented blocks to fill the space)."""

    def __init__(self, icon_name="sd-search-symbolic"):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-detail")

        self.title = Gtk.Label(xalign=0, hexpand=True, ellipsize=3, visible=True)
        add_css_class(self.title, "sd-box-title")
        self.actions = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER, visible=True)
        holder, line, self.header = _card_header(self.title, self.actions)
        self.widget.append(holder)
        self.widget.append(line)

        self.facts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, visible=False)
        add_css_class(self.facts, "sd-template-facts")
        self.widget.append(self.facts)

        self.state = StateView(icon_name)
        self.state.widget.set_visible(True)
        self.widget.append(self.state.widget)

    def set_facts(self, lines):

        while (child := self.facts.get_first_child()) is not None:
            self.facts.remove(child)

        for text in lines:
            label = Gtk.Label(label=text, xalign=0, wrap=True, visible=True)
            add_css_class(label, "sd-t2")
            self.facts.append(label)

        self.facts.set_visible(bool(lines))
