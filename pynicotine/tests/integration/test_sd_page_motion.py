# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The cover of an album goes from its place in one page to its place in the next one."""

from unittest import skipIf

from pynicotine.tests.integration.test_sd_smooth import HAS_DISPLAY
from pynicotine.tests.integration.test_sd_smooth import wait
from pynicotine.tests.integration.test_sd_smooth import WindowTest

HEADER_HEIGHT = 40


@skipIf(not HAS_DISPLAY, "Needs GTK 4 and a display")
class PageMotionTest(WindowTest):

    def setUp(self):

        from gi.repository import Gdk
        from gi.repository import GLib
        from gi.repository import Gtk

        from pynicotine.gtkgui.sdstatspage import Cover
        from pynicotine.gtkgui.widgets.sdpagemotion import PageMotion

        super().setUp()
        texture = Gdk.MemoryTexture.new(1, 1, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(b"\xff\x00\x00\xff"), 4)
        self.pages = Gtk.Stack(vexpand=True)
        self.covers = {}

        for name, size in (("list", 40), ("album", 80)):
            cover = self.covers[name] = Cover(size)
            cover.set_halign(Gtk.Align.START)
            cover.set_valign(Gtk.Align.START)
            cover.show_texture(name, texture)
            box = Gtk.Box()
            box.append(cover)
            box.append(Gtk.Label(label=name))
            self.pages.add_named(box, name)

        # Only the page of the album has something above it
        self.header = Gtk.Box(height_request=HEADER_HEIGHT, visible=False)
        self.motion = PageMotion(self.pages, self.header)
        overlay = Gtk.Overlay(child=self.pages)
        overlay.add_overlay(self.motion)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self.header)
        content.append(overlay)
        self.window.set_child(content)
        self.window.present()
        wait(400)

    def _open(self):
        self.assertTrue(self.motion.hold(self.covers["list"]))
        self.pages.set_visible_child_name("album")
        self.header.set_visible(True)

    def test_a_page_that_is_late_keeps_its_cover(self):

        self._open()
        wait(100)
        snapshot_child = self.pages.snapshot_child
        cover = self.covers["album"]

        # The first time, it can't be painted yet
        self.pages.snapshot_child = lambda *_args: None
        self.assertFalse(self.motion.go(cover, can_wait=True))
        self.assertEqual(cover.get_opacity(), 1)
        self.pages.snapshot_child = snapshot_child
        self.assertTrue(self.motion.go(cover, can_wait=True))
        self.assertIsNotNone(self.motion._new_cover)  # pylint: disable=protected-access
        self.assertEqual(cover.get_opacity(), 0)
        wait(600)
        self.assertFalse(self.motion.is_held)
        self.assertEqual((cover.get_opacity(), self.header.get_opacity(), self.pages.get_opacity()), (1, 1, 1))

    def test_nothing_moves_until_the_new_page_is_ready(self):

        self._open()
        self.assertEqual(self.header.get_opacity(), 0)
        wait(100)

        # The pages are lower now, and the old one is painted that much higher
        top = self.motion._old_top - self.motion._get_top()  # pylint: disable=protected-access
        self.assertEqual(top, -HEADER_HEIGHT)
        self.motion.go(self.covers["album"])
        self.assertEqual(self.motion._old_cover[1][:2], (0, -HEADER_HEIGHT))  # pylint: disable=protected-access
        self.assertEqual(self.header.get_opacity(), 1)

    def test_an_even_pace(self):
        """With frames that come on time, no step does a big part of the way."""

        from pynicotine.gtkgui.widgets import sdpagemotion

        frame = 1 / 60 / sdpagemotion.DURATION
        places = [sdpagemotion.EASE(number * frame) for number in range(int(1 / frame) + 1)]
        self.assertLess(max(after - before for before, after in zip(places, places[1:])), 0.12)
