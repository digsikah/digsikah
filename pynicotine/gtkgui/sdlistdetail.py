# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-777: the template of Social's pages (Rooms; Following and Discover after it): a list box of 360 px on the left,
with its 48 px header, view chips and two-line rows, and the chosen item on the right, with its 48 px header, a few
grey facts and the empty/waiting state. The same pieces everywhere (D-751)."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize

LIST_WIDTH = 360  # D-623: side lists are 360 px


class ListCard:
    """The left box: title, an optional button on the right of the header, view chips and the list.

    chips: [(key, label, tooltip or None)]; on_chip(key) runs when another one is chosen."""

    def __init__(self, title, trailing=None, chips=None, on_chip=None):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-list")
        self.widget.set_size_request(LIST_WIDTH, -1)

        # Coherència 17-12 (D-779): the header of every box. D-830: 16 px from the sides, as the box of Social on its
        # left and the details on its right; the chips and what's inside the rows start on the same line
        self.header, self.title = card_header(self.widget, title)
        add_css_class(self.header, "sd-template-header")

        if trailing is not None:
            trailing.set_valign(Gtk.Align.CENTER)
            self.header.append(trailing)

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
            self.chips_row = row
            self.chips_allowed = True

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False,
                                visible=True)
        add_css_class(self.list, "sd-discover-people")  # D-760: the two-line rows of Discover
        add_css_class(self.list, "sd-template-rows")
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        self.body.append(self.list)
        self.state = StateView(two_line_skeleton=True)
        self.state.widget.set_visible(False)
        self.body.append(self.state.widget)
        self.scrolled = Gtk.ScrolledWindow(child=self.body, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                           visible=True)
        self.widget.append(self.scrolled)

    def _on_chip_toggled(self, chip, key):

        if not chip.get_active():
            return

        self.current_chip = key
        self._update_chips_visibility()

        if self._on_chip is not None:
            self._on_chip(key)

    def set_chip_count(self, key, count):

        label = self.chip_counts[key]
        label.set_text(humanize(count) if count else "")
        label.set_visible(bool(count))
        self._update_chips_visibility()

    def set_chips_allowed(self, allowed):
        """The owner hides the chips in a view that has none (Following's banned list)."""

        self.chips_allowed = allowed
        self._update_chips_visibility()

    def _update_chips_visibility(self):
        """D-796: as the chips of Transfers (D-641): a chip with nothing in it is hidden, unless it's the one chosen,
        and a chip alone is no choice, so the row goes. Before, an empty Following showed «All · With news ·
        Suggested» over «You don't follow anyone yet»."""

        if not self.chips:
            return

        visible = 0

        for key, chip in self.chips.items():
            shown = chip.get_active() or self.chip_counts[key].get_visible()
            chip.set_visible(shown)
            visible += shown

        self.chips_row.set_visible(self.chips_allowed and visible > 1)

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
    # Repàs b3942a4: no grey line yet (Following, before their numbers come): the name stays centred on the
    # picture instead of over an empty line
    line_label = Gtk.Label(label=line, xalign=0, ellipsize=3, visible=bool(line), tooltip_text=line or None)
    add_css_class(line_label, "sd-t2")
    texts.append(line_label)
    box.append(texts)
    row.set_child(box)
    return row, title_label, line_label


class DetailCard:
    """The right box: the chosen item as the short head of Discover and Following (D-776, D-781): a 72 px circle,
    the name, a grey line with what we know and the buttons under it. Under the head, one section: a title, a grey
    text and, if there is one, a view that fills the rest (what you saw in a room). With nothing chosen, the state
    screen. No invented blocks to fill the space (Sales abans d'entrar, 17-12)."""

    def __init__(self, icon_name="sd-search-symbolic"):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-detail")

        # D-776: 16 px from the card's edges and 12 between blocks, as the profile beside a chat
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=16, margin_end=16,
                            margin_top=16, margin_bottom=16, vexpand=True, visible=False)
        self.widget.append(self.body)

        head = Gtk.Box(spacing=16, vexpand=False, visible=True)  # the spacer in it fills only the circle's height
        circle = Gtk.Box(overflow=Gtk.Overflow.HIDDEN, valign=Gtk.Align.START, hexpand=False, visible=True)
        circle.set_size_request(72, 72)
        add_css_class(circle, "sd-chat-profile-picture")
        add_css_class(circle, "sd-template-picture")
        self.icon = Gtk.Image(icon_name=icon_name, pixel_size=32, hexpand=True, halign=Gtk.Align.CENTER,
                              valign=Gtk.Align.CENTER, visible=True)
        circle.append(self.icon)
        head.append(circle)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, vexpand=False,
                        visible=True)
        self.title = Gtk.Label(xalign=0, ellipsize=3, visible=True)
        add_css_class(self.title, "sd-user-card-name")
        texts.append(self.title)
        self.line = Gtk.Label(xalign=0, wrap=True, visible=True)
        add_css_class(self.line, "sd-t2")
        texts.append(self.line)
        texts.append(Gtk.Box(vexpand=True, visible=True))
        self.actions = Gtk.Box(spacing=8, visible=True)
        texts.append(self.actions)
        head.append(texts)
        self.body.append(head)

        # The section under the head: the same title and grey text as the profile's sections (sdprofile)
        self.section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, vexpand=True,
                               visible=True)
        section_header = Gtk.Box(spacing=8, visible=True)
        self.section_title = Gtk.Label(xalign=0, hexpand=True, wrap=True, visible=True)
        add_css_class(self.section_title, "sd-profile-card-title")
        section_header.append(self.section_title)
        self.section_note = Gtk.Label(visible=False)
        add_css_class(self.section_note, "sd-t2")
        add_css_class(self.section_note, "sd-small")
        section_header.append(self.section_note)
        self.section.append(section_header)
        self.section_text = Gtk.Label(xalign=0, wrap=True, visible=True)
        add_css_class(self.section_text, "sd-t2")
        self.section.append(self.section_text)
        self.view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, margin_top=8,
                                       visible=False)
        add_css_class(self.view, "sd-template-view")
        self.section.append(self.view)
        self.body.append(self.section)

        self.state = StateView(icon_name)
        self.state.widget.set_visible(True)
        self.widget.append(self.state.widget)

    def show_item(self, title, line, section_title, section_text, note=None, show_view=False):

        self.state.widget.set_visible(False)
        self.body.set_visible(True)
        self.title.set_text(title)
        self.title.set_tooltip_text(title)
        self.line.set_text(line)
        self.line.set_visible(bool(line))
        self.section_title.set_text(section_title)
        self.section_note.set_text(note or "")
        self.section_note.set_visible(bool(note))
        self.section_text.set_text(section_text)
        self.section_text.set_visible(bool(section_text))
        self.view.set_visible(show_view)
        self.section.set_vexpand(show_view)

    def show_nothing(self, text):
        """Nothing chosen: the state screen alone (empty text when the list on the left already says why)."""

        self.body.set_visible(False)
        # With no text the box is empty, as Following: a lone icon read as a broken screen
        self.state.widget.set_visible(bool(text))
        self.state.show_empty(text)
