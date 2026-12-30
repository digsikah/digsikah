# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A map of the world with some countries painted, in five greens. A click on a country chooses it, and the map comes
closer to it. Ctrl and the wheel come closer to any other place, and dragging moves it."""

import bisect
import math
import os
import re

from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

import pynicotine

from pynicotine.gtkgui.widgets.sdcharts import Glide
from pynicotine.gtkgui.widgets.sdslide import EASE_GROW
from pynicotine.gtkgui.widgets.sdslide import bezier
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
CURVE = 1.2                # how much a trip goes up to see the way, as a plane does, instead of along the ground
CLOSER_STEP = 1.25         # whoever came closer by hand only comes a little closer to a country chosen from there
HOP = 1.18                 # between neighbours the map goes up at least this much, so that it's seen coming closer
TRAVEL_EASE = bezier(0.3, 0, 0.1, 1)  # it leaves gently and arrives more gently still
TRACE_EASE = bezier(0.45, 0, 0.55, 1)
MAIN_PIECE = 0.3           # next to the longest piece: the light goes along these ones, and the islands just light up
SOFT_VIEW_WIDTH = 100
COARSE_VIEW_WIDTH = 280    # from this far, while it moves, the coasts are drawn with fewer points
NUM_LEVELS = 5
IS_AVAILABLE = hasattr(Gsk, "Path")  # GTK 4.14
OPAQUE = Gdk.RGBA(red=0, green=0, blue=0, alpha=1)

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
    coarse_path: object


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
                    code, *numbers, path, coarse_path = line.split(";")
                    path = Gsk.Path.parse(path)
                    _countries.append(Country(code, tuple(float(number) for number in numbers), path,
                                              Gsk.Path.parse(coarse_path) if coarse_path else path))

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


def join_paths(paths):

    builder = Gsk.PathBuilder.new()

    for path in paths:
        builder.add_path(path)

    return builder.to_path()


def get_outline(path):
    """The pieces of a country, that only have straight lines: [(points, length up to each one)], and how long the
    longest one is."""

    pieces = []

    for piece in path.to_string().split("M")[1:]:
        numbers = [float(number) for number in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", piece)]
        points = list(zip(numbers[::2], numbers[1::2]))

        if points[0] != points[-1]:
            points.append(points[0])

        lengths = [0.0]

        for point, next_point in zip(points, points[1:]):
            lengths.append(lengths[-1] + math.dist(point, next_point))

        pieces.append((points, lengths))

    return pieces, max((lengths[-1] for _points, lengths in pieces), default=0)


def get_traced(outline, progress):
    """What the light has gone along so far, and the islands, that aren't gone along."""

    pieces, longest = outline
    traced = Gsk.PathBuilder.new()
    islands = Gsk.PathBuilder.new()

    for points, lengths in pieces:
        if lengths[-1] < longest * MAIN_PIECE:
            islands.move_to(*points[0])

            for point in points[1:]:
                islands.line_to(*point)

            continue

        end = lengths[-1] * progress
        last = bisect.bisect_right(lengths, end) - 1
        traced.move_to(*points[0])

        for point in points[1:last + 1]:
            traced.line_to(*point)

        if last < len(points) - 1:
            part = (end - lengths[last]) / (lengths[last + 1] - lengths[last])
            (from_x, from_y), (to_x, to_y) = points[last:last + 2]
            traced.line_to(from_x + (to_x - from_x) * part, from_y + (to_y - from_y) * part)

    return traced.to_path(), islands.to_path()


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


def get_zoom(start, goal):
    """The way between two views around a point that stays where it is, as {0…1: view}. Each moment it's as many times
    larger as the one before: adding the same width each time, the first step from very close would be a leap."""

    ratio = goal[2] / start[2]

    def get_view_at(progress):
        width = start[2] * ratio ** progress
        amount = (width - start[2]) / (goal[2] - start[2]) if abs(ratio - 1) > 0.001 else progress
        return tuple(first + (last - first) * amount for first, last in zip(start, goal))

    return get_view_at


def get_closer_view(view, box):
    """From a view that was chosen by hand: the same part of the world, around a country and a little closer to it.
    Never closer than from the list, or going from one neighbour to another would end up too close."""

    width = min(view[2], max(get_view(box)[2], view[2] / CLOSER_STEP))
    height = width * WORLD[3] / WORLD[2]
    return limit_view(box[0] + (box[2] - width) / 2, box[1] + (box[3] - height) / 2, width)


