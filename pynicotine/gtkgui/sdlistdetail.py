# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The layout of Social's pages (Rooms, Following and Discover): a 360 px list box on the left, with its 48 px
header, view chips and two-line rows, and the chosen item on the right, with its 48 px header, a few grey facts
and the empty/waiting state. The same pieces everywhere."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.sdlayout import beside_name
from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import stand_on_line
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize

LIST_WIDTH = 360  # Side lists are 360 px


def group_header(title, count=None):
    """The title over a group of rows in the lists of Social, with how many there are beside it."""

    header = Gtk.Box(spacing=8)
    add_css_class(header, "sd-social-section")
    header.append(Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END))

    if count:
        number = Gtk.Label(label=humanize(count))
        add_css_class(number, "sd-t2")
        header.append(number)

    stand_on_line(header)
    return header


class ViewChips:
    """The chips under the field of a list, that pick what it shows. chips: [(key, label, tooltip or None)]; on_chip
    (key) runs when another one is chosen."""

    def __init__(self, chips, on_chip=None):

        self.widget = Gtk.Box(spacing=8, visible=True)
        add_css_class(self.widget, "sd-template-chips")
        self.chips = {}
        self.counts = {}
        self.current = None
        self.is_allowed = True
        self._on_chip = on_chip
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
                self.current = key
            else:
                chip.set_group(group)

            chip.connect("toggled", self._on_toggled, key)
            self.widget.append(chip)
            self.chips[key] = chip
            self.counts[key] = count

    def _on_toggled(self, chip, key):

        if not chip.get_active():
            return

        self.current = key
        self._update_visibility()

        if self._on_chip is not None:
            self._on_chip(key)

    def set_count(self, key, count):

        label = self.counts[key]
        label.set_text(humanize(count) if count else "")
        label.set_visible(bool(count))
        self._update_visibility()

    def set_allowed(self, is_allowed):
        self.is_allowed = is_allowed
        self._update_visibility()

    def _update_visibility(self):
        """Like the chips of Transfers: a chip with nothing in it is hidden, unless it's the one chosen, and a chip
        alone is no choice, so the row goes. Otherwise an empty Following shows All · With news · Suggested over
        You don't follow anyone yet."""

        visible = 0

        for key, chip in self.chips.items():
            shown = chip.get_active() or self.counts[key].get_visible()
            chip.set_visible(shown)
            visible += shown

        self.widget.set_visible(self.is_allowed and visible > 1)


class TitleViews:
    """The names of the two lists of a section as the title of the box, the one you're in on grey. Each list is on its
    own page and has its own copy of these, so a click on the other one, on_view(key), goes to its page, where the grey
    slides from the one you left (slide_from).

    views: [(key, icon name, label, tooltip or None)]; current: the key of this page. In a strip of pictures the names
    don't fit: strip, over the pictures, has an icon for each."""

    def __init__(self, views, current, on_view):

        self.widget = SelectorBar(visible=True)
        add_css_class(self.widget, "sd-title-views")
        self.strip = SelectorBar(orientation=Gtk.Orientation.VERTICAL, spacing=4, halign=Gtk.Align.START, visible=False)
        add_css_class(self.strip, "sd-view-strip")
        self.current = current
        self.buttons = {}
        self.dots = {}
        self._counts = {}
        self._strip_buttons = {}
        self._on_view = on_view

        for key, icon_name, label, tooltip in views:
            content = Gtk.Box(spacing=6, visible=True)
            content.append(Gtk.Label(label=label, visible=True))
            count = self._counts[key] = Gtk.Label(valign=Gtk.Align.CENTER, visible=False)
            add_css_class(count, "sd-badge")
            content.append(count)
            dot = self.dots[key] = Gtk.Box(valign=Gtk.Align.CENTER, visible=False)
            add_css_class(dot, "sd-dot")
            add_css_class(dot, "sd-new")
            content.append(dot)
            button = Gtk.ToggleButton(child=content, active=key == current, visible=True, tooltip_text=tooltip)
            add_css_class(button, "flat")
            add_css_class(button, "sd-title-view")
            self.buttons[key] = button
            self.widget.append(button)

            icon_button = Gtk.ToggleButton(icon_name=icon_name, active=key == current, tooltip_text=label, visible=True)
            icon_button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            add_css_class(icon_button, "flat")
            add_css_class(icon_button, "sd-icon-button")
            self._strip_buttons[key] = icon_button
            self.strip.append(icon_button)

            for view_button in (button, icon_button):
                view_button.connect("clicked", self._on_clicked, key)

    def _on_clicked(self, _button, key):

        for buttons in (self.buttons, self._strip_buttons):
            for button_key, button in buttons.items():
                button.set_active(button_key == self.current)

        self._on_view(key)

    def slide_from(self, key):
        """The one you're in was already on grey here, but you come from the page of this other one."""

        for bar, buttons in ((self.widget, self.buttons), (self.strip, self._strip_buttons)):
            if bar.get_visible():
                bar.slide_from(buttons[key])

    def set_count(self, key, count):
        """What waits for you in that view."""

        self._counts[key].set_text(humanize(count))
        self._counts[key].set_visible(bool(count))

    def set_compact(self, is_compact):
        self.widget.set_visible(not is_compact)
        self.strip.set_visible(is_compact)


