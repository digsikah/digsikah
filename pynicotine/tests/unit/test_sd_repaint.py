# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""When the window changes, it goes from the old picture to the new one: nothing in between, and nothing to wait for."""

import gc
import time
import weakref

from unittest import SkipTest
from unittest import TestCase

try:
    from pynicotine.gtkgui.application import GTK_API_VERSION
except ImportError as error:
    raise SkipTest("GTK is needed") from error

if GTK_API_VERSION < 4:
    raise SkipTest("GTK 4 is needed")

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.widgets import sdminimized
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import WidthWatcher
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.sdidle import on_new_width
from pynicotine.gtkgui.widgets.sdidle import wake_frames
from pynicotine.gtkgui.widgets.sdpagestack import PageStack


def run_until(is_done, seconds=5):

    context = GLib.MainContext.default()
    ends_at = time.monotonic() + seconds

    while not is_done() and time.monotonic() < ends_at:
        if not context.iteration(False):
            time.sleep(0.001)


class WindowTest(TestCase):

    def show(self, child):

        self.window = Gtk.Window(child=child, default_width=400, default_height=300)
        self.addCleanup(self.window.destroy)
        self.window.present()
        run_until(lambda: child.get_width() > 0)
        self.run_frames()

    def run_frames(self, seconds=0.2):
        run_until(lambda: False, seconds)

    def resize(self, width):
        self.window.set_default_size(width, 300)
        self.run_frames()


class LayoutTest(WindowTest):

    def show_box(self, watcher_type):
        """A label that shows only when there's room for it, and what each painted frame had."""

        self.label = Gtk.Label(label="x")
        box = Gtk.Box()
        box.append(self.label)

        if watcher_type is AdaptiveWidth:
            watcher = AdaptiveWidth(box, 100, lambda width: self.label.set_visible(width >= 500))
        elif watcher_type is WidthWatcher:
            watcher = WidthWatcher(box, 500, lambda is_narrow: self.label.set_visible(not is_narrow))
        else:
            watcher = Gtk.Box()
            watcher.append(box)
            on_new_width(watcher, lambda: self.label.set_visible(watcher.get_width() >= 500))

        # The window keeps its size, and what changes is the room the box gets in it: on the Windows machine of the
        # automatic tests a window on screen doesn't get another size from set_default_size()
        watcher.set_hexpand(True)
        self.watcher = watcher
        holder = Gtk.Box(width_request=800)
        holder.append(watcher)
        watcher.set_margin_end(400)
        self.show(holder)
        painted = []
        self.window.get_frame_clock().connect(
            "after-paint", lambda *_args: painted.append((watcher.get_width() >= 500, self.label.get_mapped())))
        return painted

    def give_width(self, width):

        self.watcher.set_margin_end(self.watcher.get_parent().get_width() - width)
        run_until(lambda: self.watcher.get_width() == width)
        self.run_frames()

    def test_never_painted_halfway(self):

        for watcher_type in (AdaptiveWidth, WidthWatcher, None):
            with self.subTest(watcher=watcher_type):
                painted = self.show_box(watcher_type)
                self.assertFalse(self.label.get_mapped())
                self.give_width(700)
                self.give_width(400)
                self.assertIn((True, True), painted)
                self.assertEqual([frame for frame in painted if frame[0] != frame[1]], [])

    def test_after_layout_without_window(self):

        calls = []
        after_layout(Gtk.Label(), calls.append, 1)
        run_until(lambda: calls)
        self.run_frames()
        self.assertEqual(calls, [1])

    def test_after_layout_cancelled(self):

        self.show(Gtk.Label())
        calls = []
        cancel = after_layout(self.window, calls.append, 1)
        cancel()
        cancel()
        self.resize(500)
        self.assertEqual(calls, [])


