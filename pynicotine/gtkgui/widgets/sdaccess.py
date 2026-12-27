# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Windows accessibility settings that GTK does not follow on its own.

Contrast themes (Settings › Accessibility › Contrast themes): the program takes the colours of the theme chosen in
Windows, as Windows apps do.
Animation effects (Settings › Accessibility › Visual effects › Animation effects): when they are off, nothing
moves.

Both are checked every 5 seconds, so a change in Windows arrives without restarting. SOULDIGGER_HIGH_CONTRAST=1
and SOULDIGGER_REDUCED_MOTION=1 force them, for the tests."""

import os
import sys

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.logfacility import log

# Windows system colours (GetSysColor)
COLOR_WINDOW = 5
COLOR_WINDOWTEXT = 8
COLOR_HIGHLIGHT = 13
COLOR_HIGHLIGHTTEXT = 14
COLOR_BTNFACE = 15
COLOR_GRAYTEXT = 17
COLOR_BTNTEXT = 18
COLOR_HOTLIGHT = 26

SPI_GETHIGHCONTRAST = 0x0042
SPI_GETCLIENTAREAANIMATION = 0x1042
HCF_HIGHCONTRASTON = 0x00000001

# For the tests outside Windows: the colours of the "Night sky" contrast theme
TEST_COLORS = {
    COLOR_WINDOW: "#000000", COLOR_WINDOWTEXT: "#ffffff", COLOR_HIGHLIGHT: "#d6b4fd",
    COLOR_HIGHLIGHTTEXT: "#2b2b2b", COLOR_BTNFACE: "#000000", COLOR_BTNTEXT: "#ffee32",
    COLOR_GRAYTEXT: "#a6a6a6", COLOR_HOTLIGHT: "#8080ff"
}

_state = {"provider": None, "colors": None, "reduced_motion": None, "timer_id": None}


def get_high_contrast_colors():
    """The colours of the contrast theme, or None when Windows does not use one."""

    if os.environ.get("SOULDIGGER_HIGH_CONTRAST") == "1":
        return dict(TEST_COLORS)

    if sys.platform != "win32":
        return None

    import ctypes  # pylint: disable=import-outside-toplevel
    from ctypes import wintypes  # pylint: disable=import-outside-toplevel

    class HighContrast(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("flags", wintypes.DWORD), ("default_scheme", wintypes.LPWSTR)]

    user32 = ctypes.windll.user32
    high_contrast = HighContrast()
    high_contrast.size = ctypes.sizeof(HighContrast)

    if not user32.SystemParametersInfoW(SPI_GETHIGHCONTRAST, high_contrast.size, ctypes.byref(high_contrast), 0):
        return None

    if not high_contrast.flags & HCF_HIGHCONTRASTON:
        return None

    colors = {}

    for index in TEST_COLORS:
        value = user32.GetSysColor(index)  # 0x00BBGGRR
        colors[index] = f"#{value & 0xff:02x}{(value >> 8) & 0xff:02x}{(value >> 16) & 0xff:02x}"

    return colors


def _read_reduced_motion():

    if os.environ.get("SOULDIGGER_REDUCED_MOTION") == "1":
        return True

    if sys.platform != "win32":
        return False

    import ctypes  # pylint: disable=import-outside-toplevel

    enabled = ctypes.c_int(1)

    if not ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0):
        return False

    return not enabled.value


def get_high_contrast_css(colors):
    """Every colour of the theme becomes one of the contrast theme: background, text, selection,
    buttons, links and disabled text. Shadows and tints go away; the edges, drawn with lines of the theme,
    take its text colour."""

    window, text = colors[COLOR_WINDOW], colors[COLOR_WINDOWTEXT]
    highlight, highlight_text = colors[COLOR_HIGHLIGHT], colors[COLOR_HIGHLIGHTTEXT]
    button, button_text = colors[COLOR_BTNFACE], colors[COLOR_BTNTEXT]
    gray, link = colors[COLOR_GRAYTEXT], colors[COLOR_HOTLIGHT]

    return f"""
