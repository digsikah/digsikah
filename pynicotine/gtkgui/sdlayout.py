# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The air around each section (D-373, D-375), in one place.

Every section's boxes keep EDGE px from the four sides of their area: the left and right of the window,
the line under the bar of tabs and the status bar. Between boxes and rows, GAP px.
The main notebook takes EDGE - PAGE_MARGIN at the four sides: the pages keep their own 12 px at the
sides and at the bottom, and the window already leaves 12 px under the bar of tabs.
The integration test test_sd_layout measures it in every section."""

EDGE = 20
GAP = 12
PAGE_MARGIN = 12
NOTEBOOK_MARGIN = EDGE - PAGE_MARGIN
# D-462: the main field of a bar grows up to this and stops (Windows' AutoSuggestBox), the buttons right after it.
# D-501 (Víctor, 13-12: 480 was still too long): one standard width for the search fields of every section, 320
FIELD_MAX_WIDTH = 320
_compact_callbacks = []
_compact_state = {"is_compact": False}


def connect_compact(callback):
    """D-401: callback(is_compact) runs when the window goes below or above 1008 px (sdchrome), so that a
    section can hide what doesn't fit, as Windows 11 apps do (labels of a CommandBar, less useful columns)."""

    _compact_callbacks.append(callback)


def is_compact():
    """Whether the window is below 1008 px now (for things made after the change)."""
    return _compact_state["is_compact"]


def emit_compact(compact):

    _compact_state["is_compact"] = compact

    for callback in list(_compact_callbacks):
        callback(compact)


def follow_first_column(widget, paned):
    """A bar above two columns uses the same grid as them (Víctor, 12-12: «quines desalineacions»).

    The widget (the start of the bar: tabs, a title…) takes the width of the paned's first column, so it
    ends where that column ends. Put it in a Gtk.Box with spacing GAP, the space the paned leaves between
    its columns, and what comes after it starts right over the second column. Follows the handle."""

    from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled  # pylint: disable=import-outside-toplevel

    def update(*_args):
        # The position is measured on screen, so it's already at the Windows scale
        width = paned.get_position()

        if width > 0 and widget.get_size_request()[0] != width:
            set_size_request_unscaled(widget, width, -1)

    paned.connect("notify::position", update)
    update()


