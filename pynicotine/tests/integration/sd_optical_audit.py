# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Measures what is seen, not the boxes of the widgets, on every screen:

- each icon is level with the letters beside it. The letters of Segoe UI sit lower than the middle of their line, so an
  icon and a text with their boxes centred look a pixel apart, and more if the icon takes its height from another letter
- texts of several sizes on one line, and the bars of what plays, stand on the same baseline
- the first row of a list is in the middle of its two lines, as the others: no room over it only
- a text doesn't take a second line while there is an empty strip beside it
- a secondary text (grey) isn't larger or heavier than the one it goes with

Only with the measures of Segoe UI (has_windows_letters): with others what is level and the baselines say nothing."""

import gi
gi.require_version("Gtk", "4.0")

from gi.repository import Graphene  # noqa: E402  pylint: disable=wrong-import-position
from gi.repository import Gtk     # noqa: E402  pylint: disable=wrong-import-position
from gi.repository import Pango  # noqa: E402  pylint: disable=wrong-import-position

from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars  # noqa: E402  pylint: disable=wrong-import-position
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
BASE_TOLERANCE = 0.6       # Two bases are compared edge with edge: a pixel is seen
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


def _get_large_letter(context):
    """Ten times larger: in its own size, on Windows, what is measured comes rounded to whole pixels."""

    description = context.get_font_description().copy()
    size = description.get_size() * (1 if description.get_size_is_absolute() else 96 / 72)
    description.set_absolute_size(size * 10)
    return description


def _get_text(label, root):
    """Left, top of the capitals of the first line, right, base of the first line and base of the last one."""

    layout = label.get_layout()
    context = label.get_pango_context()
    capital = Pango.Layout.new(context)
    capital.set_text("H", -1)
    capital.set_font_description(_get_large_letter(context))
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
    return (left, top + first_base + ink.y / 10 / Pango.SCALE, left + logical.width, top + first_base, top + last_base)


def _get_row(widget):
    """The row of a list it's in, or None. A loose song of the collection is a button as wide as one."""
    return next((ancestor for ancestor in get_ancestors(widget)
                 if isinstance(ancestor, Gtk.ListBoxRow) or ancestor.has_css_class("sd-song-tile")), None)


def _get_labels_beside(icon, root):

    icon_left, icon_top, icon_right, icon_bottom = _get_rect(icon, root)
    gap = LARGEST_GAP * get_ui_scale()
    row = _get_row(icon)

    for ancestor in get_ancestors(icon):
        found = []

        if ancestor is row and has_whole_pixels():
            # At the other end of a row with only one line, as the heart of a song
            gap = root.get_width()

        for label in walk(ancestor):
            if not isinstance(label, Gtk.Label) or not label.get_text().strip() or not is_on_screen(label):
                continue

            text = _get_text(label, root)

            if text[1] < icon_bottom + 2 and text[4] > icon_top - 2 and (
                    -2 <= text[0] - icon_right <= gap or -2 <= icon_left - text[2] <= gap):
                found.append((label, text))

        if found:
            if ancestor is row:
                # The main text, not a smaller one beside it
                found = [max(found, key=lambda item: item[1][3] - item[1][1])]

            column = _get_column(found[0][0], ancestor, root)

            if row is not None and has_whole_pixels():
                # Between a small text and the main one, that stand on the same line: with either of them
                texts = [(label, _get_text(label, root)) for label in walk(row)
                         if isinstance(label, Gtk.Label) and label.get_text().strip() and is_on_screen(label)]
                found += [(label, text) for label, text in texts if abs(text[3] - found[0][1][3]) <= BASE_TOLERANCE]

            return found, column

        if ancestor is root or ancestor is row or row is None and isinstance(ancestor, Gtk.Button):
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

    context = widget.get_pango_context()
    description = _get_large_letter(context)
    metrics = context.get_metrics(description)
    return abs((metrics.get_ascent() + metrics.get_descent()) / description.get_size() - WINDOWS_LINE) < 0.06


