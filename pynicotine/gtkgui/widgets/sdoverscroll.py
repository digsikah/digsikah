# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The end of a page or a list answers: scrolling further, what's in it gives way a little and comes back.

GTK only draws a glow, and hardly ever with the wheel of a mouse, so the wheel seemed broken there. install() does it
for every scrolled area made afterwards. A list inside a page doesn't move while the page can still go on, and what
fits whole never does: there is no end to reach."""

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class

DISTANCE = 16     # px
OUT_TIME = 120    # ms
BACK_TIME = 250
HOLD_TIME = 100   # after the last turn of the wheel. While it goes on turning, it stays there instead of shaking

MOVING_CLASS = "sd-overscroll"
TOP_CLASS = "sd-overscroll-top"
BOTTOM_CLASS = "sd-overscroll-bottom"

_state = {"installed": False, "provider": None, "scale": None}
_turn = {"source_id": None, "moves": False, "scrolled": None, "is_down": False}
_bounces = {}


class Bounce:
    """What's in a scrolled area, out of its place while the wheel turns against the end."""

    def __init__(self, scrolled, is_down):

        self.scrolled = scrolled
        self.is_down = is_down
        self.overflow = scrolled.get_overflow()
        self.widgets = _get_content(scrolled)
        self._timer_id = None

        # A text moves whole, out of the area
        scrolled.set_overflow(Gtk.Overflow.HIDDEN)

        for widget in self.widgets:
            add_css_class(widget, MOVING_CLASS)
            add_css_class(widget, BOTTOM_CLASS if is_down else TOP_CLASS)

        self.hold()

    def _set_timer(self, delay, callback):

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)

        self._timer_id = GLib.timeout_add(delay, callback)

    def hold(self):
        self._set_timer(HOLD_TIME, self.release)

    def release(self):

        for widget in self.widgets:
            remove_css_class(widget, BOTTOM_CLASS if self.is_down else TOP_CLASS)

        self._set_timer(BACK_TIME + 50, self.end)
        return GLib.SOURCE_REMOVE

    def end(self):

        GLib.source_remove(self._timer_id)

        for widget in self.widgets:
            for css_class in (TOP_CLASS, BOTTOM_CLASS, MOVING_CLASS):
                remove_css_class(widget, css_class)

        self.scrolled.set_overflow(self.overflow)
        del _bounces[self.scrolled]
        return GLib.SOURCE_REMOVE


def _get_children(widget):

    child = widget.get_first_child()

    while child is not None:
        yield child
        child = child.get_next_sibling()


def _get_content(scrolled):
    """The widgets to move, always inside another that cuts what comes out."""

    child = scrolled.get_child()

    if isinstance(child, Gtk.Viewport):
        return [child.get_child()]

    if isinstance(child, Gtk.ColumnView):
        # The titles of the columns stay
        child = next(part for part in _get_children(child) if part.get_css_name() == "listview")

    elif not isinstance(child, (Gtk.ListView, Gtk.GridView)):
        return [child]

    # A list keeps many more rows ready than it shows
    height = child.get_height()
    rows = []

    for row in _get_children(child):
        is_known, bounds = row.compute_bounds(child)

        if is_known and row.get_mapped() and bounds.get_y() < height and bounds.get_y() + bounds.get_height() > 0:
            rows.append(row)

    return rows


def _load_css():
    """In a provider of its own: the rows have other transitions, with more specific rules."""

    scale = get_ui_scale()

    if _state["scale"] == scale:
        return

    if _state["provider"] is None:
        _state["provider"] = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), _state["provider"], Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

    _state["scale"] = scale
    distance = round(DISTANCE * scale)
    css = f"""
        .{MOVING_CLASS} {{ transition: transform {BACK_TIME}ms cubic-bezier(.55, .55, 0, 1); }}
        .{TOP_CLASS}, .{BOTTOM_CLASS} {{ transition: transform {OUT_TIME}ms cubic-bezier(0, 0, 0, 1); }}
        .{TOP_CLASS} {{ transform: translateY({distance}px); }}
        .{BOTTOM_CLASS} {{ transform: translateY(-{distance}px); }}
    """
    _state["provider"].load_from_data(css.encode())


def _bounce(scrolled, is_down):

    if not animations_enabled() or not scrolled.get_mapped() or scrolled.get_child() is None:
        return

    bounce = _bounces.get(scrolled)

    if bounce is not None and bounce.is_down == is_down:
        for widget in bounce.widgets:
            add_css_class(widget, BOTTOM_CLASS if is_down else TOP_CLASS)

        bounce.hold()
        return

    if bounce is not None:
        bounce.end()

    _load_css()
    _bounces[scrolled] = Bounce(scrolled, is_down)


def _on_turn_end():

    scrolled, moves = _turn["scrolled"], _turn["moves"]
    _turn.update(source_id=None, moves=False, scrolled=None)

    if scrolled is not None and not moves:
        _bounce(scrolled, _turn["is_down"])

    return GLib.SOURCE_REMOVE


def notice_wheel(scrolled, delta_y):
    """The wheel is about to turn over "scrolled". Called for each area under the pointer, from the outside in: if none
    can go further, the outer one is at the end."""

    adjustment = scrolled.get_vadjustment()
    value, lower = adjustment.get_value(), adjustment.get_lower()
    last = adjustment.get_upper() - adjustment.get_page_size()

    if not delta_y or last <= lower + 1:
        return

    is_down = delta_y > 0

    if (value < last - 1) if is_down else (value > lower + 1):
        _turn["moves"] = True

        if scrolled in _bounces:
            _bounces[scrolled].release()

    elif _turn["scrolled"] is None:
        _turn.update(scrolled=scrolled, is_down=is_down)

    if _turn["source_id"] is None:
        _turn["source_id"] = GLib.idle_add(_on_turn_end, priority=GLib.PRIORITY_HIGH)


def _on_scroll(controller, delta_x, delta_y, scrolled):

    event = controller.get_current_event()
    modifiers = controller.get_current_event_state()

    if (abs(delta_y) > abs(delta_x)
            and not modifiers & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK)
            # Over a menu that was opened from the page, the page is not under the pointer
            and (event is None or event.get_surface() == scrolled.get_native().get_surface())):
        notice_wheel(scrolled, delta_y)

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
