# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What you asked to be taken to is already in front of you: it says "here" instead of doing nothing."""

from gi.repository import GLib

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class

BEAT_MS = 500         # as long as their animations in the style sheet
LIGHT_MS = 2000
STILL_MS = 1000       # with the animations of Windows off


def beat(widget):
    """A picture: it grows a little and comes back. Without animations, a wide ring for a moment."""
    _show(widget, *(("sd-here-beat", BEAT_MS) if animations_enabled() else ("sd-here-ring", STILL_MS)))


def light_up(widget):
    """A row: the light of what is found in Settings and in Help. Without animations, it goes off at once."""
    _show(widget, *(("sd-found", LIGHT_MS) if animations_enabled() else ("sd-here-light", STILL_MS)))


def stop(widget):
    """The widget is going to show something else."""

    timer_id = getattr(widget, "sd_here_timer_id", 0)

    if timer_id:
        GLib.source_remove(timer_id)
        _end(widget)


def _show(widget, css_class, duration):

    if getattr(widget, "sd_here_timer_id", 0):
        # Click after click, it's still the same answer
        return

    def on_end():
        _end(widget)
        return GLib.SOURCE_REMOVE

    widget.sd_here_class = css_class
    add_css_class(widget, css_class)
    widget.sd_here_timer_id = GLib.timeout_add(duration, on_end)


def _end(widget):
    widget.sd_here_timer_id = 0
    remove_css_class(widget, widget.sd_here_class)
