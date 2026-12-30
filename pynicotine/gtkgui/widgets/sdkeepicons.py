# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Icons that GTK never has to free.

GTK keeps the icons it has read, and frees the ones nobody shows. When one of its own threads frees an icon at the very
moment that the window asks for the same one, it hands over an icon that is already gone, and the program closes without
a word (gtkicontheme.c, still so in GTK 4.24). It happened with the icon of the program, asked for by each window and
dialog that opens, and with an icon that was being drawn. An icon that somebody holds is never freed: holding ours
takes less than 1 MB, since they aren't read until they show."""

from gi.repository import Gio
from gi.repository import Gtk

# The sizes of nearly every icon, in px at 100 %
SIZES = (12, 16, 20)
SCALABLE_SIZE = -1
SIZE_OF_SCALABLE = 48  # The one a window asks for

_kept = []


def _get_scale_factors(display):
    return {monitor.get_scale_factor() for monitor in display.get_monitors()} | {1}


def keep_icons(icon_theme, app_icon_name, ui_scale=1.0):
    """Hold the icon of the windows and the symbolic ones. Again each time the theme changes, as GTK forgets them."""

    direction = Gtk.Widget.get_default_direction()
    scale_factors = _get_scale_factors(icon_theme.get_display())
    sizes = {*SIZES, *(int(size * ui_scale + 0.5) for size in SIZES)}
    icons = []

    for scale_factor in scale_factors:
        for size in icon_theme.get_icon_sizes(app_icon_name):
            icons.append(icon_theme.lookup_icon(
                app_icon_name, None, SIZE_OF_SCALABLE if size == SCALABLE_SIZE else size, scale_factor, direction, 0))

    for name in icon_theme.get_icon_names():
        if not name.endswith("-symbolic"):
            continue

        # As the images ask for it: the same names in the same order, or GTK takes it for another icon
        icon = Gio.ThemedIcon.new(name)

        for scale_factor in scale_factors:
            for size in sizes:
                icons.append(icon_theme.lookup_by_gicon(icon, size, scale_factor, direction, 0))

    # The old ones go once the new ones are held
    _kept[:] = icons
    return len(icons)
