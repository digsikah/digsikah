# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bars that go up and down beside what is playing. They don't follow the sound, they only say that there is some:
paused, and with the animations of Windows off, they stay still. Out of sight they cost nothing."""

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
BAR_WIDTH = 3 / 16       # of the size
LOWEST = 1 / 4


class PlayingBars(Gtk.Widget):
    """In the color of its text. size: as an icon. is_in_line: after a text, on its line and as high as its capitals."""

    __gtype_name__ = "DigsikahPlayingBars"

    def __init__(self, size=16, is_in_line=False, **kwargs):

        super().__init__(can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION, **kwargs)
        self.size = size
        self.is_in_line = is_in_line
        self.is_playing = False
        self._timer_id = 0
        self._handlers = []      # [(object, handler)], while it's on the screen
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def set_playing(self, is_playing):

        if is_playing != self.is_playing:
            self.is_playing = is_playing
            self._update_timer()
            self.queue_draw()

    def is_moving(self):
        return self._timer_id != 0

    def _on_map(self, *_args):

        window, settings = self.get_root(), Gtk.Settings.get_default()

        if isinstance(window, Gtk.Window):
            self._handlers.append((window, window.connect("notify::suspended", self._update_timer)))

        if settings is not None:
            self._handlers.append((settings, settings.connect(
                "notify::gtk-enable-animations", self._update_timer)))

        self._update_timer()

    def _on_unmap(self, *_args):

        for source, handler_id in self._handlers:
            source.disconnect(handler_id)

        self._handlers = []
        self._update_timer()

    def _can_move(self):
        """Minimized or behind everything, the window is suspended."""

        if not self.is_playing or not self.get_mapped() or not animations_enabled():
            return False

        window = self.get_root()
        return not (isinstance(window, Gtk.Window) and window.is_suspended())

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
        return GLib.SOURCE_CONTINUE

    def do_measure(self, _orientation, _for_size):
        size = round(self.size * get_ui_scale())
        return size, size, -1, -1

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        width, height = self.get_width(), self.get_height()
        color = self.get_color()
        bar_width = max(1, round(width * BAR_WIDTH))
        gap = (width - len(BARS) * bar_width) / (len(BARS) - 1)
        bottom = round(height * (13 if self.is_in_line else 15) / 16)
        room = height * (11 if self.is_in_line else 14) / 16
        now = monotonic()

        for index, (speed, start) in enumerate(BARS):
            part = 0.5 + 0.5 * sin(2 * pi * speed * now + start) if self._timer_id else STILL[index]
            bar_height = room * (LOWEST + (1 - LOWEST) * part)
            snapshot.append_color(color, Graphene.Rect().init(
                round(index * (bar_width + gap)), bottom - bar_height, bar_width, bar_height))
