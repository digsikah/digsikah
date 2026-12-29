# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Measures what is seen, not the boxes of the widgets, on every screen:

- each icon is level with the letters beside it. The letters of Segoe UI sit lower than the middle of their line, so an
  icon and a text with their boxes centred look a pixel apart, and more if the icon takes its height from another letter
- a text doesn't take a second line while there is an empty strip beside it
- a secondary text (grey) isn't larger or heavier than the one it goes with

Only with the measures of Segoe UI (has_windows_letters): with others the first one says nothing."""

import gi
gi.require_version("Gtk", "4.0")

from gi.repository import Graphene  # noqa: E402  pylint: disable=wrong-import-position
from gi.repository import Gtk     # noqa: E402  pylint: disable=wrong-import-position
from gi.repository import Pango  # noqa: E402  pylint: disable=wrong-import-position

from pynicotine.gtkgui.widgets.theme import get_ui_scale  # noqa: E402  pylint: disable=wrong-import-position
from pynicotine.tests.integration.sd_guidelines_audit import get_ancestors  # noqa: E402  pylint: disable=wrong-import-position
from pynicotine.tests.integration.sd_guidelines_audit import get_lines  # noqa: E402  pylint: disable=wrong-import-position
from pynicotine.tests.integration.sd_guidelines_audit import is_on_screen  # noqa: E402  pylint: disable=wrong-import-position
from pynicotine.tests.integration.sd_guidelines_audit import walk  # noqa: E402  pylint: disable=wrong-import-position

ICON_NAMES = {"arrow", "check", "radio", "expander"}  # The ones GTK draws itself
LARGEST_ICON = 32          # Larger ones are pictures, with a place of their own
BAR_HEIGHT = 8
LARGEST_GAP = 24           # Further away, they aren't one piece
LINE_TOLERANCE = 0.85      # Real pixels. An even icon in an odd line can't be nearer than half a pixel
BLOCK_TOLERANCE = 1.5      # Beside a title and its description, centred in the card as WinUI does
WINDOWS_LINE = 2724 / 2048  # Height of a line of Segoe UI for the size of its letter
SHORT_LINE = 36            # Letters. A longer line can end there because of its next word or of a short sentence
EMPTY_STRIP = 96           # Less is what the last words leave when they go together to the next line
SECONDARY_CLASSES = {"sd-t2", "sd-t3", "sd-small", "sd-caption", "dim-label"}


def _is_icon(widget):

    if widget.get_css_name() in ICON_NAMES:
        return True

    return isinstance(widget, Gtk.Image) and widget.get_storage_type() != Gtk.ImageType.EMPTY


def _get_rect(widget, root):
    """Left, top, right and bottom of what is inside its padding, once moved by its transform."""

    _is_ok, start = widget.compute_point(root, Graphene.Point())
    _is_ok, end = widget.compute_point(root, Graphene.Point().init(widget.get_width(), widget.get_height()))
    return start.x, start.y, end.x, end.y


def _get_text(label, root):
    """Left, top of the capitals of the first line, right, base of the first line and base of the last one."""

    layout = label.get_layout()
    context = label.get_pango_context()
    capital = Pango.Layout.new(context)
    capital.set_text("H", -1)
    ink, _logical = capital.get_line_readonly(0).get_extents()
    offset_x, offset_y = label.get_layout_offsets()
    _ink, logical = layout.get_pixel_extents()
    _is_ok, start = label.compute_point(root, Graphene.Point())
    iterator = layout.get_iter()
    first_base = last_base = iterator.get_baseline() / Pango.SCALE

    while iterator.next_line():
        last_base = iterator.get_baseline() / Pango.SCALE

    left = start.x + offset_x + logical.x
    top = start.y + offset_y
    return (left, top + first_base + ink.y / Pango.SCALE, left + logical.width, top + first_base, top + last_base)


def _get_labels_beside(icon, root):

    icon_left, icon_top, icon_right, icon_bottom = _get_rect(icon, root)
    gap = LARGEST_GAP * get_ui_scale()

    for ancestor in get_ancestors(icon):
        found = []

        for label in walk(ancestor):
            if not isinstance(label, Gtk.Label) or not label.get_text().strip() or not is_on_screen(label):
                continue

            text = _get_text(label, root)

            if text[1] < icon_bottom + 2 and text[4] > icon_top - 2 and (
                    -2 <= text[0] - icon_right <= gap or -2 <= icon_left - text[2] <= gap):
                found.append((label, text))

        if found:
            return found, _get_column(found[0][0], ancestor, root)

        if ancestor is root or isinstance(ancestor, (Gtk.Button, Gtk.ListBoxRow)):
            break

    return [], ([], [])


def _get_column(label, ancestor, root):
    """All the texts of the column this one is in: an icon can be centred with a title and its description."""

    column = label

    while column.get_parent() is not ancestor and column.get_parent() is not None:
        column = column.get_parent()

    texts = [_get_text(widget, root) for widget in [column, *walk(column)]
             if isinstance(widget, Gtk.Label) and widget.get_text().strip() and is_on_screen(widget)]
    # A bar under a name, as in the lists of Statistics, is the end of its block
    bars = [_get_rect(widget, root)[3] for widget in walk(column)
            if widget.get_first_child() is None and not isinstance(widget, (Gtk.Label, Gtk.Image))
            and 1 < widget.get_height() <= BAR_HEIGHT * get_ui_scale()]
    return texts, bars


def get_icon_offsets(root):
    """For every icon with a text beside it: how far its centre is from that of the letters, in real pixels, whether
    it's level with a single line, the icon and the label. Negative is too high. An icon can be level with the first
    line or with the whole block of text."""

    offsets = []

    for icon in walk(root):
        if not _is_icon(icon) or not is_on_screen(icon) or icon.get_height() > LARGEST_ICON * get_ui_scale():
            continue

        labels, (column, bars) = _get_labels_beside(icon, root)

        if not labels:
            continue

        _left, icon_top, _right, icon_bottom = _get_rect(icon, root)
        centre = (icon_top + icon_bottom) / 2
        line = min((centre - (text[1] + text[3]) / 2 for _label, text in labels), key=abs)
        block_top = min(text[1] for text in column)
        # All of it, or a title and the first line of what goes under it, however long that is
        block_ends = [max(text[4] for text in column), *sorted(text[3] for text in column)[1:2], *bars]
        block = min((centre - (block_top + block_end) / 2 for block_end in block_ends), key=abs)
        has_lines = len(column) > 1 or bars or column[0][3] != column[0][4]
        label = min(labels, key=lambda item: item[1][1])[0]

        if has_lines and abs(block) < abs(line):
            offsets.append((block, False, icon, label))
        else:
            offsets.append((line, True, icon, label))

    return offsets


def _get_letter(label):
    """Size, in the px of the design, and weight."""

    description = label.get_pango_context().get_font_description()
    size = description.get_size() / Pango.SCALE

    if not description.get_size_is_absolute():
        size = size * 96 / 72

    return round(size / get_ui_scale()), int(description.get_weight())


def has_windows_letters(widget):

    metrics = widget.get_pango_context().get_metrics()
    description = widget.get_pango_context().get_font_description()
    size = description.get_size() * (1 if description.get_size_is_absolute() else 96 / 72)
    return abs((metrics.get_ascent() + metrics.get_descent()) / size - WINDOWS_LINE) < 0.06


def get_icon_problems(root):

    problems = []
    # Over 125 % a pixel is smaller to the eye
    factor = max(1, get_ui_scale() / 1.25)

    for offset, is_line, icon, label in get_icon_offsets(root):
        if abs(offset) <= (LINE_TOLERANCE if is_line else BLOCK_TOLERANCE) * factor:
            continue

        name = icon.get_icon_name() if isinstance(icon, Gtk.Image) else icon.get_css_name()
        problems.append(("icon-level", f"{name} {abs(offset):.1f} px too {'low' if offset > 0 else 'high'}: "
                                       f"{label.get_text().strip()[:60]}"))

    return problems


def _get_room_beside(label, root):
    """Empty px at the right of the longest line, until the next thing or the edge of its box."""

    layout = label.get_layout()
    left, top, _right, bottom = _get_rect(label, root)
    longest = max(layout.get_line_readonly(index).get_pixel_extents()[1].width
                  for index in range(layout.get_line_count()))
    text_end = left + label.get_layout_offsets()[0] + longest
    previous = label

    for ancestor in get_ancestors(label):
        for child in walk(ancestor):
            if child is previous or child.is_ancestor(previous) or previous.is_ancestor(child):
                continue

            rect = _get_rect(child, root)

            if rect[0] >= text_end - 1 and rect[2] - rect[0] > 1 and rect[1] < bottom and rect[3] > top:
                return rect[0] - text_end

        if ancestor is root or any("card" in css_class or "box" in css_class or "notice" in css_class
                                   for css_class in ancestor.get_css_classes()):
            return _get_rect(ancestor, root)[2] - text_end

        previous = ancestor

    return 0


def get_strip_problems(root):

    problems = []

    for label in walk(root):
        if (not isinstance(label, Gtk.Label) or not label.get_wrap() or not is_on_screen(label)
                or label.has_css_class("sd-path") or label.get_justify() == Gtk.Justification.CENTER
                or label.get_layout().get_line_count() < 2):
            continue

        if any(ancestor.has_css_class("sd-dash-album") for ancestor in get_ancestors(label)):
            # The name of an album is as wide as its cover, also in the last row of them
            continue

        lines = [line for line, is_wrapped in get_lines(label) if is_wrapped]

        if not lines or max(len(line) for line in lines) >= SHORT_LINE:
            continue

        room = _get_room_beside(label, root) / get_ui_scale()

        if room > EMPTY_STRIP:
            problems.append(("empty-strip", f"{room:.0f} px beside {lines}"))

    return problems


def get_rank_problems(root):

    problems = []

    for box in [root, *walk(root)]:
        if not isinstance(box, Gtk.Box) or box.get_orientation() != Gtk.Orientation.VERTICAL:
            continue

        main = None
        child = box.get_first_child()

        while child is not None:
            if not isinstance(child, Gtk.Label) or not is_on_screen(child) or not child.get_text().strip():
                main = None if child.get_mapped() else main

            elif not SECONDARY_CLASSES & set(child.get_css_classes()):
                main = child

            elif main is not None:
                size, weight = _get_letter(child)
                main_size, main_weight = _get_letter(main)

                if size > main_size or size == main_size and weight > main_weight:
                    problems.append(("text-rank", f"{size}/{weight} {child.get_text()[:40]} under "
                                                  f"{main_size}/{main_weight} {main.get_text()[:40]}"))

            child = child.get_next_sibling()

    return problems


def audit(root):
    """The problems under a widget (a window, a page or a popover), as a list of [rule, what]."""

    problems = get_strip_problems(root) + get_rank_problems(root)

    if has_windows_letters(root):
        problems += get_icon_problems(root)

    return [list(problem) for problem in dict.fromkeys(problems)]