def shrinkable(widget):
    """D-401: a row that doesn't set the window's minimum width (Snap, half a screen). It keeps its natural
    width when there's room; in a narrow window, what doesn't fit is cut at the end instead."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    return Gtk.ScrolledWindow(child=widget, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                              vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_width=True,
                              propagate_natural_height=True, hexpand=widget.get_hexpand())


def side_column(column, main_min, on_change=None, fixed_width=False, scroll_when_short=False):
    """D-572: a secondary column beside the main content (a person's card in a private chat, the people in a
    room) doesn't set the window's minimum width, as Windows' details panes: when the main content would be left
    with less than main_min px (effective px), the column hides by itself, and comes back when there's room.

    Returns the holder to put where the column goes. on_change(is_hidden) runs when it hides or comes back.
    What is chosen (shown or not) stays the column's own visibility; the holder only says if it fits.

    fixed_width: the column is as wide as it asks (its size request), never as wide as its longest text: a long
    name in it is cut with «…» instead of making it wider (D-746).

    scroll_when_short: on a short screen the column scrolls up and down instead of making the window taller than
    the screen (D-760: the people in a room, with the room's card on top, asked for 867 px at 125 % on a
    1366×768 screen, that leaves 708)."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled  # pylint: disable=import-outside-toplevel

    holder = Gtk.ScrolledWindow(child=column, hscrollbar_policy=Gtk.PolicyType.EXTERNAL,
                                vscrollbar_policy=(Gtk.PolicyType.AUTOMATIC if scroll_when_short
                                                   else Gtk.PolicyType.NEVER),
                                propagate_natural_width=not fixed_width,
                                propagate_natural_height=True, hexpand=column.get_hexpand(),
                                vexpand=column.get_vexpand())
    holder.sd_hidden_by_width = False
    holder.sd_min_when_hidden = 0

    def on_tick(parent, _clock):
        if holder.get_parent() is not parent:
            return False  # moved elsewhere: the new parent ticks instead

        if not column.get_visible():
            # Not chosen: the holder goes too, so it doesn't take the width it would expand to
            holder.set_visible(False)
            return True

        width = parent.get_width()

        if width <= 0:
            return True

        column_min = column.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        min_width_func = getattr(column, "sd_min_width_func", None)

        if min_width_func is not None:
            # D-748: a column whose content sits in a frame that asks for nothing (so it doesn't change width
            # between tabs) says itself what it needs, so it hides instead of being cut on the right
            column_min = max(column_min, min_width_func())

        column_min += column.get_margin_start() + column.get_margin_end()
        if holder.sd_hidden_by_width:
            # What it needed when it hid: a column can need less once hidden (the chat's card gives Folders back
            # when it's not on screen), and it would come back and hide again at every frame
            column_min = max(column_min, holder.sd_min_when_hidden)

        is_hidden = width < round(main_min * get_ui_scale()) + column_min

        if not is_hidden and not holder.sd_hidden_by_width:
            # The window made as narrow as it goes with the column on screen: if the main content can't
            # shrink to main_min, the column has to go, or the window could never get narrower
            is_hidden = width <= parent.measure(Gtk.Orientation.HORIZONTAL, -1)[0] + 1

        # The holder isn't drawn and takes no width; the column keeps what was chosen. While it's shown, it asks
        # for the column's minimum, so it isn't cut; set here, not by the column, so that a column that grows
        # (Folders in the card) hides instead of making the window wider
        set_size_request_unscaled(holder, 0 if is_hidden else column_min, -1)
        holder.set_visible(not is_hidden)

        if is_hidden != holder.sd_hidden_by_width:
            holder.sd_hidden_by_width = is_hidden
            holder.sd_min_when_hidden = column_min if is_hidden else 0

            if on_change is not None:
                on_change(is_hidden)

        return True

    def on_parent(*_args):
        # The parent ticks, not the holder: a hidden widget doesn't, and the holder has to come back
        parent = holder.get_parent()

        if parent is not None:
            parent.add_tick_callback(on_tick)

    holder.connect("notify::parent", on_parent)
    return holder


def wrap_when_squeezed(widget, callback, slack=32):
    """D-572: callback(True) when the window is made as narrow as widget allows (it's at its minimum width), so
    it can put things one under the other and let the window go narrower; callback(False) when there's again
    slack px more than the width it had then. As a Windows 11 SettingsCard that wraps only when it must."""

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

    widget.add_tick_callback(on_tick)


def cap_field(widget):
    """D-462: the main field of a bar grows with the window up to FIELD_MAX_WIDTH, and the buttons stay right
    after it, as Windows' AutoSuggestBox. It used to stretch from edge to edge on a big screen."""

    from pynicotine.gtkgui.widgets.sdclamp import cap_field_width  # pylint: disable=import-outside-toplevel
    return cap_field_width(widget, FIELD_MAX_WIDTH)


def with_shortcut(text, shortcut):
    """U-2: a tooltip that teaches the shortcut, as Windows does: «Settings (Ctrl+,)». The keys are written
    as in Help › Keyboard shortcuts."""

    return f"{text} ({shortcut})" if shortcut else text