def has_whole_pixels():
    """Whether lines and letters are placed in whole pixels, as on Windows. Without it GTK puts a baseline up to a pixel
    away from the letters, which says nothing of what is seen there."""

    settings = Gtk.Settings.get_default()
    return (settings.get_property("gtk-font-rendering") == Gtk.FontRendering.MANUAL
            and settings.get_property("gtk-hint-font-metrics"))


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


def _get_line(box):
    """What is written on the line of a horizontal box, also inside others: its labels and the bars of what plays."""

    child = box.get_first_child()

    while child is not None:
        if is_on_screen(child):
            # A key or a counter with a shape of its own is centred in it, and the shape in the line
            if isinstance(child, PlayingBars) and child.is_in_line or isinstance(child, Gtk.Label) and (
                    child.get_text().strip() and child.get_layout().get_line_count() == 1
                    and not child.has_css_class("sd-badge") and not child.get_style_context().get_border().top):
                yield child

            elif isinstance(child, Gtk.Box) and child.get_orientation() == Gtk.Orientation.HORIZONTAL:
                yield from _get_line(child)

        child = child.get_next_sibling()


def _get_base(widget, root):

    if isinstance(widget, Gtk.Label):
        return _get_text(widget, root)[3]

    shapes = widget.get_shapes(widget.get_width(), widget.get_height())
    return _get_rect(widget, root)[1] + max(top + height for _left, top, _width, height in shapes)


def _get_group_base_problems(widgets, root):

    labels = [widget for widget in widgets if isinstance(widget, Gtk.Label)]
    problems = []

    if not labels:
        return problems

    main = max(labels, key=lambda label: _get_letter(label)[0])
    base = _get_base(main, root)

    for widget in widgets:
        offset = _get_base(widget, root) - base

        if abs(offset) > BASE_TOLERANCE:
            name = widget.get_text().strip()[:40] if isinstance(widget, Gtk.Label) else "The bars"
            problems.append(("text-base", f"{name} {abs(offset):.1f} px {'under' if offset > 0 else 'over'} the line "
                                          f"of: {main.get_text().strip()[:40]}"))

    return problems


def get_base_problems(root):

    problems = []

    for box in [root, *walk(root)]:
        if (not isinstance(box, Gtk.Box) or box.get_orientation() != Gtk.Orientation.HORIZONTAL
                or isinstance(box.get_parent(), Gtk.Box)
                and box.get_parent().get_orientation() == Gtk.Orientation.HORIZONTAL):
            continue

        # In a row all of it is one line, however far; in other places, only what is close
        gap = root.get_width() if _get_row(box) is not None else LARGEST_GAP * get_ui_scale()
        groups = []
        last_right = None

        for widget in _get_line(box):
            left, _top, right, _bottom = _get_rect(widget, root)

            if isinstance(widget, Gtk.Label):
                left, _top, right, *_bases = _get_text(widget, root)

            if last_right is None or left - last_right > gap:
                groups.append([])

            groups[-1].append(widget)
            last_right = right

        for group in groups:
            problems += _get_group_base_problems(group, root)

    return problems


def get_row_problems(root):
    """With a line over it and another under it, room over the first row only leaves its text low between them."""

    problems = []

    for rows in walk(root):
        header = rows.get_prev_sibling() if isinstance(rows, Gtk.ListBox) else None
        first, second = (rows.get_row_at_index(0), rows.get_row_at_index(1)) if header is not None else (None, None)

        if (first is None or second is None or not (header.get_mapped() and first.get_mapped() and second.get_mapped())
                or not header.has_css_class("sd-dash-header") or not rows.has_css_class("sd-album-songs")):
            # The ones with a line under the header and another over each row, all of them shadows
            continue

        room = first.compute_bounds(root)[1].get_y() - (
            header.compute_bounds(root)[1].get_y() + header.compute_bounds(root)[1].get_height())

        if room > 1:
            problems.append(("row-centre", f"{room:.0f} px over the first row of a list, and none over the others"))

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

    problems = get_strip_problems(root) + get_rank_problems(root) + get_row_problems(root)

    if has_windows_letters(root):
        problems += get_icon_problems(root)

        if has_whole_pixels():
            problems += get_base_problems(root)

    return [list(problem) for problem in dict.fromkeys(problems)]
