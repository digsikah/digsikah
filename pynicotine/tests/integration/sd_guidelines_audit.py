# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Goes through every widget on screen and returns what breaks the Windows 11 guidelines that can be measured.
The values come from Microsoft Learn (Typography, Buttons, Tooltips, Color) and from WinUI's own control templates."""

import re

import gi
gi.require_version("Gtk", "4.0")

from gi.repository import Graphene  # noqa: E402  pylint: disable=wrong-import-position
from gi.repository import Gtk     # noqa: E402  pylint: disable=wrong-import-position
from gi.repository import Pango  # noqa: E402  pylint: disable=wrong-import-position

from pynicotine.gtkgui.widgets.sdclamp import FieldWidth  # noqa: E402  pylint: disable=wrong-import-position
from pynicotine.gtkgui.widgets.theme import get_ui_scale  # noqa: E402  pylint: disable=wrong-import-position

HELP_TEXT_WIDTH = 640      # The pages of Help have a width of their own, wider than 60 letters
LINE_LENGTH = 60           # Typography, "Character count": 50-60 letters per line, never more
STRIP_CLASSES = ("sd-offline-banner", "sd-own-minimum", "sd-chat-notice")
LONG_WORD = 16             # Tied to the one before, a longer one could be wider than the label
SHORT_TEXT = 40            # A title or a label in a narrow tile isn't a text to read (sdlinebreaks)
BUTTON_TEXT_LENGTH = 26    # Buttons, "Button text"
FIELD_WIDTH = 360          # The widest thing you write in, in a page or in a dialog. Never the room there is
BAR_FIELD_WIDTH = 480      # The main field of a bar, as the AutoSuggestBox of Windows
BUTTON_HEIGHTS = {32, 24}  # Standard, and compact inside lists
STRETCH_TOLERANCE = 8
ARROW_GAP = 12             # From the text of a drop-down to its ˅, 8 and what the letters leave
ARROW_EDGE = 10            # From the box of the ˅ to the edge of its button: 12 from what is seen of it
BUTTON_PADDING = 24
TOOLTIP_LENGTH = 250       # Learn gives no number, only that large blocks of text can be overwhelming
SPLIT_ARROW_WIDTH = 35     # SplitButtonSecondaryButtonSize
PICTURE_AIR = 8
SETTINGS_NUMBER_WIDTH = 120    # SettingsCardContentControlMinWidth, only for number fields
CARD_TEXT_WIDTH = 540
SETTINGS_CARD_HEIGHT = 68      # SettingsCardMinHeight
DIALOG_WIDTHS = (320, 548)     # ContentDialogMinWidth and ContentDialogMaxWidth
DIALOG_PICTURE_WIDTH = 832     # Only the one with a picture to look at, the spectrogram: 800, and its margins
DIALOG_TITLE_SIZE = 14         # As the title of a box; the rest of a dialog, as the text of the program behind it
DIALOG_TEXT_SIZE = 12
SENTENCE_END = (".", "!", "?", "…", ":")

# Buttons that are whole rows, cards, tabs or tiles: they fill their list or grid, as in WinUI
WIDE_BUTTON_CLASSES = {
    "sd-me-item", "sd-settings-link", "sd-card", "sd-tile", "sd-maintab", "sd-view-tab", "sd-nav", "sd-row", "sd-chip",
    "sd-view-chip", "sd-artist-picture", "sd-social-nav-button"
}
# Smaller on purpose: what is inside the status bar, a 24 px table row, a selector's own capsule or a line of text
SMALL_BUTTON_CLASSES = {
    "sd-status-button", "sd-status-link", "sd-row-button", "sd-chat-header-link",
    "sd-person-crumb", "sd-link", "link", "sd-settings-expander", "sd-album-artist",
    "sd-value-button"
}
SMALL_BUTTON_PLACES = {"sd-segmented", "sd-selector-bar"}
# Their text is what someone wrote or chose, not the name of an action, or a link in a text
CONTENT_BUTTON_CLASSES = {
    "sd-text-preview", "sd-link", "link", "sd-album-artist",
    "sd-inline-text", "sd-inline-add"  # A text of your profile, or what to write there: a click turns it into a field
}
ACCENT_CLASSES = {"suggested-action", "sd-primary"}


def _is_inside(widget, css_class):

    while widget is not None:
        if widget.has_css_class(css_class):
            return True

        widget = widget.get_parent()

    return False


