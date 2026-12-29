# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The colour of menus, flyouts and dialogs while the window has Mica.

Windows gives them acrylic, which keeps the hue of what's behind. GTK can't blur what's behind a popover, so their
plain grey takes the hue Mica takes: that of the desktop wallpaper, on average. The colour stays opaque and never has
less contrast with the text than the grey. Dialogs are plain in Windows too (SolidBackgroundFillColorBase), but over a
window with a hue their grey looked like that of another program, so they take it as well. The wallpaper is only read
here, reduced to one colour in memory."""

import os
import sys
import threading

DARK_BASE = 44            # --sd-fly of style_souldigger.css
LIGHT_BASE = 249
DARK_DIALOG, DARK_DIALOG_FOOTER = (43, 43, 43), (32, 32, 32)  # --sd-card and --sd-win
LIGHT_DIALOG, LIGHT_DIALOG_FOOTER = (241, 244, 247), (225, 230, 235)
DARK_STRENGTH = 0.2       # Mica covers the wallpaper with 80 % of its own grey in dark mode, and 50 % in light mode
LIGHT_STRENGTH = 0.5
DARK_MAX_SHIFT = 16       # Of each channel, so a very bright wallpaper doesn't turn the menus into a colour
LIGHT_MAX_SHIFT = 6       # Near white any hue shows more

SPI_GETDESKWALLPAPER = 0x0073
COLOR_DESKTOP = 1
MAX_PATH = 260

_state = {"wanted": False, "key": None, "css": ""}


def _get_luminance(colour):
    """Relative luminance, as contrast is measured (WCAG)."""

    red, green, blue = (channel / 3294.6 if channel <= 10 else ((channel / 255 + 0.055) / 1.055) ** 2.4
                        for channel in colour)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def get_flyout_colour(average, is_dark, base=None):
    """The grey of the flyouts, or another base colour, with the hue of a colour (red, green, blue)."""

    base = base or (DARK_BASE if is_dark else LIGHT_BASE,) * 3
    strength = DARK_STRENGTH if is_dark else LIGHT_STRENGTH
    max_shift = DARK_MAX_SHIFT if is_dark else LIGHT_MAX_SHIFT
    base_luminance = _get_luminance(base)
    grey = 0.299 * average[0] + 0.587 * average[1] + 0.114 * average[2]
    shifts = [strength * (channel - grey) for channel in average]
    largest = max(abs(shift) for shift in shifts)

    if largest > max_shift:
        shifts = [shift * max_shift / largest for shift in shifts]

    # Darker in dark mode, or lighter in light mode, until the text reads as well as on the grey; with less colour if
    # there's no room for that
    for tenths in range(10, 0, -1):
        for step in range(max_shift):
            move = -step if is_dark else step
            colour = tuple(max(0, min(255, round(channel + shift * tenths / 10 + move)))
                           for channel, shift in zip(base, shifts))
            luminance = _get_luminance(colour)

            if (luminance <= base_luminance) if is_dark else (luminance >= base_luminance):
                return colour

    return base


def _get_wallpaper():
    """(path, colour): the picture of the desktop, or its plain colour if there's none."""

    from ctypes import create_unicode_buffer, windll  # pylint: disable=import-outside-toplevel

    buffer = create_unicode_buffer(MAX_PATH)
    windll.user32.SystemParametersInfoW(SPI_GETDESKWALLPAPER, MAX_PATH, buffer, 0)
    value = windll.user32.GetSysColor(COLOR_DESKTOP)
    return buffer.value, (value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF)


def _is_high_contrast():
    """The contrast themes of Windows have their own colours, never changed."""

    from pynicotine.gtkgui.widgets import sdaccess  # pylint: disable=import-outside-toplevel
    return bool(sdaccess.get_high_contrast_colors())


