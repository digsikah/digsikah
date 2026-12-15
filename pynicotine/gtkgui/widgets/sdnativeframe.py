# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Windows' own maximize, restore and minimize animation for the main window (D-684, D-691: last try, off by default).

Why there is none today: GTK draws its own title bar (client-side decorations), so GDK takes the title bar styles
away from the Windows window (gdksurface-win32.c, _gdk_win32_surface_update_style_bits: no WS_CAPTION,
WS_THICKFRAME, WS_MINIMIZEBOX, WS_MAXIMIZEBOX). Windows only animates windows that have a caption, so maximizing
just jumps to the new size, while apps like Chromium/Electron ones keep the styles and hide the frame themselves.

This module does the same as those apps, without changing GTK:
  - puts the styles back and keeps them there (GDK takes them away again whenever the size hints change, so they
    are added back in WM_STYLECHANGING; not in full screen, where GDK uses WS_POPUP);
  - answers WM_NCCALCSIZE with «no frame», so the whole window stays client area, exactly as now;
  - answers WM_NCACTIVATE without painting the classic frame.
Everything else goes on to GDK's window procedure unchanged. Size, maximize area and hit testing stay GDK's.

Only on when SOULDIGGER_NATIVE_ANIM is set (a .bat on the PC) or [ui] sd_native_anim in the config file (hidden,
no switch), to try it before it becomes a setting or default. The first try on the PC didn't animate, but nothing
said whether it had been switched on at all, so now it writes to the log (D-691): variant, window style, and the
style each time the window is maximized or restored. Values:
  1: caption, resize frame, minimize and maximize boxes
  2: as 1, and the system menu style too (Windows may want it for the minimize animation)
  3: as 1, with DWM's own frame drawing (shadow and edge) turned off"""

import os
import sys

WM_SIZE = 0x0005
SIZE_RESTORED = 0
SIZE_MAXIMIZED = 2
WM_STYLECHANGING = 0x007C
WM_NCDESTROY = 0x0082
WM_NCCALCSIZE = 0x0083
WM_NCACTIVATE = 0x0086

GWL_STYLE = -16
GWLP_WNDPROC = -4

WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

DWMWA_NCRENDERING_POLICY = 2
DWMWA_TRANSITIONS_FORCEDISABLED = 3
DWMNCRP_DISABLED = 1

_hooks = {}  # hwnd → GDK's window procedure, while ours is in front of it
_keep_alive = []  # our window procedures: never freed, Windows may still call one while it's being taken away


def get_variant():

    if sys.platform != "win32":
        return 0

    value = os.environ.get("SOULDIGGER_NATIVE_ANIM")

    if value is None:
        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        value = config.sections["ui"].get("sd_native_anim", 0)

    try:
        value = int(value)
    except (TypeError, ValueError):
        return 0

    return value if 1 <= value <= 3 else 0


def _wanted_styles(variant):

    styles = WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX

    if variant == 2:
        styles |= WS_SYSMENU

    return styles


def register(window):
    """Called by Window when the main window is realized."""

    variant = get_variant()

    if not variant:
        return

    surface = window.get_surface()

    if surface is None:
        return

    hwnd = surface.get_handle()

    if not hwnd or hwnd in _hooks:
        return

    try:
        _install(hwnd, variant)
        # Give GDK its window procedure back before the window goes away (on quit too)
        window.widget.connect("unrealize", lambda *_args: _uninstall(hwnd))

    except Exception as error:  # pylint: disable=broad-except
        _log(f"Souldigger: native window animation not available ({error!r})")


