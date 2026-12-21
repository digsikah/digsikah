# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Goes through every widget on screen and returns what breaks the Windows 11 guidelines that can be measured. The values
come from Microsoft Learn (Typography, Buttons, Tooltips, Color) and from WinUI's own control templates."""

import gi
gi.require_version("Gtk", "4.0")

from gi.repository import Gtk     # noqa: E402  pylint: disable=wrong-import-position

LINE_LENGTH = 60           # Typography, "Character count": 50-60 letters per line, never more
LINE_TOLERANCE = 6         # Letters aren't equally wide: a line of narrow ones holds a few more in the same width
BUTTON_TEXT_LENGTH = 26    # Buttons, "Button text"
BUTTON_HEIGHTS = {32, 24}  # Standard, and compact inside lists
STRETCH_TOLERANCE = 8
TOOLTIP_LENGTH = 200       # "Large blocks of text can be overwhelming"
SPLIT_ARROW_WIDTH = 35     # SplitButtonSecondaryButtonSize
PICTURE_AIR = 8
SENTENCE_END = (".", "!", "?", "…", ":")

# Buttons that are whole rows, cards, tabs or tiles: they fill their list or grid, as in WinUI
WIDE_BUTTON_CLASSES = {
    "sd-settings-link", "sd-card", "sd-tile", "sd-maintab", "sd-view-tab", "sd-nav", "sd-row", "sd-chip", "sd-view-chip"
}
ACCENT_CLASSES = {"suggested-action", "sd-primary"}


def walk(widget, popovers=False):
    """Every widget on screen inside this one. A popover is a surface of its own: it's looked at apart."""

    child = widget.get_first_child()

    while child is not None:
        if child.get_mapped() and (popovers or not isinstance(child, Gtk.Popover)):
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

    lines = get_lines(label)
    problems = []

    for index, (line, is_wrapped) in enumerate(lines):
        if len(line) > LINE_LENGTH + LINE_TOLERANCE and " " in line:
            problems.append(("line-length", f"{len(line)}: {line}"))

        words = line.split()

        if is_wrapped and len(words) > 1 and words[-2].endswith(SENTENCE_END) and words[-1][:1].isupper():
            problems.append(("loose-start", line))

        if index > 0 and lines[index - 1][1] and not is_wrapped and len(words) == 1:
            problems.append(("loose-end", f"{lines[index - 1][0]} / {line}"))

    return problems


def get_button_text(button):

    for widget in walk(button):
        if isinstance(widget, Gtk.Label) and widget.get_text().strip():
            return widget.get_text().strip()

    return ""


def get_button_problems(button):

    classes = set(button.get_css_classes())
    text = get_button_text(button)
    problems = []
    holder = button.get_parent() if isinstance(button.get_parent(), Gtk.MenuButton) else button
    tooltip = (holder.get_tooltip_text() or button.get_tooltip_text() or "").strip()

    if not text:
        has_picture = any(isinstance(widget, (Gtk.Image, Gtk.Picture)) for widget in walk(button))

        if has_picture and not tooltip:
            problems.append(("unnamed-icon", str(sorted(classes))))

        return problems

    if tooltip and tooltip.rstrip(".") == text.rstrip("."):
        problems.append(("tooltip-repeats", text))

    labels = [widget for widget in walk(button) if isinstance(widget, Gtk.Label)]

    # A row, a card or a tile that can be clicked: several texts, or one that isn't centred
    if (len(labels) > 1 or classes & WIDE_BUTTON_CLASSES
            or any(ancestor.get_css_name() in {"row", "modelbutton"} and ancestor.get_width() - button.get_width() < 24
                   for ancestor in get_ancestors(button))):
        return problems

    if len(text) > BUTTON_TEXT_LENGTH:
        problems.append(("button-text", f"{len(text)}: {text}"))

    natural_width = button.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
    in_footer = any(ancestor.has_css_class("sd-dialog-footer") or ancestor.has_css_class("dialog-action-area")
                    for ancestor in get_ancestors(button))

    if button.get_width() > natural_width + STRETCH_TOLERANCE and not in_footer:
        problems.append(("button-stretched", f"{text}: {button.get_width()} px, its text needs {natural_width}"))

    if not classes & {"link", "sd-link"} and button.get_height() not in BUTTON_HEIGHTS:
        problems.append(("button-height", f"{text}: {button.get_height()} px {sorted(classes)}"))

    return problems


def audit(root):
    """The problems under a widget (a window, a page or a popover), as a list of [rule, what]."""

    problems = []
    accents = []

    for widget in [root, *walk(root)]:
        if not is_on_screen(widget):
            continue

        tooltip = (widget.get_tooltip_text() or "").strip()

        if len(tooltip) > TOOLTIP_LENGTH:
            problems.append(("tooltip-length", f"{len(tooltip)}: {tooltip}"))

        if isinstance(widget, Gtk.Label):
            text = widget.get_text().strip()

            if not text:
                continue

            problems += get_line_problems(widget)

            if tooltip == text and not widget.get_layout().is_ellipsized():
                problems.append(("tooltip-repeats", text))

        elif isinstance(widget, Gtk.Button):
            problems += get_button_problems(widget)

            if ACCENT_CLASSES & set(widget.get_css_classes()) and widget.get_sensitive():
                accents.append(get_button_text(widget) or str(widget.get_tooltip_text()))

        elif isinstance(widget, (Gtk.Entry, Gtk.SearchEntry)):
            if widget.get_height() not in BUTTON_HEIGHTS:
                problems.append(("entry-height", f"{widget.get_placeholder_text()}: {widget.get_height()} px"))

        elif type(widget).__name__ == "PersonAvatar" or widget.has_css_class("sd-avatar"):
            row = next((ancestor for ancestor in get_ancestors(widget) if ancestor.get_css_name() == "row"), None)

            if row is not None:
                is_ok, rect = widget.compute_bounds(row)
                air = min(rect.get_y(), row.get_height() - rect.get_y() - rect.get_height()) if is_ok else PICTURE_AIR

                if air < PICTURE_AIR - 2:  # 2 px of each row are the gap between its background and the next one's
                    problems.append(("picture-air", f"{air} px in a row of {row.get_height()} px"))

    if len(accents) > 1:
        problems.append(("accent-buttons", " · ".join(accents)))

    return [list(problem) for problem in dict.fromkeys(problems)]
