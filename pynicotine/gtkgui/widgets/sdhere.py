# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What you asked to be taken to is already in front of you: it says "here" instead of doing nothing."""

from gi.repository import GLib

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class

BEAT_MS = 500         # as long as their animations in the style sheet
SMALL_WIDTH = 64
LIGHT_MS = 1000       # with the time it takes to light up
FADE_MS = 1000        # as long as the transition in the style sheet
SPARE_MS = 100        # the transition starts with the next frame, and has to end by itself
FILL_MS = 250         # the lists of Users are filled 150 ms after something changes
STILL_MS = 1000       # with the animations of Windows off


def beat(widget):
    """A picture: it grows a little and comes back. Without animations, a wide ring for a moment."""

    if not animations_enabled():
        _show(widget, "sd-here-ring", STILL_MS)
        return

    # The 6 % of a cover would be 2 px in the picture of a header
    _show(widget, "sd-here-beat-small" if widget.get_width() < SMALL_WIDTH else "sd-here-beat", BEAT_MS)


def beat_inside(parent, css_class):
    """The picture with that class. Asking for a page fills it again, so it waits for the one that stays."""

    def on_filled():
        widget = _find(parent, css_class)

        if widget is not None:
            beat(widget)

        return GLib.SOURCE_REMOVE

    GLib.timeout_add(FILL_MS, on_filled)


def knock_icon(image):
    """The icon of the section where you already are gives way with its line (sdslide.py), which is what stays without
    animations."""

    if animations_enabled():
        _show(image, "sd-knock", BEAT_MS)


def _find(widget, css_class):

    if not widget.get_mapped():
        return None

    if widget.has_css_class(css_class):
        return widget

    child = widget.get_first_child()

    while child is not None:
        found = _find(child, css_class)

        if found is not None:
            return found

        child = child.get_next_sibling()

    return None


def light_up(widget):
    """A row, or what is found in Settings and in Help: a light that comes, stays and fades out. Without animations, it
    goes off at once."""

    if not animations_enabled():
        _show(widget, "sd-here-light", STILL_MS)
        return

    # Asked for again: it stays for longer, or comes back from where it was
    stop(widget)
    _show(widget, "sd-found", LIGHT_MS, on_end=_fade_out)


def _fade_out(widget):
    _show(widget, "sd-found-out", FADE_MS + SPARE_MS)


def stop(widget):
    """The widget is going to show something else."""

    if getattr(widget, "sd_here_timer_id", 0):
        GLib.source_remove(widget.sd_here_timer_id)
        widget.sd_here_timer_id = 0
        remove_css_class(widget, widget.sd_here_class)


def _show(widget, css_class, duration, on_end=None):

    if getattr(widget, "sd_here_timer_id", 0):
        # Click after click, it's still the same answer
        return

    def on_timeout():

        widget.sd_here_timer_id = 0
        remove_css_class(widget, css_class)

        if on_end is not None:
            on_end(widget)

        return GLib.SOURCE_REMOVE

    widget.sd_here_class = css_class
    add_css_class(widget, css_class)
    widget.sd_here_timer_id = GLib.timeout_add(duration, on_timeout)
