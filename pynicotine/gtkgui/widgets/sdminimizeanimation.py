# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The window goes down to the taskbar and comes back from it with the animation of Windows, as the other programs.

Windows only animates the windows that have a title bar of its own, and GTK draws ours and takes that style away. Here
the window has it just while Windows starts the animation: it's given before Windows minimizes or restores it, and taken
away before GTK looks at its new place. With it, GTK would leave the window lower each time, by the height of a title
bar that isn't there. Meanwhile Windows is told that the title bar takes no room, so it's never seen.

Any way of minimizing goes through it: our button, the taskbar, Win+D or Alt+Tab. Windows doesn't animate anything if
animations are off in its settings."""

import sys

from gi.repository import GLib

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.logfacility import log

WH_CBT, HCBT_MINMAX = 5, 1
MINIMIZE_COMMANDS = {2, 6, 7, 11}  # SW_SHOWMINIMIZED, SW_MINIMIZE, SW_SHOWMINNOACTIVE, SW_FORCEMINIMIZE
GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WM_WINDOWPOSCHANGED = 0x0047
WM_NCCALCSIZE = 0x0083
WM_NCACTIVATE = 0x0086
SWP_STATECHANGED = 0x8000
SUBCLASS_ID = 2
LONGEST_WAIT = 500  # milliseconds, if in the end Windows doesn't minimize or restore it


class MinimizeAnimation:
    """Anything that fails leaves the window as it was: it's minimized without moving."""

    def __init__(self, window):

        import ctypes                # pylint: disable=import-outside-toplevel
        from ctypes import wintypes  # pylint: disable=import-outside-toplevel

        self.window = window
        self.is_paused = False
        self._handle = self._hook = None
        self._given = 0
        self._timer_id = None

        # Copies of its own of the libraries: the types said here are only for here
        self._user32, self._comctl32, self._kernel32 = (
            ctypes.WinDLL(name) for name in ("user32", "comctl32", "kernel32"))
        user32, comctl32 = self._user32, self._comctl32
        pointer, number, unsigned, result = ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t
        hook_type = ctypes.WINFUNCTYPE(result, number, unsigned, result)
        procedure_type = ctypes.WINFUNCTYPE(
            result, pointer, wintypes.UINT, unsigned, result, unsigned, unsigned)

        class WindowPosition(ctypes.Structure):
            _fields_ = [("handle", pointer), ("after", pointer), ("x", number), ("y", number), ("width", number),
                        ("height", number), ("flags", wintypes.UINT)]

        self._read_position = WindowPosition.from_address
        user32.SetWindowsHookExW.argtypes = (number, hook_type, pointer, wintypes.DWORD)
        user32.SetWindowsHookExW.restype = pointer
        user32.UnhookWindowsHookEx.argtypes = (pointer,)
        user32.CallNextHookEx.argtypes = (pointer, number, unsigned, result)
        user32.CallNextHookEx.restype = result
        user32.GetWindowLongW.argtypes = (pointer, number)
        user32.SetWindowLongW.argtypes = (pointer, number, wintypes.LONG)
        user32.IsIconic.argtypes = (pointer,)
        comctl32.SetWindowSubclass.argtypes = (pointer, procedure_type, unsigned, unsigned)
        comctl32.RemoveWindowSubclass.argtypes = (pointer, procedure_type, unsigned)
        comctl32.DefSubclassProc.argtypes = (pointer, wintypes.UINT, unsigned, result)
        comctl32.DefSubclassProc.restype = result
        self._hook_procedure = hook_type(self._on_hook)
        self._procedure = procedure_type(self._on_message)

        # A window that is realized again has a new handle
        window.connect("realize", lambda *_args: self._install())
        window.connect("unrealize", lambda *_args: self._uninstall())

        if window.get_realized():
            self._install()

    def _install(self):

        self._uninstall()
        self._handle = self.window.get_surface().get_handle()
        self._hook = self._user32.SetWindowsHookExW(
            WH_CBT, self._hook_procedure, None, self._kernel32.GetCurrentThreadId())

    def _uninstall(self):

        self._take_title_bar()

        if self._hook:
            self._user32.UnhookWindowsHookEx(self._hook)

        self._handle = self._hook = None

    def _on_hook(self, code, wparam, lparam):
        """Windows says what it's about to do with the windows of the program."""

        try:
            if (code == HCBT_MINMAX and wparam == self._handle and not self.is_paused
                    and (lparam & 0xFFFF in MINIMIZE_COMMANDS) != bool(self._user32.IsIconic(self._handle))
                    and animations_enabled()):
                self._give_title_bar()

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Animation of the window: %s", error)

        return self._user32.CallNextHookEx(None, code, wparam, lparam)

    def _on_message(self, handle, message, wparam, lparam, _subclass_id, _data):
        """Only while the window has the title bar."""

        try:
            if message == WM_NCCALCSIZE:
                return 0

            if message == WM_NCACTIVATE:
                lparam = -1  # Without painting it

            elif message == WM_WINDOWPOSCHANGED and self._read_position(lparam).flags & SWP_STATECHANGED:
                # The animation has started
                self._take_title_bar()

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Animation of the window: %s", error)

        return self._comctl32.DefSubclassProc(handle, message, wparam, lparam)

    def _give_title_bar(self):

        style = self._user32.GetWindowLongW(self._handle, GWL_STYLE)
        given = WS_CAPTION & ~style

        if self._given or not given:
            return

        self._given = given
        self._comctl32.SetWindowSubclass(self._handle, self._procedure, SUBCLASS_ID, 0)
        self._user32.SetWindowLongW(self._handle, GWL_STYLE, style | given)
        self._timer_id = GLib.timeout_add(LONGEST_WAIT, self._on_longest_wait)

    def _take_title_bar(self):

        if not self._given:
            return

        given, self._given = self._given, 0
        style = self._user32.GetWindowLongW(self._handle, GWL_STYLE)
        self._user32.SetWindowLongW(self._handle, GWL_STYLE, style & ~given)
        self._comctl32.RemoveWindowSubclass(self._handle, self._procedure, SUBCLASS_ID)

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    def _on_longest_wait(self):

        self._timer_id = None
        self._take_title_bar()
        return GLib.SOURCE_REMOVE


def create_minimize_animation(window):
    """None outside Windows, or if it doesn't let us."""

    if sys.platform != "win32":
        return None

    try:
        return MinimizeAnimation(window)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("No animation of the window: %s", error)
        return None