:root {{
    --sd-accent: {highlight}; --sd-onA: {highlight_text}; --sd-tint: transparent;
    --sd-win: {window}; --sd-card: {window}; --sd-card-stroke: {text}; --sd-fly: {window};
    --sd-row2: {window}; --sd-status: {text}; --sd-side: {window}; --sd-roof: {window};
    --sd-frame: {window}; --sd-head: transparent; --sd-chosen: {highlight}; --sd-frame-line: {text};
    --sd-piece: {highlight}; --sd-wash: {highlight}; --sd-row-chosen: {highlight};
    --sd-row-chosen-hover: {highlight}; --sd-page-l1: {text}; --sd-page-l2: {text};
    --sd-t00: {text}; --sd-t0: {text}; --sd-t2: {text}; --sd-t3: {text}; --sd-td: {gray};
    --sd-l1: {text}; --sd-l2: {text}; --sd-l3: {text}; --sd-l4: {text};
    --sd-ok: {text}; --sd-away: {text}; --sd-warn: {text}; --sd-red: {text}; --sd-redtint: {window};
    --sd-ctl: {button}; --sd-ctl-hover: {button}; --sd-ctl-press: {button};
    --sd-ctl-stroke: {button_text}; --sd-ctl-stroke2: {button_text};
    --sd-input-stroke: {text}; --sd-input-active: {window};
    --sd-hover: transparent; --sd-press: transparent; --sd-sel: {highlight};
    --sd-onA-press: {highlight_text}; --sd-accent-off: {gray}; --sd-onA-off: {window};
    --sd-e1: none; --sd-e2: none;
}}
* {{ text-shadow: none; -gtk-icon-shadow: none; }}
button {{ color: {button_text}; }}
button:hover, row:hover {{ outline: 1px solid {highlight}; outline-offset: -1px; }}
:focus-visible {{ outline: 2px solid {text}; }}
:disabled, :disabled label {{ color: {gray}; }}
row:selected, row:selected label, row:selected image, treeview.view:selected,
button:checked, button:checked label, button.suggested-action, button.suggested-action label {{
    background-color: {highlight}; color: {highlight_text};
}}
link, button.link, .sd-link-button, .sd-link-button label {{ color: {link}; }}
"""


def _apply():

    colors = get_high_contrast_colors()
    # Off in Windows or in Settings › Appearance: either is enough
    reduced_motion = _read_reduced_motion() or not config.sections["ui"]["sd_animations"]

    if colors != _state["colors"]:
        _state["colors"] = colors
        provider = _state["provider"]

        if colors is None:
            provider.load_from_string("")
        else:
            from pynicotine.gtkgui.widgets.theme import scale_css_px  # pylint: disable=import-outside-toplevel
            provider.load_from_string(scale_css_px(get_high_contrast_css(colors)))

        settings = Gtk.Settings.get_default()

        if hasattr(settings.props, "gtk_interface_contrast"):
            settings.props.gtk_interface_contrast = (
                Gtk.InterfaceContrast.MORE if colors is not None else Gtk.InterfaceContrast.NO_PREFERENCE)

    if reduced_motion != _state["reduced_motion"]:
        _state["reduced_motion"] = reduced_motion
        settings = Gtk.Settings.get_default()

        # "prefers-reduced-motion" of the theme, and the animations of GTK itself (popovers, spinners, scrolling)
        if hasattr(settings.props, "gtk_interface_reduced_motion"):
            settings.props.gtk_interface_reduced_motion = (
                Gtk.ReducedMotion.REDUCE if reduced_motion else Gtk.ReducedMotion.NO_PREFERENCE)

        if os.environ.get("GDK_BACKEND") != "broadway":
            settings.props.gtk_enable_animations = not reduced_motion

    return True


def install(display):
    """Called once, after the theme providers are in place."""

    if _state["provider"] is not None:
        return

    provider = _state["provider"] = Gtk.CssProvider()

    # Above the theme and the accent, which are at the application priority
    Gtk.StyleContext.add_provider_for_display(  # pylint: disable=no-member
        display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

    try:
        _apply()

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Could not read the Windows accessibility settings: %s", error)
        return

    if sys.platform == "win32":
        _state["timer_id"] = GLib.timeout_add_seconds(5, _check)


def refresh():
    """Animations were turned on or off in Settings: apply it right away."""

    _check()


def _check():

    try:
        _apply()

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Could not read the Windows accessibility settings: %s", error)

    return True
