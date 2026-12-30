# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The guided tour's spotlight: the window is dimmed and the part the bubble talks about stays lit, in a rounded
hole. The dim is black, like WinUI's smoke behind a ContentDialog, but darker (55 % in dark mode, 40 % in light;
the CSS of .sd-spotlight), or the lit part doesn't stand out in dark mode. The holes go from one stop to the next with
the bubble (sdtour moves both), and the dim fades in and out, with the animations of Windows: with them off it jumps.

It is painted in tiles: the ones without a hole are plain colour and don't change, so the cairo renderer of Windows only
paints again what the holes go over, and not the whole window. Clicks on the dim do nothing; inside the hole they reach
what is lit."""

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import EASE_EVEN

SHOW_DURATION = 0.25   # seconds
HIDE_DURATION = 0.167  # as WinUI's fade of a ContentDialog's smoke
TILE = 128             # pixels
RADIUS = 8  # Corners of windows and flyouts
PADDING = 4            # the hole is a little larger than what it lights


class _Smoke(Gtk.Widget):

    __gtype_name__ = "SdSpotlightSmoke"

    def __init__(self):

        super().__init__(can_focus=False, hexpand=True, vexpand=True)
        self.add_css_class("sd-spotlight")
        self.holes = ()         # (x, y, width, height) each, in this widget's coordinates
        self.opacity = 0.0

    def do_contains(self, x, y):  # pylint: disable=arguments-differ

        # The dim takes the clicks; the hole lets them through
        return not any(hole_x <= x <= hole_x + width and hole_y <= y <= hole_y + height
                       for hole_x, hole_y, width, height in self.holes)

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self.opacity <= 0:
            return

        width, height = self.get_width(), self.get_height()
        color = self.get_color()
        color.alpha *= self.opacity
        holes = [hole for hole in self.holes if hole[2] >= RADIUS and hole[3] >= RADIUS]

        for top in range(0, height, TILE):
            for left in range(0, width, TILE):
                right, bottom = min(width, left + TILE), min(height, top + TILE)
                inside = [(x, y, hole_width, hole_height) for x, y, hole_width, hole_height in holes
                          if x < right and x + hole_width > left and y < bottom and y + hole_height > top]
                tile = Graphene.Rect().init(left, top, right - left, bottom - top)

                if inside:
                    self._paint_with_holes(snapshot, tile, inside, color)
                else:
                    snapshot.append_color(color, tile)

    @staticmethod
    def _paint_with_holes(snapshot, tile, holes, color):

        radius = Graphene.Size().init(RADIUS, RADIUS)
        # The rectangle around them too: a hole half out of it would be filled there
        bounds = tile

        for hole in holes:
            bounds = bounds.union(Graphene.Rect().init(*hole))

        builder = Gsk.PathBuilder.new()
        builder.add_rect(bounds)

        for hole in holes:
            rounded = Gsk.RoundedRect()
            rounded.init(Graphene.Rect().init(*hole), radius, radius, radius, radius)
            builder.add_rounded_rect(rounded)

        snapshot.push_clip(tile)
        snapshot.append_fill(builder.to_path(), Gsk.FillRule.EVEN_ODD, color)
        snapshot.pop()


class Spotlight:
    """Put over the window's content while the tour is open (show), moved to each stop (set_holes) and taken away
    at the end (hide). The title bar has no stops; it is dimmed with the same amount by CSS (sd-tour-dim).

    bubble: goes over the dim, and comes and goes with it."""

    def __init__(self, window_widget, titlebar=None, bubble=None):

        self.window_widget = window_widget
        self.titlebar = titlebar
        self.bubble = bubble
        self.smoke = _Smoke()
        self.overlay = None
        self.content = None
        self.from_opacity = self.to_opacity = 0.0
        self.fade = Motion(self.smoke, SHOW_DURATION, self._on_fade, self._on_fade_end, delays_work=False)

    def show(self):

        if self.overlay is not None:
            # It was still going away
            self._remove()

        self.content = self.window_widget.get_child()

        if self.content is None:
            return

        # The content goes into an overlay for as long as the tour lasts, as Settings goes into a stack (sdchrome)
        focus = self.window_widget.get_focus()
        self.window_widget.set_child(None)
        self.overlay = Gtk.Overlay(child=self.content)

        for widget in (self.smoke, self.bubble):
            if widget is not None:
                self.overlay.add_overlay(widget)
                self.overlay.set_measure_overlay(widget, False)

        self.window_widget.set_child(self.overlay)

        if focus is not None:
            focus.grab_focus()

    def light_up(self):
        """Once the first stop is in its place."""

        if self.titlebar is not None:
            self.titlebar.add_css_class("sd-tour-dim")

        self._fade_to(1.0)

    def get_hole(self, widgets, padding):
        """One hole around all of them, inside the window, so its corners are always seen. None if they aren't in their
        place yet."""

        left = top = right = bottom = None

        for widget in widgets:
            success, bounds = widget.compute_bounds(self.smoke)

            if not success or not bounds.get_width():
                continue

            left = bounds.get_x() if left is None else min(left, bounds.get_x())
            top = bounds.get_y() if top is None else min(top, bounds.get_y())
            right = max(right or 0, bounds.get_x() + bounds.get_width())
            bottom = max(bottom or 0, bounds.get_y() + bounds.get_height())

        if left is None or not self.smoke.get_width():
            return None

        left = max(0, left - padding)
        top = max(0, top - padding)
        right = min(self.smoke.get_width(), right + padding)
        bottom = min(self.smoke.get_height(), bottom + padding)
        return (round(left), round(top), round(right - left), round(bottom - top))

    def set_holes(self, holes):

        if holes != self.smoke.holes:
            self.smoke.holes = holes
            self.smoke.queue_draw()

    def hide(self):

        if self.overlay is None:
            return

        if self.titlebar is not None:
            self.titlebar.remove_css_class("sd-tour-dim")

        self._fade_to(0.0)

    def _remove(self):

        if self.overlay is None:
            return

        self.to_opacity = 1.0  # not again when the fade stops
        self.fade.stop()
        focus = self.window_widget.get_focus()

        for widget in (self.smoke, self.bubble):
            if widget is not None:
                self.overlay.remove_overlay(widget)

        self.overlay.set_child(None)
        self.window_widget.set_child(self.content)
        self.overlay = self.content = None
        self.smoke.holes = ()
        self._set_opacity(0.0)

        if focus is not None and focus.get_root() is not None:
            focus.grab_focus()

    def _set_opacity(self, opacity):

        self.smoke.opacity = opacity
        self.smoke.queue_draw()

        if self.bubble is not None:
            self.bubble.set_shown(opacity)

    def _fade_to(self, opacity):

        self.from_opacity, self.to_opacity = self.smoke.opacity, opacity

        if not animations_enabled():
            self._on_fade_end()
            return

        self.fade.duration = SHOW_DURATION if opacity else HIDE_DURATION
        self.fade.start(is_ready=True)

    def _on_fade(self, progress):
        self._set_opacity(self.from_opacity + (self.to_opacity - self.from_opacity) * EASE_EVEN(progress))

    def _on_fade_end(self):

        self._set_opacity(self.to_opacity)

        if self.to_opacity == 0.0:
            idle_add(self._remove_if_hidden)

    def _remove_if_hidden(self):

        if self.to_opacity == 0.0:
            self._remove()

        return False
