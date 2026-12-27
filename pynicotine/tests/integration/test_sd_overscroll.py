# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class OverscrollTest(TestCase):
    """Turning the wheel at the end of a page or a list moves what's in it a little, and it comes back."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets import sdoverscroll  # pylint: disable=import-outside-toplevel

        self.settings = Gtk.Settings.get_default()
        self.addCleanup(self.settings.set_property, "gtk-enable-animations",
                        self.settings.props.gtk_enable_animations)
        self.settings.props.gtk_enable_animations = True
        self.window = Gtk.Window(default_width=400, default_height=300)
        self.addCleanup(self.window.destroy)
        self.sdoverscroll = sdoverscroll
        # The hook only sees what's realized after it
        Gtk.ScrolledWindow()
        sdoverscroll.install()

    @staticmethod
    def _wait(milliseconds):

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel

        done = []
        GLib.timeout_add(milliseconds, lambda: done.append(True))

        while not done:
            GLib.MainContext.default().iteration(True)

    def _show(self, child):

        self.window.set_child(child)
        self.window.present()
        self._wait(200)

    def _turn_wheel(self, delta_y, *areas):
        """As GTK does: the wheel goes through each area, from the outside in."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        for area in areas:
            for controller in list(area.observe_controllers()):
                if (isinstance(controller, Gtk.EventControllerScroll)
                        and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE):
                    controller.emit("scroll", 0.0, delta_y)

        self._wait(90)

    def _get_offset(self, widget, area):

        from gi.repository import Graphene  # pylint: disable=import-outside-toplevel
        return widget.compute_point(area, Graphene.Point())[1].y

    @staticmethod
    def _go_to_end(area):

        adjustment = area.get_vadjustment()
        adjustment.set_value(adjustment.get_upper())

    def test_page(self):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        content = Gtk.Box(height_request=2000)
        page = Gtk.ScrolledWindow(child=content)
        self._show(page)

        for is_down in (True, False):
            with self.subTest(is_down=is_down):
                page.get_vadjustment().set_value(2000 if is_down else 0)
                self._wait(50)
                place = self._get_offset(content, page)
                self._turn_wheel(1 if is_down else -1, page)
                moved = self._get_offset(content, page) - place
                self.assertTrue(-17 < moved < -5 if is_down else 5 < moved < 17, moved)

                self._wait(600)
                self.assertAlmostEqual(self._get_offset(content, page), place, delta=0.1)
                self.assertFalse([name for name in content.get_css_classes() if "overscroll" in name])

    def test_nothing_moves_when_it_should_not(self):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        for reason, height, value, has_animations in (
                ("halfway", 2000, 500, True), ("fits whole", 100, 0, True), ("animations off", 2000, 2000, False)):
            with self.subTest(reason=reason):
                self.settings.props.gtk_enable_animations = has_animations
                page = Gtk.ScrolledWindow(child=Gtk.Box(height_request=height))
                self._show(page)
                page.get_vadjustment().set_value(value)
                self._turn_wheel(1, page)
                self.assertNotIn(page, self.sdoverscroll._bounces)  # pylint: disable=protected-access

    def test_list_inside_a_page(self):
        """The list hands the wheel to the page, so only the page can be at the end."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        inner = Gtk.ScrolledWindow(child=Gtk.Box(height_request=1000), height_request=150)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(Gtk.Box(height_request=1000))
        content.append(inner)
        page = Gtk.ScrolledWindow(child=content)
        self._show(page)
        bounces = self.sdoverscroll._bounces  # pylint: disable=protected-access

        self._go_to_end(inner)
        self._turn_wheel(1, page, inner)
        self.assertFalse(bounces)

        self._go_to_end(page)
        self._turn_wheel(1, page, inner)
        self.assertEqual(list(bounces), [page])
        self._wait(600)

        inner.get_vadjustment().set_value(0)
        self._turn_wheel(1, page, inner)
        self.assertFalse(bounces)

    def test_table(self):
        """The rows in sight move, and the titles of the columns don't."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _factory, item: item.set_child(Gtk.Label(label="row")))
        table = Gtk.ColumnView(model=Gtk.NoSelection(model=Gtk.StringList.new(["row"] * 20000)))
        table.append_column(Gtk.ColumnViewColumn(title="Title", factory=factory))
        area = Gtk.ScrolledWindow(child=table)
        self._show(area)
        self._go_to_end(area)
        self._wait(100)

        header = table.get_first_child()
        self._turn_wheel(1, area)
        bounce = self.sdoverscroll._bounces[area]  # pylint: disable=protected-access
        self.assertTrue(0 < len(bounce.widgets) < 40, len(bounce.widgets))
        self.assertEqual(self._get_offset(header, area), 0)
        self._wait(600)
        self.assertFalse(self.sdoverscroll._bounces)  # pylint: disable=protected-access
