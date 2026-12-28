# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import time

from unittest import SkipTest
from unittest import TestCase

try:
    from gi.repository import GLib
except ImportError as error:
    raise SkipTest("PyGObject is needed") from error

from pynicotine.gtkgui.widgets.sdidle import idle_add


class IdleTest(TestCase):

    def setUp(self):
        self.calls = []

    def run_loop(self, seconds):

        context = GLib.MainContext.default()
        ends_at = time.monotonic() + seconds

        while time.monotonic() < ends_at:
            if not context.iteration(False):
                time.sleep(0.001)

    def always_draw(self):
        """There is always another frame, as on Windows while something moves."""

        source_id = GLib.idle_add(lambda: True, priority=GLib.PRIORITY_HIGH_IDLE + 20)
        self.addCleanup(GLib.source_remove, source_id)

    def test_runs_once(self):

        idle_add(self.calls.append, 1)
        self.run_loop(0.3)
        self.assertEqual(self.calls, [1])

    def test_runs_while_something_moves(self):

        self.always_draw()
        GLib.idle_add(self.calls.append, "GLib")
        idle_add(self.calls.append, "ours")
        self.run_loop(0.4)
        self.assertEqual(self.calls, ["ours"])

    def test_cancelled(self):

        self.always_draw()
        GLib.source_remove(idle_add(self.calls.append, 1))
        self.run_loop(0.4)
        self.assertEqual(self.calls, [])

    def test_repeats_while_it_says_so(self):

        def count():
            self.calls.append(1)
            return len(self.calls) < 3

        self.always_draw()
        idle_add(count)
        self.run_loop(0.6)
        self.assertEqual(len(self.calls), 3)