class EveryFrameTest(WindowTest):
    """Left alone, the program doesn't wake up 60 times a second to look at a page where nothing changes."""

    def setUp(self):

        self.label = Gtk.Label(label="text")
        self.box = Gtk.Box()
        self.box.append(self.label)
        self.show(self.box)
        self.num_looks = 0
        self.is_wanted = True

    def look(self, _widget, _clock):
        self.num_looks += 1
        return self.is_wanted

    def assert_rests(self):

        self.run_frames(0.8)
        self.num_looks = 0
        self.run_frames(0.5)
        self.assertLessEqual(self.num_looks, 1)

    def test_rests_when_nothing_changes(self):

        on_every_frame(self.box, self.look)
        self.run_frames(0.3)
        self.assertGreater(self.num_looks, 3)
        self.assert_rests()

        # Something else on the page: what looks at it may have to change it again, some frames later
        self.label.set_label("a longer text")
        self.run_frames(0.3)
        self.assertGreater(self.num_looks, 3)
        self.assert_rests()

        wake_frames(self.box)
        self.run_frames(0.3)
        self.assertGreater(self.num_looks, 3)

    def test_rests_between_changes(self):
        """While a song plays, its time changes twice a second: that's not 60 pictures a second."""

        on_every_frame(self.box, self.look)
        self.assert_rests()

        for number in range(4):
            self.label.set_label("a longer text" * (number % 2 + 1))
            self.run_frames(0.5)

        self.assertGreater(self.num_looks, 8)
        self.assertLess(self.num_looks, 60)

    def test_until_it_says_so(self):

        on_every_frame(self.box, self.look)
        self.run_frames(0.1)
        self.is_wanted = False
        self.run_frames(0.1)
        self.num_looks = 0
        self.label.set_label("a longer text")
        self.run_frames(0.1)
        self.assertEqual(self.num_looks, 0)

        # Not even when it's shown again
        self.window.set_child(None)
        self.window.set_child(self.box)
        self.run_frames(0.1)
        self.assertEqual(self.num_looks, 0)

    def test_what_is_closed_is_freed(self):
        """GTK keeps a tick callback where nobody sees that it knows its own page: each closed chat stayed there."""

        class Page:
            def __init__(self):
                self.widget = Gtk.Box()
                on_every_frame(self.widget, self.look)

            def look(self, *_args):
                return self.widget.get_visible()

        page = Page()
        self.box.append(page.widget)
        self.run_frames(0.1)
        self.box.remove(page.widget)
        reference = weakref.ref(page)
        page = None
        self.run_frames(0.1)
        gc.collect()
        self.assertIsNone(reference())


class PageStackTest(WindowTest):

    def setUp(self):

        self.stack = PageStack()
        self.pages = [Gtk.Label(label=str(number)) for number in range(3)]

        for number, page in enumerate(self.pages):
            self.stack.add_named(page, str(number))

    def get_visible(self):
        return [page.get_visible() for page in self.pages]

    def test_only_the_shown_one_is_visible(self):

        self.assertEqual(self.get_visible(), [True, False, False])
        self.stack.set_visible_child_name("2")
        self.assertEqual(self.stack.get_visible_child(), self.pages[2])
        self.assertEqual(self.get_visible(), [False, False, True])
        self.stack.set_visible_child(self.pages[1])
        self.assertEqual(self.stack.get_visible_child_name(), "1")
        self.assertEqual(self.get_visible(), [False, True, False])

    def test_the_one_that_leaves_stays_until_it_has_left(self):

        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(300)
        self.show(self.stack)
        self.stack.set_visible_child_name("1")
        self.assertTrue(self.stack.get_transition_running())
        self.assertEqual(self.get_visible(), [True, True, False])
        run_until(lambda: not self.stack.get_transition_running())
        self.assertEqual(self.get_visible(), [False, True, False])


class MinimizedTest(TestCase):

    class Window(Gtk.Window):
        """Minimized or not as the test says: there's no taskbar here."""

        __gtype_name__ = "DigsikahTestMinimizedWindow"
        is_minimized = False

        def is_suspended(self):
            return self.is_minimized

    def test_ready_before_it_is_back(self):

        window = self.Window(child=Gtk.Label(label="x"))
        self.addCleanup(window.destroy)
        sdminimized.install(window)

        # As GTK does it on Windows: the signal, and right after it the class goes
        window.add_css_class("maximized")
        window.set_state_flags(Gtk.StateFlags.BACKDROP, False)
        window.is_minimized = True
        window.notify("suspended")
        window.remove_css_class("maximized")
        run_until(lambda: window.has_css_class("maximized"))
        self.assertTrue(window.has_css_class("maximized"))
        self.assertFalse(window.get_state_flags() & Gtk.StateFlags.BACKDROP)

        # Back, but another window is the active one
        window.is_minimized = False
        window.notify("suspended")
        run_until(lambda: window.get_state_flags() & Gtk.StateFlags.BACKDROP)
        self.assertTrue(window.get_state_flags() & Gtk.StateFlags.BACKDROP)

    def test_small_window_looks_active_too(self):

        window = self.Window(child=Gtk.Label(label="x"))
        self.addCleanup(window.destroy)
        sdminimized.install(window)
        window.set_state_flags(Gtk.StateFlags.BACKDROP, False)
        window.is_minimized = True
        window.notify("suspended")
        run_until(lambda: False, 0.2)
        self.assertFalse(window.has_css_class("maximized"))
        self.assertFalse(window.get_state_flags() & Gtk.StateFlags.BACKDROP)
