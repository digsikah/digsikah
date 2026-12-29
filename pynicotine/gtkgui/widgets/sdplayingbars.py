# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bars that go up and down beside what is playing. They don't follow the sound, they only say that there is some.
Paused, they fall to four dots on the line where they stand: stopped halfway, the program would seem to have hung. With
the animations of Windows off, they stay still, and go from one to the other at once. Out of sight they cost nothing."""

from math import pi
from math import sin
from time import monotonic

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.theme import get_ui_scale

FRAME_MS = 40            # they are small: more frames wouldn't be seen
BARS = ((1.7, 0), (2.3, 1.9), (1.3, 3.6), (2.0, 5.1))  # ups and downs in a second, and where each one starts
STILL = (0.35, 0.8, 0.5, 0.65)
BAR_WIDTH = 0.6          # of its quarter of the size; with less air, when all are high they'd be a block
LOWEST = 1 / 4
BASELINE = 0.86          # where the bars beside a text stand. It's put on that of its letters, with BASELINE_CENTER
REST_TIME = 0.25         # seconds, down to the dots and up from them


class ScreenWatch:
    """Whether anybody can see a widget that moves on its own while something plays. on_change: it may have to start or
    to stop."""

    def __init__(self, widget, on_change):

        self._widget = widget
        self._on_change = on_change
        self._handlers = []      # [(object, handler)], while it's on the screen
        widget.connect("map", self._on_map)
        widget.connect("unmap", self._on_unmap)

    def is_seen(self):
        """Minimized or behind everything, the window is suspended."""

        if not self._widget.get_mapped() or not animations_enabled():
            return False

        window = self._widget.get_root()
        return not (isinstance(window, Gtk.Window) and window.is_suspended())

    def _on_map(self, *_args):

        window, settings = self._widget.get_root(), Gtk.Settings.get_default()

        if isinstance(window, Gtk.Window):
            self._handlers.append((window, window.connect("notify::suspended", self._on_change)))

        if settings is not None:
            self._handlers.append((settings, settings.connect("notify::gtk-enable-animations", self._on_change)))

        self._on_change()

    def _on_unmap(self, *_args):

        for source, handler_id in self._handlers:
            source.disconnect(handler_id)

        self._handlers = []
        self._on_change()


class PlayingBars(Gtk.Widget):
    """In the color of its text. size: as an icon. is_in_line: after a text, on its line and as high as its capitals.
    Both of them aligned by their baseline."""

    __gtype_name__ = "DigsikahPlayingBars"

    def __init__(self, size=16, is_in_line=False, **kwargs):

        super().__init__(can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION, **kwargs)
        self.size = size
        self.is_in_line = is_in_line
        self.is_playing = False
        self._change = (0, 0)    # how high they were when it was paused or went on, from 0 (dots) to 1, and when
        self._timer_id = 0
        self.connect("unmap", self._on_unmap)
        self._watch = ScreenWatch(self, self._update_timer)

    def set_playing(self, is_playing):

        if is_playing != self.is_playing:
            self._change = (self._get_level(), monotonic()) if self._watch.is_seen() else (0, 0)
            self.is_playing = is_playing
            self._update_timer()
            self.queue_draw()

    def _get_level(self):
        """0 is the dots, 1 is the bars."""

        level, changed_at = self._change
        part = min(1, (monotonic() - changed_at) / REST_TIME)
        return level + (int(self.is_playing) - level) * (1 - (1 - part) ** 3)

    def is_moving(self):
        return self._timer_id != 0

    def _on_unmap(self, *_args):
        self._change = (0, 0)

    def _can_move(self):
        return self._watch.is_seen() and (self.is_playing or self._get_level() > 0)

    def _update_timer(self, *_args):

        can_move = self._can_move()

        if can_move and not self._timer_id:
            self._timer_id = GLib.timeout_add(FRAME_MS, self._on_frame)

        elif not can_move and self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0
            self.queue_draw()

    def _on_frame(self):

        self.queue_draw()

        if self._can_move():
            return GLib.SOURCE_CONTINUE

        self._timer_id = 0
        return GLib.SOURCE_REMOVE

    def do_measure(self, orientation, _for_size):

        size = round(self.size * get_ui_scale())
        baseline = round(size * BASELINE) if self.is_in_line and orientation == Gtk.Orientation.VERTICAL else -1
        return size, size, baseline, baseline

    def get_shapes(self, width, height):
        """[(x, y, width, height)], in px. All stand on the same line, that never moves: paused, the bars fall on it."""

        # In whole px, and the same between all of them
        step = width // len(BARS)
        bar_width = max(1, round(step * BAR_WIDTH))
        left = (width - len(BARS) * step + step - bar_width) // 2
        level = self._get_level() if self._timer_id else int(self.is_playing)
        bottom = round(height * (BASELINE if self.is_in_line else 15 / 16))
        room = height * (11 if self.is_in_line else 14) / 16
        now = monotonic()
        shapes = []

        for index, (speed, start) in enumerate(BARS):
            part = 0.5 + 0.5 * sin(2 * pi * speed * now + start) if self._timer_id else STILL[index]
            bar_height = bar_width + (room * (LOWEST + (1 - LOWEST) * part) - bar_width) * level
            shapes.append((left + index * step, bottom - bar_height, bar_width, bar_height))

        return shapes

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        color = self.get_color()

        for shape in self.get_shapes(self.get_width(), self.get_height()):
            snapshot.append_color(color, Graphene.Rect().init(*shape))