def get_hop(start, goal):
    """The way to a country that is seen from almost as close as now: up a little and down on it. Going only sideways,
    or not moving at all, it would look chosen all at once. As get_trip()."""

    get_view_at, length = get_trip(start, goal)
    highest = max(get_view_at(step / 20)[2] for step in range(21))
    missing = max(0, math.log(HOP * goal[2] / highest))

    if missing == 0:
        return get_view_at, length

    def get_higher_view_at(progress):

        left, top, width, height = get_view_at(progress)
        higher_width = width * math.exp(missing * math.sin(math.pi * progress) ** 2)
        higher_height = height * higher_width / width
        return limit_view(left + (width - higher_width) / 2, top + (height - higher_height) / 2, higher_width)

    return get_higher_view_at, length


def get_trip(start, goal):
    """The way from a view to another place, and how long it is. It goes up, along and down in one curve, so that what
    is seen moves always as fast ("Smooth and efficient zooming and panning", van Wijk and Nuij, 2003)."""

    start_x, start_y = start[0] + start[2] / 2, start[1] + start[3] / 2
    goal_x, goal_y = goal[0] + goal[2] / 2, goal[1] + goal[3] / 2
    distance = math.hypot(goal_x - start_x, goal_y - start_y)
    start_width, goal_width = start[2], goal[2]

    if distance < 0.01 * min(start_width, goal_width):
        return get_zoom(start, goal), abs(math.log(goal_width / start_width)) / CURVE

    def get_angle(width, sign):
        height = (goal_width ** 2 - start_width ** 2 + sign * CURVE ** 4 * distance ** 2) / (
            2 * width * CURVE ** 2 * distance)
        return -math.asinh(height)

    first_angle = get_angle(start_width, 1)
    length = (get_angle(goal_width, -1) - first_angle) / CURVE

    def get_view_at(progress):

        if progress >= 1:
            return goal

        angle = first_angle + CURVE * length * progress
        width = start_width * math.cosh(first_angle) / math.cosh(angle)
        along = start_width / CURVE ** 2 / distance * (
            math.cosh(first_angle) * math.tanh(angle) - math.sinh(first_angle))
        height = width * WORLD[3] / WORLD[2]
        return limit_view(start_x + (goal_x - start_x) * along - width / 2,
                          start_y + (goal_y - start_y) * along - height / 2, width)

    return get_view_at, length


def has_box(view, box):
    """Whether something is all in sight."""

    left, top, width, height = view
    pos_x, pos_y, box_width, box_height = box
    return (left <= pos_x and top <= pos_y and pos_x + box_width <= left + width
            and pos_y + box_height <= top + height)


def get_distance(point, box):
    """From a point to the centre of a box."""
    return math.hypot(point[0] - box[0] - box[2] / 2, point[1] - box[1] - box[3] / 2)


def get_nearest_small(point, boxes, exact=None):
    """The country that is meant by a point that isn't exactly on it. point and boxes ({code: x, y, width, height}) in
    effective pixels of the screen; exact: the country under the point, if any."""

    pos_x, pos_y = point

    if exact is not None and max(boxes[exact][2:]) < TINY_SIZE:
        return exact

    nearest = exact
    shortest = None

    for code, (left, top, width, height) in boxes.items():
        to_centre = get_distance(point, (left, top, width, height))

        if exact is not None:
            is_near = max(width, height) < TINY_SIZE and to_centre <= TINY_REACH
        else:
            to_edge = math.hypot(max(left - pos_x, 0, pos_x - left - width), max(top - pos_y, 0, pos_y - top - height))
            is_near = max(width, height) < SMALL_SIZE and to_edge <= REACH

        if is_near and (shortest is None or to_centre < shortest):
            nearest = code
            shortest = to_centre

    return nearest


def fade(colour, opacity):
    return Gdk.RGBA(red=colour.red, green=colour.green, blue=colour.blue, alpha=colour.alpha * opacity)


