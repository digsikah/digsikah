# SPDX-FileCopyrightText: 2026 Souldigger Contributors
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


def _shown_reference(root):

    for widget in _HEADER_REFERENCES:
        if widget.get_mapped() and widget.get_root() is root:
            return widget

    return None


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

    def align(*_args):

        if not line.get_mapped():
            return True

        root = line.get_root()
        reference = _shown_reference(root)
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

    line.add_tick_callback(align)
    return line
