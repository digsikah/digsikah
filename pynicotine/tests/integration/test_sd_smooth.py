# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

import gi

try:
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib
    from gi.repository import Gtk
    HAS_DISPLAY = Gtk.init_check()

except (ImportError, ValueError):
    HAS_DISPLAY = False


def wait(milliseconds):
    loop = GLib.MainLoop()
    GLib.timeout_add(milliseconds, loop.quit)
    loop.run()


class WindowTest(TestCase):

    def setUp(self):

        self.settings = Gtk.Settings.get_default()
        self.addCleanup(self.settings.set_property, "gtk-enable-animations", self.settings.props.gtk_enable_animations)
        self.settings.props.gtk_enable_animations = True

        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.window = Gtk.Window(child=self.box, default_width=400, default_height=200)
        self.addCleanup(self.window.destroy)


@skipIf(not HAS_DISPLAY, "Needs GTK 4 and a display")
class SmoothBarsTest(WindowTest):
    """The progress bars of a list glide to their new value, but only while they show the same thing."""

    def setUp(self):

        from pynicotine.gtkgui.widgets.sdbars import SmoothBars

        super().setUp()
        self.bar = Gtk.ProgressBar(fraction=0.1)
        self.box.append(self.bar)
        self.bars = SmoothBars(self.box)
        self.window.present()
        wait(300)

        self.values = []
        self.bar.connect("notify::fraction", lambda *_args: self.values.append(self.bar.get_fraction()))

    def test_glides_and_arrives(self):

        self.bars.set_fraction(self.bar, 0.8)
        self.assertAlmostEqual(self.bar.get_fraction(), 0.1)
        wait(900)

        self.assertEqual(self.bar.get_fraction(), 0.8)
        self.assertEqual(self.values, sorted(self.values))

    def test_a_new_value_on_the_way(self):

        self.bars.set_fraction(self.bar, 0.5)
        wait(60)
        self.bars.set_fraction(self.bar, 0.9)
        wait(900)

        self.assertEqual(self.bar.get_fraction(), 0.9)
        self.assertEqual(self.values, sorted(self.values))

    def test_another_row_jumps(self):

        self.bars.set_fraction(self.bar, 0.9)
        self.bars.set_fraction(self.bar, 0.4, glide=False)
        self.assertEqual(self.bar.get_fraction(), 0.4)
        wait(400)
        self.assertEqual(self.values, [0.4])

    def test_the_same_value_of_another_row(self):

        self.bars.set_fraction(self.bar, 0.9)
        self.bars.set_fraction(self.bar, 0.9, glide=False)
        self.assertEqual(self.bar.get_fraction(), 0.9)

    def test_going_back_jumps(self):
        self.bars.set_fraction(self.bar, 0)
        self.assertEqual(self.bar.get_fraction(), 0)

    def test_animations_off(self):
        self.settings.props.gtk_enable_animations = False
        self.bars.set_fraction(self.bar, 0.8)
        self.assertEqual(self.values, [0.8])


@skipIf(not HAS_DISPLAY, "Needs GTK 4 and a display")
class GlidePaceTest(WindowTest):
    """What crosses a part of the screen goes at an even pace, and a late frame doesn't make it skip a part."""

    def setUp(self):

        from pynicotine.gtkgui.widgets.sdcharts import Glide

        super().setUp()
        self.window.present()
        wait(300)
        self.values = []
        self.glide = Glide(self.box, self.values.append)

    def _run_frames(self, frame_times):
        """As GTK would call it, with frames for these moments."""

        motion = self.glide._motion  # pylint: disable=protected-access
        self.glide.go(1)

        for frame_time in frame_times:
            if not self.glide.is_moving:
                break

            clock = Mock()
            clock.get_frame_time.return_value = round(frame_time * 1000000)
            motion._on_tick(self.box, clock)  # pylint: disable=protected-access

    def _get_steps(self):
        return [end - start for start, end in zip([0, *self.values], self.values)]

    def test_an_even_pace(self):

        self._run_frames([10 + number / 60 for number in range(40)])
        self.assertLess(max(self._get_steps()), 0.2)
        self.assertGreater(min(self._get_steps()), 0)

    def test_after_a_late_frame_it_goes_on(self):

        self._run_frames([10, 10 + 1 / 60, 10 + 2 / 60, 10.3])
        self.assertLess(self.values[-1], 0.75)
        self.glide.finish()

    def test_it_stays_where_it_is_stopped(self):

        self._run_frames([10, 10 + 1 / 60, 10 + 2 / 60])
        value = self.glide.value
        self.glide.stop()
        self.assertEqual(self.glide.value, value)
        self.assertFalse(self.glide.is_moving)

    def test_off_the_screen_it_ends(self):

        self.glide.go(1)
        self.window.set_visible(False)
        self.assertEqual(self.glide.value, 1)
        self.assertFalse(self.glide.is_moving)


