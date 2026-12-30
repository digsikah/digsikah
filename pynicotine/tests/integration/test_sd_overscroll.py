# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config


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
        patcher = patch.dict(config.sections["ui"], {"sd_overscroll": True})
        patcher.start()
        self.addCleanup(patcher.stop)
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
                size = (content.get_width(), content.get_height())
                self._turn_wheel(1 if is_down else -1, page)
                moved = self._get_offset(content, page) - place
                self.assertTrue(-17 < moved < -5 if is_down else 5 < moved < 17, moved)

                self._wait(1000)
                self.assertEqual(self._get_offset(content, page), place)
                self.assertEqual((content.get_width(), content.get_height()), size)
                self.assertFalse(self.sdoverscroll._bounces)  # pylint: disable=protected-access

    def test_many_turns_are_one_movement(self):
        """It neither stops short nor goes back to its place between two notches, and text always is on whole pixels."""

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        content = Gtk.Box(height_request=2000)
        page = Gtk.ScrolledWindow(child=content)
        self._show(page)
        self._go_to_end(page)
        self._wait(100)
        place = self._get_offset(content, page)
        offsets = []

        def on_tick(*_args):
            offsets.append(place - self._get_offset(content, page))
            return GLib.SOURCE_CONTINUE

        self._turn_wheel(1, page)
        tick_id = content.add_tick_callback(on_tick)

        for _ in range(8):
            self._turn_wheel(1, page)

        content.remove_tick_callback(tick_id)
        self.assertGreater(min(offsets), 3)
        self.assertGreater(max(offsets), 16)
        self.assertLessEqual(max(offsets), self.sdoverscroll.LIMIT)
        self.assertEqual(offsets, [round(offset) for offset in offsets])

        # The other way, the page takes over at once
        page.get_vadjustment().set_value(500)
        self.assertFalse(self.sdoverscroll._bounces)  # pylint: disable=protected-access
        self._wait(100)
        self.assertEqual(self._get_offset(content, page), -500)

    def test_a_fast_wheel(self):
        """It gets to the end and goes on in the same frame, before the rows are in their new place: they stayed where
        they were before."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _factory, item: item.set_child(Gtk.Label(label="row", height_request=40)))
        rows = Gtk.ListView(model=Gtk.NoSelection(model=Gtk.StringList.new(["row"] * 200)), factory=factory)
        page = Gtk.ScrolledWindow(child=rows)
        self._show(page)
        page.get_vadjustment().set_value(300)
        self._wait(100)
        page.get_vadjustment().set_value(0)
        self._turn_wheel(-1, page)
        offsets = [self._get_offset(row, page) for row in rows.observe_children() if row.get_mapped()]
        self.assertTrue(0 < min(offsets) < 17, min(offsets))

    def test_closed_halfway(self):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        page = Gtk.ScrolledWindow(child=Gtk.Box(height_request=2000))
        self._show(page)
        self._go_to_end(page)
        self._turn_wheel(1, page)
        self.assertTrue(self.sdoverscroll._bounces)  # pylint: disable=protected-access
        self.window.set_child(None)
        self.assertFalse(self.sdoverscroll._bounces)  # pylint: disable=protected-access

    def test_nothing_moves_when_it_should_not(self):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        for reason, height, value, has_animations, is_on in (
                ("halfway", 2000, 500, True, True), ("fits whole", 100, 0, True, True),
                ("animations off", 2000, 2000, False, True), ("off in Settings", 2000, 2000, True, False)):
            with self.subTest(reason=reason):
                self.settings.props.gtk_enable_animations = has_animations
                config.sections["ui"]["sd_overscroll"] = is_on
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
        self._wait(1000)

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
        provider = Gtk.CssProvider()
        provider.load_from_string("columnview > listview > row { margin: 2px 4px; border: 1px solid; padding: 3px; }")
        Gtk.StyleContext.add_provider_for_display(
            self.window.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.addCleanup(Gtk.StyleContext.remove_provider_for_display, self.window.get_display(), provider)
        self._show(area)
        self._go_to_end(area)
        self._wait(100)

        header = table.get_first_child()
        self._turn_wheel(1, area)
        bounce = self.sdoverscroll._bounces[area]  # pylint: disable=protected-access
        self.assertTrue(0 < len(bounce.places) < 40, len(bounce.places))
        self.assertEqual(self._get_offset(header, area), 0)
        row = bounce.places[-1][0]
        moved = row.compute_bounds(row.get_parent())[1]
        self._wait(1000)
        self.assertFalse(self.sdoverscroll._bounces)  # pylint: disable=protected-access
        placed = row.compute_bounds(row.get_parent())[1]
        self.assertTrue(5 < placed.get_y() - moved.get_y() < 17)

        # Neither moved to a side nor of another size, with its margins, border and padding
        self.assertEqual((moved.get_x(), moved.get_width(), moved.get_height()),
                         (placed.get_x(), placed.get_width(), placed.get_height()))
