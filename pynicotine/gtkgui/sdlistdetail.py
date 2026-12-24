# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The layout of Social's pages (Rooms, Following and Discover): a 360 px list box on the left, with its 48 px
header, view chips and two-line rows, and the chosen item on the right, with its 48 px header, a few grey facts
and the empty/waiting state. The same pieces everywhere."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize

LIST_WIDTH = 360  # Side lists are 360 px
# The box on the right is no wider than this, and what's left of a wide window stays empty beside it. The name column of
# the folders stretches up to about 470 px (an "Artist — 1971 - Album" name fits whole) and the format, the size and
# Download stay right after it; the buttons of the header stay near the name
DETAIL_MAX_WIDTH = 880
DETAIL_SLACK = 120  # up to this much more, it reaches the edge of the window (as at 1366 px)


def detail_width(widget):
    """The box on the right of Discover, Following and Rooms, next to the list and no wider than DETAIL_MAX_WIDTH."""

    return Clamp(widget, DETAIL_MAX_WIDTH, start=True, slack=DETAIL_SLACK)


class ListCard:
    """The left box: title, an optional button on the right of the header, view chips and the list.

    chips: [(key, label, tooltip or None)]; on_chip(key) runs when another one is chosen."""

    def __init__(self, title, trailing=None, chips=None, on_chip=None):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-list")
        self.widget.set_size_request(LIST_WIDTH, -1)

        # The header of every box: 16 px from the sides, like the box of Social on its left and the details on its
        # right; the chips and what's inside the rows start on the same line
        self.header, self.title = card_header(self.widget, title)
        add_css_class(self.header, "sd-template-header")

        if trailing is not None:
            trailing.set_valign(Gtk.Align.CENTER)
            self.header.append(trailing)

        # Under the header's line, the field that filters the list (see set_field)
        self.field_box = Gtk.Box(visible=False)
        add_css_class(self.field_box, "sd-template-field")
        self.widget.append(self.field_box)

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
                add_css_class(chip, "sd-view-chip")  # Picks a view, so neutral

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
        add_css_class(self.list, "sd-discover-people")  # The two-line rows of Discover
        add_css_class(self.list, "sd-template-rows")
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        self.body.append(self.list)
        self.state = StateView(two_line_skeleton=True)
        self.state.widget.set_visible(False)
        self.body.append(self.state.widget)
        self.scrolled = Gtk.ScrolledWindow(child=self.body, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                           visible=True)
        self.widget.append(self.scrolled)

    def set_field(self, entry):
        """The field that filters the list, on top of it; None takes it away."""

        while (child := self.field_box.get_first_child()) is not None:
            self.field_box.remove(child)

        if entry is not None:
            entry.set_hexpand(True)
            self.field_box.append(entry)

        self.show_field(entry is not None)

    def show_field(self, is_shown):
        self.field_box.set_visible(is_shown)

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

    def set_compact(self, is_compact):
        """The list as a strip of pictures: the title, its button and the chips go."""

        self.title.set_visible(not is_compact)
        self.set_chips_allowed(not is_compact)

    def _update_chips_visibility(self):
        """Like the chips of Transfers: a chip with nothing in it is hidden, unless it's the one chosen, and a chip
        alone is no choice, so the row goes. Otherwise an empty Following shows All · With news · Suggested over
        You don't follow anyone yet."""

        if not self.chips:
            return

        visible = 0

        for key, chip in self.chips.items():
            shown = chip.get_active() or self.chip_counts[key].get_visible()
            chip.set_visible(shown)
            visible += shown

        self.chips_row.set_visible(self.chips_allowed and visible > 1)

    def show_state(self, show):
        """The list's empty/waiting/error screen instead of its rows (the caller fills self.state)."""
        self.list.set_visible(not show)
        self.state.widget.set_visible(show)


def two_line_row(icon_name, title, line, tags=()):
    """A row of the template: a 32 px round icon (the place of a picture), the title over a grey line, and small
    widgets (a "You're in" tag, a pin) after the title. Returns (row, title label, grey line label)."""

    row = Gtk.ListBoxRow(visible=True)
    box = Gtk.Box(spacing=10, margin_top=8, margin_bottom=8, visible=True)
    add_css_class(box, "sd-template-row")

    icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER, visible=True)
    add_css_class(icon, "sd-template-row-icon")
    box.append(icon)

    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                    visible=True)
    top = Gtk.Box(spacing=6, visible=True)
    title_label = full_text_when_cut(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3, visible=True))
    add_css_class(title_label, "sd-person-name")
    top.append(title_label)

    for tag in tags:
        top.append(tag)

    texts.append(top)
    # No grey line yet (Following, before their numbers come): the name stays centred on the picture instead of over an
    # empty line
    line_label = full_text_when_cut(Gtk.Label(label=line, xalign=0, ellipsize=3, visible=bool(line)))
    add_css_class(line_label, "sd-t2")
    texts.append(line_label)
    box.append(texts)
    row.set_child(box)
    return row, title_label, line_label


