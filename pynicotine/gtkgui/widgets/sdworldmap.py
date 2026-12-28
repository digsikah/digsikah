# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A map of the world with some countries painted, more or less strong. A click on a country chooses it, and the map
comes closer to it."""

import math
import os

from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

import pynicotine

from pynicotine.gtkgui.widgets.sdcharts import Glide
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale

WORLD = (0.0, 0.0, 800.0, 350.0)
MIN_VIEW_WIDTH = 190       # closer, the borders look like broken lines
CONTEXT = 2.6              # how much of the neighbours is seen around the chosen country
IS_AVAILABLE = hasattr(Gsk, "Path")  # GTK 4.14

# On the screen, whatever the zoom. With the whole world in sight, half of Europe is smaller than a pointer
SMALL_SIZE = 24            # a country up to this size is also chosen from around it...
REACH = 8                  # ...this far from its edges, where there is nothing else to choose
TINY_SIZE = 8              # inside a larger neighbour, these ones have a little room of their own too
TINY_REACH = 5


class Country(NamedTuple):
    code: str
    box: tuple      # of its largest piece: x, y, width, height
    path: object


_countries = []


def get_countries():
    """The countries of the data file, read once."""

    if not _countries:
        file_path = os.path.join(os.path.dirname(os.path.realpath(pynicotine.__file__)), "external", "data",
                                 "world_map.csv")

        with open(file_path, encoding="utf-8") as file_handle:
            for line in file_handle:
                line = line.strip()

                if line and not line.startswith("#"):
                    code, *numbers, path = line.split(";")
                    _countries.append(Country(code, tuple(float(number) for number in numbers), Gsk.Path.parse(path)))

    return _countries


def get_view(box):
    """The part of the map to show to see a country well, with some of its neighbours."""

    if box is None:
        return WORLD

    x, y, width, height = box
    _left, _top, world_width, world_height = WORLD
    ratio = world_width / world_height
    view_width = min(world_width, max(MIN_VIEW_WIDTH, width * CONTEXT, height * CONTEXT * ratio))
    view_height = view_width / ratio
    left = max(0.0, min(world_width - view_width, x + (width - view_width) / 2))
    top = max(0.0, min(world_height - view_height, y + (height - view_height) / 2))
    return left, top, view_width, view_height


def get_nearest_small(point, boxes, exact=None):
    """The country that is meant by a point that isn't exactly on it. point and boxes ({code: x, y, width, height}) in
    effective pixels of the screen; exact: the country under the point, if any."""

    pos_x, pos_y = point

    if exact is not None and max(boxes[exact][2:]) < TINY_SIZE:
        return exact

    nearest = exact
    shortest = None

    for code, (left, top, width, height) in boxes.items():
        to_centre = math.hypot(pos_x - left - width / 2, pos_y - top - height / 2)

        if exact is not None:
            is_near = max(width, height) < TINY_SIZE and to_centre <= TINY_REACH
        else:
            to_edge = math.hypot(max(left - pos_x, 0, pos_x - left - width), max(top - pos_y, 0, pos_y - top - height))
            is_near = max(width, height) < SMALL_SIZE and to_edge <= REACH

        if is_near and (shortest is None or to_centre < shortest):
            nearest = code
            shortest = to_centre

    return nearest


class WorldMap(Gtk.Widget):

    __gtype_name__ = "SdWorldMap"

    # The colours, from the CSS
    COLOURS = ("land", "border", "full", "mark")
    WEAKEST = 0.35  # the country with the fewest files is still seen

    BUBBLE_GAP = 12  # from the pointer, or from the country, to its name

    def __init__(self, on_click, get_text):
        """on_click(code); get_text(code) → what is said of the country under the pointer."""

        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN,
                         accessible_role=Gtk.AccessibleRole.IMG)
        self.add_css_class("sd-world-map")
        self.on_click = on_click
        self.get_text = get_text
        self.values = {}
        self.selected = None
        self.highlighted = None
        self._view = WORLD
        self._from_view = WORLD
        self._goal_view = WORLD
        self._zoom = Glide(self, self._on_zoom, 1.0, duration=0.5)
        self._empty_land = None  # every country without files, as one shape: one thing to draw, not 150

        # Widgets that only hold a colour of the CSS
        self._samples = {}

        for name in self.COLOURS:
            sample = Gtk.Box(visible=False)
            sample.add_css_class(f"sd-map-{name}")
            sample.set_parent(self)
            self._samples[name] = sample

        # Like a tooltip, but at once: with countries this small, it has to be seen which one a click would choose
        self._pointer = None
        self._bubble = Gtk.Label(visible=False, can_target=False)
        add_css_class(self._bubble, "sd-map-bubble")
        self._bubble.set_parent(self)

        click = Gtk.GestureClick()
        click.connect("released", self._on_released)
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def set_values(self, values, selected=None):
        """values: {country code: from 0 to 1}."""

        if values != self.values or self._empty_land is None:
            self.values = values
            builder = Gsk.PathBuilder.new()

            for country in get_countries():
                if country.code not in values:
                    builder.add_path(country.path)

            self._empty_land = builder.to_path()
            self._hide_bubble()

        if selected != self.selected:
            self.selected = selected
            self._from_view = self._view
            self._goal_view = get_view(next(
                (country.box for country in get_countries() if country.code == selected), None)
                if selected else None)
            self._zoom.go(0.0, animate=False)
            self._zoom.go(1.0)

        self.queue_draw()

    def set_highlighted(self, code, name=None):
        """The country under the pointer, here or in a list beside the map. name: what to call it, from a list."""

        if code != self.highlighted:
            self.highlighted = code
            self.queue_draw()

        if code is None:
            self._hide_bubble()

        elif name:
            self._pointer = None
            self._show_bubble(name)

    def _show_bubble(self, text):

        self._bubble.set_label(text)
        self._bubble.set_visible(True)
        self.queue_allocate()

    def _hide_bubble(self):
        self._bubble.set_visible(False)

    def _get_bubble_target(self):
        """What the name goes over: the pointer, or the country chosen in a list. As (x, top, bottom)."""

        if self._pointer is not None:
            pos_x, pos_y = self._pointer
            return pos_x, pos_y, pos_y

        box = next((country.box for country in get_countries() if country.code == self.highlighted), None)

        if box is None:
            return None

        scale, left, top = self._get_transform()
        pos_x, pos_y, width, height = box
        return left + (pos_x + width / 2) * scale, top + pos_y * scale, top + (pos_y + height) * scale

    def _on_zoom(self, progress):
        self._view = tuple(start + (goal - start) * progress
                           for start, goal in zip(self._from_view, self._goal_view))

        if self._bubble.get_visible():
            self.queue_allocate()

        self.queue_draw()

    def _get_transform(self):
        """The scale and where the corner of the map falls, with the view centred."""

        left, top, view_width, view_height = self._view
        width = self.get_width()
        height = self.get_height()
        scale = min(width / view_width, height / view_height)
        return scale, (width - view_width * scale) / 2 - left * scale, (height - view_height * scale) / 2 - top * scale

    def get_country_at(self, pos_x, pos_y):
        """The code of the painted country at a point, or of a small one beside it, or None."""

        scale, left, top = self._get_transform()

        if scale <= 0:
            return None

        point = Graphene.Point().init((pos_x - left) / scale, (pos_y - top) / scale)

        # The small ones are last in the file, and drawn over the others
        painted = [country for country in reversed(get_countries()) if country.code in self.values]
        exact = next((country.code for country in painted if country.path.in_fill(point, Gsk.FillRule.WINDING)), None)
        ui_scale = get_ui_scale()
        boxes = {
            country.code: ((left + country.box[0] * scale) / ui_scale, (top + country.box[1] * scale) / ui_scale,
                           country.box[2] * scale / ui_scale, country.box[3] * scale / ui_scale)
            for country in painted
        }
        return get_nearest_small((pos_x / ui_scale, pos_y / ui_scale), boxes, exact)

    def _on_released(self, _gesture, _num_press, pos_x, pos_y):

        code = self.get_country_at(pos_x, pos_y)

        if code is not None:
            # The map moves under the pointer
            self._hide_bubble()
            self.on_click(code)

    def _on_motion(self, _controller, pos_x, pos_y):
        """A country that can be clicked shows its outline and its name under the pointer."""

        if (pos_x, pos_y) == self._pointer:
            return

        self._pointer = (pos_x, pos_y)
        code = self.get_country_at(pos_x, pos_y)
        self.set_highlighted(code)

        if code is not None:
            self._show_bubble(self.get_text(code))

    def _on_leave(self, *_args):
        self._pointer = None
        self.set_highlighted(None)

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            return 80, 400, -1, -1

        return 48, round((for_size if for_size > 0 else 400) * WORLD[3] / WORLD[2]), -1, -1

    def do_size_allocate(self, width, height, _baseline):

        if not self._bubble.get_visible():
            return

        bubble_width = self._bubble.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        bubble_height = self._bubble.measure(Gtk.Orientation.VERTICAL, bubble_width)[1]
        target = self._get_bubble_target()
        gap = round(self.BUBBLE_GAP * get_ui_scale())
        pos_x = pos_y = 0

        if target is not None:
            centre, above, below = target
            pos_x = max(0, min(width - bubble_width, round(centre - bubble_width / 2)))
            pos_y = round(above - gap - bubble_height)

            if pos_y < 0:
                # Below, away from the arrow of the pointer
                pos_y = round(below + (2 * gap if self._pointer is not None else gap))

            pos_y = max(0, min(height - bubble_height, pos_y))

        self._bubble.allocate(bubble_width, bubble_height, -1, Gsk.Transform.new().translate(
            Graphene.Point().init(pos_x, pos_y)))

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self._empty_land is None or self.get_width() <= 0 or self.get_height() <= 0:
            return

        colours = {name: sample.get_color() for name, sample in self._samples.items()}
        scale, left, top = self._get_transform()
        winding = Gsk.FillRule.WINDING
        snapshot.save()
        snapshot.translate(Graphene.Point().init(left, top))
        snapshot.scale(scale, scale)
        snapshot.append_fill(self._empty_land, winding, colours["land"])
        borders = Gsk.Stroke.new(0.8 / scale)
        marked = []

        snapshot.append_stroke(self._empty_land, borders, colours["border"])

        for country in get_countries():
            value = self.values.get(country.code)

            if value is None:
                if country.code and country.code == self.highlighted:
                    marked.append(country)
                continue

            strength = self.WEAKEST + (1 - self.WEAKEST) * max(0.0, min(1.0, value)) ** 0.5

            if self.selected is not None and country.code != self.selected:
                strength *= 0.4

            snapshot.append_fill(country.path, winding, mix(colours["land"], colours["full"], strength))
            snapshot.append_stroke(country.path, borders, colours["border"])

            if country.code in (self.selected, self.highlighted):
                marked.append(country)

        for country in marked:
            # Over the borders of the neighbours
            snapshot.append_stroke(country.path, Gsk.Stroke.new(1.6 / scale), colours["mark"])

        snapshot.restore()

        if self._bubble.get_visible():
            self.snapshot_child(self._bubble, snapshot)

    def do_dispose(self):

        if self._bubble is not None:
            self._bubble.unparent()
            self._bubble = None

        for sample in self._samples.values():
            sample.unparent()

        self._samples = {}


def mix(first, second, amount):
    """As color-mix() in CSS: each colour counts as much as it can be seen. Over Mica the land is a thin veil of white,
    and mixed as a solid white it made the countries with the fewest files the brightest ones."""

    first_weight = first.alpha * (1 - amount)
    second_weight = second.alpha * amount
    colour = Gdk.RGBA()
    colour.alpha = first_weight + second_weight

    if colour.alpha > 0:
        colour.red = (first.red * first_weight + second.red * second_weight) / colour.alpha
        colour.green = (first.green * first_weight + second.green * second_weight) / colour.alpha
        colour.blue = (first.blue * first_weight + second.blue * second_weight) / colour.alpha

    return colour
