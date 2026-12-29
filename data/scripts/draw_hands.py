# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Draws the open and the closed hand in the sizes Windows uses for the pointer (needs Pillow).

White with a dark line, with fingers and height like the hand Windows shows over a link.
Usage: python3 draw_hands.py FOLDER"""

import sys

from PIL import Image, ImageChops, ImageDraw

S = 16                                # Drawn this many times larger, then reduced
LINE_COLOR = (20, 20, 20)
SIZES = ((32, 3, 1), (48, 4, 1), (64, 6, 2))   # Size of the image, distance between fingers, width of the line


def draw(size, pitch, line, is_closed):

    scale = size / 32
    white = pitch - line              # Width of a finger, without its line
    left = round(6 * scale)           # Where the first finger begins

    def shapes(grow):
        mask = Image.new("L", (size * S, size * S))
        pen = ImageDraw.Draw(mask)

        def box(x0, y0, x1, y1, radius):
            pen.rounded_rectangle(((x0 - grow) * S, (y0 - grow) * S, (x1 + grow) * S - 1, (y1 + grow) * S - 1),
                                  (radius + grow) * S, fill=255)

        def limb(points, width):
            half = width / 2 + grow
            points = [(x * S, y * S) for x, y in points]
            pen.line(points, fill=255, width=round(2 * half * S))
            for x, y in points:
                pen.ellipse((x - half * S, y - half * S, x + half * S, y + half * S), fill=255)

        tops = (8, 7, 7, 8) if is_closed else (3, 1, 2, 4)
        palm_top = 11 if is_closed else 12
        bottom = 20 if is_closed else 22
        right = left + 4 * pitch - line

        for i, top in enumerate(tops):
            x = left + i * pitch
            box(x, round(top * scale), x + white, (palm_top + 2) * scale, white / 2)

        # Palm: straight at the top, narrower at the wrist
        limb_width = 6 * scale
        half = limb_width / 2
        box(left, palm_top * scale, right, (bottom - 4) * scale, 0.8 * scale)
        limb([(left + half, (bottom - 5) * scale), (left + half + 1.2 * scale, bottom * scale - half),
              (right - half - 0.8 * scale, bottom * scale - half), (right - half, (bottom - 5) * scale)], limb_width)

        if is_closed:
            limb([(left - 1.2 * scale, 12.5 * scale), (left - 0.8 * scale, 14 * scale),
                  (left + 3 * scale, 17 * scale)], 2.6 * scale)
        else:
            limb([(left - 3.6 * scale, 12.6 * scale), (left - 1.5 * scale, 14.4 * scale),
                  (left + 2.5 * scale, 18 * scale)], 2.6 * scale)

        return mask

    inside, outside = shapes(0), shapes(line)
    masks = (inside, ImageChops.lighter(inside, outside))
    reduced = [mask.resize((size, size), Image.Resampling.BOX) for mask in masks]
    image = Image.new("RGBA", (size, size))

    for y in range(size):
        for x in range(size):
            fill, alpha = (mask.getpixel((x, y)) for mask in reduced)

            if alpha:
                part = min(1, fill / alpha)
                image.putpixel((x, y), tuple(round(c + (255 - c) * part) for c in LINE_COLOR) + (alpha,))

    return image


if __name__ == "__main__":
    for image_size, *widths in SIZES:
        for name in ("grab", "grabbing"):
            picture = draw(image_size, *widths, is_closed=name == "grabbing")
            picture.save(f"{sys.argv[1]}/{name}-{image_size}.png", optimize=True)
