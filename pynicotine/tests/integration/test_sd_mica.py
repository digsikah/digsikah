# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import ctypes
import sys

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch

import gi

try:
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib
    from gi.repository import Gtk
    HAS_DISPLAY = Gtk.init_check()

except (ImportError, ValueError):
    HAS_DISPLAY = False

NONE = 1
MICA = 2


class FakeWindows:
    """Keeps what Digsikah asks of Windows, and whether the window had been painted and was active by then."""

    def __init__(self, window):
        self.window = window
        self.backdrops = []
        self.dwmapi = SimpleNamespace(
            DwmSetWindowAttribute=self.set_attribute, DwmExtendFrameIntoClientArea=lambda *_args: 0)
        self.user32 = SimpleNamespace(SetWindowRgn=lambda *_args: 1)

    def set_attribute(self, _hwnd, attribute, value, _size):

        from pynicotine.gtkgui.widgets import sdmica

        if attribute == sdmica.DWMWA_SYSTEMBACKDROP_TYPE:
            backdrop = value._obj.value  # pylint: disable=protected-access
            self.backdrops.append((backdrop, self.window.painted and self.window.active))

        return 0


class FakeWindow:
    """What sdmica.py needs of Window, around a real GTK window. Whether it's active is decided by the test."""

    sd_reaches_edge = False

    def __init__(self):

        self.painted = False
        self.active = True
        self.widget = Gtk.Window(default_width=300, default_height=200)
        self.widget.is_active = lambda: self.active

    def get_surface(self):
        return self.widget.get_surface()

    def show(self):

        from pynicotine.gtkgui.widgets import sdmica

        self.widget.connect("realize", lambda *_args: sdmica.register(self))
        self.widget.realize()
        self.widget.get_frame_clock().connect("after-paint", lambda *_args: setattr(self, "painted", True))
        self.widget.present()


@skipIf(not HAS_DISPLAY or sys.platform == "win32", "Needs GTK 4 and a display, and a pretended Windows")
class MicaTest(TestCase):
    """Mica turned on in the settings is there from the start, without touching its switch."""

    def setUp(self):

        from pynicotine.gtkgui.widgets import sdmica

        self.window = FakeWindow()
        self.windows = FakeWindows(self.window)
        self.wanted = True

        for patcher in (
            patch.object(ctypes, "windll", self.windows, create=True),
            patch.object(sdmica, "_get_hwnd", lambda _window: 1),
            patch.object(sdmica, "is_wanted", lambda: self.wanted)
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.addCleanup(self.window.widget.destroy)

    def wait(self, milliseconds=800):
        loop = GLib.MainLoop()
        GLib.timeout_add(milliseconds, loop.quit)
        loop.run()

    def has_mica(self):
        return self.window.widget.has_css_class("sd-mica")

    def test_starts_as_the_switch_does(self):
        """Without it first, and then once, with the window painted and active."""

        self.window.show()
        self.assertFalse(self.has_mica())
        self.wait()

        self.assertEqual(self.windows.backdrops, [(NONE, False), (MICA, True)])
        self.assertTrue(self.has_mica())

    def test_a_window_that_opens_later_leaves_the_flyouts_as_they_are(self):

        from pynicotine.gtkgui.widgets import sdflyouttint

        self.window.show()
        self.wait()
        other_window = FakeWindow()
        self.addCleanup(other_window.widget.destroy)

        with patch.object(sdflyouttint, "update") as update:
            other_window.show()
            self.assertFalse(other_window.widget.has_css_class("sd-mica"))
            self.wait()

        self.assertTrue(other_window.widget.has_css_class("sd-mica"))
        self.assertEqual({call.args for call in update.call_args_list}, {(True,)})

    def test_waits_for_an_inactive_window(self):

        self.window.active = False
        self.window.show()
        self.wait()
        self.assertFalse(self.has_mica())

        self.window.active = True
        self.window.widget.notify("is-active")
        self.assertEqual(self.windows.backdrops[-1], (MICA, True))
        self.assertTrue(self.has_mica())

    def test_stays_off(self):

        self.wanted = False
        self.window.show()
        self.wait()
        self.assertNotIn(MICA, [backdrop for backdrop, _is_ready in self.windows.backdrops])
        self.assertFalse(self.has_mica())

    def test_switch(self):

        from pynicotine.gtkgui.widgets import sdmica

        self.window.show()
        self.wait()

        for wanted in (False, True):
            self.wanted = wanted
            sdmica.refresh()
            self.assertEqual(self.has_mica(), wanted)

    def test_no_band_around_a_cover(self):
        """What reaches the edge had a frame of Mica around it: the band GTK keeps for its shadow."""

        from pynicotine.gtkgui.widgets import sdmica

        widget = self.window.widget
        self.window.sd_reaches_edge = True
        widget.set_resizable(False)
        widget.set_default_size(-1, -1)
        widget.set_child(Gtk.Box(width_request=200, height_request=100))
        self.window.show()
        self.assertFalse(widget.get_decorated())

        for wanted in (True, False, True):
            self.wanted = wanted
            sdmica.refresh()
            self.wait()
            self.assertEqual(widget.get_decorated(), not wanted)
            self.assertFalse(widget.get_resizable())
            self.assertEqual((widget.get_width(), widget.get_height()), (200, 100))

    def test_opaque_before_mica_goes(self):
        """It flickered: Windows took Mica away while the window was still see-through."""

        from pynicotine.gtkgui.widgets import sdmica

        self.window.show()
        self.wait()
        self.windows.backdrops.clear()
        self.window.painted = False
        self.wanted = False
        sdmica.refresh()

        self.assertFalse(self.has_mica())
        self.assertEqual(self.windows.backdrops, [])  # Windows still has it, behind an opaque window
        self.wait()
        self.assertEqual(self.windows.backdrops, [(NONE, True)])
        self.assertFalse(self.window.widget.has_css_class(sdmica.LEAVING_CSS_CLASS))

    def test_off_and_on_again_quickly(self):

        from pynicotine.gtkgui.widgets import sdmica

        self.window.show()
        self.wait()
        self.windows.backdrops.clear()

        for wanted in (False, True):
            self.wanted = wanted
            sdmica.refresh()

        self.wait()
        self.assertEqual([backdrop for backdrop, _is_ready in self.windows.backdrops], [MICA])
        self.assertTrue(self.has_mica())
        self.assertFalse(self.window.widget.has_css_class(sdmica.LEAVING_CSS_CLASS))

    def test_shown_again_from_the_tray(self):
        """As at the start: without it first. Set again right away, the window stayed plain grey."""

        self.window.show()
        self.wait()
        self.window.widget.set_visible(False)
        self.windows.backdrops.clear()
        self.window.widget.present()
        self.assertFalse(self.has_mica())
        self.wait()
        self.assertEqual([backdrop for backdrop, _is_ready in self.windows.backdrops], [NONE, MICA])
        self.assertTrue(self.has_mica())
