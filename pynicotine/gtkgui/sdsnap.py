# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Snap Layouts on Windows 11.

Our title bar is drawn by GTK, so Windows doesn't know where the maximize button is and doesn't show the Snap
Layouts menu when you hover it. As Microsoft explains for apps with their own title bar, the window answers
WM_NCHITTEST with HTMAXBUTTON over the button. From then on the button gets non-client messages instead of GTK's,
so here we also draw its hover and pressed states and maximize or restore on click.

Everywhere else in the window the answer is "this is the inside of the window". When it's maximized GTK leaves the
question to Windows, which looks for the buttons of the title bar it would have drawn: they fall on top of our toolbar,
and there the clicks were lost.

Anything that fails leaves the window as it was: the button keeps working as a normal GTK button."""

import sys

from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class

WM_NCHITTEST = 0x0084
WM_NCMOUSEMOVE = 0x00A0
WM_NCLBUTTONDOWN = 0x00A1
WM_NCLBUTTONUP = 0x00A2
WM_NCLBUTTONDBLCLK = 0x00A3
WM_NCMOUSELEAVE = 0x02A2
WM_MOUSEMOVE = 0x0200
HTCLIENT = 1
HTMAXBUTTON = 9
GWLP_WNDPROC = -4


class SnapLayouts:

    def __init__(self, window, header_bar):

        self.window = window
        self.header_bar = header_bar
        self.hwnd = None
        self.old_proc = None
        self.new_proc = None
        self.button = None
        self.is_hovered = False
        self.is_pressed = False
        self.is_button_down = False
        self.has_failed = False
        self.user32 = None

        if sys.platform != "win32":
            return

        if window.get_realized():
            self._install()

        # A window that is realized again has a new handle
        window.connect("realize", lambda *_args: self._install())

    def _find_maximize_button(self, widget):

        child = widget.get_first_child()

        while child is not None:
            if child.has_css_class("maximize"):
                return child

            found = self._find_maximize_button(child)

            if found is not None:
                return found

            child = child.get_next_sibling()

        return None

    def _install(self):

        try:
            import ctypes  # pylint: disable=import-outside-toplevel
            from ctypes import wintypes  # pylint: disable=import-outside-toplevel

            self.hwnd = self.window.get_surface().get_handle()

            lresult = ctypes.c_ssize_t
            self.wndproc_type = ctypes.WINFUNCTYPE(
                lresult, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            user32 = self.user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetWindowLongPtrW.restype = ctypes.c_void_p
            user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_void_p)
            user32.CallWindowProcW.restype = lresult
            user32.CallWindowProcW.argtypes = (
                ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            user32.ScreenToClient.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
            user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
            self.point_type = wintypes.POINT
            self.rect_type = wintypes.RECT

            self.new_proc = self.wndproc_type(self._window_proc)
            self.old_proc = user32.SetWindowLongPtrW(
                self.hwnd, GWLP_WNDPROC, ctypes.cast(self.new_proc, ctypes.c_void_p).value)

            if not self.old_proc:
                self.new_proc = None

        except Exception as error:  # pylint: disable=broad-except
            from pynicotine.logfacility import log  # pylint: disable=import-outside-toplevel
            log.add("Snap Layouts not available: %s", repr(error))
            self.new_proc = self.old_proc = None

    def _get_position(self, lparam):
        """Where the pointer is, in GTK's units for the surface, or None outside of the window's inside."""

        # Screen coordinates in physical pixels, packed as two signed 16-bit numbers
        x_pos = lparam & 0xFFFF
        y_pos = (lparam >> 16) & 0xFFFF
        x_pos = x_pos - 0x10000 if x_pos & 0x8000 else x_pos
        y_pos = y_pos - 0x10000 if y_pos & 0x8000 else y_pos

        point = self.point_type(x_pos, y_pos)
        self.user32.ScreenToClient(self.hwnd, point)
        rect = self.rect_type()
        self.user32.GetClientRect(self.hwnd, rect)
        client_width = rect.right - rect.left
        client_height = rect.bottom - rect.top

        if not (0 <= point.x < client_width and 0 <= point.y < client_height):
            return None

        # From physical pixels of the client area to GTK's surface units, whatever scale each side uses
        surface = self.window.get_surface()
        return point.x * surface.get_width() / client_width, point.y * surface.get_height() / client_height

    def _is_over_button(self, position):

        if self.button is None or self.button.get_root() is not self.window:
            self.button = self._find_maximize_button(self.header_bar)

        if self.button is None or not self.button.get_mapped():
            return False

        success, bounds = self.button.compute_bounds(self.window)

        if not success:
            return False

        # The surface includes the window shadow: the window's own coordinates start inside it
        surface_x, surface_y = self.window.get_surface_transform()
        x_pos = position[0] - surface_x
        y_pos = position[1] - surface_y

        return (bounds.get_x() <= x_pos < bounds.get_x() + bounds.get_width()
                and bounds.get_y() <= y_pos < bounds.get_y() + bounds.get_height())

    def _set_state(self, hovered, pressed=False):

        if (hovered, pressed) == (self.is_hovered, self.is_pressed) or self.button is None:
            return

        self.is_hovered = hovered
        self.is_pressed = pressed

        for css_class, active in (("sd-snap-hover", hovered), ("sd-snap-pressed", pressed)):
            if active:
                add_css_class(self.button, css_class)
            else:
                remove_css_class(self.button, css_class)

    def _toggle_maximized(self):

        if self.window.is_maximized():
            self.window.unmaximize()
        else:
            self.window.maximize()

        return False

    def _window_proc(self, hwnd, msg, wparam, lparam):

        try:
            if msg == WM_NCHITTEST:
                position = self._get_position(lparam)

                if position is not None and self._is_over_button(position):
                    idle_add(self._set_state, True, self.is_button_down)
                    return HTMAXBUTTON

                result = self.user32.CallWindowProcW(self.old_proc, hwnd, msg, wparam, lparam)
                return HTCLIENT if position is not None and result > HTCLIENT else result

            if msg in (WM_NCMOUSEMOVE, WM_NCLBUTTONDOWN, WM_NCLBUTTONUP, WM_NCLBUTTONDBLCLK) \
                    and wparam == HTMAXBUTTON:
                if msg == WM_NCLBUTTONDOWN:
                    # Noted right away: a quick click ends before the button has been drawn as pressed
                    self.is_button_down = True
                    idle_add(self._set_state, True, True)

                elif msg == WM_NCLBUTTONUP:
                    if self.is_button_down:
                        idle_add(self._toggle_maximized)

                    self.is_button_down = False
                    idle_add(self._set_state, True, False)

                # Handled here: Windows would draw its old-style button otherwise
                return 0

            if msg in (WM_NCMOUSELEAVE, WM_MOUSEMOVE) or (msg == WM_NCMOUSEMOVE and wparam != HTMAXBUTTON):
                self.is_button_down = False

                if self.is_hovered:
                    idle_add(self._set_state, False, False)

        except Exception as error:  # pylint: disable=broad-except
            if not self.has_failed:
                from pynicotine.logfacility import log  # pylint: disable=import-outside-toplevel
                self.has_failed = True
                idle_add(log.add, "Snap Layouts: %s", repr(error))

        return self.user32.CallWindowProcW(self.old_proc, hwnd, msg, wparam, lparam)
