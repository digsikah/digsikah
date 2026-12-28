# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""GLib.idle_add() for what somebody is waiting for.

What is left for when there's nothing to draw may never run: while something moves all the time (the grey bars of
"Searching…", a ring), a large or slow screen always has another frame to draw first. It happened on Windows with the
results of Search. This one waits for the same moment, but not for ever."""

from gi.repository import GLib

CHECK_INTERVAL = 40  # ms
SETTLING_FRAMES = 8  # after the last layout: what looks at it may change it again, more than once
MAX_CHECKS = 3       # After a long task there's time for a frame between two of them, so sizes are up to date


def idle_add(callback, *args):
    """Runs callback(*args) when there's nothing to draw, or soon if there always is. The id is for GLib.source_remove,
    as with GLib.idle_add()."""

    num_checks = 0
    source_id = GLib.idle_add(callback, *args)

    def check():

        nonlocal num_checks
        source = GLib.MainContext.default().find_source_by_id(source_id)

        if source is None or source.is_destroyed():
            # It has run, or it isn't wanted any more
            return GLib.SOURCE_REMOVE

        num_checks += 1

        if num_checks < MAX_CHECKS:
            return GLib.SOURCE_CONTINUE

        # The source stays while it runs, so that the callback can remove it
        if callback(*args):
            return GLib.SOURCE_CONTINUE

        source = GLib.MainContext.default().find_source_by_id(source_id)

        if source is not None and not source.is_destroyed():
            GLib.source_remove(source_id)

        return GLib.SOURCE_REMOVE

    GLib.timeout_add(CHECK_INTERVAL, check)
    return source_id


class _LayoutQueue:
    """What waits for the end of the layout of a window. Its frame clock lays out again, in the same frame, when
    something asks for a new size at that moment, so none of it is painted halfway."""

    def __init__(self, clock):
        self.waiting = []
        clock.connect_after("layout", self._on_layout)

    def _on_layout(self, *_args):

        waiting, self.waiting = self.waiting, []

        for run in waiting:
            run()


def after_layout(widget, callback, *args):
    """Runs callback(*args) once, when GTK has given everything its place and before it's painted: for a layout that
    changes with the width it gets. From an idle, the window was painted once with the old layout in the new width, and
    you saw it jump when you maximized it. Returns a function that cancels it.

    If GTK isn't laying out the window at the moment, it runs as idle_add() above."""

    clock = widget.get_frame_clock()
    source_id = None
    is_done = False

    def cancel():

        nonlocal is_done

        if not is_done:
            is_done = True
            GLib.source_remove(source_id)

    def run():

        if not is_done:
            cancel()
            callback(*args)

    def on_idle():

        nonlocal is_done

        if not is_done:
            is_done = True
            callback(*args)

        return GLib.SOURCE_REMOVE

    source_id = idle_add(on_idle)

    if clock is not None:
        if not hasattr(clock, "sd_layout_queue"):
            clock.sd_layout_queue = _LayoutQueue(clock)

        clock.sd_layout_queue.waiting.append(run)

    return cancel


class _FrameWatch:
    """Who looks at each frame of a window. A frame clock with a tick callback never stops: 60 frames a second, or as
    many as the screen has, also with the program left alone for hours. This one lets it stop once nothing moves."""

    def __init__(self, clock):

        self.clock = clock
        self.looks = []
        self._is_updating = False
        self._num_frames_left = 0

        clock.connect("before-paint", self._on_frame)
        clock.connect_after("layout", self.wake)

    def add(self, look):
        self.looks.append(look)
        self.wake()

    def remove(self, look):

        self.looks.remove(look)

        if not self.looks:
            # Its window may be closing
            self._stop_updating()

    def _stop_updating(self):

        if self._is_updating:
            self._is_updating = False
            self.clock.end_updating()

    def wake(self, *_args):

        # Frames, not a time: the player moves its bar twice a second, and with half a second it never rested while a
        # song played
        self._num_frames_left = SETTLING_FRAMES

        if not self._is_updating and self.looks:
            self._is_updating = True
            self.clock.begin_updating()

    def _on_frame(self, *_args):

        for look in self.looks[:]:
            if look in self.looks:
                look()

        self._num_frames_left -= 1

        if self._num_frames_left <= 0:
            self._stop_updating()


def _get_frame_watch(widget):

    clock = widget.get_frame_clock()

    if clock is None:
        return None

    if not hasattr(clock, "sd_frame_watch"):
        clock.sd_frame_watch = _FrameWatch(clock)

    return clock.sd_frame_watch


def on_every_frame(widget, callback):
    """callback(widget, None) before each frame, until it returns False, as widget.add_tick_callback(). The difference:
    it doesn't ask for frames while nothing changes on the screen, so the program can rest. For what looks at how the
    page is; what moves by itself needs add_tick_callback().

    Something that changes without a new layout (what's inside a hidden widget) has to call wake_frames()."""

    watch = None
    handler_ids = []

    def look():
        if callback(widget, None) is False:
            on_unrealize()

            for handler_id in handler_ids:
                widget.disconnect(handler_id)

            handler_ids.clear()

    def on_realize(*_args):

        nonlocal watch

        watch = _get_frame_watch(widget)
        watch.add(look)

    def on_unrealize(*_args):

        nonlocal watch

        if watch is not None:
            watch.remove(look)
            watch = None

    handler_ids += [widget.connect("realize", on_realize), widget.connect("unrealize", on_unrealize)]

    if widget.get_realized():
        on_realize()


def wake_frames(widget):
    """What on_every_frame() looks at has changed, and GTK has nothing to draw."""

    watch = _get_frame_watch(widget)

    if watch is not None:
        watch.wake()


def on_new_width(widget, callback):
    """callback() whenever the width of widget has just changed, before it's painted (see after_layout). For what
    already looks at the width at every frame: that look comes before the new layout, so it was always a frame late."""

    last = {"width": 0, "clock": None, "handler_id": None}

    def on_layout(*_args):

        width = widget.get_width()

        if width > 0 and width != last["width"]:
            last["width"] = width
            callback()

    def on_realize(*_args):
        last["clock"] = widget.get_frame_clock()
        last["handler_id"] = last["clock"].connect_after("layout", on_layout)

    def on_unrealize(*_args):

        if last["handler_id"] is not None:
            last["clock"].disconnect(last["handler_id"])
            last["clock"] = last["handler_id"] = None

    widget.connect("realize", on_realize)
    widget.connect("unrealize", on_unrealize)

    if widget.get_realized():
        on_realize()
