# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A new page slides in from the side you're going to, and only what changes moves."""

from unittest import skipIf
from unittest.mock import patch

from pynicotine.tests.integration.test_sd_smooth import HAS_DISPLAY
from pynicotine.tests.integration.test_sd_smooth import wait
from pynicotine.tests.integration.test_sd_smooth import WindowTest

REGION = (0, 40, 400, 100)  # inside the window also on Windows, whose title bar takes a part of it


@skipIf(not HAS_DISPLAY, "Needs GTK 4 and a display")
class PageTurnTest(WindowTest):

    def setUp(self):

        from pynicotine.gtkgui.widgets import sdpageturn

        super().setUp()

        # A busy computer would give up, as it should: here it always gets to the end
        for name in ("LONGEST_GAP", "LONGEST_PAINT"):
            patcher = patch.object(sdpageturn, name, 10)
            patcher.start()
            self.addCleanup(patcher.stop)

        from gi.repository import Gtk

        self.module = sdpageturn
        self.pages = Gtk.Stack()

        for name in ("one", "two"):
            self.pages.add_named(Gtk.Label(label=name), name)

        self.turn = sdpageturn.PageTurn()
        self.turn.set_content(self.pages)
        self.window.set_child(self.turn)
        self.window.present()
        self.distances = []
        paint_moving = self.turn._paint_moving  # pylint: disable=protected-access

        def note_progress(snapshot):
            self.distances.append(self.turn._motion.progress)  # pylint: disable=protected-access
            paint_moving(snapshot)

        self.turn._paint_moving = note_progress  # pylint: disable=protected-access
        wait(400)

    def _go(self, name, direction=(1, 0), region=REGION):
        self.turn.hold(lambda: region, lambda: direction, self.pages.get_visible_child)
        self.pages.set_visible_child_name(name)

    def test_it_gets_there(self):

        self._go("two")
        self.assertTrue(self.turn.is_turning())
        wait(700)
        self.assertGreater(len(self.distances), 1)
        self.assertEqual(self.distances, sorted(self.distances))
        self.assertEqual(self.turn.region, REGION)
        self.assertFalse(self.turn.is_turning())

    def test_the_first_call_knows_where_you_were(self):

        self._go("two", direction=(-1, 0))
        self._go("two", direction=(1, 0))
        wait(700)
        self.assertEqual(self.turn.direction, (-1, 0))

    def test_another_one_halfway(self):

        self._go("two")
        wait(80)
        self._go("one", direction=(-1, 0))
        wait(700)
        self.assertEqual(self.turn.direction, (-1, 0))
        self.assertFalse(self.turn.is_turning())

    def test_never_out_of_the_window(self):

        self._go("two", region=(-10, 40, 5000, 5000))
        wait(700)
        self.assertEqual(self.turn.region, (0, 40, self.turn.get_width(), self.turn.get_height() - 40))

    def test_nothing_to_move(self):

        self._go("two", region=(0, 40, 0, 0))
        wait(300)
        self.assertEqual(self.distances, [])
        self.assertFalse(self.turn.is_turning())

    def test_a_slow_computer(self):

        with patch.object(self.module, "LONGEST_PAINT", 0):
            self._go("two")
            wait(300)

            self.assertEqual(self.distances, [])
            self.assertFalse(self.turn.is_turning())
            self._go("one")
            wait(300)

        # Two in a row: it rests for a while
        for _number in range(self.module.REST):
            self._go("two")
            self.assertFalse(self.turn.is_turning())

        self._go("one")
        self.assertTrue(self.turn.is_turning())

    def test_the_window_goes_away(self):

        self._go("two")
        self.window.set_visible(False)
        self.assertFalse(self.turn.is_turning())

    def test_animations_off(self):

        self.settings.props.gtk_enable_animations = False
        self._go("two")
        self.assertFalse(self.turn.is_turning())
        self.assertEqual(self.pages.get_visible_child_name(), "two")