class WorldMap(Gtk.Widget):

    __gtype_name__ = "SdWorldMap"

    # The colours, from the CSS
    LEVELS = tuple(f"level-{level}" for level in range(1, NUM_LEVELS + 1))
    COLOURS = ("land", "border", "line", "glow", *LEVELS)
    UNCHOSEN = 0.5  # what is left of the colour of the others, when there is a chosen one
    ZOOM_DURATION = 0.2
    TRAVEL_DURATIONS = (0.4, 0.8)  # from the shortest trip to the longest one

    TRACE_DURATION = 0.55  # the light, around the chosen country
    GLOW_SIZE = 7          # how far it goes out to sea
    GLOW_LINE = 7          # what is blurred to make it, and how much
    GLOW_BLUR = 4
    POINTED_GLOW = 0.4     # how much of it the country under the pointer has

    BUBBLE_GAP = 12  # from the pointer, or from the country, to its name
    CARD_GAP = 8     # from the country to its card
    MAX_NEAR_ISLANDS = 1.5  # times the height of the largest piece, to be under them too
    MAX_CARD_COUNTRY = 240  # a country larger than this has its card by the pointer

    def __init__(self, on_click, get_text, create_card=None):
        """on_click(code); get_text(code) → what is said of the country under the pointer, whether it's
        painted or not. create_card(code): on a large map, a widget that says more, instead of the text."""

        super().__init__(hexpand=True, vexpand=True, accessible_role=Gtk.AccessibleRole.IMG)
        self.add_css_class("sd-world-map")
        self.on_click = on_click
        self.get_text = get_text
        self.on_view_changed = lambda: None
        self.values = {}
        self._levels = {}
        self.selected = None
        self.highlighted = None
        self._view = WORLD
        self._goal_view = WORLD
        self._get_view_at = lambda _progress: WORLD
        self._is_explored = False  # the view was chosen by hand
        self._drag_view = None
        self._zoom = Glide(self, self._on_zoom, 1.0, duration=self.ZOOM_DURATION)
        self._trace = Glide(self, lambda _value: self.queue_draw(), 1.0, duration=self.TRACE_DURATION)
        self._trace.ease = TRACE_EASE
        # The chosen country, as the light goes along it, and with fewer points for the glow
        self._outline = self._soft_outline = None
        # Every country without files, as one shape: one thing to draw, not 150
        self._empty_land = None
        self._coarse_empty_land = None

        self._picture = None      # the land as it's seen now, already drawn
        self._picture_key = None  # what it was drawn with
        self._land_shape = None   # where there is land, in the same picture
        self._land_shape_key = None
        self._marks = None        # the outlines
        self._marks_key = None

        # Widgets that only hold a colour of the CSS
        self._samples = {}

        for name in self.COLOURS:
            sample = Gtk.Box(visible=False)
            sample.add_css_class(f"sd-map-{name}")
            sample.set_parent(self)
            self._samples[name] = sample

        # Like a tooltip, but at once: with countries this small, it has to be seen which one a click would choose
        self._pointer = None
        self._create_card = create_card
        self._card_code = None
        self._bubble = (Gtk.Label if create_card is None else Gtk.Box)(visible=False, can_target=False)
        add_css_class(self._bubble, "sd-map-bubble" if create_card is None else "sd-map-card")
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
        self.connect("unmap", self._on_unmap)

    def set_values(self, values, selected=None):
        """values: {country code: files}."""

        if values != self.values or self._empty_land is None:
            self.values = values
            ranges = get_level_ranges(max(values.values(), default=0))
            self._levels = {code: get_level(num_files, ranges) for code, num_files in values.items()}
            empty = [country for country in get_countries() if country.code not in values]
            self._empty_land = join_paths(country.path for country in empty)
            self._coarse_empty_land = join_paths(country.coarse_path for country in empty)
            self._picture_key = None
            self._hide_bubble()

        if selected != self.selected:
            self.selected = selected
            self._outline = None
            self._trace.stop()
            self._trace.value = 0.0
            self._show_selected()

        self.queue_draw()

    # What part of the world is seen #

    @property
    def can_zoom_in(self):
        return self._goal_view[2] > CLOSEST_WIDTH + 0.01

    @property
    def can_zoom_out(self):
        return self._goal_view[2] < WORLD[2] - 0.01

    def _travel_to(self, view, is_country=False):
        """To another place: a country, or the whole world."""

        shortest, longest = self.TRAVEL_DURATIONS
        get_view_at, length = (get_hop if is_country else get_trip)(self._view, view)
        self._go_to_view(view, get_view_at, min(longest, shortest + length / 10), TRAVEL_EASE)

    def _go_to_view(self, view, get_view_at, duration, ease):

        self._goal_view = view
        self._get_view_at = get_view_at
        self._zoom.duration = duration
        self._zoom.ease = ease
        self._zoom.stop()
        self._zoom.value = 0.0
        self._zoom.go(1.0)
        self.on_view_changed()

    def _show_selected(self):

        box = next((country.box for country in get_countries() if country.code == self.selected), None)

        if self._is_explored and box is None:
            self._trace.go(1.0)
            return

        if self._is_explored and has_box(self._goal_view, box):
            # Whoever came closer by hand goes from one neighbour to another without losing the place
            view = get_closer_view(self._goal_view, box)
        else:
            self._is_explored = False
            view = get_view(box)

        self._travel_to(view, is_country=box is not None)

    def show_selected_again(self):
        """Back to the chosen country, with its light, from wherever the map is."""

        self._is_explored = False
        self._trace.stop()
        self._trace.value = 0.0
        self._show_selected()

    def show_world(self):

        self._is_explored = False
        self._hide_bubble()
        self._travel_to(WORLD)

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
        self._go_to_view(view, get_zoom(self._view, view), self.ZOOM_DURATION, EASE_GROW)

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
        self._view = self._goal_view = limit_view(
            left - offset_x / scale, top - offset_y / scale, width)
        self._is_explored = True
        self.queue_draw()

    def _on_drag_end(self, *_args):

        if self._drag_view is not None:
            self._drag_view = None
            self.set_cursor(None)

    # The country under the pointer #

    def set_highlighted(self, code, name=None):
        """The country under the pointer, here or in a list beside the map. name: what to call it, from a list that
        doesn't say it."""

        if code != self.highlighted:
            self.highlighted = code
            self.queue_draw()

        if code is not None and name:
            self._pointer = None
            self._show_bubble(name)
        else:
            self._hide_bubble()

    def _show_bubble(self, text):

        self._bubble.set_label(text)
        self._bubble.set_visible(True)
        self.queue_allocate()

    def _hide_bubble(self):
        self._bubble.set_visible(False)

    def _show_card(self, code):

        # Before its content changes: while it's hidden, GTK keeps the size it had
        self._bubble.set_visible(True)

        if code != self._card_code:
            self._card_code = code

            if (card := self._bubble.get_first_child()) is not None:
                self._bubble.remove(card)

            self._bubble.append(self._create_card(code))

        self.queue_allocate()

    def update_card(self):
        """What the cards say has changed."""

        self._card_code = None

        if self._create_card is not None:
            self._hide_bubble()

    def _get_bubble_target(self):
        """What the name goes over: the pointer, or the country chosen in a list. As (x, top, bottom)."""

        code = self.highlighted if self._create_card is None else self._card_code
        country = next((country for country in get_countries() if country.code == code), None)
        box = None if country is None else country.box
        scale, left, top = self._get_transform()

        if self._pointer is not None and (
                self._create_card is None or box is None
                or max(box[2:]) * scale > self.MAX_CARD_COUNTRY * get_ui_scale()):
            pos_x, pos_y = self._pointer
            return pos_x, pos_y, pos_y

        if box is None:
            return None

        pos_x, pos_y, width, height = box

        if self._create_card is not None:
            # Also under Sicily, that is another piece, but not under islands as far as the Canaries
            bounds = country.path.get_bounds()[1]
            whole_height = bounds.get_y() + bounds.get_height() - pos_y

            if whole_height < height * self.MAX_NEAR_ISLANDS:
                height = max(height, whole_height)

        return left + (pos_x + width / 2) * scale, top + pos_y * scale, top + (pos_y + height) * scale

    def _on_zoom(self, progress):

        self._view = self._get_view_at(progress) if progress < 1 else self._goal_view

        is_at_country = progress >= 1 and self._trace.value == 0

        if is_at_country:
            # Once there: with the map moving, the light couldn't be followed
            self._trace.go(1.0)

        if self._bubble.get_visible():
            self.queue_allocate()

        if (progress >= 1 and not is_at_country and self._is_explored and self._pointer is not None
                and self._drag_view is None):
            # After coming closer with the wheel, the name is back without having to move the pointer
            self._show_pointed()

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

        code = self.get_land_at(pos_x, pos_y)
        return code if code in self.values else None

    def get_land_at(self, pos_x, pos_y):
        """The code of any country at a point, or of a small one beside it, or None. Those that can be chosen, the
        painted ones, go first: the others around them only have a name."""

        scale, left, top = self._get_transform()

        if scale <= 0:
            return None

        ui_scale = get_ui_scale()
        point = Graphene.Point().init((pos_x - left) / scale, (pos_y - top) / scale)
        place = (pos_x / ui_scale, pos_y / ui_scale)

        # The small ones are last in the file, and drawn over the others
        exact = next((country.code for country in reversed(get_countries())
                      if country.code and country.path.in_fill(point, Gsk.FillRule.WINDING)), None)
        painted = {}
        empty = {}
        places = [(country.code, country.box) for country in get_countries()] + [GAZA]

        for code, (box_x, box_y, width, height) in places:
            size = max(width, height) * scale

            if not code or code == GAZA[0] and size < DOT_SIZE * ui_scale:
                continue

            is_painted = ("PS" if code == GAZA[0] else code) in self.values

            if is_painted or size >= DOT_SIZE * ui_scale or code == exact:
                # The empty ones have no dot: nothing would be seen there
                (painted if is_painted else empty)[code] = (
                    (left + box_x * scale) / ui_scale, (top + box_y * scale) / ui_scale,
                    width * scale / ui_scale, height * scale / ui_scale)

        nearest = get_nearest_small(place, painted, exact if exact in painted else None)

        if exact in empty and (nearest is None or get_distance(place, empty[exact]) < get_distance(
                place, painted[nearest])):
            nearest = exact

        if nearest is None:
            nearest = get_nearest_small(place, empty)

        return "PS" if nearest == GAZA[0] else nearest

    def _on_released(self, _gesture, _num_press, pos_x, pos_y):

        code = self.get_country_at(pos_x, pos_y)

        if code is not None:
            # The map moves under the pointer
            self._hide_bubble()
            self.on_click(code)

    def _on_motion(self, _controller, pos_x, pos_y):
        """Every country shows its name over the pointer. Those that can be clicked, their outline too."""

        if (pos_x, pos_y) == self._pointer:
            return

        if self._drag_view is not None:
            self._pointer = (pos_x, pos_y)
            return

        self._pointer = (pos_x, pos_y)
        self._show_pointed()

    def _show_pointed(self):

        code = self.get_land_at(*self._pointer)
        self.set_highlighted(code if code in self.values else None)

        if code is not None and self._create_card is not None:
            self._show_card(code)
        elif code is not None:
            self._show_bubble(self.get_text(code))

    def _on_unmap(self, *_args):
        """Out of sight, its pictures are megabytes for nothing: they are drawn again when it's back."""

        self._picture = self._land_shape = self._marks = None
        self._picture_key = self._land_shape_key = self._marks_key = None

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

            if self._create_card is not None:
                # Under the country, that stays in sight, or over it when there's no room
                is_by_pointer = above == below
                gap = round(self.CARD_GAP * get_ui_scale())
                under = round(below + (3 * gap if is_by_pointer else gap))
                pos_y = under if under + bubble_height <= height else round(above - gap - bubble_height)

            if pos_y < 0:
                # Below, away from the arrow of the pointer
                pos_y = round(below + (2 * gap if self._pointer is not None else gap))

            pos_y = max(0, min(height - bubble_height, pos_y))

        self._bubble.allocate(bubble_width, bubble_height, -1, Gsk.Transform.new().translate(
            Graphene.Point().init(pos_x, pos_y)))

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        width = self.get_width()
        height = self.get_height()

        if self._empty_land is None or width <= 0 or height <= 0:
            return

        colours = {name: sample.get_color() for name, sample in self._samples.items()}
        # The land is drawn once for each view and kept as a picture: what is under the pointer goes over it, at once.
        # And as a picture, GTK doesn't have to work out what has changed around each country, that takes much longer
        # than drawing them all again
        pixel_scale = self.get_native().get_surface().get_scale()
        area = Graphene.Rect().init(0, 0, width, height)
        shape_key = (self._view, width, height, pixel_scale, self._get_is_coarse())
        key = (*shape_key, self.selected, *(colour.to_string() for colour in colours.values()))
        if key != self._picture_key:
            self._picture_key = key
            self._picture = self._get_picture(area, pixel_scale, lambda picture: self._draw_land(picture, colours))

        if self._picture is not None:
            self._append_picture(snapshot, self._picture, area, pixel_scale)

        if self.highlighted is not None or self.selected is not None:
            if shape_key != self._land_shape_key:
                self._land_shape_key = shape_key
                self._land_shape = self._get_picture(area, pixel_scale, self._draw_land_shape)

            marks_key = (*key, self.highlighted, self._trace.value)
            marks_area = self._get_marks_area(width, height)

            if marks_key != self._marks_key:
                self._marks_key = marks_key
                self._marks = self._get_picture(marks_area, pixel_scale, lambda picture: self._draw_marks(
                    picture, colours, pixel_scale))

            if self._marks is not None:
                self._append_picture(snapshot, self._marks, marks_area, pixel_scale)

        if self._bubble.get_visible():
            self.snapshot_child(self._bubble, snapshot)

    def _get_marks_area(self, width, height):
        """Where the world ends, there's room for the light around the last islands."""

        left, top, view_width, view_height = self._view
        margin = math.ceil(self.GLOW_SIZE * get_ui_scale())
        before_x, before_y, after_x, after_y = (margin if is_end else 0 for is_end in (
            left <= 0, top <= 0, left + view_width >= WORLD[2], top + view_height >= WORLD[3]))
        return Graphene.Rect().init(-before_x, -before_y, width + before_x + after_x, height + before_y + after_y)

    def _get_picture(self, area, pixel_scale, draw):

        picture = Gtk.Snapshot()
        picture.scale(pixel_scale, pixel_scale)
        draw(picture)
        node = picture.to_node()

        if node is None:
            return None

        return self.get_native().get_renderer().render_texture(node, Graphene.Rect().init(
            area.get_x() * pixel_scale, area.get_y() * pixel_scale,
            math.ceil(area.get_width() * pixel_scale), math.ceil(area.get_height() * pixel_scale)))

    @staticmethod
    def _append_picture(snapshot, picture, area, pixel_scale):
        snapshot.append_texture(picture, Graphene.Rect().init(
            area.get_x(), area.get_y(), picture.get_width() / pixel_scale, picture.get_height() / pixel_scale))

    def _place(self, snapshot):
        """What is drawn next goes in the measures of the map. Returns how many pixels each one is."""

        scale, left, top = self._get_transform()
        snapshot.translate(Graphene.Point().init(left, top))
        snapshot.scale(scale, scale)
        return scale

    def _get_is_coarse(self):
        """With the finest coasts, from afar, there would be no time for every frame. Near the end it's slow enough to
        see the difference."""
        return self._zoom.is_moving and self._zoom.value < 0.97 and self._view[2] > COARSE_VIEW_WIDTH

    def _is_dot(self, country, scale):

        size = max(country.box[2:])
        return country.code in self._levels and size <= SPECK and size * scale < DOT_SIZE * get_ui_scale()

    def _draw_land(self, snapshot, colours):

        scale, left, top = self._get_transform()
        winding = Gsk.FillRule.WINDING
        is_coarse = self._get_is_coarse()
        empty_land = self._coarse_empty_land if is_coarse else self._empty_land
        snapshot.save()
        snapshot.translate(Graphene.Point().init(left, top))
        snapshot.scale(scale, scale)
        snapshot.append_fill(empty_land, winding, colours["land"])
        borders = Gsk.Stroke.new(0.8 / scale)
        dots = []

        snapshot.append_stroke(empty_land, borders, colours["border"])

        for country in get_countries():
            level = self._levels.get(country.code)

            if level is None:
                continue

            colour = colours[self.LEVELS[level - 1]]

            if self.selected is not None and country.code != self.selected:
                colour = mix(colours["land"], colour, self.UNCHOSEN)

            path = country.coarse_path if is_coarse else country.path
            snapshot.append_fill(path, winding, colour)

            if country.code != self.selected:
                # The chosen one has a line of its own, and both together look like a double one
                snapshot.append_stroke(path, borders, colours["border"])

            if self._is_dot(country, scale):
                dots.append((get_dot(country.box, DOT_SIZE * get_ui_scale() / scale), colour))

        for dot, colour in dots:
            snapshot.append_stroke(dot, Gsk.Stroke.new(1.6 / scale), colours["border"])
            snapshot.append_fill(dot, winding, colour)

        snapshot.restore()

    def _draw_land_shape(self, snapshot):

        is_coarse = self._get_is_coarse()
        self._place(snapshot)
        snapshot.append_fill(self._coarse_empty_land if is_coarse else self._empty_land, Gsk.FillRule.WINDING, OPAQUE)

        for country in get_countries():
            if country.code in self._levels:
                snapshot.append_fill(country.coarse_path if is_coarse else country.path, Gsk.FillRule.WINDING, OPAQUE)

    def _draw_marks(self, snapshot, colours, pixel_scale):
        """A thin line of light around the country under the pointer, and a brighter one around the chosen one."""

        for country in get_countries():
            if country.code and country.code in (self.selected, self.highlighted):
                self._draw_outline(snapshot, country, colours, pixel_scale)

    def _draw_outline(self, snapshot, country, colours, pixel_scale):
        """All of it goes outside: the green of a country says how much it has, and it's never touched. For the same
        reason, the glow is only seen on the sea: over a neighbour, it would look like one with more files."""

        ui_scale = get_ui_scale()
        view_area = Graphene.Rect().init(0, 0, self.get_width(), self.get_height())
        scale = self._get_transform()[0]
        is_selected = country.code == self.selected
        is_whole = not is_selected or self._trace.value >= 1

        if is_selected and self._trace.value <= 0:
            return

        if self._is_dot(country, scale):
            path = soft_path = get_dot(country.box, DOT_SIZE * ui_scale / scale)
            is_whole = True
        else:
            path = country.coarse_path if self._get_is_coarse() else country.path
            # Blurred, the finest coasts can't be seen, and they take much longer
            soft_path = country.coarse_path if self._view[2] > SOFT_VIEW_WIDTH else country.path

        if is_whole:
            parts = ((path, 1),)
            soft_parts = ((soft_path, 1),)
        else:
            if self._outline is None:
                self._outline = get_outline(country.path)
                self._soft_outline = get_outline(soft_path)

            progress = self._trace.value
            traced, islands = get_traced(self._outline, progress)
            parts = ((traced, 1), (islands, progress))
            traced, islands = get_traced(self._soft_outline, progress)
            soft_parts = ((traced, 1), (islands, progress))

        strength = 1 if is_selected else self.POINTED_GLOW

        # The glow, softer the farther it goes
        snapshot.push_mask(Gsk.MaskMode.INVERTED_ALPHA)

        if self._land_shape is not None:
            self._append_picture(snapshot, self._land_shape, view_area, pixel_scale)

        snapshot.save()
        self._place(snapshot)
        snapshot.append_fill(path, Gsk.FillRule.WINDING, OPAQUE)
        snapshot.restore()
        snapshot.pop()
        snapshot.push_blur(self.GLOW_BLUR * ui_scale)
        snapshot.save()
        self._place(snapshot)

        for part, opacity in soft_parts:
            self._append_line(
                snapshot, part, self.GLOW_LINE * ui_scale / scale, fade(colours["glow"], opacity * strength))

        snapshot.restore()
        snapshot.pop()
        snapshot.pop()

        # The line, also between neighbours
        snapshot.save()
        self._place(snapshot)
        snapshot.push_mask(Gsk.MaskMode.INVERTED_ALPHA)
        snapshot.append_fill(path, Gsk.FillRule.WINDING, OPAQUE)
        snapshot.pop()

        for part, opacity in parts:
            if is_selected:
                self._append_line(snapshot, part, 4 * ui_scale / scale, fade(colours["line"], opacity * 0.1))

            self._append_line(snapshot, part, 2 / scale, fade(colours["line"], opacity * (1 if is_selected else 0.9)))

        snapshot.pop()
        snapshot.restore()

    @staticmethod
    def _append_line(snapshot, path, width, colour):

        line = Gsk.Stroke.new(width)
        line.set_line_join(Gsk.LineJoin.ROUND)
        line.set_line_cap(Gsk.LineCap.ROUND)
        snapshot.append_stroke(path, line, colour)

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
