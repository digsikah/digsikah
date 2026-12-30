# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The clock of the small movements that come with a change of page (the line of the tabs, the piece of a selector).

The page you go to is built and painted in one long frame, and what's left to refresh in it comes right after. Moving
something meanwhile gives a few frames far apart: a jerk. So the page goes first, the movement starts when the frames
come on time, and the work that can wait (when_still) comes after it. A computer that never gets there sees a jump, as
with the animations of Windows off."""

from gi.repository import GLib

from pynicotine.gtkgui.widgets.sdidle import idle_add

FIRST_STEP = 1 / 60      # seconds: however long the frame that it starts in takes, it doesn't leave with a leap
LONGEST_FRAME = 0.034    # seconds; with longer ones nothing looks fluid
LONGEST_WAIT = 0.6      # for the page to be ready
LONGEST_MOTION = 1.5    # its widget went off the screen halfway

_running = set()
_waiting_callbacks = []
_waiting = {"timer_id": None}


def monotonic():
    """The clock of the frames, in seconds."""

    return GLib.get_monotonic_time() / 1000000


class Motion:
    """on_step(progress, from 0 to 1) for every frame, then on_end(). Started again halfway, it starts over.

    delays_work: what can wait (when_still) waits for it to get there. Not for a small one that takes its time."""

    def __init__(self, widget, duration, on_step, on_end, delays_work=True):

        self.widget = widget
        self.duration = duration
        self.on_step = on_step
        self.on_end = on_end
        self.delays_work = delays_work
        self.progress = 0
        self._is_ready = False
        self._started_at = 0
        self._last_time = None
        self._tick_id = None
        self._unmap_id = None

    def is_running(self):
        return self._tick_id is not None

    def is_older_than(self, seconds, now):
        return now - self._started_at > seconds

    def start(self, is_ready=False):
        """is_ready: it answers something that you just did. It's on its way in the first frame, without waiting for the
        ones that come on time."""

        self.progress = 0
        self._is_ready = is_ready
        self._started_at = monotonic()
        self._last_time = None

        if self.delays_work:
            _running.add(self)

        if self._tick_id is None:
            self._tick_id = self.widget.add_tick_callback(self._on_tick)

            # Off the screen there are no more frames, and what waits for the movement would wait for nothing. Only
            # while it moves: the widget and its movement know each other, and would never be freed
            self._unmap_id = self.widget.connect_after("unmap", lambda *_args: self.stop())

    def stop(self):

        if self._tick_id is not None:
            self.widget.remove_tick_callback(self._tick_id)
            self._end()

    def _end(self):

        self._tick_id = None
        self.widget.disconnect(self._unmap_id)
        self._unmap_id = None
        _running.discard(self)
        self.on_end()

        if not _is_moving() and _waiting_callbacks:
            # After the last frame, not before it
            idle_add(_run_waiting_callbacks)

    def _on_tick(self, _widget=None, frame_clock=None):

        now = monotonic()
        # When the frame is for, not when its turn came: that varies by a few milliseconds, and so would each step
        frame_time = frame_clock.get_frame_time() / 1000000 if frame_clock is not None else now
        elapsed = frame_time - self._last_time if self._last_time is not None else None
        self._last_time = frame_time

        if not self._is_ready:
            self._is_ready = elapsed is not None and elapsed <= LONGEST_FRAME

            if not self._is_ready and now - self._started_at > LONGEST_WAIT:
                self._end()
                return GLib.SOURCE_REMOVE

        else:
            if elapsed is None:
                elapsed = FIRST_STEP

            # After a long frame it goes on from where it was, instead of skipping a part of the way
            self.progress += min(elapsed, LONGEST_FRAME) / self.duration

        if self.progress >= 1 or now - self._started_at > LONGEST_MOTION:
            self._end()
            return GLib.SOURCE_REMOVE

        self.on_step(self.progress)
        return GLib.SOURCE_CONTINUE


def _is_moving():

    now = monotonic()

    for motion in list(_running):
        if motion.is_older_than(LONGEST_MOTION, now):
            # Its widget was thrown away before it was ever shown, so it never got a frame
            _running.discard(motion)

    return bool(_running)


def when_still(callback):
    """Runs callback now, or when what's moving gets there."""

    if not _is_moving():
        callback()
        return

    if callback not in _waiting_callbacks:
        _waiting_callbacks.append(callback)

    if _waiting["timer_id"] is None:
        # A widget that goes off the screen gets no more frames, and its movement doesn't end
        _waiting["timer_id"] = GLib.timeout_add(round(LONGEST_MOTION * 1000), _on_waited_too_long)


def _on_waited_too_long():

    _waiting["timer_id"] = None
    _run_waiting_callbacks()
    return GLib.SOURCE_REMOVE


def _run_waiting_callbacks():

    if _is_moving():
        # Another movement started meanwhile: its end calls this again
        if _waiting_callbacks and _waiting["timer_id"] is None:
            _waiting["timer_id"] = GLib.timeout_add(round(LONGEST_MOTION * 1000), _on_waited_too_long)

        return GLib.SOURCE_REMOVE

    if _waiting["timer_id"] is not None:
        # Left alone, it would run what waits for the next movement in the middle of it
        GLib.source_remove(_waiting["timer_id"])
        _waiting["timer_id"] = None

    callbacks = _waiting_callbacks[:]
    _waiting_callbacks.clear()

    for callback in callbacks:
        callback()

    return GLib.SOURCE_REMOVE
