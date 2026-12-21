# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The guided tour's spotlight: the window is dimmed and the part the bubble talks about stays lit, in a
rounded hole. The dim is black, as WinUI's «smoke» behind a ContentDialog, but darker (55 % in dark mode, 40 % in
light; the CSS of .sd-spotlight), or the lit part doesn't stand out in dark mode. The hole moves from
one stop to the next, and the dim fades in and out, with the animations of Windows (D-443): with them off it jumps.

It is one fill with a hole (even-odd rule), so the cairo renderer of Windows draws it in one pass. Clicks on the
dim do nothing; inside the hole they reach what is lit."""

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdslide import EASE_SHRINK

MOVE_DURATION = 0.25   # seconds
FADE_DURATION = 0.167  # as WinUI's fade of a ContentDialog's smoke
RADIUS = 8             # D-123: corners of windows and flyouts
PADDING = 4            # the hole is a little larger than what it lights


class _Smoke(Gtk.Widget):

    __gtype_name__ = "SdSpotlightSmoke"

    def __init__(self):

        super().__init__(can_focus=False, hexpand=True, vexpand=True)
        self.add_css_class("sd-spotlight")
        self.hole = None        # (x, y, width, height) in this widget's coordinates
        self.opacity = 0.0

    def do_contains(self, x, y):  # pylint: disable=arguments-differ

        # The dim takes the clicks; the hole lets them through
        if self.hole is None:
            return True

        hole_x, hole_y, width, height = self.hole
        return not (hole_x <= x <= hole_x + width and hole_y <= y <= hole_y + height)

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self.opacity <= 0:
            return

        width, height = self.get_width(), self.get_height()
        builder = Gsk.PathBuilder.new()
        builder.add_rect(Graphene.Rect().init(0, 0, width, height))

        if self.hole is not None:
            hole_x, hole_y, hole_width, hole_height = self.hole
            radius = Graphene.Size().init(RADIUS, RADIUS)
            rounded = Gsk.RoundedRect()
            rounded.init(Graphene.Rect().init(hole_x, hole_y, hole_width, hole_height), radius, radius, radius, radius)
            builder.add_rounded_rect(rounded)

        color = self.get_color()
        color.alpha *= self.opacity
        snapshot.append_fill(builder.to_path(), Gsk.FillRule.EVEN_ODD, color)


class Spotlight:
    """Put over the window's content while the tour is open (show), moved to each stop (light) and taken away
    at the end (hide). The title bar has no stops; it is dimmed with the same amount by CSS (sd-tour-dim)."""

    def __init__(self, window_widget, titlebar=None):

        self.window_widget = window_widget
        self.titlebar = titlebar
        self.smoke = _Smoke()
        self.overlay = None
        self.content = None
        self.tick_id = None
        self.start_time = None
        self.from_hole = self.to_hole = None
        self.from_opacity = self.to_opacity = 0.0
        self.on_hidden = None

    @staticmethod
    def _animations_on():
        settings = Gtk.Settings.get_default()
        return settings is None or settings.props.gtk_enable_animations

    def show(self):

        if self.overlay is not None:
            return

        self.content = self.window_widget.get_child()

        if self.content is None:
            return

        # The content goes into an overlay for as long as the tour lasts, as Settings goes into a stack (sdchrome)
        focus = self.window_widget.get_focus()
        self.window_widget.set_child(None)
        self.overlay = Gtk.Overlay(child=self.content)
        self.overlay.add_overlay(self.smoke)
        self.overlay.set_measure_overlay(self.smoke, False)
        self.window_widget.set_child(self.overlay)

        if focus is not None:
            focus.grab_focus()

        if self.titlebar is not None:
            self.titlebar.add_css_class("sd-tour-dim")

        self._animate(self.smoke.hole, 1.0)

    def light(self, widgets):
        """Lights the widgets (one hole around all of them)."""

        if self.overlay is None:
            return None

        left = top = right = bottom = None

        for widget in widgets:
            success, bounds = widget.compute_bounds(self.smoke)

            if not success:
                continue

            left = bounds.get_x() if left is None else min(left, bounds.get_x())
            top = bounds.get_y() if top is None else min(top, bounds.get_y())
            right = max(right or 0, bounds.get_x() + bounds.get_width())
            bottom = max(bottom or 0, bounds.get_y() + bounds.get_height())

        if left is None:
            hole = None
        else:
            # Inside the window, so the corners of the hole are always seen
            left = max(0, left - PADDING)
            top = max(0, top - PADDING)
            right = min(self.smoke.get_width(), right + PADDING)
            bottom = min(self.smoke.get_height(), bottom + PADDING)
            hole = (round(left), round(top), round(right - left), round(bottom - top))

        if self.smoke.hole is None or hole is None:
            # The first stop, or a stop with nothing to light: no movement, only the fade
            self.smoke.hole = hole
            self.smoke.queue_draw()
            self._animate(hole, 1.0)
        else:
            self._animate(hole, 1.0)

        return hole

    def hide(self):

        if self.overlay is None:
            return

        if self.titlebar is not None:
            self.titlebar.remove_css_class("sd-tour-dim")

        self._animate(self.smoke.hole, 0.0)

    def _remove(self):

        if self.overlay is None:
            return

        focus = self.window_widget.get_focus()
        self.overlay.remove_overlay(self.smoke)
        self.overlay.set_child(None)
        self.window_widget.set_child(self.content)
        self.overlay = self.content = None
        self.smoke.hole = None
        self.smoke.opacity = 0.0

        if focus is not None and focus.get_root() is not None:
            focus.grab_focus()

    def _animate(self, hole, opacity):

        self.from_hole, self.to_hole = self.smoke.hole, hole
        self.from_opacity, self.to_opacity = self.smoke.opacity, opacity

        if not self._animations_on() or (self.from_hole == self.to_hole and self.from_opacity == self.to_opacity):
            self._set(1.0)
            self._done()
            return

        self.start_time = None

        if self.tick_id is None:
            self.tick_id = self.smoke.add_tick_callback(self._on_tick)

    def _set(self, amount):

        if self.from_hole is not None and self.to_hole is not None:
            self.smoke.hole = tuple(
                start + (end - start) * amount for start, end in zip(self.from_hole, self.to_hole))
        else:
            self.smoke.hole = self.to_hole

        self.smoke.opacity = self.from_opacity + (self.to_opacity - self.from_opacity) * amount
        self.smoke.queue_draw()

    def _on_tick(self, _widget, frame_clock):

        now = frame_clock.get_frame_time() / 1_000_000

        if self.start_time is None:
            self.start_time = now

        moving = self.from_hole != self.to_hole
        duration = MOVE_DURATION if moving else FADE_DURATION
        progress = min(1.0, (now - self.start_time) / duration)
        self._set(EASE_SHRINK(progress))

        if progress >= 1:
            self.tick_id = None
            self._done()
            return GLib.SOURCE_REMOVE

        return GLib.SOURCE_CONTINUE

    def _done(self):

        if self.to_opacity == 0.0:
            GLib.idle_add(self._remove)
