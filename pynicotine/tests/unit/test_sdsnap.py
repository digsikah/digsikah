# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ctypes
import os

from types import SimpleNamespace
from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch

HTTRANSPARENT = -1
HTCLIENT = 1
HTMAXBUTTON = 9
HTCLOSE = 20


class Point(ctypes.Structure):  # pylint: disable=too-few-public-methods
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class Rect(ctypes.Structure):  # pylint: disable=too-few-public-methods
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class User32:
    """A maximized window of 2560 × 1392 that starts at (-1000, 0), on a screen at the left of the main one."""

    windows_answer = HTCLIENT

    def ScreenToClient(self, _hwnd, point):  # pylint: disable=invalid-name
        point.x += 1000

    def GetClientRect(self, _hwnd, rect):  # pylint: disable=invalid-name
        rect.right, rect.bottom = 2560, 1392

    def CallWindowProcW(self, *_args):  # pylint: disable=invalid-name
        return self.windows_answer


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0", reason="GTK isn't available")
class SnapLayoutsTest(TestCase):

    def setUp(self):

        from pynicotine.gtkgui.sdsnap import SnapLayouts  # pylint: disable=import-outside-toplevel

        surface = SimpleNamespace(get_width=lambda: 2560, get_height=lambda: 1392)
        window = SimpleNamespace(
            get_surface=lambda: surface, get_surface_transform=lambda: (0, 0), get_realized=lambda: False,
            connect=lambda *_args: None)
        bounds = SimpleNamespace(get_x=lambda: 2445, get_y=lambda: 0, get_width=lambda: 57, get_height=lambda: 55)
        self.snap = SnapLayouts(window, None)
        self.snap.user32 = User32()
        self.snap.point_type, self.snap.rect_type = Point, Rect
        self.snap.button = SimpleNamespace(
            get_root=lambda: window, get_mapped=lambda: True, compute_bounds=lambda _window: (True, bounds))

    def ask(self, x, y, windows_answer=HTCLIENT):

        from pynicotine.gtkgui.sdsnap import WM_NCHITTEST  # pylint: disable=import-outside-toplevel

        self.snap.user32.windows_answer = windows_answer
        lparam = ((y & 0xFFFF) << 16) | ((x - 1000) & 0xFFFF)
        return self.snap._window_proc(1, WM_NCHITTEST, 0, lparam)  # pylint: disable=protected-access

    def test_maximize_button_shows_snap_layouts(self):
        self.assertEqual(self.ask(2470, 25), HTMAXBUTTON)

    def test_buttons_that_windows_would_draw_take_no_clicks(self):
        """Over our toolbar, Windows answers that its own maximize and close buttons are there."""

        self.assertEqual(self.ask(2415, 80, windows_answer=HTMAXBUTTON), HTCLIENT)
        self.assertEqual(self.ask(2500, 80, windows_answer=HTCLOSE), HTCLIENT)

    def test_other_answers_are_kept(self):

        self.assertEqual(self.ask(500, 500, windows_answer=HTTRANSPARENT), HTTRANSPARENT)
        self.assertEqual(self.ask(500, 500), HTCLIENT)
        self.assertEqual(self.ask(500, 1395, windows_answer=HTCLOSE), HTCLOSE)
        self.assertFalse(self.snap.has_failed)

    def get_toggles(self, *message_names):
        """How many times the window is maximized, when nothing is drawn until the end."""

        from pynicotine.gtkgui import sdsnap  # pylint: disable=import-outside-toplevel

        waiting = []
        toggles = []

        with (patch.object(sdsnap, "idle_add", lambda callback, *args: waiting.append((callback, args))),
              patch.object(sdsnap, "add_css_class"), patch.object(sdsnap, "remove_css_class"),
              patch.object(self.snap, "_toggle_maximized", lambda: toggles.append(True))):
            for name in message_names:
                # pylint: disable-next=protected-access
                self.snap._window_proc(1, getattr(sdsnap, name), HTMAXBUTTON, 0)

            for callback, args in waiting:
                callback(*args)

        return len(toggles)

    def test_quick_click_while_something_is_drawn(self):
        self.assertEqual(self.get_toggles("WM_NCLBUTTONDOWN", "WM_NCLBUTTONUP"), 1)

    def test_no_click(self):
        self.assertEqual(self.get_toggles("WM_NCLBUTTONUP"), 0)
        self.assertEqual(self.get_toggles("WM_NCLBUTTONDOWN", "WM_NCMOUSELEAVE", "WM_NCLBUTTONUP"), 0)