class DetailCard:
    """The right box: a room you haven't joined, with the header it will have once you're in: a round icon, the name, a
    grey line with what we know and the buttons that aren't the main one. Under it, the same screen as every empty page
    in the middle of the box, with the only accent button. If there's something to show (what you saw in the room), it
    goes over that, as the end of a conversation where the box to write would be. With nothing chosen, the state
    screen alone. No made-up blocks to fill the space."""

    READING_WIDTH = 800  # The widest a conversation gets (sdchatperson.CONVERSATION_MAX_WIDTH)
    READING_SLACK = 160  # up to this much more, it starts on the line of the header (as at 1366 px)

    def __init__(self, icon_name="sd-search-symbolic"):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-detail")

        # The header of a room or a conversation, its line level with the box on the left, with the buttons at the end
        from pynicotine.gtkgui.sdchat import create_chat_header  # pylint: disable=import-outside-toplevel
        self.header, self.line = create_chat_header("", icon_name=icon_name)
        self.header.set_visible(False)
        self.icon = self.header.sd_icon
        self.title = self.header.sd_name_label
        full_text_when_cut(self.line)
        self.actions = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER, visible=True)
        self.header.append(self.actions)
        self.widget.append(self.header)

        # What there is to read: a small title, a grey text and the view, in a column as wide as a conversation and
        # centred over the button. The view takes the whole box, so its scrollbar is at the edge
        self.section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, visible=False)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=16, visible=True)
        self.section_title = Gtk.Label(xalign=0, wrap=True, visible=True)
        add_css_class(self.section_title, "sd-profile-card-title")
        texts.append(self.section_title)
        self.section_text = Gtk.Label(xalign=0, wrap=True, visible=True)
        add_css_class(self.section_text, "sd-t2")
        texts.append(readable_text(self.section_text))
        self.section.append(self._reading_column(texts))
        self.view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, margin_top=8,
                                       visible=True)
        add_css_class(self.view, "sd-template-view")
        self.section.append(self.view)
        self.widget.append(self.section)

        self.state = StateView(icon_name)
        self.state.widget.set_visible(True)
        self.widget.append(self.state.widget)

    def _reading_column(self, widget):

        widget.set_margin_start(16)
        widget.set_margin_end(16)
        return Clamp(widget, self.READING_WIDTH, slack=self.READING_SLACK)

    def set_view_content(self, widget):
        """What's in the view, lined up with its title."""

        self.view.set_child(None)
        self.view.set_child(self._reading_column(widget))

    def _show_state(self, is_footer):
        """The state screen in the middle of the box, or at its foot, without its icon, under something to read."""

        self.section.set_visible(is_footer)
        self.state.widget.set_visible(True)
        self.state.widget.set_vexpand(not is_footer)
        self.state.widget.set_margin_top(16 if is_footer else 32)
        self.state.widget.set_margin_bottom(16 if is_footer else 32)

        if is_footer:
            self.state.icon.set_visible(False)

    def show_item(self, title, line, state_title, state_text, button_label, callback, section=None, icon_name=None):
        """section: (title, text) of what's in self.view, or None."""

        self.header.set_visible(True)
        self.title.set_text(title)
        self.line.set_text(line)
        self.line.set_visible(bool(line))

        if section is not None:
            self.section_title.set_text(section[0])
            self.section_text.set_text(section[1])

        self.state.show_empty(state_title, state_text, icon_name=icon_name, button_label=button_label,
                              callback=callback, primary=True)
        self._show_state(is_footer=section is not None)

    def show_nothing(self, text):
        """Nothing chosen: the state screen alone (empty text when the list on the left already says why)."""

        self.header.set_visible(False)
        self.state.show_empty(text)
        self._show_state(is_footer=False)
        # With no text the box is empty, as Following: a lone icon read as a broken screen
        self.state.widget.set_visible(bool(text))
