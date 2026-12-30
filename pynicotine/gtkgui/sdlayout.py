# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The spacing shared by every section, in one place.

Every section's boxes keep EDGE px from the left and right of the window. Between boxes and rows, GAP px, and the same
from the line under the tab bar to the first row and from the last box, or the small player, to the line of the status
bar: the space above and below a section is always identical. The main notebook takes EDGE - PAGE_MARGIN at the sides:
the pages keep their own 12 px there and at the bottom, and the window already leaves GAP px under the tab bar.
Settings, Help and your profile have no tab bar or status bar, and the same GAP px: from the title bar to the title,
from the title to what comes under it, and to the end of the window. The letters of a title (28) are 9 px inside their
line, so 12 looks like the 20 of the sides. test_sd_layout measures it."""

import weakref

EDGE = 20
GAP = 12
PAGE_MARGIN = 12
NOTEBOOK_MARGIN = EDGE - PAGE_MARGIN
# The main field of a bar grows up to this and stops, with its buttons right after it, as Windows' AutoSuggestBox. Every
# search field uses the same width.
FIELD_MAX_WIDTH = 320
_compact_callbacks = []
_compact_state = {"is_compact": False}


def connect_compact(callback):
    """callback(is_compact) runs when the window goes below or above 1008 px (see sdchrome), so a section can hide what
    doesn't fit, as Windows 11 apps hide the labels of a CommandBar or the less useful columns."""

    _compact_callbacks.append(callback)


def is_compact():
    """Whether the window is below 1008 px right now, for widgets created after the last change."""
    return _compact_state["is_compact"]


def emit_compact(compact):

    _compact_state["is_compact"] = compact

    for callback in list(_compact_callbacks):
        callback(compact)


