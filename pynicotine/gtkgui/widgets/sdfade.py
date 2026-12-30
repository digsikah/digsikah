# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pictures that take a moment to come (a photo another user sends, a cover read from disk) appear little by little.

Only the first time each one is shown: scrolling, changing section or building the page again shows it at once.

    fade_in(picture, ("cover", folder_path))

Call it for every picture each time it's put on the page; the key says which picture it is."""

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdmotion import when_still
from pynicotine.gtkgui.widgets.sdpageturn import is_page_coming
from pynicotine.gtkgui.widgets.sdpageturn import is_page_moving

DURATION = 0.2

_shown = set()
_halfway = {}  # key: opacity of one whose page was built again, or left, while it appeared


def skip_fade(key):
    """This picture was ready before anybody asked for it: the first time, it's there at once too."""
    _shown.add(key)


def fade_in(widget, key, on_end=None):
    """True if it's going to appear little by little; on_end() is called when it's whole."""

    settings = Gtk.Settings.get_default()

    if (key in _shown or (settings is not None and not settings.props.gtk_enable_animations)
            or is_page_coming()):
        _shown.add(key)
        _halfway.pop(key, None)
        widget.set_opacity(1)
        return False

    start = _halfway.get(key, 0)

    def on_step(progress):
        _halfway[key] = opacity = start + (1 - start) * progress
        widget.set_opacity(opacity)

    def on_finished():

        widget.set_opacity(1)

        if motion.progress < 1 and not widget.get_mapped():
            # It went off the screen: the rest, when it's back
            return

        _shown.add(key)
        _halfway.pop(key, None)

        if on_end is not None:
            on_end()

    widget.set_opacity(start)
    motion = Motion(widget, DURATION * (1 - start), on_step, on_finished)

    if is_page_moving():
        when_still(motion.start)
    else:
        motion.start()

    return True