def is_surface(widget):
    """What floats over the rest: a popover, and the bubble of the guided tour, which is painted inside the window."""
    return isinstance(widget, Gtk.Popover) or widget.has_css_class("sd-tour-box")


def walk(widget, popovers=False):
    """Every widget on screen inside this one. What floats is a surface of its own: it's looked at apart."""

    child = widget.get_first_child()

    while child is not None:
        if child.get_mapped() and (popovers or not is_surface(child)):
            yield child
            yield from walk(child, popovers)

        child = child.get_next_sibling()


def get_ancestors(widget):

    ancestor = widget.get_parent()

    while ancestor is not None:
        yield ancestor
        ancestor = ancestor.get_parent()


def is_on_screen(widget):
    """Not what is scrolled out of sight sideways or squeezed to nothing."""

    return widget.get_mapped() and widget.get_width() > 1 and widget.get_height() > 1


def get_edges(widget, root=None):
    """Left, top, right and bottom with its padding, which get_width() and get_height() leave out."""

    _is_ok, rect = widget.compute_bounds(root or widget)
    return rect.get_x(), rect.get_y(), rect.get_x() + rect.get_width(), rect.get_y() + rect.get_height()


def get_size(widget):

    left, top, right, bottom = get_edges(widget)
    scale = get_ui_scale()
    # At 125 % GTK rounds each padding up, and the whole can be 1 px more
    return int((right - left) / scale), int((bottom - top) / scale)


def get_lines(label):

    layout = label.get_layout()
    text = layout.get_text().encode("utf-8")
    lines = []

    for index in range(layout.get_line_count()):
        line = layout.get_line_readonly(index)
        start, length = line.start_index, line.length
        lines.append((text[start:start + length].decode("utf-8", "replace").strip(),
                      # Whether the line was cut to fit, not ended on purpose
                      text[start + length:start + length + 1] not in {b"", b"\n"}))

    return lines


def get_line_problems(label):
    """Lines that are too long, that end with the word that starts a sentence, or a last line of a single word."""

    if not label.get_wrap() or label.get_ellipsize() != Pango.EllipsizeMode.NONE:
        # A name on one line, cut where the box ends
        return []

    if label.has_css_class("sd-path"):
        # Not a text to read, and tying its last words would change what is copied
        return []

    lines = get_lines(label)
    is_short = len(label.get_text()) < SHORT_TEXT
    # The texts of Settings have a width of their own, between a text to read and a whole SettingsCard
    is_card_text = label.has_css_class("sd-card-text")
    # A strip across the window is an InfoBar: its message takes the width there is
    is_strip_text = any(_is_inside(label, css_class) for css_class in STRIP_CLASSES)
    is_help_text = _is_inside(label, "sd-help-page")
    problems = []

    if is_help_text and label.get_width() > HELP_TEXT_WIDTH:
        problems.append(("help-text-width", f"{label.get_width()} px: {label.get_text()}"))

    if is_card_text and label.get_width() > CARD_TEXT_WIDTH:
        problems.append(("card-text-width", f"{label.get_width()} px: {label.get_text()}"))

    if is_card_text and label.has_css_class("sd-small") and label.get_width() == CARD_TEXT_WIDTH and len(lines) > 1:
        # A description says what the option does in one line; the details go to Help
        problems.append(("card-text-lines", label.get_text()))

    for index, (line, is_wrapped) in enumerate(lines):
        if len(line) > LINE_LENGTH and " " in line and not is_card_text and not is_help_text and not is_strip_text:
            problems.append(("line-length", f"{len(line)}: {line}"))

        words = line.split()

        if (is_wrapped and not is_short and len(words) > 1 and words[-2].endswith(SENTENCE_END)
                and words[-1][:1].isupper()):
            problems.append(("loose-start", line))

        if index > 0 and not is_short and lines[index - 1][1] and not is_wrapped and len(words) == 1 \
                and len(line) <= LONG_WORD:
            problems.append(("loose-end", f"{lines[index - 1][0]} / {line}"))

    return problems


def get_button_text(button):

    for widget in walk(button):
        if isinstance(widget, Gtk.Label) and widget.get_text().strip():
            return widget.get_text().strip()

    return ""


def without_shortcut(tooltip):
    """"Search (Ctrl+F)" says "Search"."""

    return re.sub(r"\s*\([^()]*\)$", "", tooltip).rstrip(".").casefold()


