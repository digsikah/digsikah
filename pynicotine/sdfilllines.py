# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The order in which pieces of different widths fill their lines, instead of leaving one alone in the last."""

MAX_AHEAD = 9     # how many of the next ones are tried for a line
MAX_TRIES = 200   # with many of them, any good order will do


def count_lines(widths, line_width, gap):
    """How many pieces go in each line, one after the other."""

    lines = []
    left = -1

    for width in widths:
        if lines and width + gap <= left:
            lines[-1] += 1
            left -= width + gap
        else:
            lines.append(1)
            left = line_width - width

    return lines


def _find_lines(widths, first, candidates, room, gap):
    """Every way of filling a line that starts with first and where none of the candidates left out would fit, as
    [(room left, indexes)]."""

    ways = []

    def add(chosen, start, left):

        for position in range(start, len(candidates)):
            index = candidates[position]

            if widths[index] + gap <= left:
                add([*chosen, index], position + 1, left - widths[index] - gap)

        if all(index in chosen or widths[index] + gap > left for index in candidates):
            ways.append((left, chosen))

    add([first], 0, room - widths[first])
    return sorted(ways)


def fill_lines(widths, line_width, gap):
    """The indexes of the pieces in the order they're shown. It's the one they have, unless another needs fewer lines
    or doesn't leave a single piece in the last one."""

    order = list(range(len(widths)))
    lines = count_lines(widths, line_width, gap)
    fewest = -(-(sum(widths) + gap * len(widths)) // (line_width + gap))

    if len(lines) < 2 or (len(lines) <= fewest and lines[-1] > 1):
        return order

    def get_score(found):
        found_lines = count_lines([widths[index] for index in found], line_width, gap)
        return len(found_lines), found_lines[-1] == 1

    best = order
    num_tries = 0

    def search(filled, remaining, num_lines):
        """The fullest lines first, until there's nothing better or it has been tried enough."""

        nonlocal best, num_tries

        if not remaining:
            num_tries += 1

            if get_score(filled) < get_score(best):
                best = filled

            return get_score(best) <= (fewest, False) or num_tries >= MAX_TRIES

        if num_lines >= get_score(best)[0]:
            num_tries += 1
            return num_tries >= MAX_TRIES

        first, others = remaining[0], remaining[1:]

        for _left, line in _find_lines(widths, first, others[:MAX_AHEAD], line_width, gap):
            if search([*filled, *line], [index for index in others if index not in line], num_lines + 1):
                return True

        return False

    search([], order, 0)
    return best