def _install(hwnd, variant):

    # pylint: disable=import-outside-toplevel
    from ctypes import WINFUNCTYPE, Structure, byref, c_int, c_size_t, c_ssize_t, c_uint, c_ulong, c_void_p, sizeof
    from ctypes import POINTER, cast, windll

    lresult = c_ssize_t
    wparam_t = c_size_t
    lparam_t = c_ssize_t
    wndproc_t = WINFUNCTYPE(lresult, c_void_p, c_uint, wparam_t, lparam_t)

    class StyleStruct(Structure):
        _fields_ = [("styleOld", c_ulong), ("styleNew", c_ulong)]

    user32 = windll.user32
    user32.SetWindowLongPtrW.restype = c_void_p
    user32.SetWindowLongPtrW.argtypes = [c_void_p, c_int, c_void_p]
    user32.GetWindowLongPtrW.restype = c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [c_void_p, c_int]
    user32.CallWindowProcW.restype = lresult
    user32.CallWindowProcW.argtypes = [c_void_p, c_void_p, c_uint, wparam_t, lparam_t]
    user32.SetWindowPos.argtypes = [c_void_p, c_void_p, c_int, c_int, c_int, c_int, c_uint]

    styles = _wanted_styles(variant)
    old_proc = None
    last_size = [None]

    def window_proc(h_wnd, msg, wparam, lparam):

        try:
            if msg == WM_NCCALCSIZE:
                # The whole window is client area, as GTK expects (it draws its own title bar and edges)
                return 0

            if msg == WM_NCACTIVATE:
                # -1: don't repaint the classic frame on (de)activation
                return user32.CallWindowProcW(old_proc, h_wnd, msg, wparam, -1)

            if msg == WM_STYLECHANGING and c_int(wparam & 0xFFFFFFFF).value == GWL_STYLE:
                change = cast(lparam, POINTER(StyleStruct)).contents

                if not change.styleNew & WS_POPUP:  # full screen: leave it as GDK wants
                    change.styleNew |= styles

            elif msg == WM_SIZE and wparam in (SIZE_RESTORED, SIZE_MAXIMIZED) and wparam != last_size[0]:
                last_size[0] = wparam
                style = user32.GetWindowLongPtrW(h_wnd, GWL_STYLE) & 0xFFFFFFFF
                state = "maximized" if wparam == SIZE_MAXIMIZED else "restored"
                _log(f"Souldigger: native window animation: {state}, style 0x{style:08X}, "
                     f"caption {'yes' if style & WS_CAPTION == WS_CAPTION else 'NO'}")

            elif msg == WM_NCDESTROY:
                _uninstall(hwnd)

        except Exception:  # pylint: disable=broad-except
            pass

        return user32.CallWindowProcW(old_proc, h_wnd, msg, wparam, lparam)

    callback = wndproc_t(window_proc)
    old_proc = user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, cast(callback, c_void_p))

    if not old_proc:
        raise OSError("SetWindowLongPtrW failed")

    _keep_alive.append(callback)
    _hooks[hwnd] = old_proc

    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)

    if not style & WS_POPUP:
        user32.SetWindowLongPtrW(hwnd, GWL_STYLE, c_void_p((style | styles) & 0xFFFFFFFF))

    # Make sure nothing has turned Windows' transitions off for this window
    transitions_off = c_int(0)
    windll.dwmapi.DwmSetWindowAttribute(
        c_void_p(hwnd), DWMWA_TRANSITIONS_FORCEDISABLED, byref(transitions_off), sizeof(transitions_off))

    if variant == 3:
        policy = c_int(DWMNCRP_DISABLED)
        windll.dwmapi.DwmSetWindowAttribute(c_void_p(hwnd), DWMWA_NCRENDERING_POLICY, byref(policy), sizeof(policy))

    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)

    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE) & 0xFFFFFFFF
    _log(f"Souldigger: native window animation on, variant {variant}, style 0x{style:08X}")


def _log(message):
    """To the program's log (errorlogs on the PC), later: not from inside the window procedure."""

    print(message)

    try:
        from gi.repository import GLib  # pylint: disable=import-outside-toplevel,no-name-in-module
        from pynicotine.logfacility import log  # pylint: disable=import-outside-toplevel

        def add():
            log.add(message)
            return False

        GLib.idle_add(add)

    except Exception:  # pylint: disable=broad-except
        pass


def _uninstall(hwnd):

    old_proc = _hooks.pop(hwnd, None)

    if old_proc is None:
        return

    try:
        from ctypes import c_int, c_void_p, windll  # pylint: disable=import-outside-toplevel
        windll.user32.SetWindowLongPtrW.restype = c_void_p
        windll.user32.SetWindowLongPtrW.argtypes = [c_void_p, c_int, c_void_p]
        windll.user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, old_proc)

    except Exception:  # pylint: disable=broad-except
        pass