def get_button_problems(button):

    if any(isinstance(ancestor, (Gtk.SpinButton, Gtk.WindowControls)) for ancestor in get_ancestors(button)):
        # + and - of a number and the window's own buttons: GTK names them, and WinUI's have no tooltip either
        return []

    classes = set(button.get_css_classes())
    text = get_button_text(button)
    places = {css_class for ancestor in get_ancestors(button) for css_class in ancestor.get_css_classes()}
    is_choice = isinstance(button.get_parent(), Gtk.DropDown)
    problems = []
    holder = button.get_parent() if isinstance(button.get_parent(), Gtk.MenuButton) else button
    tooltip = (holder.get_tooltip_text() or button.get_tooltip_text() or "").strip()

    if not text:
        has_picture = any(isinstance(widget, (Gtk.Image, Gtk.Picture)) for widget in walk(button))

        if has_picture and not tooltip:
            problems.append(("unnamed-icon", str(sorted(classes))))

        return problems

    if tooltip and any(without_shortcut(tooltip) == widget.get_text().strip().rstrip(".").casefold()
                       and not widget.get_layout().is_ellipsized()
                       for widget in walk(button) if isinstance(widget, Gtk.Label)):
        problems.append(("tooltip-repeats", text))

    # A field that opens a menu is as wide as its form, like a drop-down; a column title, as its column
    if "sd-field-button" in holder.get_css_classes() or isinstance(button.get_parent(), Gtk.TreeView):
        return problems

    labels = [widget for widget in walk(button) if isinstance(widget, Gtk.Label)]

    # A row, a card or a tile that can be clicked: several texts, or one that isn't centred
    if (len(labels) > 1 or classes & WIDE_BUTTON_CLASSES
            or any(ancestor.get_css_name() in {"row", "modelbutton"} and ancestor.get_width() - button.get_width() < 24
                   for ancestor in get_ancestors(button))):
        return problems

    if len(text) > BUTTON_TEXT_LENGTH and not is_choice and not classes & CONTENT_BUTTON_CLASSES:
        problems.append(("button-text", f"{len(text)}: {text}"))

    # What it says and its padding, without a narrowest width that would leave air around it
    natural_width = button.get_child().measure(Gtk.Orientation.HORIZONTAL, -1)[1] / get_ui_scale() + BUTTON_PADDING
    # The buttons of a dialog and the parts of a selector are as wide as the widest one, and so are two that take turns
    # in the same place ("Edit profile" and "Done"), and those of a grid of several rows, that share its columns
    is_even = (is_choice or places & {"sd-dialog-footer", "dialog-action-area", "sd-segmented", "sd-button-grid"}
               or isinstance(button.get_parent(), Gtk.Stack))

    if get_size(button)[0] > natural_width + STRETCH_TOLERANCE and not is_even:
        problems.append(("button-stretched", f"{text}: {get_size(button)[0]} px, its text needs {natural_width:.0f}"))

    if (not classes & SMALL_BUTTON_CLASSES and not places & SMALL_BUTTON_PLACES
            and get_size(button)[1] not in BUTTON_HEIGHTS):
        problems.append(("button-height", f"{text}: {get_size(button)[1]} px {sorted(classes)}"))

    return problems