def _is_transparency_on():
    """Settings › Personalization › Colors › Transparency effects. Without it, Mica is a plain grey."""

    import winreg  # pylint: disable=import-outside-toplevel,import-error

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
    except OSError:
        return True


def get_average_colour(path):
    """The average colour of a picture, read at 16 × 16."""

    from gi.repository import GdkPixbuf  # pylint: disable=import-outside-toplevel

    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 16, 16, False)
    pixels, stride, channels = pixbuf.get_pixels(), pixbuf.get_rowstride(), pixbuf.get_n_channels()
    width, height = pixbuf.get_width(), pixbuf.get_height()
    totals = [0, 0, 0]

    for row in range(height):
        for column in range(width):
            start = row * stride + column * channels

            for channel in range(3):
                totals[channel] += pixels[start + channel]

    return tuple(total / (width * height) for total in totals)


def _set_css(css):

    if css == _state["css"]:
        return

    from pynicotine.gtkgui.widgets.theme import SOULDIGGER_FLYOUT_PROVIDER  # pylint: disable=import-outside-toplevel

    _state["css"] = css
    SOULDIGGER_FLYOUT_PROVIDER.load_from_data(css.encode("utf-8"))


def show(average):
    """Gives the flyouts the hue of a colour, or their grey back with None."""

    if average is None:
        _set_css("")
        return

    # Both modes at once, chosen by GTK as in style_souldigger.css
    rules = []

    for is_dark in (False, True):
        colour = "rgb(%d, %d, %d)" % get_flyout_colour(average, is_dark)
        rules.append("window.sd-mica, window.sd-tray-window { --sd-fly: %s; --popover-bg-color: %s; }"
                     % (colour, colour))

        # The body and the band of the buttons. The variables of libadwaita were worked out at :root
        body, footer = ("rgb(%d, %d, %d)" % get_flyout_colour(average, is_dark, base) for base in (
            (DARK_DIALOG, DARK_DIALOG_FOOTER) if is_dark else (LIGHT_DIALOG, LIGHT_DIALOG_FOOTER)))
        rules.append("window.dialog, window.messagedialog { --sd-fly: %s; --popover-bg-color: %s; --sd-card: %s; "
                     "--sd-side: %s; --sd-win: %s; --view-bg-color: %s; --card-bg-color: %s; --dialog-bg-color: %s; "
                     "--window-bg-color: %s;%s }"
                     % (colour, colour, body, body, footer, body, body, body, footer,
                        # A field being written in, as in the flyouts, and the lines, whose grey looked brown
                        " --sd-input-active: color-mix(in srgb, %s 72%%, black); "
                        "--sd-l2: color-mix(in srgb, %s 93%%, white);"
                        % (body, body) if is_dark else ""))

    _set_css("%s\n%s\n@media (prefers-color-scheme: dark) { %s\n%s }" % tuple(rules))


def update(is_wanted):
    """Mica has been turned on or off, or the window is active again: the wallpaper may be another one. The picture is
    read in a thread, and only when it has changed."""

    _state["wanted"] = is_wanted

    if not is_wanted or sys.platform != "win32" or _is_high_contrast() or not _is_transparency_on():
        _state["key"] = None
        show(None)
        return

    path, colour = _get_wallpaper()

    try:
        key = (path, os.path.getmtime(path)) if path else colour
    except OSError:
        key, path = colour, ""

    if key == _state["key"]:
        return

    _state["key"] = key

    if not path:
        show(colour)
        return

    threading.Thread(target=_read_wallpaper, args=(path, key), name="FlyoutTint", daemon=True).start()


def _read_wallpaper(path, key):

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel

    try:
        average = get_average_colour(path)
    except (GLib.Error, OSError):
        average = None  # A picture that can't be read: the grey stays

    def finish():
        if _state["wanted"] and _state["key"] == key:
            show(average)
        return False

    # Before painting, or it could wait for as long as something moves
    GLib.idle_add(finish, priority=GLib.PRIORITY_HIGH_IDLE)