def keep_room_for_hint(entry, hint):
    """U-13: the grey «Ctrl+F» inside a search field never lands on the placeholder. The text part of the
    field ends before the hint (the placeholder is cut with «…»), and gets the room back while you type,
    when the hint hides."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    text = entry.get_first_child()

    while text is not None and not isinstance(text, Gtk.Text):
        text = text.get_next_sibling()

    if text is None:
        return

    def update(*_args):
        width = hint.measure(Gtk.Orientation.HORIZONTAL, -1)[1] + hint.get_margin_end() if hint.get_visible() else 0
        text.set_margin_end(max(width - 8, 0))

    hint.connect("notify::visible", update)
    update()


def add_type_ahead(widget, get_count, get_text, select):
    """U-6 (D-419): in a list with the focus, typing a few letters jumps to the first row that starts with
    them, as in File Explorer («ste» → «Stereolab»). It doesn't filter anything (that's Ctrl+F). Letters
    typed less than a second apart add up; after a pause, it starts again."""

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
    """D-751: the navigation rows at the top of a side list, the same piece in Social (Following · Discover ·
    Rooms) and in Shared folders (Requests · Users · Groups): rows of 36 px with an icon, the text and a badge
    with the number of what waits for you, only when it's more than 0 (D-787), as the items of Windows'
    NavigationView. Both get it from here, so they can't drift apart. Returns the list and its rows by id; each row has
    sd_id, sd_texts and sd_count."""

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
        # D-787: a number only where someone waits for you (requests), as the unread badge of a conversation
        row.sd_count = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
        row.sd_count.add_css_class("sd-badge")
        box.append(row.sd_count)
        row.set_child(box)
        list_box.append(row)
        rows[item_id] = row

    return list_box, rows


def with_icon(button, icon_name):
    """D-521: a command button with its Fluent icon before the text, as «Download» or «Add», 8 px apart (the
    spacing of WinUI). The text stays the button's own (mnemonic included); dialog buttons (OK, Cancel, Next)
    and links don't take one, as in Windows."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    label = Gtk.Label(label=button.get_label() or "", use_underline=button.get_use_underline())
    content = Gtk.Box(spacing=8)
    content.append(Gtk.Image(icon_name=icon_name))
    content.append(label)
    button.set_child(content)
    return button


def full_text_when_cut(label):
    """D-569: a text cut with «…» shows all of it under the pointer, as File Explorer does. A tooltip of
    its own (a path, an explanation) still wins; a text that fits shows nothing."""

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


# D-546: one header line for blocks side by side #

_HEADER_REFERENCES = []


def add_header_reference(widget):
    """The header that sets the line of its screen (the conversation's header in Chat). Only the one that is
    shown counts, so there can be one per page."""

    _HEADER_REFERENCES.append(widget)
    widget.connect("destroy", lambda *_args: _HEADER_REFERENCES.remove(widget)
                   if widget in _HEADER_REFERENCES else None)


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

    for widget in _HEADER_REFERENCES:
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
    """Coherència 17-12 (D-625, D-751): the header of a box, one piece for all of them. A 48 px row at the top of the
    card, «margin» px from its sides (16: D-830, what's inside the rows of a list starts there too), with the
    title in sd-box-title and the subtle line under it on the line of the other boxes' headers (D-546). Returns
    (header, title label); append buttons to the header after the title."""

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


def add_header_line(box, after_widget, min_space=0):
    """D-546: on a screen with blocks side by side, the headers of all of them end on the same line. Puts a
    subtle line in the vertical box, after after_widget, at the height where the shown reference header ends
    (add_header_reference), with a space before it that grows or shrinks to get there. Without a reference
    shown, the line stays min_space px under after_widget. Returns the line."""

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
        # Not a tick callback: that would keep the frame clock (and the processor) busy all the time. A few
        # checks a second follow a resized window or a header that changes
        if timer["id"] is None:
            align()
            timer["id"] = GLib.timeout_add(150, align)

    def on_unmap(*_args):
        if timer["id"] is not None:
            GLib.source_remove(timer["id"])
            timer["id"] = None

    line.connect("map", on_map)
    line.connect("unmap", on_unmap)
    return line