def get_place_problems(widget, classes):
    """The pieces with a size of their own: the arrow of a split button, a card of Settings, a dialog, a picture."""

    problems = []

    if "sd-split-button" in classes and isinstance(widget.get_last_child(), Gtk.MenuButton):
        arrow = widget.get_last_child()  # what is seen: the button inside starts 1 px before

        if get_size(arrow)[0] != SPLIT_ARROW_WIDTH:
            problems.append(("split-arrow", f"{get_size(arrow)[0]} px: {get_button_text(widget)}"))

        # A gap between the two parts shows as a second line
        if get_size(widget)[0] != get_size(widget.get_first_child())[0] + get_size(arrow)[0]:
            problems.append(("split-gap", get_button_text(widget)))

    if "sd-settings-control" in classes and isinstance(widget, Gtk.SpinButton):
        if get_size(widget)[0] < SETTINGS_NUMBER_WIDTH:
            problems.append(("settings-control", f"{get_size(widget)[0]} px: {get_button_text(widget)}"))

    if "sd-settings-control" in classes and isinstance(widget, Gtk.Button) and widget.get_child() is not None:
        # A button is as wide as what it says: no narrowest width that leaves air around a short text
        air = get_size(widget)[0] - widget.get_child().measure(Gtk.Orientation.HORIZONTAL, -1)[1] / get_ui_scale()

        if air > BUTTON_PADDING + 2:
            problems.append(("settings-button", f"{air:g} px of air: {get_button_text(widget)}"))

    if "sd-settings-card" in classes and get_size(widget)[1] < SETTINGS_CARD_HEIGHT:
        problems.append(("settings-card", f"{get_size(widget)[1]} px: {get_button_text(widget)}"))

    if "sd-content-dialog" in classes:
        has_picture = any(child.has_css_class("sd-spectrogram") for child in walk(widget))
        maximum = DIALOG_PICTURE_WIDTH if has_picture else DIALOG_WIDTHS[1]

        if not DIALOG_WIDTHS[0] <= widget.get_width() / get_ui_scale() <= maximum:
            problems.append(("dialog-width", f"{widget.get_width()} px: {widget.get_title()}"))

    if isinstance(widget, Gtk.ScrolledWindow) and _is_inside(widget, "sd-content-dialog"):
        # Dialog._sd_fit_body sets how tall it can be in this window: shorter than that, everything has to be in sight
        room = widget.get_max_content_height() - widget.get_height()
        adjustment = widget.get_vadjustment()
        hidden = adjustment.get_upper() - adjustment.get_page_size()

        if room > 0 and hidden > 0:
            problems.append(("dialog-scroll", f"{hidden:g} px hidden, with room for {room} more"))

    if "dialog-action-area" in classes:
        buttons = [button for button in walk(widget) if isinstance(button, Gtk.Button)]

        # The safe way out is the last one
        if len(buttons) > 1 and ACCENT_CLASSES & set(buttons[-1].get_css_classes()):
            problems.append(("dialog-order", " · ".join(get_button_text(button) for button in buttons)))

    if "sd-person-avatar-box" in classes:
        row = next((ancestor for ancestor in get_ancestors(widget) if ancestor.get_css_name() == "row"), None)

        if row is not None:
            _left, top, _right, bottom = get_edges(widget, row)
            _left, row_top, _right, row_bottom = get_edges(row)
            air = min(top - row_top, row_bottom - bottom)

            if air < PICTURE_AIR * get_ui_scale():
                problems.append(("picture-air", f"{air} px in a row of {row_bottom - row_top} px"))

    return problems


def get_field_problems(widget):
    """A field is as wide as what goes in it, and a drop-down as its longest option: never as the room there is."""

    is_field = (isinstance(widget, (Gtk.Entry, Gtk.PasswordEntry, Gtk.SearchEntry, Gtk.SpinButton))
                or isinstance(widget, Gtk.TextView) and widget.get_editable())
    width = get_size(widget)[0]

    if is_field:
        is_main_field = any(isinstance(ancestor, FieldWidth) for ancestor in get_ancestors(widget))

        maximum = BAR_FIELD_WIDTH if is_main_field else FIELD_WIDTH

        # What you write in a conversation is the end of its box, and as wide as it
        if width > maximum and not widget.has_css_class("sd-composer-entry"):
            name = (widget.get_tooltip_text() or getattr(widget.props, "placeholder_text", None)
                    or str(sorted(widget.get_css_classes())))
            return [("field-width", f"{name}: {width} px")]

    if isinstance(widget, Gtk.DropDown) or widget.has_css_class("sd-field-button"):
        natural_width = widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1] / get_ui_scale()

        if width > natural_width + STRETCH_TOLERANCE:
            return [("field-stretched", f"{get_button_text(widget.get_first_child())}: {width} px, "
                                        f"its text needs {natural_width:.0f}")]

    return []


