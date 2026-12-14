# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Souldigger (D-609): how long the whole computer has been idle, and whether Windows is locked.

Nicotine+ only counted clicks and keys inside its own window, so with the program in the tray you
were always «Away» after 15 minutes, even while using the computer. On Windows, the system knows
the time since the last mouse or keyboard input (GetLastInputInfo), and a locked session (Win+L)
has no input desktop (OpenInputDesktop fails). Elsewhere, AVAILABLE is False and the old timer stays.
"""

import sys

AVAILABLE = False

if sys.platform == "win32":
    try:
        import ctypes
        from ctypes import wintypes

        class _LastInputInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        _user32 = ctypes.WinDLL("user32", use_last_error=True)
        _kernel32 = ctypes.WinDLL("kernel32")

        _user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInputInfo)]
        _user32.GetLastInputInfo.restype = wintypes.BOOL
        _user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        _user32.OpenInputDesktop.restype = wintypes.HANDLE
        _user32.CloseDesktop.argtypes = [wintypes.HANDLE]
        _user32.CloseDesktop.restype = wintypes.BOOL
        _kernel32.GetTickCount.restype = wintypes.DWORD

        AVAILABLE = True

    except (ImportError, OSError, AttributeError):
        AVAILABLE = False

DESKTOP_SWITCHDESKTOP = 0x0100

# The idle time that counts as «back at the computer» after an automatic «Away»
BACK_SECONDS = 10


def get_idle_seconds():
    """Seconds since the last mouse or keyboard input anywhere in Windows, or None."""

    if not AVAILABLE:
        return None

    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(_LastInputInfo)

    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return None

    # Both counters wrap around every 49.7 days, so subtract them as 32-bit numbers
    return ((_kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def is_session_locked():
    """True while Windows is locked (Win+L, or the lock screen after sleep)."""

    if not AVAILABLE:
        return False

    desktop = _user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)

    if not desktop:
        return True

    _user32.CloseDesktop(desktop)
    return False


def decide(is_online, is_auto_away, away_minutes, idle_seconds, locked):
    """What the automatic «Away» should do now: "away", "back" or None (nothing).

    A manual «Away» (is_online False and is_auto_away False) is never touched. «Never» (0 minutes)
    also turns off going away when Windows is locked."""

    if away_minutes <= 0:
        return None

    if is_online:
        if locked or (idle_seconds is not None and idle_seconds >= away_minutes * 60):
            return "away"

        return None

    if is_auto_away and not locked and idle_seconds is not None and idle_seconds < BACK_SECONDS:
        return "back"

    return None