class ListCard:
    """The left box: title, an optional button on the right of the header, view chips and the list.

    chips: [(key, label, tooltip or None)]; on_chip(key) runs when another one is chosen.
    views: a TitleViews in place of the title, when the section has two lists.
    has_square_pictures: the grey rows while it loads have squares, as the pictures of the rooms, not circles."""

    def __init__(self, title, trailing=None, chips=None, on_chip=None, views=None, has_square_pictures=False):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-list")
        self.widget.set_size_request(LIST_WIDTH, -1)

        # The header of every box: 16 px from the sides, like the box of Social on its left and the details on its
        # right; the chips and what's inside the rows start on the same line
        self.header, self.title = card_header(self.widget, title)
        add_css_class(self.header, "sd-template-header")

        self.views = views

        if views is not None:
            self.header.prepend(views.widget)

        if trailing is not None:
            trailing.set_valign(Gtk.Align.CENTER)
            self.header.append(trailing)

        # Under the header's line, the field that filters the list (see set_field)
        self.field_box = Gtk.Box(visible=False)
        add_css_class(self.field_box, "sd-template-field")

        if views is not None:
            self.widget.append(views.strip)

        self.widget.append(self.field_box)

        self.view_chips = None

        if chips:
            self.view_chips = ViewChips(chips, on_chip)
            self.widget.append(self.view_chips.widget)

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False,
                                visible=True)
        add_css_class(self.list, "sd-discover-people")  # The two-line rows of Discover
        add_css_class(self.list, "sd-template-rows")
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        self.body.append(self.list)
        self.state = StateView(two_line_skeleton=True, has_square_pictures=has_square_pictures)
        self.state.widget.set_visible(False)
        self.body.append(self.state.widget)
        self.scrolled = Gtk.ScrolledWindow(child=self.body, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                           visible=True)
        self.widget.append(self.scrolled)

    def add_footer(self, icon_name, label, tooltip, callback):
        """A quiet row under the list, always in sight, that goes to another page. Its icon and its text are in line
        with the pictures and the names of the rows. Returns it, to show or hide it."""

        footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=True)
        add_css_class(footer, "sd-list-footer")
        content = Gtk.Box(spacing=PICTURE_GAP, visible=True)
        content.append(Gtk.Image(icon_name=icon_name, visible=True))
        content.append(Gtk.Label(label=label, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END, visible=True))
        content.append(Gtk.Image(icon_name="sd-chevron-right-symbolic", visible=True))
        button = Gtk.Button(child=content, tooltip_text=tooltip, visible=True)
        button.update_property([Gtk.AccessibleProperty.LABEL], [label])
        add_css_class(button, "flat")
        add_css_class(button, "sd-social-nav-button")
        button.connect("clicked", lambda *_args: callback())
        footer.append(button)
        self.widget.append(footer)
        return footer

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

    @property
    def current_chip(self):
        return self.view_chips.current if self.view_chips is not None else None

    def set_chip_count(self, key, count):
        self.view_chips.set_count(key, count)

    def set_chips_allowed(self, allowed):
        """The owner hides the chips in a view that has none (Following's banned list)."""

        if self.view_chips is not None:
            self.view_chips.set_allowed(allowed)

    def set_compact(self, is_compact):
        """The list as a strip of pictures: the title, its button and the chips go."""

        self.title.set_visible(not is_compact)

        if self.views is not None:
            self.views.set_compact(is_compact)

        self.set_chips_allowed(not is_compact)

    def show_state(self, show):
        """The list's empty/waiting/error screen instead of its rows (the caller fills self.state)."""
        self.list.set_visible(not show)
        self.state.widget.set_visible(show)