def get_arrow_problems(widget):
    """The gap between what a drop-down or a button with a menu says and its ˅. The width it asks for says nothing: a
    narrowest width, or that of its longest option, would be part of it."""

    holder = widget.get_parent()

    if not isinstance(widget, Gtk.Button) or not isinstance(holder, (Gtk.DropDown, Gtk.MenuButton)):
        return []

    parts = [part for part in walk(widget) if part.get_mapped()]
    labels = [part for part in parts if isinstance(part, Gtk.Label) and part.get_text().strip()]
    arrow = next((part for part in parts if part.get_css_name() == "arrow" or isinstance(part, Gtk.Image)
                  and part.get_icon_name() == "sd-chevron-down-symbolic"), None)

    if not labels or arrow is None:
        return []

    label = labels[-1]
    _ink, text = label.get_layout().get_pixel_extents()
    _is_ok, start = label.compute_point(widget, Graphene.Point())
    text_end = start.x + label.get_layout_offsets()[0] + text.x + text.width
    gap = (get_edges(arrow, widget)[0] - text_end) / get_ui_scale()

    problems = [("arrow-air", f"{gap:.0f} px before the ˅: {label.get_text()}")] if gap > ARROW_GAP else []

    # The buttons of 24 px have less padding
    edge = (get_edges(widget)[2] - get_edges(arrow, widget)[2]) / get_ui_scale()

    if get_size(widget)[1] == 32 and abs(edge - ARROW_EDGE) > 1.5:
        problems.append(("arrow-edge", f"{edge:.0f} px after the ˅: {label.get_text()}"))

    return problems


def get_type_problems(root, label):
    """The text of a dialog is as large as that of the program, except in the ones with a long text to read."""

    if not root.has_css_class("sd-content-dialog") or root.has_css_class("sd-dialog-reading"):
        return []

    if _is_inside(label, "sd-person-avatar-box") or label.has_css_class("sd-profile-initial"):
        return []  # The initial follows its circle

    description = label.get_pango_context().get_font_description()
    size = description.get_size() / Pango.SCALE

    if not description.get_size_is_absolute():
        size = size * 96 / 72

    size = round(size / get_ui_scale())
    expected_size = DIALOG_TITLE_SIZE if label.has_css_class("sd-dialog-title") else DIALOG_TEXT_SIZE

    return [("dialog-type", f"{size} px: {label.get_text()}")] if size != expected_size else []


def get_mark_problems(widget):
    """Our logo beside the name of who uses Digsikah: in the accent color everywhere, also where the icons of a row are
    grey, and right after the name."""

    if not widget.has_css_class("sd-users-mark"):
        return []

    color, name, problems = widget.get_color(), widget.get_prev_sibling(), []

    while name is not None and not name.get_visible():
        name = name.get_prev_sibling()  # the name as a link, while it isn't one

    if max(color.red, color.green, color.blue) - min(color.red, color.green, color.blue) < 0.15:
        problems.append(("digsikah-mark", "without the accent color"))

    if name is not None:
        gap = get_edges(widget, widget.get_parent())[0] - get_edges(name, widget.get_parent())[2]

        if gap > 12 * get_ui_scale():
            problems.append(("digsikah-mark", f"{round(gap)} px from the name"))

    return problems


def audit(root):
    """The problems under a widget (a window, a page or a popover), as a list of [rule, what]."""

    problems = []
    accents = []

    for widget in [root, *walk(root)]:
        if not is_on_screen(widget):
            continue

        tooltip = (widget.get_tooltip_text() or "").strip()
        problems += get_place_problems(widget, set(widget.get_css_classes()))
        problems += get_mark_problems(widget)

        if len(tooltip) > TOOLTIP_LENGTH:
            problems.append(("tooltip-length", f"{len(tooltip)}: {tooltip}"))

        problems += get_field_problems(widget)
        problems += get_arrow_problems(widget)

        if isinstance(widget, Gtk.Label):
            text = widget.get_text().strip()

            if not text:
                continue

            problems += get_line_problems(widget)
            problems += get_type_problems(root, widget)

            if tooltip and tooltip in text and not widget.get_layout().is_ellipsized():
                problems.append(("tooltip-repeats", text))

        elif isinstance(widget, Gtk.Button):
            problems += get_button_problems(widget)

            if ACCENT_CLASSES & set(widget.get_css_classes()) and widget.get_sensitive():
                accents.append(get_button_text(widget) or str(widget.get_tooltip_text()))

        elif isinstance(widget, (Gtk.Entry, Gtk.SearchEntry)):
            if tooltip and without_shortcut(tooltip) == (widget.get_placeholder_text() or "").rstrip(".").casefold():
                problems.append(("tooltip-repeats", tooltip))

            if get_size(widget)[1] not in BUTTON_HEIGHTS:
                problems.append(("entry-height", f"{widget.get_placeholder_text()}: {get_size(widget)[1]} px"))

    if len(accents) > 1:
        problems.append(("accent-buttons", " · ".join(accents)))

    return [list(problem) for problem in dict.fromkeys(problems)]