@skipIf(not HAS_DISPLAY, "Needs GTK 4 and a display")
class FadeTest(WindowTest):
    """A picture appears little by little the first time, and at once from then on."""

    def _show(self, key):

        from pynicotine.gtkgui.widgets.sdfade import fade_in

        label = Gtk.Label(label="picture")
        is_fading = fade_in(label, key)
        self.box.append(label)
        self.window.present()
        return label, is_fading

    def test_only_the_first_time(self):

        label, is_fading = self._show("once")
        self.assertTrue(is_fading)
        self.assertEqual(label.get_opacity(), 0)
        wait(1200)
        self.assertEqual(label.get_opacity(), 1)

        label, is_fading = self._show("once")
        self.assertFalse(is_fading)
        self.assertEqual(label.get_opacity(), 1)

    def test_built_again_halfway(self):
        """It goes on from where it was, instead of starting over."""

        from pynicotine.gtkgui.widgets import sdfade

        with patch.object(sdfade, "DURATION", 1):
            label, _is_fading = self._show("halfway")
            wait(500)
            opacity = label.get_opacity()
            self.box.remove(label)
            label, is_fading = self._show("halfway")

        self.assertTrue(0 < opacity < 1, msg=opacity)
        self.assertTrue(is_fading)
        self.assertAlmostEqual(label.get_opacity(), opacity, places=2)
        wait(1500)
        self.assertEqual(label.get_opacity(), 1)

    def test_animations_off(self):
        self.settings.props.gtk_enable_animations = False
        label, is_fading = self._show("off")
        self.assertFalse(is_fading)
        self.assertEqual(label.get_opacity(), 1)