PICTURE_GAP = 12  # from the picture of a row to its texts


def picture_row_box(picture):
    """The inside of every row with a 32 px picture and two lines: your users, the rooms, Discover, banned users. The
    air around it is in the CSS, the same for all of them. Returns (box, box of the lines, first line)."""

    box = Gtk.Box(spacing=PICTURE_GAP, visible=True)
    picture.set_valign(Gtk.Align.CENTER)
    box.append(picture)
    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER,
                    visible=True)
    top = Gtk.Box(spacing=8, visible=True)
    texts.append(top)
    box.append(texts)
    return box, texts, top


def two_line_row(icon_name, title, line, tags=(), picture=None, mark=None):
    """A row of the template: a 32 px round icon (or a picture in its place), the title over a grey line, and small
    widgets (a "You're in" tag, a pin) at the end of the title's line. mark: right after the title. Returns (row, title
    label, grey line label)."""

    row = Gtk.ListBoxRow(visible=True)
    title_label, line_label = fill_two_line_row(row, icon_name, title, line, tags, picture, mark)
    return row, title_label, line_label


def fill_two_line_row(row, icon_name, title, line, tags=(), picture=None, mark=None):
    """What's inside a two_line_row, for a long list whose rows are filled when they're about to be seen. Returns (title
    label, grey line label)."""

    if picture is None:
        picture = Gtk.Image(icon_name=icon_name, visible=True)
        add_css_class(picture, "sd-template-row-icon")

    box, texts, top = picture_row_box(picture)
    title_label = full_text_when_cut(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3, visible=True))
    add_css_class(title_label, "sd-person-name")
    top.append(title_label if mark is None else beside_name(title_label, mark))

    for tag in tags:
        top.append(tag)

    # No grey line yet (Following, before their numbers come): the name stays centred on the picture instead of over an
    # empty line
    line_label = full_text_when_cut(Gtk.Label(label=line, xalign=0, ellipsize=3, visible=bool(line)))
    add_css_class(line_label, "sd-t2")
    texts.append(line_label)
    row.set_child(box)
    return title_label, line_label


class DetailCard:
    """The right box: a room you haven't joined, with the header it will have once you're in: its picture, the name, a
    grey line with what we know. Under it, the same screen as every empty page in the middle of the box, with the only
    button. With nothing chosen, the state screen alone. No made-up blocks to fill the space."""

    def __init__(self, icon_name="sd-search-symbolic"):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=True)
        add_css_class(self.widget, "sd-card")
        add_css_class(self.widget, "sd-template-detail")

        # The header of a room or a conversation, its line level with the box on the left
        from pynicotine.gtkgui.sdchat import create_chat_header  # pylint: disable=import-outside-toplevel
        self.header, self.line = create_chat_header("")
        self.header.set_visible(False)
        self.picture = self.header.sd_picture
        self.title = self.header.sd_name_label
        full_text_when_cut(self.line)
        self.widget.append(self.header)

        self.state = StateView(icon_name, is_large=True)
        self.state.widget.set_visible(True)
        self.widget.append(self.state.widget)

    def show_item(self, title, line, state_title, state_text, button_label, callback):

        self.header.set_visible(True)
        self.title.set_text(title)
        self.line.set_text(line)
        self.line.set_visible(bool(line))
        self.state.show_empty(state_title, state_text, button_label=button_label, callback=callback, primary=True)
        self.state.widget.set_visible(True)

    def show_nothing(self, text):
        """Nothing chosen: the state screen alone (empty text when the list on the left already says why)."""

        self.header.set_visible(False)
        self.state.show_empty(text)
        # With no text the box is empty, as Following: a lone icon read as a broken screen
        self.state.widget.set_visible(bool(text))
