# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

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
