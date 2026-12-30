# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The progress bars of a list, which glide to their new value instead of jumping there once a second.

All of them share one clock, and a bar is only touched when its end reaches another pixel, so a list with every row
downloading costs little more than before. If the frames come late all the same, the bars jump, as with the animations
off."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdmotion import LONGEST_FRAME
from pynicotine.gtkgui.widgets.sdslide import EASE_EVEN

DURATION = 0.25  # ControlNormalAnimationDuration of WinUI


class SmoothBars:

    def __init__(self, widget):

        self.widget = widget
        self._moves = {}  # progress bar: [where it was, where it goes, when it started or None, last pixel]
        self._last_time = None
        self._tick_id = None

    def set_fraction(self, progress_bar, fraction, glide=True):
        """glide=False when the bar starts showing something else, e.g. another row while scrolling."""

        move = self._moves.get(progress_bar)

        if fraction == (move[1] if move is not None else progress_bar.get_fraction()) and (glide or move is None):
            return

        start = progress_bar.get_fraction()

        if not glide or not self._can_glide(progress_bar, start, fraction):
            self._moves.pop(progress_bar, None)
            progress_bar.set_fraction(fraction)
            return

        self._moves[progress_bar] = [start, fraction, None, round(start * progress_bar.get_width())]
        # The frame that comes now also paints the texts that changed with the bar: it doesn't count as a late one
        self._last_time = None

        if self._tick_id is None:
            self._tick_id = self.widget.add_tick_callback(self._on_tick)

    def forget(self, progress_bar):
        """Its row went off the screen."""
        self._moves.pop(progress_bar, None)

    @staticmethod
    def _can_glide(progress_bar, start, fraction):

        # Back to the start (a download that begins again) isn't progress, and one pixel can't be split
        if not progress_bar.get_mapped() or (fraction - start) * progress_bar.get_width() < 2:
            return False

        settings = Gtk.Settings.get_default()
        return settings is None or settings.props.gtk_enable_animations

    def _on_tick(self, _widget, frame_clock):

        # When the frame is for, not when its turn came, which varies: each step would too
        now = frame_clock.get_frame_time() / 1000000
        is_late = self._last_time is not None and now - self._last_time > LONGEST_FRAME
        is_first = self._last_time is None
        self._last_time = now

        for progress_bar, move in list(self._moves.items()):
            start, end, started_at, last_pixel = move

            if is_late or not progress_bar.get_mapped():
                progress = 1
            elif started_at is None:
                if not is_first:
                    move[2] = now
                continue
            else:
                progress = (now - started_at) / DURATION

            if progress >= 1:
                del self._moves[progress_bar]
                progress_bar.set_fraction(end)
                continue

            fraction = start + (end - start) * EASE_EVEN(progress)
            pixel = round(fraction * progress_bar.get_width())

            if pixel != last_pixel:
                move[3] = pixel
                progress_bar.set_fraction(fraction)

        if self._moves:
            return GLib.SOURCE_CONTINUE

        self._tick_id = None
        return GLib.SOURCE_REMOVE
