# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Mica, the background of Windows 11 apps. Settings › Appearance › Mica background, off by default.

Windows paints Mica itself behind the window (DwmSetWindowAttribute with DWMWA_SYSTEMBACKDROP_TYPE): it takes a
faint tint from the desktop wallpaper, and turns into a plain colour when the window isn't active, when
Transparency effects is off in Windows or on battery saver. Digsikah only has to leave the background of the
window transparent, so it shows through (CSS class "sd-mica" on the main window and on the player's).

GTK 4 on Windows already lets DWM see the alpha of each pixel (gdksurface-win32.c calls DwmEnableBlurBehindWindow
with an empty region on every window), so no change in GTK is needed.

The catch: GTK draws its own shadow around the window, so the Windows window is 12 px or more bigger than what you
see, and Windows paints Mica over that band too. Two ways to handle it (SOULDIGGER_MICA_CLIP):
  0 (default): the GTK shadow is taken away; the band may show around the window when it isn't maximized.
  1: the Windows window is cut to the size you see, with round corners (SetWindowRgn): no band, but no shadow
     and the edges can't be grabbed from outside to resize.
In a window whose content reaches the edge (Window.sd_reaches_edge, the player's) the band would be a frame around
it. That one can't be resized, so GTK's frame isn't needed there: without it there's no band (_update_frame).
SOULDIGGER_BACKDROP=2/3/4 tries Mica / Acrylic / Mica Alt (DWM_SYSTEMBACKDROP_TYPE) without changing the code."""

import os

DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_COLOR_DEFAULT = 0xFFFFFFFF
DWMWA_COLOR_NONE = 0xFFFFFFFE
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMSBT_NONE = 1
DWMSBT_MAINWINDOW = 2   # Mica
DWMWCP_DEFAULT = 0
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2

CSS_CLASS = "sd-mica"
LEAVING_CSS_CLASS = "sd-mica-leaving"  # Already opaque, while Windows still has Mica behind
CORNER_RADIUS = 8        # Windows 11 top-level windows
RESIZE_HANDLE_SIZE = 12  # gtkwindow.c: GTK keeps at least this much around a window that isn't maximized

START_DELAY = 150        # ms after the first frame, so Windows has shown the window without Mica

LEAVE_DELAY = 100        # ms after the first opaque frame, so Windows has it on screen before Mica goes

_windows = []
_ready_windows = []      # Those already on screen, where Windows takes Mica


def is_supported():
    from pynicotine import sdexperimental  # pylint: disable=import-outside-toplevel
    return sdexperimental.is_mica_supported()


def is_wanted():

    if not is_supported() or os.environ.get("SOULDIGGER_MICA") == "0":
        return False

    if os.environ.get("SOULDIGGER_MICA") == "1":
        return True

    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    return bool(config.sections["ui"].get("sd_mica", False))


def _backdrop_type():

    try:
        value = int(os.environ.get("SOULDIGGER_BACKDROP", DWMSBT_MAINWINDOW))
    except ValueError:
        value = DWMSBT_MAINWINDOW

    return value if 2 <= value <= 4 else DWMSBT_MAINWINDOW


def _border_colour():
    """--sd-l2 of the theme in use, as a COLORREF (0x00BBGGRR)."""

    from pynicotine.gtkgui.widgets import theme  # pylint: disable=import-outside-toplevel
    red, green, blue = (0x3a, 0x3a, 0x3a) if theme.is_dark_mode() else (0xcc, 0xd3, 0xd9)
    return (blue << 16) | (green << 8) | red


def _clip_wanted():
    return os.environ.get("SOULDIGGER_MICA_CLIP") == "1"


def register(window):
    """Called by Window when the main window, or the one of the player, is realized. Applies Mica once it's on screen
    (_turn_on_when_shown), and whenever the setting changes."""

    if window not in _windows:
        _windows.append(window)
        handlers = []  # (object, handler id), disconnected when the window goes away

        surface = window.get_surface()

        if surface is not None:
            handlers.append((surface, surface.connect("layout", _guarded(window, _update_clip))))
            handlers.append((surface, surface.connect("notify::state", _guarded(window, _update_clip))))

        widget = window.widget
        handlers.append((widget, widget.connect("map", _guarded(window, _turn_on_when_shown))))

        handlers.append((widget, widget.connect("notify::maximized", _guarded(window, _update_clip))))
        handlers.append((widget, widget.connect("notify::fullscreened", _guarded(window, _update_clip))))
        handlers.append((widget, widget.connect("notify::is-active", _guarded(window, _on_active_changed))))
        # The edge follows light and dark
        try:
            from gi.repository import Adw  # pylint: disable=import-outside-toplevel,no-name-in-module
            style_manager = Adw.StyleManager.get_default()
            handlers.append((style_manager, style_manager.connect("notify::dark", _guarded(window, apply))))
        except (ImportError, ValueError):
            pass

        def forget(*_args):
            # On quit, the surface still sends notify::state after Window.destroy() has emptied the window; the handler
            # failed and the error dialog held the quit, so the X didn't close the program. Nothing of ours may run once
            # the window is gone
            if window in _windows:
                _windows.remove(window)

            if window in _ready_windows:
                _ready_windows.remove(window)

            for obj, handler_id in handlers:
                try:
                    obj.disconnect(handler_id)
                except (TypeError, ValueError):
                    pass

            handlers.clear()

        # All of them go, ours on the window too: if it's realized again, register() connects them anew
        handlers.append((widget, widget.connect("unrealize", forget)))
        handlers.append((widget, widget.connect("destroy", forget)))

    apply(window)


def _guarded(window, function):
    """Signal handler that only runs while the window is alive, and never lets an error out: Mica is only about
    looks, it must never get in the way of the program (an error here opens the critical error dialog)."""

    def handler(*_args):

        if window not in _windows:
            return

        try:
            function(window)

        except Exception as error:  # pylint: disable=broad-except
            print(f"Digsikah: Mica: {error!r}")

    return handler


def _turn_on_when_shown(window):
    """At start, Mica didn't show until its switch was turned off and on again, even when it was set a second time after
    the window was mapped. Most likely Windows does nothing with a value it already has. So the start does what the
    switch does: the window opens without Mica, and it's turned on once the first frame has been painted and the window
    is active (Windows paints Mica as a plain colour in inactive windows, so nothing is missed). Back from the tray it's
    the same: setting it again right away left the window plain grey."""

    if window in _ready_windows:
        _ready_windows.remove(window)
        apply(window, at_once=True)

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel,no-name-in-module
    from pynicotine.gtkgui.widgets.sdidle import idle_add  # pylint: disable=import-outside-toplevel

    frame_clock = window.widget.get_frame_clock()

    if frame_clock is None:
        return

    def turn_on(*_args):
        window.sd_mica_painted = True
        _turn_on_if_ready(window)

    def wait_for_size():
        idle_add(_guarded(window, turn_on))
        return GLib.SOURCE_REMOVE

    def on_painted(*_args):
        frame_clock.disconnect(handler_id)
        # When there's nothing to draw: a maximized window gets its final size first
        GLib.timeout_add(START_DELAY, wait_for_size)

    window.sd_mica_painted = False
    handler_id = frame_clock.connect("after-paint", on_painted)


def _turn_on_if_ready(window):

    if window in _ready_windows or not getattr(window, "sd_mica_painted", False) or not window.widget.is_active():
        return

    _ready_windows.append(window)
    apply(window)


def _on_active_changed(window):

    _turn_on_if_ready(window)
    # Back from the desktop, where the wallpaper may have changed
    _update_flyouts()


def refresh():
    """Settings › Appearance: the switch changed."""

    for window in list(_windows):
        if window not in _ready_windows:
            _ready_windows.append(window)

        apply(window)


def _get_hwnd(window):

    surface = window.get_surface()

    if surface is None:
        return None

    return surface.get_handle()


def apply(window, at_once=False):
    """at_once: Mica goes without waiting for an opaque frame, for a window that isn't on screen yet."""

    if not _get_hwnd(window):
        return

    widget = window.widget
    wanted = window in _ready_windows and is_wanted()

    if not wanted and not at_once and widget.get_mapped():
        if widget.has_css_class(LEAVING_CSS_CLASS):
            return

        if widget.has_css_class(CSS_CLASS):
            _leave(window)
            return

    widget.remove_css_class(LEAVING_CSS_CLASS)
    _set_backdrop(window, wanted)


def _update_frame(window):
    """From the first moment, and not when Mica comes: the window would move."""

    from pynicotine.gtkgui.widgets.sdidle import idle_add  # pylint: disable=import-outside-toplevel

    widget = window.widget

    if not window.sd_reaches_edge or widget.get_decorated() != is_wanted():
        return

    widget.set_decorated(not is_wanted())

    if widget.get_mapped():
        # Already open, it would keep the size it had with the band
        widget.set_resizable(True)
        widget.set_default_size(1, 1)
        idle_add(widget.set_resizable, False)


def _leave(window):
    """Turning Mica off flickered: Windows took it away at once, and until GTK painted again there was nothing behind
    a window that was still see-through. The window turns opaque first, and Mica goes once it can't be seen. GTK's
    shadow comes back at the end, or Mica would show in it."""

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel,no-name-in-module

    widget = window.widget
    frame_clock = widget.get_frame_clock()

    window.sd_mica_leave_id = leave_id = getattr(window, "sd_mica_leave_id", 0) + 1

    def finish(*_args):
        # Turned on again meanwhile, or even on and off: this one no longer counts
        if window.sd_mica_leave_id == leave_id and widget.has_css_class(LEAVING_CSS_CLASS):
            widget.remove_css_class(LEAVING_CSS_CLASS)
            _set_backdrop(window, False)

    def on_painted(*_args):
        frame_clock.disconnect(handler_id)
        GLib.timeout_add(LEAVE_DELAY, _guarded(window, finish))

    handler_id = frame_clock.connect("after-paint", on_painted)

    widget.add_css_class(LEAVING_CSS_CLASS)
    widget.remove_css_class(CSS_CLASS)
    widget.queue_draw()
    _update_flyouts()


def _set_backdrop(window, wanted):

    hwnd = _get_hwnd(window)

    if not hwnd:
        return

    from ctypes import byref, c_int, c_void_p, sizeof, windll  # pylint: disable=import-outside-toplevel
    from ctypes import Structure  # pylint: disable=import-outside-toplevel

    class MARGINS(Structure):  # pylint: disable=too-few-public-methods
        _fields_ = [("cxLeftWidth", c_int), ("cxRightWidth", c_int),
                    ("cyTopHeight", c_int), ("cyBottomHeight", c_int)]

    dwmapi = windll.dwmapi
    value = c_int(_backdrop_type() if wanted else DWMSBT_NONE)
    result = dwmapi.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_SYSTEMBACKDROP_TYPE, byref(value), sizeof(value))
    active = wanted and result == 0

    # Mica is painted where the frame is; GTK has no frame, so it's spread over the whole window
    extent = -1 if active else 0
    dwmapi.DwmExtendFrameIntoClientArea(c_void_p(hwnd), byref(MARGINS(extent, extent, extent, extent)))

    _update_frame(window)

    if active:
        window.widget.add_css_class(CSS_CLASS)
    else:
        window.widget.remove_css_class(CSS_CLASS)

    if wanted and not active:
        print(f"Digsikah: Mica is not available (DwmSetWindowAttribute returned {result & 0xFFFFFFFF:#x})")

    _update_clip(window)
    _update_flyouts()


def _update_flyouts():
    """Menus and flyouts follow the wallpaper too. They are the same for all the windows: one that is still opening
    without Mica doesn't take it from the flyouts of the others."""

    from pynicotine.gtkgui.widgets import sdflyouttint  # pylint: disable=import-outside-toplevel
    sdflyouttint.update(any(window.widget.has_css_class(CSS_CLASS) for window in _windows))


def _is_docked(window):
    """Maximized, full screen or snapped to a side: Windows 11 draws these with square corners and no edge."""

    widget = window.widget

    if widget.is_maximized() or widget.is_fullscreen():
        return True

    surface = window.get_surface()

    try:
        from gi.repository import Gdk  # pylint: disable=import-outside-toplevel,no-name-in-module
        tiled = (Gdk.ToplevelState.TILED | Gdk.ToplevelState.TOP_TILED | Gdk.ToplevelState.BOTTOM_TILED
                 | Gdk.ToplevelState.LEFT_TILED | Gdk.ToplevelState.RIGHT_TILED)
        return bool(surface is not None and surface.get_state() & tiled)
    except (AttributeError, TypeError, ImportError):
        return False


def _update_edges(window):
    """Corners and the 1 px edge, as Windows 11 does: round with an edge when the window floats; square and without
    an edge when it's maximized or snapped (we ask Windows for round corners, and GTK maximizes the window itself,
    so Windows doesn't square them)."""

    hwnd = _get_hwnd(window)

    if not hwnd:
        return

    from ctypes import byref, c_int, c_uint, c_void_p, sizeof, windll  # pylint: disable=import-outside-toplevel

    dwmapi = windll.dwmapi
    active = window.widget.has_css_class(CSS_CLASS)
    docked = _is_docked(window)

    if not active and window.widget.get_decorated():
        corners, border = DWMWCP_DEFAULT, DWMWA_COLOR_DEFAULT
    elif docked:
        corners, border = DWMWCP_DONOTROUND, DWMWA_COLOR_NONE
    else:
        # With the frame spread over the window, Windows' 1 px edge lets the desktop through (seen on the PC:
        # a line that didn't look straight at the left and top). An edge of our own colour (--sd-l2) closes it
        corners, border = DWMWCP_ROUND, _border_colour()

    value = c_int(corners)
    dwmapi.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_WINDOW_CORNER_PREFERENCE, byref(value), sizeof(value))
    colour = c_uint(border)
    dwmapi.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_BORDER_COLOR, byref(colour), sizeof(colour))