@skipIf(not HAS_DISPLAY, "Needs GTK 4 and a display")
class CallWhenThereTest(WindowTest):
    """The piece of a selector answers the click, and what takes a while (another theme) comes as it arrives."""

    def setUp(self):

        from pynicotine.gtkgui.widgets.sdselector import SelectorBar

        super().setUp()
        self.selector = SelectorBar(homogeneous=True)
        self.buttons = []
        self.calls = []

        for name in ("Light", "Dark", "System"):
            button = Gtk.ToggleButton(label=name, group=self.buttons[0] if self.buttons else None,
                                      active=(name == "Light"))
            self.selector.append(button)
            self.buttons.append(button)
            button.connect("notify::active", self._on_active_changed, name)

        self.box.append(self.selector)
        self.window.present()
        wait(400)

    def _on_active_changed(self, button, _pspec, name):
        if button.get_active():
            self.selector.call_when_there(lambda: self.calls.append((name, self.selector.is_sliding())))

    def test_after_the_piece(self):

        self.buttons[1].set_active(True)
        self.assertTrue(self.selector.is_sliding())
        self.assertEqual(self.calls, [])
        wait(900)
        self.assertEqual(self.calls, [("Dark", False)])

    def test_only_the_last_one(self):

        self.buttons[1].set_active(True)
        wait(80)
        self.buttons[2].set_active(True)
        wait(900)
        self.assertEqual(self.calls, [("System", False)])

    def test_the_page_is_left(self):
        """It isn't lost if you go to another page on the way."""

        self.buttons[1].set_active(True)
        self.box.remove(self.selector)
        wait(100)
        self.assertEqual(self.calls, [("Dark", False)])

    def test_animations_off(self):
        self.settings.props.gtk_enable_animations = False
        self.buttons[1].set_active(True)
        self.assertEqual(self.calls, [("Dark", False)])

    def _press(self, x, y):

        gesture = Mock()
        self.selector._on_pressed(gesture, 1, x, y)  # pylint: disable=protected-access
        return gesture.set_state.called

    def test_it_answers_the_press(self):
        """Without waiting for the button to go up, and also between two pieces or at the edge."""

        width, height = self.selector.get_width(), self.selector.get_height()

        for x, y, chosen in ((width - 1, height - 1, 2), (0, 0, 0), (width / 2, -3, 1)):
            self.assertTrue(self._press(x, y))
            self.assertEqual([button.get_active() for button in self.buttons],
                             [number == chosen for number in range(3)])

    def test_a_press_of_another_control(self):
        """If the mouse jumps, it can come with a place far from the bar: nothing is chosen."""

        self.assertFalse(self._press(self.selector.get_width() + 300, 5))
        self.assertFalse(self._press(5, -40))
        self.assertTrue(self.buttons[0].get_active())

    def test_a_piece_that_is_off(self):

        self.buttons[2].set_sensitive(False)
        self.assertFalse(self._press(self.selector.get_width() - 1, 5))
        self.assertTrue(self.buttons[0].get_active())

    def test_the_one_already_chosen(self):
        """It gives way and comes back. One that has just been chosen is already on its way."""

        from pynicotine.gtkgui.widgets.sdslide import widget_rect

        def get_width():
            rect = self.selector.piece_rect
            return rect[2] if rect is not None else None

        whole_width = widget_rect(self.buttons[0], self.selector)[2]
        self.assertTrue(self._press(1, 5))
        wait(90)
        self.assertLess(get_width(), whole_width - 2)
        self.assertTrue(self.buttons[0].get_active())
        self.assertFalse(self.selector.is_sliding())
        wait(700)
        self.assertIsNone(get_width())

        self._press(1, 5)
        wait(90)
        self._press(self.selector.get_width() - 1, 5)
        self.assertTrue(self.selector.is_sliding())
        wait(900)
        self.assertIsNone(get_width())

        self.settings.props.gtk_enable_animations = False
        self._press(self.selector.get_width() - 1, 5)
        wait(90)
        self.assertIsNone(get_width())


@skipIf(not HAS_DISPLAY, "Needs GTK 4 and a display")
class KnockTest(WindowTest):
    """The line of the tab where you already are shrinks and springs back to where it was."""

    def setUp(self):

        from pynicotine.gtkgui.widgets.sdslide import SlidingLine

        super().setUp()
        self.tabs = Gtk.Box()
        self.buttons = [Gtk.ToggleButton(label=name) for name in ("One", "Two")]

        for button in self.buttons:
            self.tabs.append(button)

        self.line = SlidingLine(self.tabs, lambda button: (100 * self.buttons.index(button), 30, 24, 3))
        self.box.append(self.line.widget)
        self.window.present()
        wait(400)

    def test_it_springs_back(self):

        self.line.knock(self.buttons[0])
        wait(90)
        (left, _top, width, _height), = self.line.line.rects
        self.assertLess(width, 16)
        self.assertAlmostEqual(left + width / 2, 12)
        self.assertTrue(self.tabs.has_css_class("sd-sliding"))
        wait(700)
        self.assertEqual(self.line.line.rects, ())
        self.assertFalse(self.tabs.has_css_class("sd-sliding"))

    def test_to_another_tab_halfway(self):

        self.line.knock(self.buttons[0])
        wait(90)
        self.line.slide(*self.buttons)
        self.assertTrue(self.tabs.has_css_class("sd-sliding"))
        wait(1000)
        self.assertEqual(self.line.line.rects, ())
        self.assertFalse(self.tabs.has_css_class("sd-sliding"))

    def test_animations_off(self):

        self.settings.props.gtk_enable_animations = False
        self.line.knock(self.buttons[0])
        self.assertEqual(self.line.line.rects, ())
        self.assertFalse(self.tabs.has_css_class("sd-sliding"))
