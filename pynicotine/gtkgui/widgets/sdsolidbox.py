# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A box with a plain colour behind that can go little by little: what's behind the window, as Mica, takes a while to
be there, and it isn't seen how it comes."""

from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion

FADE_TIME = 0.5  # seconds: both colours are about the same, and the change isn't noticed


class SolidBox(Gtk.Box):

    __gtype_name__ = "DigsikahSolidBox"

    def __init__(self, on_gone):

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.colour = None
        self._opacity = 1
        self._on_gone = on_gone
        self._motion = Motion(self, FADE_TIME, self._on_step, self._on_end, delays_work=False)

    def show_colour(self, colour):
        """At once. None: there's none."""

        self._motion.stop()
        self.colour = colour
        self._opacity = 1
        self.queue_draw()

    def is_going(self):
        return self._motion.is_running()

    def fade_colour(self):

        if self.colour is None or self.is_going():
            return

        if animations_enabled():
            self._motion.start()
        else:
            self._on_end()

    def _on_step(self, progress):
        self._opacity = 1 - progress
        self.queue_draw()

    def _on_end(self):
        self.show_colour(None)
        self._on_gone()

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self.colour is not None:
            colour = self.colour.copy()
            colour.alpha *= self._opacity
            snapshot.append_color(colour, Graphene.Rect().init(0, 0, self.get_width(), self.get_height()))

        Gtk.Box.do_snapshot(self, snapshot)
