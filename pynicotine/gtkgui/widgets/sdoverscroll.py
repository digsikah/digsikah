# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The end of a page or a list answers: scrolling further, what's in it gives way a little and comes back.

GTK only draws a glow, and hardly ever with the wheel of a mouse, so the wheel seemed broken there. install() does it
for every scrolled area made afterwards. A list inside a page doesn't move while the page can still go on, and what
fits whole never does: there is no end to reach."""

import math

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.theme import get_ui_scale

# What pulls the content out is a force that fades, and the content follows it on a spring that never goes past its
# place. A turn of the wheel only adds force, so many in a row are one movement: nothing starts again from zero
PUSH = 24          # px, with one notch of the wheel. The content gets to a bit more than half of it
LIMIT = 38         # px. The further out, the less each notch adds
FADE_TIME = 0.13   # s
STIFFNESS = 28     # 1/s
STEP_TIME = 0.004  # s
MAX_FRAME = 0.04   # s. After a slow frame it goes on from where it was, instead of jumping ahead
MAX_NOTCHES = 3    # at once

_state = {"installed": False}
_turn = {"source_id": None, "moves": False, "scrolled": None, "notches": 0}
_bounces = {}


class Bounce:
    """What's in a scrolled area, out of its place while the wheel turns against the end.

    It's moved by placing it again in each frame, which GTK does without a new layout. With a CSS class, it would look
    for the style of everything inside again, and the largest pages stumbled. Always whole pixels: text painted between
    two of them is blurred, and it shimmers as it moves."""

    def __init__(self, scrolled):

        self.scrolled = scrolled
        self.overflow = scrolled.get_overflow()
        self.places = []
        self.force = self.position = self.speed = 0.0
        self.offset = 0
        self._last_time = None

        # A text moves whole, out of the area
        scrolled.set_overflow(Gtk.Overflow.HIDDEN)

        self._clock = scrolled.get_frame_clock()
        self._tick_id = scrolled.add_tick_callback(self._on_tick)
        adjustment = scrolled.get_vadjustment()
        self._handlers = [
            # Whatever GTK placed again in this frame goes back out, before it's painted
            (self._clock, self._clock.connect_after("layout", self._place)),
            # The page moves on its own again, or its content is another
            (adjustment, adjustment.connect("value-changed", self.end)),
            (adjustment, adjustment.connect("changed", self.end)),
            (scrolled, scrolled.connect("unmap", self.end))
        ]

    def push(self, notches):
        """notches: below zero at the top."""

        sign = 1 if notches > 0 else -1
        room = max(0, 1 - sign * self.force / LIMIT)
        self.force = max(-LIMIT, min(LIMIT, self.force + PUSH * notches * room))

    def _on_tick(self, _widget, clock):

        now = clock.get_frame_time() / 1000000
        elapsed = min(now - self._last_time, MAX_FRAME) if self._last_time is not None else 0
        self._last_time = now

        num_steps = math.ceil(elapsed / STEP_TIME)

        for _ in range(num_steps):
            step = elapsed / num_steps
            self.force *= math.exp(-step / FADE_TIME)
            self.speed += (STIFFNESS ** 2 * (self.force - self.position) - 2 * STIFFNESS * self.speed) * step
            self.position += self.speed * step

        scale = self.scrolled.get_scale_factor()
        self.offset = round(self.position * get_ui_scale() * scale) / scale

        if not self.offset and abs(self.force) < 0.5:
            self.end()
            return GLib.SOURCE_REMOVE

        self._place()
        return GLib.SOURCE_CONTINUE

    def _place(self, *_args):

        if not self.places and self.offset:
            # Not before: when a fast wheel gets to the end, the rows are still where they were until the next frame,
            # and they were left there
            self.places = _get_places(self.scrolled)

        for widget, left, top, width, height in self.places:
            place = Graphene.Point().init(left, top - self.offset)
            widget.allocate(width, height, -1, Gsk.Transform().translate(place))

    def end(self, *_args):

        if _bounces.get(self.scrolled) is not self:
            return

        del _bounces[self.scrolled]
        self.scrolled.remove_tick_callback(self._tick_id)

        for instance, handler_id in self._handlers:
            instance.disconnect(handler_id)

        self.offset = 0
        self._place()
        self.scrolled.set_overflow(self.overflow)

        # From here on, their place is GTK's business again
        for parent in {widget.get_parent() for widget, *_place in self.places}:
            if parent is not None:
                parent.queue_allocate()

        self.places = []


def _get_children(widget):

    child = widget.get_first_child()

    while child is not None:
        yield child
        child = child.get_next_sibling()


def _get_place(widget):
    """A widget, and what its parent gave it: margins included.

    The bounds have the border and the padding, which get_width() and get_height() leave out."""

    bounds = widget.compute_bounds(widget.get_parent())[1]
    margin = widget.get_style_context().get_margin()
    left, top = margin.left + widget.get_margin_start(), margin.top + widget.get_margin_top()

    return (widget, bounds.get_x() - left, bounds.get_y() - top,
            round(bounds.get_width()) + left + margin.right + widget.get_margin_end(),
            round(bounds.get_height()) + top + margin.bottom + widget.get_margin_bottom())


def _get_places(scrolled):
    """The widgets to move, always inside another that cuts what comes out, and where they are."""

    child = scrolled.get_child()

    if isinstance(child, Gtk.Viewport):
        across, down = scrolled.get_hadjustment(), scrolled.get_vadjustment()
        return [(child.get_child(), -across.get_value(), -down.get_value(),
                 round(across.get_upper()), round(down.get_upper()))]

    if isinstance(child, Gtk.ColumnView):
        # The titles of the columns stay
        child = next(part for part in _get_children(child) if part.get_css_name() == "listview")

    elif not isinstance(child, (Gtk.ListView, Gtk.GridView)):
        return [_get_place(child)]

    # A list keeps many more rows ready than it shows
    height = child.get_height()
    reach = LIMIT * get_ui_scale()
    places = []

    for row in _get_children(child):
        is_known, bounds = row.compute_bounds(child)

        if (is_known and row.get_mapped()
                and bounds.get_y() < height + reach and bounds.get_y() + bounds.get_height() > -reach):
            places.append(_get_place(row))

    return places


def _bounce(scrolled, notches):

    child = scrolled.get_child()

    if (not config.sections["ui"]["sd_overscroll"] or not animations_enabled() or not scrolled.get_mapped()
            or child is None or (isinstance(child, Gtk.Viewport) and child.get_child() is None)):
        return

    if scrolled not in _bounces:
        _bounces[scrolled] = Bounce(scrolled)

    _bounces[scrolled].push(notches)


def _on_turn_end():

    scrolled, moves, notches = _turn["scrolled"], _turn["moves"], _turn["notches"]
    _turn.update(source_id=None, moves=False, scrolled=None, notches=0)

    if scrolled is not None and not moves:
        _bounce(scrolled, max(-MAX_NOTCHES, min(MAX_NOTCHES, notches)))

    return GLib.SOURCE_REMOVE


def notice_wheel(scrolled, delta_y, unit=Gdk.ScrollUnit.WHEEL):
    """The wheel is about to turn over "scrolled". A touchpad counts in pixels instead of notches.

    Called for each area under the pointer, from the outside in: if none can go further, the outer one is at the
    end."""

    adjustment = scrolled.get_vadjustment()
    value, lower = adjustment.get_value(), adjustment.get_lower()
    last = adjustment.get_upper() - adjustment.get_page_size()

    if not delta_y or last <= lower + 1:
        return

    is_down = delta_y > 0

    if (value < last - 1) if is_down else (value > lower + 1):
        _turn["moves"] = True

    elif _turn["scrolled"] in {None, scrolled}:
        # As many pixels as GTK moves the page with a notch
        notch = 1 if unit == Gdk.ScrollUnit.WHEEL else adjustment.get_page_size() ** (2 / 3)
        _turn.update(scrolled=scrolled, notches=_turn["notches"] + delta_y / notch)

    if _turn["source_id"] is None:
        _turn["source_id"] = GLib.idle_add(_on_turn_end, priority=GLib.PRIORITY_HIGH)


def _on_scroll(controller, delta_x, delta_y, scrolled):

    event = controller.get_current_event()
    modifiers = controller.get_current_event_state()

    if (abs(delta_y) > abs(delta_x)
            and not modifiers & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
            # Over a menu that was opened from the page, the page is not under the pointer
            and (event is None or event.get_surface() == scrolled.get_native().get_surface())):
        notice_wheel(scrolled, delta_y, controller.get_unit())

    return Gdk.EVENT_PROPAGATE


def _on_realize(widget, *_args):

    if isinstance(widget, Gtk.ScrolledWindow) and not getattr(widget, "sd_has_overscroll", False):
        widget.sd_has_overscroll = True
        controller = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES,
                                               propagation_phase=Gtk.PropagationPhase.CAPTURE)
        controller.connect("scroll", _on_scroll, widget)
        widget.add_controller(controller)

    return True


def install():

    if _state["installed"] or Gtk.get_major_version() < 4:
        return

    _state["installed"] = True
    GObject.add_emission_hook(Gtk.Widget, "realize", _on_realize)