def shrinkable(widget):
    """A row that doesn't set the window's minimum width (Snap, half a screen). It keeps its natural width when there's
    room; in a narrow window, what doesn't fit is cut at the end instead."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    return Gtk.ScrolledWindow(css_classes=["sd-shrinkable"], child=widget, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                              vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                              propagate_natural_height=True, hexpand=widget.get_hexpand())


def side_column(column, main_min, on_change=None, fixed_width=False, scroll_when_short=False):
    """A secondary column beside the main content (a person's card in a private chat, the people in a room) that doesn't
    set the window's minimum width, as Windows' details panes: when the main content would be left with less than
    main_min effective px, the column hides by itself, and comes back when there's room.

    Returns the holder to put where the column goes. on_change(is_hidden) runs when it hides or comes back. Whether
    the column is wanted stays its own visibility; the holder only says whether it fits.

    fixed_width: the column is as wide as its size request, never as wide as its longest text, so a long name in it
    is cut with an ellipsis instead of widening it.

    scroll_when_short: on a short screen the column scrolls instead of making the window taller than the screen (the
    people in a room, with the room's card on top, need 867 px at 125 % scaling, and a 1366×768 screen leaves 708).

    holder.sd_is_alone: set it while the main content is hidden and the column has the whole width. It never hides then,
    and sd_hidden_by_width still says whether the column would fit beside the main content."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.sdidle import on_every_frame  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.sdidle import on_new_width  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.sdidle import wake_frames  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled  # pylint: disable=import-outside-toplevel

    holder = Gtk.ScrolledWindow(child=column, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                vscrollbar_policy=(Gtk.PolicyType.AUTOMATIC if scroll_when_short
                                                   else Gtk.PolicyType.NEVER),
                                propagate_natural_width=not fixed_width,
                                propagate_natural_height=True, hexpand=column.get_hexpand(),
                                vexpand=column.get_vexpand())
    holder.sd_hidden_by_width = False
    holder.sd_is_alone = False
    holder.sd_min_when_hidden = 0
    holder.sd_min_beside = 0
    # The width of the parent when the column hid because the main content couldn't get narrower
    squeezed = {"width": 0}
    waiting = {"frames": 0}
    last_window = {"width": 0}

    def hide_until_it_fits():
        """Something else is about to take room beside the main content (a list that comes back): the column hides
        now, before the window has to grow to hold all of them, and shows again if there's room."""

        # The width it has now is still the one without the other: it looks again once both are placed
        waiting["frames"] = 2
        wake_frames(holder)

        if holder.sd_hidden_by_width or holder.sd_is_alone:
            return

        holder.sd_hidden_by_width = True
        holder.sd_min_when_hidden = holder.sd_min_beside
        set_size_request_unscaled(holder, 0, -1)
        holder.set_visible(False)

        if on_change is not None:
            on_change(True)

    holder.sd_hide_until_it_fits = hide_until_it_fits

    def on_tick(parent, _clock):
        if holder.get_parent() is not parent:
            return False  # moved elsewhere: the new parent ticks instead

        if waiting["frames"] > 0:
            waiting["frames"] -= 1
            return True

        if not column.get_visible():
            # Not chosen: the holder goes too, so it doesn't take the width it would expand to
            holder.set_visible(False)
            return True

        width = parent.get_width()

        if width <= 0:
            return True

        if holder.sd_is_alone and holder.sd_min_beside:
            # With the whole width it shows more, and needs more, than it will beside the main content
            column_min = holder.sd_min_beside
        else:
            margins = column.get_margin_start() + column.get_margin_end()
            min_width_func = getattr(column, "sd_min_width_func", None)

            if holder.sd_is_alone and min_width_func is not None:
                # Opened at full width before it was ever beside the main content: its header is another one there
                column_min = column.get_size_request()[0] + margins
            else:
                column_min = column.measure(Gtk.Orientation.HORIZONTAL, -1)[0]  # its margins are in it

            if min_width_func is not None:
                # A column whose content sits in a frame that asks for nothing (so it keeps its width between tabs) has
                # to say what it needs, so that it hides instead of being cut on the right
                column_min = max(column_min, min_width_func() + margins)

            if not holder.sd_is_alone:
                holder.sd_min_beside = column_min

        if holder.sd_hidden_by_width:
            # What it needed when it hid: a column can need less once hidden (the chat's card gives Folders back
            # when it's not on screen), and it would come back and hide again at every frame
            column_min = max(column_min, holder.sd_min_when_hidden)

        is_hidden = width < round(main_min * get_ui_scale()) + column_min

        if not is_hidden and not holder.sd_hidden_by_width and not holder.sd_is_alone:
            # The window made as narrow as it goes with the column on screen: if the main content can't
            # shrink to main_min, the column has to go, or the window could never get narrower
            is_hidden = width <= parent.measure(Gtk.Orientation.HORIZONTAL, -1)[0] + 1

            if is_hidden:
                squeezed["width"] = width

        elif not is_hidden and holder.sd_hidden_by_width and width <= squeezed["width"]:
            # The same width it didn't fit in: it would come back and hide again at every frame
            is_hidden = True

        # The holder isn't drawn and takes no width; the column keeps what was chosen. While it's shown, it asks
        # for the column's minimum, so it isn't cut; set here, not by the column, so that a column that grows
        # (Folders in the card) hides instead of making the window wider
        set_size_request_unscaled(holder, 0 if is_hidden or holder.sd_is_alone else column_min, -1)
        holder.set_visible(holder.sd_is_alone or not is_hidden)

        if is_hidden != holder.sd_hidden_by_width:
            holder.sd_hidden_by_width = is_hidden
            holder.sd_min_when_hidden = column_min if is_hidden else 0

            if not is_hidden:
                squeezed["width"] = 0

            if on_change is not None:
                on_change(is_hidden)

        return True

    def on_parent(*_args):
        # The parent ticks, not the holder: a hidden widget doesn't, and the holder has to come back
        parent = holder.get_parent()

        if parent is not None:
            on_every_frame(parent, on_tick)
            on_new_width(parent, lambda: waiting["frames"] or on_tick(parent, None))
            parent.connect("map", on_map)
            parent.connect("unmap", on_unmap)

    def on_map(widget):
        """The window can be narrower than when this page was last on screen (it doesn't tick meanwhile): shown as it
        was, the page would make the window grow back to hold the column."""

        if widget.get_root().get_width() < last_window["width"]:
            hide_until_it_fits()

    def on_unmap(widget):
        if widget.get_root() is not None:
            last_window["width"] = widget.get_root().get_width()

    holder.connect("notify::parent", on_parent)
    # Inside a hidden holder, GTK doesn't lay out anything when it's shown
    column.connect("notify::visible", lambda *_args: wake_frames(holder))
    return holder


def wrap_when_squeezed(widget, callback, slack=32):
    """callback(True) when the window is made as narrow as widget allows, so it can stack its children and let the
    window shrink further; callback(False) when there are again slack px more than the width it had then. As a
    Windows 11 SettingsCard, which wraps only when it must."""

    from pynicotine.gtkgui.widgets.sdidle import on_every_frame  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.sdidle import on_new_width  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

    state = {"wrapped": False, "unwrap_at": 0}

    def on_tick(_widget, _clock):
        if not widget.get_mapped():
            return True

        width = widget.get_width()

        if not state["wrapped"]:
            from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

            minimum = widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]

            if 0 < width <= minimum + 1:
                state["wrapped"] = True
                state["unwrap_at"] = width + round(slack * get_ui_scale())
                callback(True)

        elif width >= state["unwrap_at"]:
            state["wrapped"] = False
            callback(False)

        return True

    on_every_frame(widget, on_tick)
    on_new_width(widget, lambda: on_tick(widget, None))


def cap_field(widget):
    """The main field of a bar grows with the window up to FIELD_MAX_WIDTH, and the buttons stay right after it, as
    Windows' AutoSuggestBox."""

    from pynicotine.gtkgui.widgets.sdclamp import cap_field_width  # pylint: disable=import-outside-toplevel
    return cap_field_width(widget, FIELD_MAX_WIDTH)


def with_shortcut(text, shortcut):
    """A tooltip that teaches the shortcut, as Windows does: "Settings (Ctrl+,)". The keys are written as in Help ›
    Keyboard shortcuts."""

    return f"{text} ({shortcut})" if shortcut else text


def add_type_ahead(widget, get_count, get_text, select):
    """In a focused list, typing a few letters jumps to the first row that starts with them, as in File Explorer ("ste"
    goes to "Stereolab"). Nothing is filtered (that's Ctrl+F). Letters typed less than a second apart add up; after a
    pause, it starts again."""

    import time  # pylint: disable=import-outside-toplevel

    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    state = {"typed": "", "time": 0.0}
    modifiers = (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK)

    def on_key_pressed(_controller, keyval, _keycode, key_state):

        if key_state & modifiers:
            return False

        character = chr(Gdk.keyval_to_unicode(keyval) or 0)

        if not character.isprintable() or character == "\0":
            return False

        now = time.monotonic()

        if now - state["time"] > 1:
            state["typed"] = ""

        if not state["typed"] and character.isspace():
            # Space alone keeps doing what it does in a list (select, check)
            return False

        state["time"] = now
        state["typed"] += character.casefold()
        typed = state["typed"]

        for position in range(get_count()):
            text = get_text(position)

            if text and str(text).casefold().startswith(typed):
                select(position)
                return True

        return True

    controller = Gtk.EventControllerKey()
    controller.connect("key-pressed", on_key_pressed)
    widget.add_controller(controller)
    return controller


def add_column_view_type_ahead(tree_view, column_id):
    """add_type_ahead for a ColumnTreeView, matching the text of one of its columns."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    def get_text(position):
        tree_row = tree_view.view_model.get_item(position)
        row = tree_row.get_item() if tree_row is not None else None
        return tree_view.get_row_value(row, column_id) if row is not None else None

    def select(position):
        tree_view.widget.scroll_to(position, None, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT, None)

    return add_type_ahead(tree_view.widget, tree_view.view_model.get_n_items, get_text, select)


def nav_list(items, on_activated):
    """The navigation rows at the top of a side list, as the message requests in Social: 36 px rows with an icon,
    the text and a badge with the number of things waiting for you, shown only above 0, as the items of Windows'
    NavigationView. Returns the list and its rows by id; each row has sd_id, sd_texts and sd_count."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, visible=True)
    list_box.add_css_class("sd-chat-list")
    list_box.add_css_class("sd-social-nav")
    list_box.connect("row-activated", on_activated)
    rows = {}

    for item_id, icon_name, text in items:
        row = Gtk.ListBoxRow(visible=True)
        row.sd_id = item_id
        box = Gtk.Box(spacing=12, visible=True)
        box.append(Gtk.Image(icon_name=icon_name, visible=True))
        row.sd_texts = Gtk.Label(label=text, xalign=0, hexpand=True, ellipsize=3, visible=True)
        box.append(row.sd_texts)
        # A number only where someone is waiting for you, as the unread badge of a conversation
        row.sd_count = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        row.sd_count.add_css_class("sd-badge")
        box.append(row.sd_count)
        row.set_child(box)
        list_box.append(row)
        rows[item_id] = row

    return list_box, rows


def selector_bar(items, on_clicked):
    """The views of a section in its first row, as "Downloads | Uploads": text, and a badge with the number of things
    waiting for you, shown only above 0. Returns the bar and its buttons by id; each button has sd_count."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.sdselector import SelectorBar  # pylint: disable=import-outside-toplevel

    selector = SelectorBar(valign=Gtk.Align.CENTER, visible=True)
    selector.add_css_class("sd-subtabs")
    selector.add_css_class("sd-selector-bar")
    buttons = {}

    for item_id, text in items:
        content = Gtk.Box(spacing=4, visible=True)
        content.append(Gtk.Label(label=text, visible=True))
        count_label = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        count_label.add_css_class("sd-badge")
        content.append(count_label)

        button = Gtk.ToggleButton(child=content, visible=True)
        button.add_css_class("sd-view-tab")
        button.sd_count = count_label
        button.connect("clicked", on_clicked, item_id)
        selector.append(button)
        buttons[item_id] = button

    return selector, buttons


def with_icon(button, icon_name):
    """A command button with its Fluent icon before the text, 8 px apart as in WinUI. The text stays the button's own
    (mnemonic included). Dialog buttons (OK, Cancel, Next) and links don't get an icon, as in Windows; in a
    dialog, only a command that has its icon everywhere else does (see MessageDialog.button_icons)."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    label = Gtk.Label(label=button.get_label() or "", use_underline=button.get_use_underline())
    content = Gtk.Box(spacing=8)
    content.append(Gtk.Image(icon_name=icon_name))
    content.append(label)
    button.set_child(content)
    return button


def split_button(button, menu_button):
    """The SplitButton of Windows 11: a button and, stuck to it, a ⌄ with the other ways to do the same. They're drawn
    as one: a single 1 px line between them, and both look pressed while the menu is open."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    box = Gtk.Box()

    for css_class in ("linked", "sd-split-button"):
        box.add_css_class(css_class)

    menu_button.add_css_class("sd-chevron-menu")  # the arrow nudges down while pressed
    # The arrow starts 1 px before its place and that pixel is cut off: it's the left side of its own frame, which would
    # be a second line beside the one of the button
    menu_button.set_overflow(Gtk.Overflow.HIDDEN)

    def on_active(*_args):
        if menu_button.get_active():
            box.add_css_class("sd-open")
        else:
            box.remove_css_class("sd-open")

    menu_button.connect("notify::active", on_active)
    box.append(button)
    box.append(menu_button)
    return box


def get_file_icon_name(basename):
    """A note for music and a page for the rest, in every list that mixes files and folders."""

    from pynicotine.sdsongs import is_song  # pylint: disable=import-outside-toplevel

    return "sd-music-note-symbolic" if is_song(basename) else "sd-document-symbolic"


def full_text_when_cut(label):
    """A label cut with an ellipsis shows its whole text under the pointer, as File Explorer does. A tooltip of its own
    (a path, an explanation) still wins; a text that fits shows nothing."""

    def on_query_tooltip(widget, _pos_x, _pos_y, _keyboard_mode, tooltip):

        if widget.get_tooltip_text() or widget.get_tooltip_markup():
            return False

        layout = widget.get_layout()

        if layout is None or not layout.is_ellipsized():
            return False

        tooltip.set_text(widget.get_text())
        return True

    label.set_has_tooltip(True)
    label.connect("query-tooltip", on_query_tooltip)
    return label


# One header line for blocks side by side #

_HEADER_REFERENCES = weakref.WeakSet()  # Otherwise each page you close would stay in memory


def add_header_reference(widget):
    """The header that sets the line of its screen (the conversation's header in Chat). Only the one that is
    shown counts, so there can be one per page."""

    _HEADER_REFERENCES.add(widget)


def _ancestors(widget):

    ancestors = []

    while widget is not None:
        ancestors.append(widget)
        widget = widget.get_parent()

    return ancestors


def _shown_reference(line):
    """The shown reference closest to the line in the window: the one that shares the deepest container
    with it (in Chat, the folders of a person borrowed into the card have their own path bar)."""

    root = line.get_root()
    box = line.get_parent()
    line_ancestors = _ancestors(line)
    depths = {id(widget): len(line_ancestors) - index for index, widget in enumerate(line_ancestors)}
    best, best_key = None, None

    for widget in tuple(_HEADER_REFERENCES):
        if not widget.get_mapped() or widget.get_root() is not root:
            continue

        widget_ancestors = _ancestors(widget)

        if box in widget_ancestors:
            # A header further down in the same block (Folders shown in the chat card) doesn't count
            continue

        depth = next((depths[id(ancestor)] for ancestor in widget_ancestors if id(ancestor) in depths), -1)
        found, bounds = widget.compute_bounds(root)
        key = (depth, -(bounds.get_y() if found else 0))

        if best_key is None or key > best_key:
            best, best_key = widget, key

    return best


def card_header(card, title=None, margin=16):
    """The header of a box, the same for all of them: a 48 px row at the top of the card, margin px from its sides
    (where the content of list rows starts too), with the title in sd-box-title and the subtle line under it level
    with the other boxes' headers. Returns (header, title label); append buttons to the header after the title."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    header = Gtk.Box(spacing=8, margin_start=margin, margin_end=margin, visible=True)
    header.add_css_class("sd-card-header")
    label = Gtk.Label(label=title or "", xalign=0, hexpand=True, valign=Gtk.Align.CENTER, ellipsize=3,
                      visible=True)
    label.add_css_class("sd-box-title")
    header.append(label)
    card.prepend(header)
    add_header_line(card, header)
    return header, label


PEEK_ICONS = {"view-reveal-symbolic": "sd-eye-symbolic", "view-conceal-symbolic": "sd-eye-off-symbolic"}


def use_own_peek_icon(password_entry):
    """The eye of a password field, from the same family as the rest of the icons. GTK puts its own again every time
    it's pressed."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    def on_icon_name(image, _param):

        icon_name = PEEK_ICONS.get(image.get_icon_name())

        if icon_name is not None:
            image.set_from_icon_name(icon_name)

    for child in password_entry:
        if isinstance(child, Gtk.Image) and child.get_icon_name() in PEEK_ICONS:
            child.connect("notify::icon-name", on_icon_name)
            on_icon_name(child, None)


def stand_on_line(box):
    """All the letters in a horizontal box, whatever their size, stand on the same line, also those in the boxes inside
    it. What isn't a text stays in the middle, and what has a place of its own (valign), in it."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    def align(line):
        for child in line:
            if isinstance(child, Gtk.Label):
                child.set_valign(Gtk.Align.BASELINE_FILL)

            elif (isinstance(child, Gtk.Box) and child.get_orientation() == Gtk.Orientation.HORIZONTAL
                    and child.get_valign() == Gtk.Align.FILL):
                child.set_valign(Gtk.Align.BASELINE_FILL)
                align(child)

    box.add_css_class("sd-same-line")
    align(box)


def digsikah_mark(visible=True):
    """What says that someone uses Digsikah too, the same everywhere: our logo, small and in the accent color, right
    after their name. White and at the end of the row it seemed one more state, like the grey ring of "offline"."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    text = _("Uses Digsikah")
    mark = Gtk.Image(icon_name="sd-logo-symbolic", tooltip_text=text, visible=visible)
    mark.update_property([Gtk.AccessibleProperty.LABEL], [text])
    mark.add_css_class("sd-users-mark")
    return mark


def beside_name(name_label, mark, hexpand=True):
    """A name with its mark right after it, also when the name is short and the row is wide. A long name is cut and the
    mark stays whole."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    name_label.set_hexpand(False)
    box = Gtk.Box(spacing=8, hexpand=hexpand, visible=True)
    box.append(name_label)
    box.append(mark)
    return box


def first_line_icon(icon_name):
    """The icon at the start of a text that can take more than one line, level with its first line (an icon at the top
    of its row stays higher than the text: it's smaller than the line). It takes its height from the size of the
    letter it inherits, so a size set on the text goes on its box, not on the label alone."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.START, visible=True)
    icon.add_css_class("sd-line-icon")
    return icon


def add_header_line(box, after_widget, min_space=0):
    """On a screen with blocks side by side, the headers of all of them end on the same line. Puts a subtle line in the
    vertical box after after_widget, at the height where the shown reference header ends (add_header_reference), with
    a space before it that grows or shrinks to get there. With no reference shown, the line stays min_space px under
    after_widget. Returns the line."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled  # pylint: disable=import-outside-toplevel

    spacer = Gtk.Box(can_target=False)
    line = Gtk.Box(can_target=False)
    line.add_css_class("sd-header-line")
    box.insert_child_after(spacer, after_widget)
    box.insert_child_after(line, spacer)
    set_size_request_unscaled(spacer, -1, min_space)

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel

    timer = {"id": None}

    def align(*_args):

        if not line.get_mapped():
            timer["id"] = None
            return False

        root = line.get_root()
        reference = _shown_reference(line)
        space = spacer.get_height()

        if reference is None:
            wanted = min_space
        else:
            found_reference, reference_bounds = reference.compute_bounds(root)
            found_line, line_bounds = line.compute_bounds(root)

            if not found_reference or not found_line:
                return True

            # The line is drawn on the last pixel of the reference header (its bottom border)
            reference_end = reference_bounds.get_y() + reference_bounds.get_height()
            wanted = max(0, round(space + reference_end - line_bounds.get_y() - line_bounds.get_height()))

        if wanted != space and spacer.get_size_request()[1] != wanted:
            set_size_request_unscaled(spacer, -1, wanted)

        return True

    def on_map(*_args):
        box.add_css_class("sd-headed")  # the tone of the header, painted by the box

        # Not a tick callback: that would keep the frame clock (and the processor) busy all the time. A few
        # checks a second follow a resized window or a header that changes
        if timer["id"] is None:
            align()
            timer["id"] = GLib.timeout_add(150, align)

    def on_unmap(*_args):
        box.remove_css_class("sd-headed")

        if timer["id"] is not None:
            GLib.source_remove(timer["id"])
            timer["id"] = None

    line.connect("map", on_map)
    line.connect("unmap", on_unmap)
    return line


def tooltip_above(widget):
    """The tooltip of a button in a bar over a list shows above it, so it doesn't cover the column titles. GTK always
    puts its own tooltip below, so this is a small popover without an arrow that takes the widget's tooltip text (and
    follows it when it changes), after the usual half second. A key hides it, Ctrl too, as GTK's own and Windows'."""

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    label = Gtk.Label()
    # can_target must stay on: a popover that can't be targeted is never mapped
    popover = Gtk.Popover(child=label, position=Gtk.PositionType.TOP, has_arrow=False, autohide=False,
                          can_focus=False)
    popover.add_css_class("sd-tooltip-above")
    popover.set_parent(widget)
    state = {"timer": None, "text": None, "root": None}

    def take_text(*_args):
        text = widget.get_tooltip_text()

        # Also when it's taken away: a button whose name is in sight again would still say it twice
        state["text"] = text

        if text:
            label.set_label(text)
            widget.set_has_tooltip(False)

    def stop_timer():
        if state["timer"] is not None:
            GLib.source_remove(state["timer"])
            state["timer"] = None

    def on_key_pressed(*_args):
        on_leave()
        return False  # The key still does what it does

    def watch_keys():
        state["root"] = widget.get_root()
        state["keys"] = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        state["keys"].connect("key-pressed", on_key_pressed)
        state["root"].add_controller(state["keys"])

    def stop_watching_keys(*_args):
        if state["root"] is not None:
            state["root"].remove_controller(state["keys"])
            state["root"] = None

    def show():
        state["timer"] = None

        if state["text"] and widget.get_mapped() and widget.is_sensitive():
            popover.popup()

            if state["root"] is None:
                watch_keys()

        return False

    def on_enter(*_args):
        stop_timer()
        state["timer"] = GLib.timeout_add(500, show)

    def on_leave(*_args):
        stop_timer()
        popover.popdown()
        stop_watching_keys()

    motion = Gtk.EventControllerMotion()
    motion.connect("enter", on_enter)
    motion.connect("leave", on_leave)
    widget.add_controller(motion)

    click = Gtk.GestureClick()
    click.connect("pressed", on_leave)
    widget.add_controller(click)

    widget.connect("notify::tooltip-text", take_text)
    widget.connect("unmap", on_leave)
    take_text()
    return popover


_menu_tooltips = {"installed": False}


def hide_tooltips_under_open_menus():
    """On Windows a button's tooltip goes away when its flyout opens; GTK leaves it on top of the open menu. This
    handles every popover at once: while one is on screen, the widget it hangs from has no tooltip, and gets it back
    when the popover closes. Popovers that are themselves a tooltip (tooltip_above) are left alone."""

    if _menu_tooltips["installed"]:
        return

    from gi.repository import GObject  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    _menu_tooltips["installed"] = True
    hidden = set()

    def on_map(widget):
        if widget.has_css_class("sd-tooltip-above"):
            return

        owner = widget.get_parent()

        if owner is None:
            return

        child = owner.get_first_child()

        while child is not None:
            # The tooltip that shows above some buttons is a popover of its own
            if child is not widget and isinstance(child, Gtk.Popover) and child.has_css_class("sd-tooltip-above"):
                child.popdown()

            child = child.get_next_sibling()

        if owner.get_has_tooltip():
            owner.set_has_tooltip(False)
            hidden.add(owner)

    def on_unmap(widget):
        owner = widget.get_parent()

        if owner in hidden:
            hidden.discard(owner)
            owner.set_has_tooltip(True)

    def on_realize(widget, *_args):
        # Once for each popover. A hook on "map" would run for every widget of a section each time it's opened
        # (thousands, in a long list)
        if isinstance(widget, Gtk.Popover) and not getattr(widget, "_sd_hides_tooltip", False):
            widget._sd_hides_tooltip = True  # pylint: disable=protected-access
            widget.connect("map", on_map)
            widget.connect("unmap", on_unmap)

        return True

    GObject.add_emission_hook(Gtk.Widget, "realize", on_realize)


class ContextualCommands:
    """A contextual command bar, as in Windows 11's File Explorer. The commands that act on the selection are always
    there and greyed out until something is selected, so the row doesn't jump. With nothing selected the bar says
    what there is ("11 folders"), and with a selection, how much is chosen ("2 selected"). Shared by Transfers and
    Shared folders."""

    def __init__(self, commands, label=None):

        self.commands = list(commands)
        self.label = label

    def update(self, num_selected, idle_text="", selected_text=None):

        has_selection = num_selected > 0

        for widget in self.commands:
            widget.set_sensitive(has_selection)

        if self.label is not None:
            text = (selected_text or "") if has_selection else idle_text
            self.label.set_text(text)
            self.label.set_visible(bool(text))


def animated_icon(icon, kind, button=None, once_ms=None):
    """The icons of the top bar move according to what they are, as WinUI's AnimatedIcon (folder, bell, gear). The CSS
    does the movement; the box around the icon is what shrinks a little while the button is pressed, so the two
    transforms don't fight. With Windows' animations off, nothing moves. With once_ms the movement plays once, whole,
    each time the pointer comes in, even if it leaves before the end."""

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk   # pylint: disable=import-outside-toplevel

    box = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, can_target=False)
    box.add_css_class("sd-anim-icon")
    box.add_css_class(kind)
    box.append(icon)

    if button is not None:
        # The class goes on and off from here, not with :hover in the CSS, so that with the animations off the icon
        # doesn't jump to its moved shape either (GTK only makes the transitions instant)
        motion = Gtk.EventControllerMotion()

        def on_enter(*_args):
            if not animations_enabled() or box.has_css_class("sd-moving"):
                return

            box.add_css_class("sd-moving")

            if once_ms is not None:
                GLib.timeout_add(once_ms, box.remove_css_class, "sd-moving")

        motion.connect("enter", on_enter)

        if once_ms is None:
            motion.connect("leave", lambda *_args: box.remove_css_class("sd-moving"))

        button.add_controller(motion)

    return box


def animations_enabled():
    """False when animations are off in Windows or in Settings (gtk-enable-animations follows both)."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    settings = Gtk.Settings.get_default()
    return settings is None or settings.get_property("gtk-enable-animations")


_after_first_frame_pending = set()


def after_first_frame(widget, callback, key=None):
    """Work that only refreshes something already on screen waits until the section has been painted once, so switching
    sections stays fast. callback runs once, in the first idle moment after the next frame; asked again with the same
    key before then, it isn't repeated."""

    from pynicotine.gtkgui.widgets.sdidle import idle_add  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.sdmotion import when_still  # pylint: disable=import-outside-toplevel

    pending = _after_first_frame_pending
    key = key if key is not None else callback

    if key in pending:
        return

    pending.add(key)

    def run():
        # Not in the middle of what moves with the change of section
        when_still(refresh)
        return False

    def refresh():
        pending.discard(key)
        callback()

    clock = widget.get_frame_clock()

    if clock is None:
        idle_add(run)
        return

    def on_after_paint(frame_clock):
        frame_clock.disconnect(handler_id)
        idle_add(run)

    handler_id = clock.connect("after-paint", on_after_paint)
    widget.queue_draw()