def _update_clip(window):

    hwnd = _get_hwnd(window)

    if not hwnd:
        return

    from ctypes import c_void_p, windll  # pylint: disable=import-outside-toplevel

    if window.widget.has_css_class(LEAVING_CSS_CLASS):
        # The corners and the edge change at the end, with Mica
        return

    _update_edges(window)

    user32 = windll.user32
    widget = window.widget
    clip = (_clip_wanted() and widget.has_css_class(CSS_CLASS)
            and not widget.is_maximized() and not widget.is_fullscreen())

    if not clip:
        user32.SetWindowRgn(c_void_p(hwnd), None, True)
        return

    surface = window.get_surface()
    scale = surface.get_scale() if hasattr(surface, "get_scale") else surface.get_scale_factor()
    width = round(surface.get_width() * scale)
    height = round(surface.get_height() * scale)
    margin = round(RESIZE_HANDLE_SIZE * scale)
    radius = round(CORNER_RADIUS * 2 * scale)

    windll.gdi32.CreateRoundRectRgn.restype = c_void_p
    region = windll.gdi32.CreateRoundRectRgn(margin, margin, width - margin + 1, height - margin + 1, radius, radius)

    if region:
        # Windows owns the region from now on: it isn't deleted here
        user32.SetWindowRgn(c_void_p(hwnd), c_void_p(region), True)