def tooltip_above(widget):
    """15-12 (Víctor): the tooltip of a button in a bar over a list shows ABOVE it, so it doesn't cover the
    column titles. GTK always puts its own tooltip below, so this is a small popover without arrow that
    takes the widget's tooltip text (and follows it when it changes), with the usual half second of wait."""

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    label = Gtk.Label()
    # can_target must stay on: a popover that can't be targeted is never mapped
    popover = Gtk.Popover(child=label, position=Gtk.PositionType.TOP, has_arrow=False, autohide=False,
                          can_focus=False)
    popover.add_css_class("sd-tooltip-above")
    popover.set_parent(widget)
    state = {"timer": None, "text": None}

    def take_text(*_args):
        text = widget.get_tooltip_text()

        if text:
            state["text"] = text
            label.set_label(text)
            widget.set_has_tooltip(False)

    def stop_timer():
        if state["timer"] is not None:
            GLib.source_remove(state["timer"])
            state["timer"] = None

    def show():
        state["timer"] = None

        if state["text"] and widget.get_mapped() and widget.is_sensitive():
            popover.popup()

        return False

    def on_enter(*_args):
        stop_timer()
        state["timer"] = GLib.timeout_add(500, show)

    def on_leave(*_args):
        stop_timer()
        popover.popdown()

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
    """D-840 (Víctor, Search, 19-12): «Search scope» stayed on top of its own open menu. On Windows a button's tooltip
    goes away when its flyout opens. For every menu and flyout of the program at once (D-751), not button by
    button: while a popover is on the screen, the widget it hangs from has no tooltip, and gets it back when the
    popover closes. Popovers that are themselves a tooltip (tooltip_above) are left alone."""

    if _menu_tooltips["installed"]:
        return

    from gi.repository import GObject  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    _menu_tooltips["installed"] = True
    hidden = set()

    def on_map(widget, *_args):
        if not isinstance(widget, Gtk.Popover) or widget.has_css_class("sd-tooltip-above"):
            return True

        owner = widget.get_parent()

        if owner is None:
            return True

        child = owner.get_first_child()

        while child is not None:
            # The tooltip that shows above some buttons is a popover of its own
            if child is not widget and isinstance(child, Gtk.Popover) and child.has_css_class("sd-tooltip-above"):
                child.popdown()

            child = child.get_next_sibling()

        if owner.get_has_tooltip():
            owner.set_has_tooltip(False)
            hidden.add(owner)

        return True

    def on_unmap(widget, *_args):
        if isinstance(widget, Gtk.Popover):
            owner = widget.get_parent()

            if owner in hidden:
                hidden.discard(owner)
                owner.set_has_tooltip(True)

        return True

    GObject.add_emission_hook(Gtk.Widget, "map", on_map)
    GObject.add_emission_hook(Gtk.Widget, "unmap", on_unmap)


class ContextualCommands:
    """D-553 (3): a contextual command bar, as Windows 11's File Explorer. The commands that act on what you select
    are always there and greyed out until something is selected (coherència 17-12: they used to appear and hide,
    so the row jumped when you chose a line and Downloads and Uploads looked different). With nothing selected,
    the bar says what there is («11 folders»), and with a selection, how much is chosen («2 selected»). Shared by
    Transfers and Shared folders."""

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


def animated_icon(icon, kind, button=None):
    """D-747: the icons of the top bar move by what they are, as WinUI's AnimatedIcon (folder, bell, gear).
    The CSS does the movement; the box around the icon is what shrinks a little while the button is pressed,
    so the two transforms don't fight. With the animations of Windows off, nothing moves (D-443)."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    box = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, can_target=False)
    box.add_css_class("sd-anim-icon")
    box.add_css_class(kind)
    box.append(icon)

    if button is not None:
        # The class goes on and off from here, not with :hover in the CSS, so that with the animations off the icon
        # doesn't jump to its moved shape either (GTK only makes the transitions instant)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_args: animations_enabled() and box.add_css_class("sd-moving"))
        motion.connect("leave", lambda *_args: box.remove_css_class("sd-moving"))
        button.add_controller(motion)

    return box


def animations_enabled():
    """False when «Animation effects» are off in Windows (D-443 sets gtk-enable-animations from it)."""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    settings = Gtk.Settings.get_default()
    return settings is None or settings.get_property("gtk-enable-animations")


_after_first_frame_pending = set()


def after_first_frame(widget, callback, key=None):
    """21-12 (Víctor: Social took a moment longer than the other sections to appear): work that only brings up
    to date something already on screen waits until the section has been painted once. callback runs once, in
    the first idle moment after the next frame; asked again with the same key before then, it isn't repeated."""

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel

    pending = _after_first_frame_pending
    key = key if key is not None else callback

    if key in pending:
        return

    pending.add(key)

    def run():
        pending.discard(key)
        callback()
        return False

    clock = widget.get_frame_clock()

    if clock is None:
        GLib.idle_add(run)
        return

    def on_after_paint(frame_clock):
        frame_clock.disconnect(handler_id)
        GLib.idle_add(run)

    handler_id = clock.connect("after-paint", on_after_paint)
    widget.queue_draw()
