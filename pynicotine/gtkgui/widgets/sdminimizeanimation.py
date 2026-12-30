# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Trial."""

import ctypes
import os
import time
from ctypes import wintypes

LOG = []
VARIANT = [0]
STYLES = {1: 0x00C00000, 2: 0x00C00000, 3: 0x00CF0000, 4: 0x00CB0000}
KEEP = []


def install(hwnd):
    pointer, number, unsigned = ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t
    result = ctypes.c_ssize_t
    user32, comctl32 = ctypes.WinDLL("user32"), ctypes.WinDLL("comctl32")
    hook_type = ctypes.WINFUNCTYPE(result, number, unsigned, result)
    proc_type = ctypes.WINFUNCTYPE(result, pointer, wintypes.UINT, unsigned, result, unsigned, unsigned)
    user32.SetWindowsHookExW.argtypes = (number, hook_type, pointer, wintypes.DWORD)
    user32.SetWindowsHookExW.restype = pointer
    user32.CallNextHookEx.argtypes = (pointer, number, unsigned, result)
    user32.CallNextHookEx.restype = result
    user32.GetWindowLongW.argtypes = (pointer, number)
    user32.SetWindowLongW.argtypes = (pointer, number, ctypes.c_long)
    user32.IsIconic.argtypes = (pointer,)
    comctl32.SetWindowSubclass.argtypes = (pointer, proc_type, unsigned, unsigned)
    comctl32.DefSubclassProc.argtypes = (pointer, wintypes.UINT, unsigned, result)
    comctl32.DefSubclassProc.restype = result
    state = {"on": 0}

    def say(*args):
        LOG.append((time.perf_counter(), *args))

    def give(on):
        style = user32.GetWindowLongW(hwnd, -16)
        bits = STYLES[VARIANT[0]]
        if on:
            state["on"] = bits & ~style
            user32.SetWindowLongW(hwnd, -16, style | bits)
        elif state["on"]:
            bits, state["on"] = state["on"], 0
            user32.SetWindowLongW(hwnd, -16, style & ~bits)
        say("style", hex(user32.GetWindowLongW(hwnd, -16) & 0xffffffff))

    def hook(code, wparam, lparam):
        try:
            if code == 1 and wparam == hwnd:
                say("minmax", lparam & 0xffff, "iconic", user32.IsIconic(hwnd))
                if VARIANT[0]:
                    from gi.repository import GLib
                    give(True)
                    if VARIANT[0] != 1:
                        GLib.timeout_add(500, lambda: give(False))
        except Exception as error:
            say(repr(error))
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def proc(handle, message, wparam, lparam, _id, _data):
        try:
            if message in (0x24, 0x46, 0x47, 0x83, 0x86, 0x112, 0x13, 0x18, 0x5):
                extra = ""
                if message in (0x46, 0x47):
                    data = ctypes.cast(lparam, ctypes.POINTER(ctypes.c_int))
                    extra = [data[i] for i in range(4, 8)] + [hex(data[8] & 0xffffffff)]
                    if message == 0x47 and VARIANT[0] == 1 and data[8] & 0x8000:
                        give(False)
                say("message", hex(message), wparam, extra)
            if state["on"]:
                if message == 0x83:
                    return 0
                if message == 0x86:
                    return comctl32.DefSubclassProc(handle, message, wparam, -1)
        except Exception as error:
            say(repr(error))
        return comctl32.DefSubclassProc(handle, message, wparam, lparam)

    KEEP.extend((hook_type(hook), proc_type(proc)))
    say("hook", user32.SetWindowsHookExW(5, KEEP[0], None, ctypes.WinDLL("kernel32").GetCurrentThreadId()))
    comctl32.SetWindowSubclass(hwnd, KEEP[1], 77, 0)
