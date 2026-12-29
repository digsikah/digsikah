# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A map of the world with some countries painted, in five greens. A click on a country chooses it, and the map comes
closer to it. Ctrl and the wheel come closer to any other place, and dragging moves it."""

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
from pynicotine.gtkgui.widgets.theme import get_grab_cursor
from pynicotine.gtkgui.widgets.theme import get_ui_scale

WORLD = (0.0, 0.0, 800.0, 350.0)
MIN_VIEW_WIDTH = 190       # to see a country well, with its part of the world around it...
SMALL_VIEW_WIDTH = 12      # ...and one so small that from there it would be a dot, such as Malta
SMALL_CONTEXT = 18         # between them, this many times the size of the country
CLOSEST_WIDTH = 10         # for whoever wants to come closer: enough to see the shape of the smallest islands
ZOOM_STEP = 1.6
WHEEL_STEP = 1.25
MOVE_THRESHOLD = 6         # effective pixels, until a press is a drag and not a click
CONTEXT = 2.6              # how much of the neighbours is seen around the chosen country
NUM_LEVELS = 5
IS_AVAILABLE = hasattr(Gsk, "Path")  # GTK 4.14

# On the screen, whatever the zoom. With the whole world in sight, half of Europe is smaller than a pointer
SMALL_SIZE = 24            # a country up to this size is also chosen from around it...
REACH = 8                  # ...this far from its edges, where there is nothing else to choose
TINY_SIZE = 8              # inside a larger neighbour, these ones have a little room of their own too
TINY_REACH = 5
SPECK = 0.9                # on the map: a country up to this size can't be seen with the whole world in sight...
DOT_SIZE = 3               # ...so it's a dot this wide on the screen, always the same, until its shape is larger
# Palestine is in two pieces: the small one can be chosen from around it too
GAZA = ("PS-GAZA", (473.3, 121.6, 0.7, 1.0))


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
    min_width = max(SMALL_VIEW_WIDTH, min(MIN_VIEW_WIDTH, max(width, height) * SMALL_CONTEXT))
    view_width = min(world_width, max(min_width, width * CONTEXT, height * CONTEXT * ratio))
    view_height = view_width / ratio
    left = max(0.0, min(world_width - view_width, x + (width - view_width) / 2))
    top = max(0.0, min(world_height - view_height, y + (height - view_height) / 2))
    return left, top, view_width, view_height


def get_dot(box, width):
    """A circle this wide where a country is."""

    x, y, box_width, box_height = box
    builder = Gsk.PathBuilder.new()
    builder.add_circle(Graphene.Point().init(x + box_width / 2, y + box_height / 2), width / 2)
    return builder.to_path()


def get_level_ranges(maximum):
    """The files of each green, [(first, last)]. Each one is as many times the one before, so that the countries with
    few files are told apart also when one of them has almost all. With last < first, no country can be in it."""

    maximum = max(1, maximum)
    firsts = [math.ceil(round(maximum ** (level / NUM_LEVELS), 6)) for level in range(NUM_LEVELS)]
    return [(first, last) for first, last in zip(firsts, [first - 1 for first in firsts[1:]] + [maximum])]


def get_level(num_files, ranges):
    """From 1 to NUM_LEVELS."""
    return max(level for level, (first, _last) in enumerate(ranges, start=1) if num_files >= first)


def limit_view(left, top, width):
    """A view of this width, or the nearest one that is inside the world."""

    _left, _top, world_width, world_height = WORLD
    width = max(CLOSEST_WIDTH, min(world_width, width))
    height = width * world_height / world_width
    return max(0.0, min(world_width - width, left)), max(0.0, min(world_height - height, top)), width, height


def has_box(view, box):
    """Whether something is all in sight."""

    left, top, width, height = view
    pos_x, pos_y, box_width, box_height = box
    return (left <= pos_x and top <= pos_y and pos_x + box_width <= left + width
            and pos_y + box_height <= top + height)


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
    LEVELS = tuple(f"level-{level}" for level in range(1, NUM_LEVELS + 1))
    COLOURS = ("land", "border", "mark", *LEVELS)
    UNCHOSEN = 0.5  # what is left of the colour of the others, when there is a chosen one
    ZOOM_DURATION = 0.2
    TRAVEL_DURATION = 0.5

    BUBBLE_GAP = 12  # from the pointer, or from the country, to its name

    def __init__(self, on_click, get_text):
        """on_click(code); get_text(code) → what is said of the country under the pointer."""

        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN,
                         accessible_role=Gtk.AccessibleRole.IMG)
        self.add_css_class("sd-world-map")
        self.on_click = on_click
        self.get_text = get_text
        self.on_view_changed = lambda: None
        self.values = {}
        self._levels = {}
        self.selected = None
        self.highlighted = None
        self._view = WORLD
        self._from_view = WORLD
        self._goal_view = WORLD
        self._is_explored = False  # the view was chosen by hand
        self._drag_view = None
        self._zoom = Glide(self, self._on_zoom, 1.0, duration=self.TRAVEL_DURATION)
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
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        drag.connect("cancel", self._on_drag_end)
        self.add_controller(drag)
        # Before the page, that scrolls with the wheel alone
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                          propagation_phase=Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._on_wheel)
        self.add_controller(wheel)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def set_values(self, values, selected=None):
        """values: {country code: files}."""

        if values != self.values or self._empty_land is None:
            self.values = values
            ranges = get_level_ranges(max(values.values(), default=0))
            self._levels = {code: get_level(num_files, ranges) for code, num_files in values.items()}
            builder = Gsk.PathBuilder.new()

            for country in get_countries():
                if country.code not in values:
                    builder.add_path(country.path)

            self._empty_land = builder.to_path()
            self._hide_bubble()

        if selected != self.selected:
            self.selected = selected
            self._show_selected()

        self.queue_draw()

    # What part of the world is seen #

    @property
    def can_zoom_in(self):
        return self._goal_view[2] > CLOSEST_WIDTH + 0.01

    @property
    def can_zoom_out(self):
        return self._goal_view[2] < WORLD[2] - 0.01

    def _go_to_view(self, view, duration):

        self._from_view = self._view
        self._goal_view = view
        self._zoom.duration = duration
        self._zoom.go(0.0, animate=False)
        self._zoom.go(1.0)
        self.on_view_changed()

    def _show_selected(self):

        box = next((country.box for country in get_countries() if country.code == self.selected), None)

        if self._is_explored and (box is None or has_box(self._goal_view, box)):
            # Whoever came closer by hand goes from one neighbour to another without losing the place
            return

        self._is_explored = False
        self._go_to_view(get_view(box), self.TRAVEL_DURATION)

    def show_world(self):

        self._is_explored = False
        self._hide_bubble()
        self._go_to_view(WORLD, self.TRAVEL_DURATION)

    def zoom_in(self):
        self._zoom_by(ZOOM_STEP)

    def zoom_out(self):
        self._zoom_by(1 / ZOOM_STEP)

    def _zoom_by(self, factor, point=None):
        """point: what stays where it is, in pixels of the widget; without it, the centre."""

        widget_width = self.get_width()
        widget_height = self.get_height()

        if widget_width <= 0 or widget_height <= 0:
            return

        pos_x, pos_y = point or (widget_width / 2, widget_height / 2)
        view = self._goal_view
        scale, left, top = self._get_transform(view)
        width = max(CLOSEST_WIDTH, min(WORLD[2], view[2] / factor))

        if width == view[2]:
            return

        new_scale = scale * view[2] / width
        height = width * WORLD[3] / WORLD[2]
        view = limit_view(
            (pos_x - left) / scale + (widget_width - width * new_scale) / 2 / new_scale - pos_x / new_scale,
            (pos_y - top) / scale + (widget_height - height * new_scale) / 2 / new_scale - pos_y / new_scale, width)
        self._is_explored = view != WORLD
        self._hide_bubble()
        self._go_to_view(view, self.ZOOM_DURATION)

    def _on_wheel(self, controller, _delta_x, delta_y):

        if not controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            return Gdk.EVENT_PROPAGATE

        if delta_y:
            # A notch of the wheel is 1; a touchpad gives many small steps, in pixels
            step = delta_y / 40 if controller.get_unit() == Gdk.ScrollUnit.SURFACE else delta_y
            self._zoom_by(WHEEL_STEP ** -max(-3, min(3, step)), self._pointer)

        return Gdk.EVENT_STOP

    def _on_drag_begin(self, gesture, _pos_x, _pos_y):

        if not self.can_zoom_out:
            # The whole world is in sight: there's nowhere to go
            gesture.set_state(Gtk.EventSequenceState.DENIED)

    def _on_drag_update(self, gesture, offset_x, offset_y):

        if self._drag_view is None:
            if math.hypot(offset_x, offset_y) < MOVE_THRESHOLD * get_ui_scale():
                return

            # Not a click any more
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self._zoom.finish()
            self._drag_view = self._view
            self.set_highlighted(None)
            self.set_cursor(get_grab_cursor(is_grabbing=True))

        left, top, width, _height = self._drag_view
        scale = self._get_transform(self._drag_view)[0]
        self._view = self._from_view = self._goal_view = limit_view(
            left - offset_x / scale, top - offset_y / scale, width)
        self._is_explored = True
        self.queue_draw()

    def _on_drag_end(self, *_args):

        if self._drag_view is not None:
            self._drag_view = None
            self.set_cursor(None)

    # The country under the pointer #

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

    def _get_transform(self, view=None):
        """The scale and where the corner of the map falls, with the view centred."""

        left, top, view_width, view_height = view or self._view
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
        places = [(country.code, country.box) for country in painted]

        if "PS" in self.values and GAZA[1][3] * scale >= DOT_SIZE * get_ui_scale():
            places.append(GAZA)

        boxes = {
            code: ((left + box_x * scale) / ui_scale, (top + box_y * scale) / ui_scale,
                   width * scale / ui_scale, height * scale / ui_scale)
            for code, (box_x, box_y, width, height) in places
        }
        nearest = get_nearest_small((pos_x / ui_scale, pos_y / ui_scale), boxes, exact)
        return "PS" if nearest == GAZA[0] else nearest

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

        if self._drag_view is not None:
            self._pointer = (pos_x, pos_y)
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
        dots = []

        snapshot.append_stroke(self._empty_land, borders, colours["border"])

        for country in get_countries():
            level = self._levels.get(country.code)

            if level is None:
                if country.code and country.code == self.highlighted:
                    marked.append(country)
                continue

            colour = colours[self.LEVELS[level - 1]]

            if self.selected is not None and country.code != self.selected:
                colour = mix(colours["land"], colour, self.UNCHOSEN)

            snapshot.append_fill(country.path, winding, colour)
            snapshot.append_stroke(country.path, borders, colours["border"])

            size = max(country.box[2:])

            if size <= SPECK and size * scale < DOT_SIZE * get_ui_scale():
                dots.append((country, colour))
            elif country.code in (self.selected, self.highlighted):
                marked.append(country)

        for country in marked:
            # Over the borders of the neighbours
            snapshot.append_stroke(country.path, Gsk.Stroke.new(1.6 / scale), colours["mark"])

        for country, colour in dots:
            dot = get_dot(country.box, DOT_SIZE * get_ui_scale() / scale)
            is_marked = country.code in (self.selected, self.highlighted)
            snapshot.append_stroke(dot, Gsk.Stroke.new(1.6 / scale), colours["mark" if is_marked else "border"])
            snapshot.append_fill(dot, winding, colour)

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
